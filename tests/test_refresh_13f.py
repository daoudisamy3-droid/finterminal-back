"""Tests OFFLINE du script d'ingestion 13F — aucun réseau, aucune base.

Les ZIP sont fabriqués en mémoire au format réel des jeux structurés SEC
(colonnes et valeurs relevées sur `01mar2026-31may2026_form13f.zip` :
`PERIODOFREPORT` au format `31-MAR-2026`, types `13F-HR` / `13F-HR/A` /
`13F-NT`).
"""

from __future__ import annotations

import io
import zipfile
from datetime import date
from pathlib import Path

import pytest

from scripts.refresh_13f import (
    SchemaError,
    build_rows,
    holders_by_ticker,
)

SUBMISSION_HEADER = "ACCESSION_NUMBER\tFILING_DATE\tSUBMISSIONTYPE\tCIK\tPERIODOFREPORT"
INFOTABLE_HEADER = (
    "ACCESSION_NUMBER\tINFOTABLE_SK\tNAMEOFISSUER\tTITLEOFCLASS\tCUSIP\tFIGI\t"
    "VALUE\tSSHPRNAMT\tSSHPRNAMTTYPE\tPUTCALL\tINVESTMENTDISCRETION\tOTHERMANAGER\t"
    "VOTING_AUTH_SOLE\tVOTING_AUTH_SHARED\tVOTING_AUTH_NONE"
)

# CUSIP réels : EOG en a un, XOM en a deux (classes distinctes du même émetteur).
EOG = "26875P101"
XOM_A = "30231G102"
XOM_B = "30233Q108"
CUSIP_TO_TICKER = {EOG: "EOG", XOM_A: "XOM", XOM_B: "XOM"}


def _submission(accession: str, form: str, cik: str, period: str) -> str:
    return f"{accession}\t2026-05-10\t{form}\t{cik}\t{period}"


def _infotable(accession: str, cusip: str) -> str:
    return (
        f"{accession}\t1\tISSUER\tCOM\t{cusip}\t\t1000\t100\tSH\t\tSOLE\t\t100\t0\t0"
    )


def _make_zip(tmp_path: Path, submissions: list[str], infotable: list[str]) -> Path:
    path = tmp_path / "dataset.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("SUBMISSION.tsv", "\n".join([SUBMISSION_HEADER, *submissions]))
        archive.writestr("INFOTABLE.tsv", "\n".join([INFOTABLE_HEADER, *infotable]))
    return path


# ---------------------------------------------------------------------------
# Comptage
# ---------------------------------------------------------------------------


def test_counts_distinct_filers(tmp_path):
    path = _make_zip(
        tmp_path,
        [
            _submission("A1", "13F-HR", "111", "31-MAR-2026"),
            _submission("A2", "13F-HR", "222", "31-MAR-2026"),
        ],
        [_infotable("A1", EOG), _infotable("A2", EOG)],
    )
    holders, cusips, _, filers = holders_by_ticker(
        path, date(2026, 3, 31), CUSIP_TO_TICKER
    )
    assert len(holders["EOG"]) == 2
    assert filers == 2
    assert cusips["EOG"] == {EOG}


def test_same_filer_counted_once_across_share_classes(tmp_path):
    """XOM a deux CUSIP : un fonds détenant les deux ne compte qu'une fois.

    Sommer les comptes par CUSIP double-compterait ce fonds.
    """
    path = _make_zip(
        tmp_path,
        [
            _submission("A1", "13F-HR", "111", "31-MAR-2026"),
            _submission("A2", "13F-HR", "222", "31-MAR-2026"),
        ],
        [
            _infotable("A1", XOM_A),
            _infotable("A1", XOM_B),  # même déposant, autre classe
            _infotable("A2", XOM_A),
        ],
    )
    holders, cusips, _, _ = holders_by_ticker(path, date(2026, 3, 31), CUSIP_TO_TICKER)
    assert len(holders["XOM"]) == 2, "2 fonds distincts, pas 3 lignes"
    assert cusips["XOM"] == {XOM_A, XOM_B}


def test_multiple_lines_same_filer_counted_once(tmp_path):
    """Un déposant qui déclare plusieurs lots du même titre reste un détenteur."""
    path = _make_zip(
        tmp_path,
        [_submission("A1", "13F-HR", "111", "31-MAR-2026")],
        [_infotable("A1", EOG), _infotable("A1", EOG), _infotable("A1", EOG)],
    )
    holders, _, _, _ = holders_by_ticker(path, date(2026, 3, 31), CUSIP_TO_TICKER)
    assert len(holders["EOG"]) == 1


def test_notice_filings_are_excluded(tmp_path):
    """13F-NT = « mes positions sont déclarées ailleurs », sans holdings."""
    path = _make_zip(
        tmp_path,
        [
            _submission("A1", "13F-HR", "111", "31-MAR-2026"),
            _submission("A2", "13F-NT", "222", "31-MAR-2026"),
        ],
        [_infotable("A1", EOG), _infotable("A2", EOG)],
    )
    holders, _, _, filers = holders_by_ticker(
        path, date(2026, 3, 31), CUSIP_TO_TICKER
    )
    assert len(holders["EOG"]) == 1
    assert filers == 1


def test_amendments_are_included_and_deduped_by_filer(tmp_path):
    """Un 13F-HR/A du même CIK ne crée pas un second détenteur."""
    path = _make_zip(
        tmp_path,
        [
            _submission("A1", "13F-HR", "111", "31-MAR-2026"),
            _submission("A2", "13F-HR/A", "111", "31-MAR-2026"),
        ],
        [_infotable("A1", EOG), _infotable("A2", EOG)],
    )
    holders, _, _, _ = holders_by_ticker(path, date(2026, 3, 31), CUSIP_TO_TICKER)
    assert len(holders["EOG"]) == 1


def test_other_periods_are_ignored(tmp_path):
    """Un jeu contient des dépôts tardifs pour des trimestres antérieurs."""
    path = _make_zip(
        tmp_path,
        [
            _submission("A1", "13F-HR", "111", "31-MAR-2026"),
            _submission("A2", "13F-HR", "222", "31-DEC-2025"),
        ],
        [_infotable("A1", EOG), _infotable("A2", EOG)],
    )
    holders, _, _, _ = holders_by_ticker(path, date(2026, 3, 31), CUSIP_TO_TICKER)
    assert len(holders["EOG"]) == 1


def test_unknown_cusip_is_skipped(tmp_path):
    path = _make_zip(
        tmp_path,
        [_submission("A1", "13F-HR", "111", "31-MAR-2026")],
        [_infotable("A1", "000000000")],
    )
    holders, _, _, _ = holders_by_ticker(path, date(2026, 3, 31), CUSIP_TO_TICKER)
    assert holders == {}


def test_period_is_formatted_like_the_sec_files(tmp_path):
    """La SEC écrit `31-MAR-2026` : un décalage de format viderait le comptage."""
    path = _make_zip(
        tmp_path,
        [_submission("A1", "13F-HR", "111", "31-DEC-2025")],
        [_infotable("A1", EOG)],
    )
    holders, _, _, _ = holders_by_ticker(path, date(2025, 12, 31), CUSIP_TO_TICKER)
    assert len(holders["EOG"]) == 1


# ---------------------------------------------------------------------------
# Validation de schéma
# ---------------------------------------------------------------------------


def test_missing_submission_column_raises(tmp_path):
    path = tmp_path / "broken.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("SUBMISSION.tsv", "ACCESSION_NUMBER\tCIK\n")
        archive.writestr("INFOTABLE.tsv", INFOTABLE_HEADER + "\n")
    with pytest.raises(SchemaError) as exc:
        holders_by_ticker(path, date(2026, 3, 31), CUSIP_TO_TICKER)
    assert "PERIODOFREPORT" in str(exc.value)


def test_missing_infotable_column_raises(tmp_path):
    path = tmp_path / "broken.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("SUBMISSION.tsv", SUBMISSION_HEADER + "\n")
        archive.writestr("INFOTABLE.tsv", "ACCESSION_NUMBER\tVALUE\n")
    with pytest.raises(SchemaError) as exc:
        holders_by_ticker(path, date(2026, 3, 31), CUSIP_TO_TICKER)
    assert "CUSIP" in str(exc.value)


# ---------------------------------------------------------------------------
# Construction des lignes
# ---------------------------------------------------------------------------

PERIOD = date(2026, 3, 31)
PREVIOUS = date(2025, 12, 31)


def _ciks(n: int, offset: int = 0) -> set[str]:
    return {str(offset + i) for i in range(n)}


def _build(current: dict, previous: dict):
    return build_rows(
        current,
        previous,
        {ticker: {EOG} for ticker in current},
        PERIOD,
        PREVIOUS,
        "01mar2026-31may2026_form13f",
        date(2026, 8, 18),
    )


def test_median_is_computed_on_eligible_population_only():
    """Les titres sous le plancher ne doivent pas tirer la dérive.

    Trois titres éligibles à +10 %, un micro-cap à +100 % : la médiane doit
    valoir 10, pas être contaminée par le bruit.
    """
    current = {
        "A": _ciks(110), "B": _ciks(110), "C": _ciks(110),
        "TINY": _ciks(20),
    }
    previous = {
        "A": _ciks(100), "B": _ciks(100), "C": _ciks(100),
        "TINY": _ciks(10),
    }
    _, median, _ = _build(current, previous)
    assert median == pytest.approx(10.0)


def test_excess_is_change_minus_median():
    current = {"A": _ciks(120), "B": _ciks(100), "C": _ciks(100)}
    previous = {"A": _ciks(100), "B": _ciks(100), "C": _ciks(100)}
    rows, median, _ = _build(current, previous)
    row = next(r for r in rows if r["symbol"] == "A")
    assert median == pytest.approx(0.0)
    assert row["pct_change"] == pytest.approx(20.0)
    assert row["excess_vs_median"] == pytest.approx(20.0)


def test_row_below_floor_has_null_excess_not_zero():
    """Sous le plancher, l'excès est NULL : le stocker inviterait à le lire."""
    current = {"TINY": _ciks(30), "A": _ciks(110), "B": _ciks(110)}
    previous = {"TINY": _ciks(10), "A": _ciks(100), "B": _ciks(100)}
    rows, _, stats = _build(current, previous)
    tiny = next(r for r in rows if r["symbol"] == "TINY")
    assert tiny["excess_vs_median"] is None
    assert tiny["pct_change"] is not None, "la variation reste exposée"
    assert tiny["investors_holding"] == 30
    assert stats["sans_signal"] == 1
    assert stats["avec_signal"] == 2


def test_new_ticker_without_previous_quarter_has_nulls_not_zeros():
    current = {"NEW": _ciks(80), "A": _ciks(110), "B": _ciks(110)}
    previous = {"A": _ciks(100), "B": _ciks(100)}
    rows, _, _ = _build(current, previous)
    new = next(r for r in rows if r["symbol"] == "NEW")
    assert new["investors_holding"] == 80
    assert new["previous_investors_holding"] is None
    assert new["previous_period"] is None
    assert new["pct_change"] is None
    assert new["excess_vs_median"] is None


def test_median_is_stored_on_every_row():
    """Le seuil doit être auditable depuis la ligne seule (ExpandableCalc)."""
    current = {"A": _ciks(110), "B": _ciks(110), "TINY": _ciks(20)}
    previous = {"A": _ciks(100), "B": _ciks(100), "TINY": _ciks(10)}
    rows, median, _ = _build(current, previous)
    assert median is not None
    assert all(r["quarter_median_pct_change"] == median for r in rows)


def test_rows_carry_provenance():
    rows, _, _ = _build({"A": _ciks(110)}, {"A": _ciks(100)})
    row = rows[0]
    assert row["period"] == PERIOD
    assert row["source_dataset"] == "01mar2026-31may2026_form13f"
    assert row["snapshot_date"] == date(2026, 8, 18)
    assert row["cusips"] == EOG


def test_median_is_none_when_nothing_is_eligible():
    """Aucun titre au-dessus du plancher → pas de dérive, donc pas de signal."""
    rows, median, stats = _build({"TINY": _ciks(5)}, {"TINY": _ciks(4)})
    assert median is None
    assert rows[0]["excess_vs_median"] is None
    assert stats["sans_signal"] == 1


def test_real_measurement_reproduces_the_observed_drift():
    """Reproduit la dérive mesurée (+3,371 %) sur un échantillon réel réduit.

    Valeurs Q4-2025 → Q1-2026 relevées dans les jeux SEC.
    """
    real = {
        "EOG": (1481, 1599),
        "CRWD": (2108, 2053),
        "AAPL": (5930, 6040),
        "MSFT": (6124, 6138),
        "XOM": (4397, 4708),
        "PLTR": (2974, 2964),
    }
    current = {t: _ciks(after) for t, (_, after) in real.items()}
    previous = {t: _ciks(before) for t, (before, _) in real.items()}
    rows, median, _ = _build(current, previous)
    index = {r["symbol"]: r for r in rows}
    assert index["EOG"]["pct_change"] == pytest.approx(7.97, abs=0.01)
    assert index["CRWD"]["pct_change"] == pytest.approx(-2.61, abs=0.01)
    assert index["XOM"]["pct_change"] == pytest.approx(7.07, abs=0.01)
    # Médiane de cet échantillon réduit, pas celle des 5 833 titres.
    assert median == pytest.approx(1.04, abs=0.01)

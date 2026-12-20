"""D20-2 — la règle « un rapport moyenne diluée / fin d'exercice hors [0,9 ; 1,1]
retire la série de fin d'exercice du symbole ».

Entrées : les gels RÉELS de la Phase 0 (`docs/phase0/actions-fin-exercice-brut.json`,
42 cotations ; `actions-fin-exercice-regle-brut.json`, 32 cotations neuves),
jamais des valeurs écrites à la main. Les attendus sont ceux que les deux
mesures ont rendus AVANT le code (D20-0 §5, D20-1 §5).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import yf_fundamentals as yf

PHASE0 = Path(__file__).parent.parent / "docs" / "phase0"

# D20-1 §4 K2 : exactement ces huit symboles sur les 42 de D20-0.
EXPECTED_D20_0 = {"BRK-B", "BH-A", "AKO-A", "AKO-B", "PBR-A", "BF-A", "BF-B", "GEF-B"}
# D20-1 §5 : trois symboles sur les 32 neufs.
EXPECTED_D20_1 = {"005935.KS", "PRX.AS", "BBD-B.TO"}


def _symbols(name: str) -> list[dict]:
    return json.loads((PHASE0 / name).read_text(encoding="utf-8"))["symbols"]


def _concepts(entry: dict) -> dict:
    """Les deux séries que la règle lit, rebâties telles que `_series_for` les sert."""
    def block(key: str) -> dict:
        return {
            "series": [
                {"year": r["year"], "end": r["end"], "value": r[key]}
                for r in entry["years"]
                if r.get(key) is not None
            ]
        }

    return {yf.SHARES_END: block("shares_outstanding_end"),
            yf.SHARES_AVG: block("shares_outstanding_diluted")}


# D236-1 : quatre actions PRÉFÉRENTIELLES du gel de D20-0 n'avaient déjà aucune
# moyenne diluée en novembre ; leur nombre de fin d'exercice est celui des
# ordinaires, une autre classe que la cotée. Servies sans contrôle avant D236-1,
# retirées depuis (`unverifiable`).
EXPECTED_D20_0_UNVERIFIABLE = {"DCOM-P", "ETI-P", "TFIN-P", "TY-P"}


def _withheld(file: str, status: str = "withheld") -> set[str]:
    out = set()
    for entry in _symbols(file):
        if entry.get("http_status") != 200:
            continue
        concepts = _concepts(entry)
        check = yf.withhold_shares_end(concepts)
        if check and check["status"] in ("withheld", "unverifiable"):
            assert concepts[yf.SHARES_END]["series"] == []
            if check["status"] == status:
                out.add(entry["symbol"])
        elif check:
            assert concepts[yf.SHARES_END]["series"]  # série saine intacte
    return out


def test_replay_of_the_42_listings_of_d20_0_withholds_exactly_the_eight():
    assert _withheld("actions-fin-exercice-brut.json") == EXPECTED_D20_0


def test_replay_of_d20_0_marks_the_four_preferred_shares_unverifiable():
    assert (_withheld("actions-fin-exercice-brut.json", "unverifiable")
            == EXPECTED_D20_0_UNVERIFIABLE)


def test_replay_of_the_32_new_listings_of_d20_1_withholds_exactly_the_three():
    assert _withheld("actions-fin-exercice-regle-brut.json") == EXPECTED_D20_1
    assert _withheld("actions-fin-exercice-regle-brut.json", "unverifiable") == set()


def test_the_withheld_block_serves_every_value_yahoo_gave_and_never_redresses():
    entry = next(e for e in _symbols("actions-fin-exercice-brut.json") if e["symbol"] == "BF-B")
    concepts = _concepts(entry)
    check = yf.withhold_shares_end(concepts)
    row = next(r for r in check["rows"] if r["year"] == 2025)
    assert row["shares_outstanding_end"] == 951_094_000
    assert row["shares_outstanding_diluted"] == 472_950_000
    assert row["ratio"] == pytest.approx(472_950_000 / 951_094_000, rel=1e-12)
    assert row["outside_band"] is True
    assert check["band"] == [0.9, 1.1]
    # La moyenne n'est PAS recopiée à la place du nombre retiré.
    assert concepts[yf.SHARES_END]["series"] == []
    assert concepts[yf.SHARES_AVG]["series"]


def test_a_year_without_an_average_is_not_checked_when_another_year_is():
    concepts = {
        yf.SHARES_END: {"series": [
            {"year": 2025, "end": "2025-12-31", "value": 1_000.0},
            {"year": 2024, "end": "2024-12-31", "value": 990.0},
        ]},
        yf.SHARES_AVG: {"series": [{"year": 2024, "end": "2024-12-31", "value": 985.0}]},
    }
    check = yf.withhold_shares_end(concepts)
    assert check["status"] == "served"
    assert [r["year"] for r in check["rows"]] == [2024]
    assert len(concepts[yf.SHARES_END]["series"]) == 2


def test_no_checkable_year_withholds_the_series_and_says_so():
    """D236-1 : ce cas rendait `None` et servait la série (test réécrit).

    Écrit quand Yahoo servait la moyenne diluée sur 48/48 cotations ; le
    2026-12-20 il ne la sert plus sur aucune (`actions-sans-temoin.md`), et le
    silence laissait passer les séries que la règle retirait.
    """
    concepts = {
        yf.SHARES_END: {"series": [{"year": 2025, "end": "2025-12-31", "value": 1_000.0}]},
        yf.SHARES_AVG: {"series": []},
    }
    check = yf.withhold_shares_end(concepts)
    assert check["status"] == "unverifiable"
    assert concepts[yf.SHARES_END]["series"] == []
    assert check["withheld_values"] == [
        {"year": 2025, "end": "2025-12-31", "shares_outstanding_end": 1_000.0}
    ]
    assert check["rows"] == []


def test_no_end_series_returns_none():
    concepts = {yf.SHARES_END: {"series": []}, yf.SHARES_AVG: {"series": []}}
    assert yf.withhold_shares_end(concepts) is None


def test_replay_of_the_frozen_outage_serves_no_unchecked_series():
    """Gel du 2026-12-20 (D236-1) : 0 moyenne diluée sur 33 cotations."""
    gel = json.loads((PHASE0 / "actions-sans-temoin.json").read_text(encoding="utf-8"))
    statuses = {}
    for row in gel["symbols"]:
        lines = row["lines"]
        assert lines["DilutedAverageShares"] == {}
        out = yf.build_fundamentals_long(
            {"Diluted Average Shares": lines["DilutedAverageShares"]},
            {"Ordinary Shares Number": lines["OrdinarySharesNumber"]},
            {},
            {},
        )
        assert out["concepts"][yf.SHARES_END]["series"] == []
        check = out["coverage"]["shares_end_check"]
        statuses[row["symbol"]] = None if check is None else check["status"]
    assert set(EXPECTED_D20_1) <= {s for s, v in statuses.items() if v == "unverifiable"}
    assert sum(v == "unverifiable" for v in statuses.values()) == 32
    assert statuses["ROG.SW"] is None  # aucune série de fin d'exercice servie


def test_bbd_b_frozen_2025_value_is_named_not_served():
    gel = json.loads((PHASE0 / "actions-sans-temoin.json").read_text(encoding="utf-8"))
    lines = next(r for r in gel["symbols"] if r["symbol"] == "BBD-B.TO")["lines"]
    out = yf.build_fundamentals_long(
        {}, {"Ordinary Shares Number": lines["OrdinarySharesNumber"]}, {}, {}
    )
    check = out["coverage"]["shares_end_check"]
    assert check["status"] == "unverifiable"
    assert any(v["year"] == 2025 and v["shares_outstanding_end"] == 186_068_555
               for v in check["withheld_values"])
    assert any("aucune moyenne diluée" in n for n in out["coverage"]["notes"])


def test_the_band_is_closed_at_both_ends():
    def run(avg: float):
        c = {
            yf.SHARES_END: {"series": [{"year": 2025, "end": "2025-12-31", "value": 100.0}]},
            yf.SHARES_AVG: {"series": [{"year": 2025, "end": "2025-12-31", "value": avg}]},
        }
        return yf.withhold_shares_end(c)["status"]

    assert run(90.0) == "served" and run(110.0) == "served"
    assert run(89.9) == "withheld" and run(110.1) == "withheld"


def test_the_payload_names_the_withdrawal_and_counts_the_concept_as_missing():
    entry = next(e for e in _symbols("actions-fin-exercice-brut.json") if e["symbol"] == "BRK-B")
    income = {"Diluted Average Shares": {r["end"]: r["shares_outstanding_diluted"]
                                         for r in entry["years"]
                                         if r.get("shares_outstanding_diluted") is not None}}
    balance = {"Ordinary Shares Number": {r["end"]: r["shares_outstanding_end"]
                                          for r in entry["years"]
                                          if r.get("shares_outstanding_end") is not None}}
    out = yf.build_fundamentals_long(income, balance, {}, {"currency": "USD", "financialCurrency": "USD"})
    assert out["concepts"][yf.SHARES_END]["series"] == []
    assert yf.SHARES_END in out["coverage"]["missing_concepts"]
    assert out["coverage"]["shares_end_check"]["status"] == "withheld"
    assert any("shares_outstanding_end" in n for n in out["coverage"]["notes"])
    assert out["concepts"][yf.SHARES_AVG]["series"]

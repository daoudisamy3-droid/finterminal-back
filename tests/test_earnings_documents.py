"""Le module d'appariement du lot 13-2 : quel 8-K porte le communiqué.

Hors réseau. Les cas écrits à la main fixent la règle ; le rejeu sur l'index
figé de 13-0 (`docs/phase0/resultats-index.json`) vérifie que le module rend
les 56 appariements que la Phase 0 a mesurés, à la date près.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import earnings_documents as ed

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"


def _recent(rows):
    """Lignes → colonnes parallèles, la forme de `filings.recent`."""
    cols = ("form", "filingDate", "reportDate", "items", "accessionNumber")
    return {c: [r.get(c, "") for r in rows] for c in cols}


def _row(form, filing, report="", items="", acc=None):
    return {"form": form, "filingDate": filing, "reportDate": report,
            "items": items, "accessionNumber": acc or f"{form}-{filing}"}


def test_the_latest_release_in_the_window_is_the_one_paired():
    out = ed.pair_reports(_recent([
        _row("10-Q", "2025-05-01", report="2025-03-31"),
        _row("8-K", "2025-05-01", items="2.02,9.01"),
        _row("8-K", "2025-04-10", items="2.02"),
    ]))
    rep = out["reports"][0]
    assert rep["release"]["filing_date"] == "2025-05-01"
    assert rep["release"]["has_item_901"] is True
    assert rep["release_unavailable_reason"] is None
    # Le 2.02 de début de trimestre est servi à part, jamais comme communiqué.
    assert [k["filing_date"] for k in out["other_item_202"]] == ["2025-04-10"]
    assert out["other_item_202"][0]["has_item_901"] is False


def test_a_release_outside_the_window_is_not_paired():
    # Déposé avant la fin de période ou après le rapport : hors fenêtre.
    out = ed.pair_reports(_recent([
        _row("10-Q", "2025-05-01", report="2025-03-31"),
        _row("8-K", "2025-03-30", items="2.02,9.01"),
        _row("8-K", "2025-05-02", items="2.02,9.01"),
    ]))
    rep = out["reports"][0]
    assert rep["release"] is None
    assert rep["release_unavailable_reason"] == ed.REASON_NO_RELEASE_IN_WINDOW


def test_an_8k_without_item_202_is_never_a_release():
    out = ed.pair_reports(_recent([
        _row("10-Q", "2025-05-01", report="2025-03-31"),
        _row("8-K", "2025-05-01", items="7.01,9.01"),
    ]))
    assert out["reports"][0]["release"] is None
    assert out["other_item_202"] == []


def test_amendments_are_not_reports():
    out = ed.pair_reports(_recent([
        _row("10-Q/A", "2025-06-01", report="2025-03-31"),
        _row("10-Q", "2025-05-01", report="2025-03-31"),
        _row("8-K", "2025-05-01", items="2.02,9.01"),
    ]))
    assert [r["form"] for r in out["reports"]] == ["10-Q"]


def test_a_foreign_filer_gets_a_named_null_not_a_6k():
    out = ed.pair_reports(_recent([
        _row("6-K", "2025-05-01"),
        _row("20-F", "2025-03-01", report="2024-12-31"),
    ]))
    assert out["profile"] == "foreign"
    assert out["reports"] == []
    assert out["unavailable_reason"] == ed.REASON_NOT_IN_INDEX


def test_an_empty_index_is_not_called_foreign():
    out = ed.pair_reports(_recent([]))
    assert out["profile"] == "no_periodic_report"
    assert out["unavailable_reason"] == ed.REASON_NOT_IN_INDEX


def test_limit_keeps_the_most_recent_reports():
    rows = []
    for y in (2023, 2024, 2025):
        rows.append(_row("10-Q", f"{y}-05-01", report=f"{y}-03-31"))
        rows.append(_row("8-K", f"{y}-05-01", items="2.02,9.01"))
    out = ed.pair_reports(_recent(rows), limit=2)
    assert [r["filing_date"] for r in out["reports"]] == ["2025-05-01", "2024-05-01"]
    # Le 2.02 de 2023 n'est pas « non apparié » : son rapport n'est pas servi.
    assert out["other_item_202"] == []


def test_the_merged_index_cik_is_carried():
    recent = _recent([
        _row("10-Q", "2025-05-01", report="2025-03-31"),
        _row("8-K", "2025-05-01", items="2.02,9.01"),
    ])
    recent["cik"] = ["0000000002", "0000000001"]
    out = ed.pair_reports(recent)
    assert out["reports"][0]["cik"] == "0000000002"
    assert out["reports"][0]["release"]["cik"] == "0000000001"


# ------------------------------------- D88 : les 2.02 d'après le dernier rapport


def _pending_rows():
    return _recent([
        _row("8-K", "2025-08-20", items="7.01,9.01", acc="autre"),
        _row("8-K", "2025-08-05", items="2.02,9.01", acc="attente-2"),
        _row("8-K", "2025-07-10", items="2.02", acc="attente-1"),
        _row("10-Q", "2025-05-08", report="2025-03-31", acc="rapport"),
        _row("8-K", "2025-05-01", items="2.02,9.01", acc="communique"),
    ])


def test_a_202_filed_after_the_latest_report_is_served_apart():
    out = ed.pair_reports(_pending_rows())
    after = out["item_202_after_last_report"]
    assert [k["accession_number"] for k in after] == ["attente-2", "attente-1"]
    assert [k["has_item_901"] for k in after] == [True, False]
    # Jamais présenté comme le communiqué d'un rapport, ni mêlé aux autres.
    assert out["reports"][0]["release"]["accession_number"] == "communique"
    assert out["other_item_202"] == []


def test_the_limit_does_not_move_what_follows_the_latest_report():
    assert ed.pair_reports(_pending_rows(), limit=1)["item_202_after_last_report"] == (
        ed.pair_reports(_pending_rows())["item_202_after_last_report"]
    )


def test_a_filer_without_a_report_serves_an_empty_list():
    assert ed.pair_reports(_recent([]))["item_202_after_last_report"] == []


def test_a_pending_202_is_readable_as_a_release():
    pairs = ed.pair_reports(_pending_rows())
    pending = ed.find_pending_release(pairs, "attente-2")
    assert pending["release"]["accession_number"] == "attente-2"
    out = ed.document_payload(pending, "release", source_document=None, text="Résultats")
    assert out["text"] == "Résultats"
    # Aucun rapport : le payload ne fait pas passer le 8-K pour un rapport.
    assert out["report"] is None


def test_only_the_pending_list_is_found_there():
    pairs = ed.pair_reports(_pending_rows())
    for accession in ("rapport", "communique", "autre", ""):
        assert ed.find_pending_release(pairs, accession) is None
    assert ed.find_report(pairs, "attente-2") is None


# ------------------------------------------------- rejeu sur l'index de 13-0

FROZEN = json.loads((PHASE0 / "resultats-index.json").read_text(encoding="utf-8"))
MEASURED = json.loads((PHASE0 / "resultats-documents.json").read_text(encoding="utf-8"))
DOMESTIC = ("EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX")


def _frozen(symbol):
    return ed.pair_reports(_recent(FROZEN["symbols"][symbol]["rows"]))


@pytest.mark.parametrize("symbol", DOMESTIC)
def test_replays_the_56_pairs_of_phase0(symbol):
    out = _frozen(symbol)
    assert out["profile"] == "domestic"
    got = [(r["form"], r["report_date"], r["filing_date"], r["release"]["filing_date"])
           for r in out["reports"]]
    want = [(p["form"], p["reportDate"], p["filingDate"], p["release_filing_date"])
            for p in MEASURED["symbols"][symbol]["pairs"]]
    assert got == list(reversed(want))
    assert all(r["release"]["has_item_901"] for r in out["reports"])


def test_the_unpaired_202_are_the_measured_ones():
    # 13-1 §5.2 : les 7 d'EOG sans `9.01`, les 2 d'ARDX avec, le complément
    # de TMDX — dans la fenêtre que couvrent les huit rapports servis.
    eog = _frozen("EOG")["other_item_202"]
    assert len(eog) == 7 and not any(k["has_item_901"] for k in eog)
    ardx = _frozen("ARDX")["other_item_202"]
    assert len(ardx) == 2 and all(k["has_item_901"] for k in ardx)
    tmdx = _frozen("TMDX")["other_item_202"]
    assert [k["filing_date"] for k in tmdx] == ["2026-02-27"]
    for s in ("TTAN", "RS", "MPWR", "KEX"):
        assert _frozen(s)["other_item_202"] == []


def test_rio_is_foreign_on_the_frozen_index():
    out = _frozen("RIO")
    assert out["profile"] == "foreign"
    assert out["unavailable_reason"] == ed.REASON_NOT_IN_INDEX

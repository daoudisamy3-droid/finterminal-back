"""D107 — les achats d'initiés tombent sur l'action, pas sur un autre papier du CIK.

Mesure : `docs/phase0/symbole-inities.md` (`SRZNW`, `SPG-PJ`, `NEWTP` servis à la
place de l'action : le dernier symbole d'un CIK écrasait les autres).
"""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import date

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import DiscoveryMetrics
from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm

TODAY = date(2026, 11, 29)


def _declared(*texts: str) -> list[set[str]]:
    return [dm.declared_symbols(t) for t in texts]


def test_the_declared_text_is_cut_into_symbols():
    assert dm.declared_symbols("NYSE: brk.a, BRK.B") == {"NYSE", "BRK-A", "BRK-B"}
    assert dm.declared_symbols(None) == set()


def test_another_paper_shape_is_set_aside_before_any_declaration():
    scope = [("SPG", 1), ("SPG-PJ", 1), ("SRZN", 2), ("SRZNW", 2)]
    assert dm.insider_symbols(scope, {}) == {1: "SPG", 2: "SRZN"}


def test_the_unit_a_filer_writes_does_not_win_over_the_share():
    scope = [("XSLL", 3), ("XSLLU", 3), ("XSLLW", 3)]
    assert dm.insider_symbols(scope, {3: _declared("XSLLU", "XSLLU")}) == {3: "XSLL"}


def test_between_two_plain_symbols_the_filers_say_which():
    """`HCXY` (une dette cotée) passe avant `HTGC` à longueur égale."""
    scope = [("HCXY", 4), ("HTGC", 4), ("BATRA", 5), ("BATRK", 5)]
    declared = {4: _declared("HTGC", "HTGC"), 5: _declared("BATRA", "BATRK", "BATRK")}
    assert dm.insider_symbols(scope, declared) == {4: "HTGC", 5: "BATRK"}


def test_a_tie_goes_to_the_shortest_then_the_alphabet():
    scope = [("GOOG", 6), ("GOOGL", 6)]
    assert dm.insider_symbols(scope, {6: _declared("GOOG, GOOGL")}) == {6: "GOOG"}


def test_no_symbol_named_writes_nothing():
    assert dm.insider_symbols([("PFH", 7), ("PRU", 7)], {7: _declared("NONE")}) == {}


def test_a_single_symbol_needs_no_declaration():
    assert dm.insider_symbols([("ACME", 8)], {}) == {8: "ACME"}


def _form345(cik: int, declared: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(
            "SUBMISSION.tsv",
            "ACCESSION_NUMBER\tFILING_DATE\tISSUERCIK\tISSUERTRADINGSYMBOL\tDOCUMENT_TYPE\n"
            f"A1\t01-AUG-2026\t{cik:010d}\t{declared}\t4\n",
        )
        zf.writestr(
            "REPORTINGOWNER.tsv",
            "ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNERNAME\nA1\t7\tDOE JOHN\n",
        )
        zf.writestr(
            "NONDERIV_TRANS.tsv",
            "ACCESSION_NUMBER\tTRANS_CODE\tTRANS_SHARES\tTRANS_PRICEPERSHARE\tTRANS_DATE\n"
            "A1\tP\t100\t10\t30-JUL-2026\n",
        )
    return buffer.getvalue()


def _run(monkeypatch, payload: bytes, scope, predecessors) -> dict:
    seen: dict = {}

    async def fake_get(url: str, timeout: float = 300.0) -> httpx.Response:
        if "2026q4" in url:
            return httpx.Response(404)
        return httpx.Response(200, content=payload)

    async def fake_upsert(rows, after=None) -> int:
        seen["rows"], seen["after"] = rows, after
        return len(rows)

    monkeypatch.setattr(rdm, "_sec_get", fake_get)
    monkeypatch.setattr(rdm, "upsert", fake_upsert)
    asyncio.run(rdm.stage_insiders(scope, TODAY, predecessors))
    return seen


def test_the_stage_writes_the_declared_symbol(monkeypatch):
    seen = _run(monkeypatch, _form345(42, "BATRA"), [("BATRA", 42), ("BATRK", 42)], {})
    assert [r["symbol"] for r in seen["rows"]] == ["BATRA"]


def test_the_filings_of_the_predecessor_name_the_symbol_of_the_holding(monkeypatch):
    scope = [("DMRC", 50), ("DMRZ", 50)]
    seen = _run(monkeypatch, _form345(42, "DMRC"), scope, {"DMRC": 42, "DMRZ": 42})
    assert [r["symbol"] for r in seen["rows"]] == ["DMRC"]


def test_a_row_of_the_same_pass_on_another_symbol_is_cleared():
    """Rejoué le même jour sur le même jeu, `SRZNW` ne doit pas rester à côté."""
    engine = create_engine("sqlite://")
    DiscoveryMetrics.__table__.create(engine)
    with Session(engine) as session:
        for symbol in ("SRZN", "SRZNW"):
            session.add(
                DiscoveryMetrics(
                    symbol=symbol,
                    cik=2,
                    insider_buyers=12,
                    insider_dataset="2026q3",
                    insider_snapshot_date=TODAY,
                )
            )
        session.commit()
        session.execute(rdm.build_clear_insiders("2026q3", TODAY, ["SRZN"]))
        session.commit()
        rows = {r.symbol: r.insider_buyers for r in session.scalars(select(DiscoveryMetrics))}
    assert rows == {"SRZN": 12, "SRZNW": None}

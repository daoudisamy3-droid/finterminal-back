"""R13-1b — le bloc `atm_program` de `/quality`, rejoué sur les réponses réelles de la SEC.

Entrées : le gel de la Phase 0 (`docs/phase0/dilution-atm-b4-brut.json`, la
requête à cinq formes lue à `efts.sec.gov` le 2026-11-23 pour MSTR, RIOT et
ARDX), remis dans la forme de `efts.sec.gov` ; et l'index `submissions` réel
d'EOG (`tests/fixtures/cik_cinq_familles/`). Les cas limites écrits à la main
sont nommés comme tels.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routes.ticker import get_services, router
from app.services import atm_program

ROOT = Path(__file__).resolve().parent.parent
GEL = json.loads((ROOT / "docs" / "phase0" / "dilution-atm-b4-brut.json").read_text(encoding="utf-8"))
FIXTURES = ROOT / "tests" / "fixtures" / "cik_cinq_familles"
AS_OF = date(2026, 11, 16)  # la fin de la fenêtre lue par la Phase 0
START = date(2023, 11, 16)


def _page(frozen: dict[str, Any], cik: str) -> dict[str, Any]:
    """Le gel remis dans la forme de `efts.sec.gov` (une page, `ciks` de la requête)."""
    return {"hits": {
        "total": {"value": frozen["total"], "relation": frozen["relation"]},
        "hits": [{"_id": i, "_source": {"adsh": a, "form": f, "root_forms": [r], "file_date": d, "ciks": [cik]}}
                 for i, a, f, r, d in frozen["hits"]],
    }}


def _gel_pages(symbol: str) -> list[list[dict[str, Any]]]:
    cik = GEL["ciks"][symbol]
    return [[_page(GEL["symbols"][symbol][q], cik)] for q in ("Q3a", "Q3b")]


def _block(symbol: str) -> dict[str, Any]:
    return atm_program.build_atm_program(_gel_pages(symbol), AS_OF, START, GEL["ciks"][symbol])


def _compact(obj: Any) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


# ---------------------------------------------------------------------------
# le bloc, sur le gel


def test_mstr_serves_its_31_supplements_and_its_registration_on_two_lines():
    block = _block("MSTR")
    assert block["search_complete"] is True
    assert block["prospectus_supplements"]["count"] == 31
    assert {f["root_form"] for f in block["prospectus_supplements"]["filings"]} == {"424B5"}
    regs = block["registrations"]
    assert regs["count"] == 1
    assert (regs["filings"][0]["form"], regs["filings"][0]["filing_date"]) == ("S-3ASR", "2024-08-01")


@pytest.mark.parametrize("symbol, supplements, registration_date", [
    ("RIOT", ["2025-12-31", "2024-02-26"], "2024-08-09"),
    ("ARDX", [], "2025-11-03"),
])
def test_a_program_announced_only_in_the_shelf_is_its_own_line(symbol, supplements, registration_date):
    block = _block(symbol)
    assert [f["filing_date"] for f in block["prospectus_supplements"]["filings"]] == supplements
    assert block["prospectus_supplements"]["count"] == len(supplements)
    assert [f["filing_date"] for f in block["registrations"]["filings"]] == [registration_date]


def test_two_pieces_of_one_filing_are_served_once():
    # RIOT : la S-3ASR du 2024-08-09 est rendue deux fois par requête (prospectus et pièce 1.2)
    hits = GEL["symbols"]["RIOT"]["Q3a"]["hits"]
    assert sum(h[1] == "0001558370-24-011763" for h in hits) == 2
    assert _block("RIOT")["registrations"]["count"] == 1


def test_each_filing_carries_its_index_link():
    f = _block("RIOT")["registrations"]["filings"][0]
    assert f["url"] == ("https://www.sec.gov/Archives/edgar/data/1167419/000155837024011763/"
                        "0001558370-24-011763-index.htm")


def test_the_block_says_it_is_a_mention_never_an_issuance():
    block = _block("MSTR")
    assert block["meaning"] == "mention_of_an_at_the_market_program_not_an_issuance"
    assert "shares" not in json.dumps(block)


def test_the_block_is_small():
    assert _compact(_block("MSTR")) < 12_000


def test_an_incomplete_search_lists_what_it_read_but_counts_nothing():
    """Écrit à la main : `relation` = `gte`, ou moins de rendus que le total."""
    pages = _gel_pages("MSTR")
    pages[0][0]["hits"]["total"]["relation"] = "gte"
    block = atm_program.build_atm_program(pages, AS_OF, START, None)
    for line in ("prospectus_supplements", "registrations"):
        assert block[line]["count"] is None
        assert block[line]["count_unavailable_reason"] == "full_text_search_incomplete"
    assert len(block["prospectus_supplements"]["filings"]) == 31
    pages = _gel_pages("MSTR")
    pages[1][0]["hits"]["total"]["value"] = 500
    assert atm_program.build_atm_program(pages, AS_OF, START, None)["search_complete"] is False


# ---------------------------------------------------------------------------
# la lecture


class _Edgar:
    def __init__(self, index: Any = None, pages: dict[str, list[dict[str, Any]]] | Exception | None = None):
        self.index = index
        self.pages = pages
        self.calls: list[tuple[str, int]] = []

    async def get_submissions_resolved(self, symbol: str) -> Any:
        if isinstance(self.index, Exception):
            raise self.index
        return self.index, {"merged": False}

    async def search_filings_bounded(self, symbol, query, forms, start, end, offset=0):
        assert forms == "424B5,S-3,S-3ASR,F-3,F-3ASR"
        self.calls.append((query, offset))
        if isinstance(self.pages, Exception):
            raise self.pages
        return self.pages[query][offset // 100]


def _index(*rows: tuple[str, str]) -> dict[str, Any]:
    """Écrit à la main : un index minimal, `files` vide."""
    return {"cik": "1050446", "filings": {"recent": {
        "form": [f for f, _ in rows], "filingDate": [d for _, d in rows],
        "accessionNumber": [f"a-{i}" for i in range(len(rows))], "fileNumber": [None] * len(rows),
    }, "files": []}}


def _mstr_pages() -> dict[str, list[dict[str, Any]]]:
    q3a, q3b = _gel_pages("MSTR")
    return {'"at-the-market"': q3a, '"at the market offering"': q3b}


def test_an_index_without_any_of_the_five_forms_costs_no_search():
    eog = json.loads((FIXTURES / "submissions_EOG_witness.json").read_text(encoding="utf-8"))
    edgar = _Edgar(index=_index(("10-K", "2026-02-20"), ("424B2", "2025-05-01")))
    block, reason = asyncio.run(atm_program.read_atm_program("EOG", edgar, AS_OF))
    assert reason is None and edgar.calls == []
    assert block["prospectus_supplements"] == {
        "forms_read": ["424B5"], "count": 0, "count_unavailable_reason": None, "filings": []}
    assert block["registrations"]["count"] == 0
    # l'index réel d'EOG porte une S-3ASR dans la fenêtre : la recherche part
    assert atm_program._candidates_in_window(eog, START, AS_OF) is True


def test_an_index_with_a_page_beyond_recent_is_searched_anyway():
    index = _index(("10-K", "2026-02-20"))
    index["filings"]["files"] = [{"name": "p-001.json", "filingTo": "2025-01-01"}]
    edgar = _Edgar(index=index, pages=_mstr_pages())
    block, _ = asyncio.run(atm_program.read_atm_program("MSTR", edgar, AS_OF))
    assert len(edgar.calls) == 2
    assert block["prospectus_supplements"]["count"] == 31


def test_a_title_with_supplements_reads_both_phrases_in_the_window():
    edgar = _Edgar(index=_index(("424B5", "2026-11-02")), pages=_mstr_pages())
    block, reason = asyncio.run(atm_program.read_atm_program("MSTR", edgar, AS_OF))
    assert reason is None
    assert sorted(edgar.calls) == [('"at the market offering"', 0), ('"at-the-market"', 0)]
    assert (block["as_of"], block["window_start"]) == ("2026-11-16", "2023-11-16")


def test_a_second_page_is_read_when_the_total_says_so():
    """Écrit à la main : 150 résultats, deux pages de 100 et 50."""
    def page(n: int, start: int) -> dict[str, Any]:
        return {"hits": {"total": {"value": 150, "relation": "eq"}, "hits": [
            {"_id": f"x{i}", "_source": {"adsh": f"x{i}", "form": "424B5", "root_forms": ["424B5"],
                                         "file_date": "2025-01-01", "ciks": ["1"]}}
            for i in range(start, start + n)]}}
    pages = [page(100, 0), page(50, 100)]
    edgar = _Edgar(index=_index(("424B5", "2025-01-01")),
                   pages={'"at-the-market"': pages, '"at the market offering"': pages})
    block, _ = asyncio.run(atm_program.read_atm_program("MSTR", edgar, AS_OF))
    assert ('"at-the-market"', 100) in edgar.calls and len(edgar.calls) == 4
    assert block["prospectus_supplements"]["count"] == 150


def test_out_of_us_coverage_costs_no_call():
    edgar = _Edgar()
    assert asyncio.run(atm_program.read_atm_program("AIXA.DE", edgar)) == (None, "out_of_coverage")
    assert edgar.calls == []


@pytest.mark.parametrize("error, reason", [
    (TickerNotFoundError(), "not_in_sec_ticker_table"),
    (SourceUnavailableError("edgar", "HTTP 500"), "source_unavailable"),
    (RateLimitError("edgar"), "source_unavailable"),
    (DataIncompleteError(), "empty_submissions"),
])
def test_each_known_refusal_has_its_own_reason_on_the_index_or_the_search(error, reason):
    assert asyncio.run(atm_program.read_atm_program("MSTR", _Edgar(index=error), AS_OF)) == (None, reason)
    edgar = _Edgar(index=_index(("424B5", "2026-11-02")), pages=error)
    assert asyncio.run(atm_program.read_atm_program("MSTR", edgar, AS_OF)) == (None, reason)


def test_an_unknown_defect_is_not_disguised_as_an_absence():
    with pytest.raises(RuntimeError):
        asyncio.run(atm_program.read_atm_program("MSTR", _Edgar(index=RuntimeError("bug")), AS_OF))


# ---------------------------------------------------------------------------
# la route


class _RouteEdgar(_Edgar):
    async def get_fundamentals_long(self, symbol: str) -> Any:
        raise SourceUnavailableError("edgar", "scores hors sujet ici")


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_route_serves_the_block_beside_data(client: TestClient, monkeypatch):
    edgar = _RouteEdgar(index=_index(("424B5", "2026-11-02")), pages=_mstr_pages())

    async def fake_quality(symbol, edgar, yfsvc, years):
        return {"years": []}

    monkeypatch.setattr("app.services.quality.get_quality", fake_quality)
    client.app.dependency_overrides[get_services] = lambda: (None, edgar, None)
    body = client.get("/api/v1/ticker/MSTR/quality").json()
    assert body["atm_program"]["source"] == "sec_full_text_search"
    assert body["atm_program_unavailable_reason"] is None
    assert "shelf_registration" in body and "auditor" in body


def test_route_names_the_absence_and_keeps_the_rest(client: TestClient, monkeypatch):
    edgar = _RouteEdgar(index=_index(("424B5", "2026-11-02")), pages=SourceUnavailableError("edgar", "HTTP 500"))

    async def fake_quality(symbol, edgar, yfsvc, years):
        return {"years": []}

    monkeypatch.setattr("app.services.quality.get_quality", fake_quality)
    client.app.dependency_overrides[get_services] = lambda: (None, edgar, None)
    body = client.get("/api/v1/ticker/MSTR/quality").json()
    assert body["atm_program"] is None
    assert body["atm_program_unavailable_reason"] == "source_unavailable"
    assert body["shelf_registration"] is not None

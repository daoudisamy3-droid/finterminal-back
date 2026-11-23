"""R19-1 — `/filings/search` borné par formulaire, item et dates.

Entrées : le gel de R19-0 (`docs/phase0/recherche-filtree-brut.json`, lu à
`efts.sec.gov` le 2026-11-23 pour EOG, CRWD, MSTR et JPM), remis dans la
forme d'EFTS et découpé en pages de 100. Les cas limites écrits à la main sont
nommés comme tels.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.routes.ticker import get_services, router
from app.services import filings_search

ROOT = Path(__file__).resolve().parent.parent
GEL = json.loads((ROOT / "docs" / "phase0" / "recherche-filtree-brut.json").read_text(encoding="utf-8"))
START, END = "2023-11-23", "2026-11-23"


def _hits(symbol: str) -> list[dict[str, Any]]:
    """R1 du gel (tous les 8-K de la fenêtre) dans la forme d'EFTS."""
    return [{"_id": i, "_source": {"adsh": a, "form": f, "root_forms": [r], "file_date": d, "items": items}}
            for i, a, f, r, d, items in GEL["symbols"][symbol]["R1"]["hits"]]


class _Edgar:
    """Rend le gel page par page ; note chaque appel borné."""

    def __init__(self, hits: list[dict[str, Any]], relation: str = "eq", total: int | None = None):
        self.hits, self.relation = hits, relation
        self.total = len(hits) if total is None else total
        self.calls: list[tuple] = []
        self.plain: list[tuple] = []

    async def get_cik(self, symbol: str) -> str:
        return "0000000001"

    async def search_filings(self, symbol: str, query: str) -> Any:
        self.plain.append((symbol, query))
        return {"hits": {"total": {"value": 1, "relation": "eq"}, "hits": []}}

    async def search_filings_bounded(self, symbol, query, forms, start, end, offset=0) -> Any:
        self.calls.append((symbol, query, forms, start, end, offset))
        return {"hits": {"total": {"value": self.total, "relation": self.relation},
                         "hits": self.hits[offset:offset + filings_search.PAGE]}}


def _run(edgar: _Edgar, symbol: str, **kw: Any) -> Any:
    args = {"q": None, "forms": None, "items": None, "start": None, "end": None, **kw}
    bounds = filings_search.parse_bounds(**args)
    return asyncio.run(filings_search.search(edgar, symbol, bounds))


# --- le filtre par item, sur le gel -----------------------------------------


@pytest.mark.parametrize("symbol,expected", [("EOG", 5), ("CRWD", 5), ("MSTR", 7), ("JPM", 12)])
def test_item_filter_keeps_exactly_the_measured_5_02(symbol: str, expected: int):
    """La colonne « portent 5.02 » du §5 de R19-0, retrouvée dépôt par dépôt."""
    edgar = _Edgar(_hits(symbol))
    body = _run(edgar, symbol, forms="8-K", items="5.02", start=START, end=END)

    assert body["hits"]["total"] == {"value": expected, "relation": "eq"}
    assert all("5.02" in h["_source"]["items"] for h in body["hits"]["hits"])
    f = body["filter"]
    assert f["complete"] is True and f["incomplete_reason"] is None
    assert f["scanned"] == GEL["symbols"][symbol]["R1"]["total"]
    assert f["items_filtered_by"] == "finterminal"


def test_mstr_reads_its_two_pages_and_no_more():
    """Le prix mesuré : 191 8-K sur trois ans = 2 pages de 100."""
    edgar = _Edgar(_hits("MSTR"))
    body = _run(edgar, "MSTR", forms="8-K", items="5.02", start=START, end=END)

    assert [c[5] for c in edgar.calls] == [0, 100]
    assert body["filter"]["pages_read"] == 2
    assert all(c[1] is None for c in edgar.calls)  # aucune phrase envoyée


def test_several_items_match_any_of_them():
    edgar = _Edgar(_hits("EOG"))
    one = _run(_Edgar(_hits("EOG")), "EOG", forms="8-K", items="5.07", start=START, end=END)
    both = _run(edgar, "EOG", forms="8-K", items="5.02,5.07", start=START, end=END)
    assert both["hits"]["total"]["value"] == 5 + one["hits"]["total"]["value"]
    assert both["filter"]["items"] == ["5.02", "5.07"]


def test_page_cap_is_named_never_silent():
    """Écrit à la main : 700 résultats annoncés, le plafond coupe à 500."""
    many = _hits("MSTR") * 4  # 764 résultats
    edgar = _Edgar(many[:700], total=700)
    body = _run(edgar, "MSTR", forms="8-K", items="5.02", start=START, end=END)

    f = body["filter"]
    assert f["pages_read"] == filings_search.MAX_PAGES
    assert f["complete"] is False
    assert f["incomplete_reason"] == "page_cap_reached"
    assert body["hits"]["total"]["relation"] == "gte"
    assert f["source_total"] == {"value": 700, "relation": "eq"}


def test_inexact_source_count_is_named():
    """Écrit à la main : la SEC annonce un total « au moins »."""
    edgar = _Edgar(_hits("EOG"), relation="gte")
    body = _run(edgar, "EOG", forms="8-K", items="5.02", start=START, end=END)
    assert body["filter"]["incomplete_reason"] == "source_count_not_exact"
    assert body["hits"]["total"]["relation"] == "gte"


# --- les autres modes --------------------------------------------------------


def test_bounded_without_items_is_one_raw_page_at_offset():
    edgar = _Edgar(_hits("MSTR"))
    bounds = filings_search.parse_bounds(None, "8-K", None, START, END)
    body = asyncio.run(filings_search.search(edgar, "MSTR", bounds, offset=100))

    assert edgar.calls == [("MSTR", None, "8-K", START, END, 100)]
    assert len(body["hits"]["hits"]) == 91
    assert body["hits"]["total"]["value"] == 191  # le total de la SEC, intact
    assert body["filter"]["offset"] == 100
    assert body["filter"]["items_filtered_by"] is None


def test_phrase_alone_keeps_the_old_call():
    """Sans borne : le même appel qu'avant R19-1, sans bloc `filter`."""
    edgar = _Edgar([])
    body = _run(edgar, "EOG", q="climate")
    assert edgar.plain == [("EOG", "climate")]
    assert edgar.calls == []
    assert "filter" not in body


def test_forms_alone_is_a_bound():
    edgar = _Edgar(_hits("EOG"))
    _run(edgar, "EOG", forms="10-k, 10-q")
    assert edgar.calls == [("EOG", None, "10-K,10-Q", None, None, 0)]


# --- les refus, avant tout appel --------------------------------------------


@pytest.mark.parametrize("kw,error", [
    ({}, "missing_query"),
    ({"q": "   "}, "missing_query"),
    ({"start": START}, "incomplete_date_range"),
    ({"start": "2026-13-01", "end": END}, "invalid_date"),
    ({"start": END, "end": START}, "invalid_date_range"),
    ({"forms": "8-K", "items": "5.02"}, "items_need_date_range"),
    ({"forms": "8-K", "items": "502", "start": START, "end": END}, "invalid_items"),
    ({"forms": "8-K;DROP", "start": START, "end": END}, "invalid_forms"),
])
def test_refusals_carry_their_label(kw: dict, error: str):
    args = {"q": None, "forms": None, "items": None, "start": None, "end": None, **kw}
    with pytest.raises(filings_search.InvalidSearch) as e:
        filings_search.parse_bounds(**args)
    assert e.value.error == error


# --- la route ----------------------------------------------------------------


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_route_serves_the_filtered_search(client: TestClient):
    edgar = _Edgar(_hits("EOG"))
    client.app.dependency_overrides[get_services] = lambda: (None, edgar, None)
    r = client.get("/api/v1/ticker/EOG/filings/search",
                   params={"forms": "8-K", "items": "5.02", "start": START, "end": END})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["hits"]["total"]["value"] == 5
    assert data["filter"]["complete"] is True


def test_route_refuses_before_calling_the_sec(client: TestClient):
    edgar = _Edgar(_hits("EOG"))
    client.app.dependency_overrides[get_services] = lambda: (None, edgar, None)
    r = client.get("/api/v1/ticker/EOG/filings/search", params={"items": "5.02"})
    assert r.status_code == 422
    assert r.json()["detail"]["error"] == "items_need_date_range"
    assert edgar.calls == [] and edgar.plain == []

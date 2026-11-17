"""R46-1 — actualités hors US en repli : la recherche Yahoo par le nom.

Le module rejoue la Phase 0 de R46-0b cotation par cotation, sur son gel
(`docs/phase0/actualites-hors-us-nom-long-brut.json`, lu sur Yahoo le
2026-11-17) : aucun article n'est écrit à la main hors des cas de la route.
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
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.routes.ticker import get_services, router
from app.services import news_name_search
from app.services import yfinance_service as yfs
from scripts.measure_actualites_hors_us import ALL_SUFFIXES, CONTROL, PANEL

PHASE0 = Path(__file__).resolve().parent.parent / "docs" / "phase0"
BRUT = json.loads((PHASE0 / "actualites-hors-us-nom-long-brut.json").read_text(encoding="utf-8"))
MESURE = json.loads((PHASE0 / "actualites-hors-us-nom-long.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# le module rejoue R46-0b §5.1


def test_the_legal_suffixes_are_those_of_the_measure():
    """Un mot de plus ou de moins changerait le nom envoyé : la liste est celle mesurée."""
    assert news_name_search.LEGAL_SUFFIXES == ALL_SUFFIXES


@pytest.mark.parametrize("symbol", PANEL + [CONTROL])
def test_the_name_sent_is_the_one_measured(symbol: str):
    read = BRUT["reads"][symbol]
    raw, field = news_name_search.pick_name({"longName": read["raw_name"]})
    assert field == read["name_source"] == "longName"
    assert news_name_search.reduce_name(raw) == read["name"]


@pytest.mark.parametrize("symbol", PANEL + [CONTROL])
def test_attachment_replays_the_measure(symbol: str):
    read = BRUT["reads"][symbol]
    expected = MESURE["control"] if symbol == CONTROL else MESURE["per_symbol"][symbol]
    kept, discarded = news_name_search.attach(symbol, read["name"], read["l2"]["news"])
    assert len(kept) == expected["linked"]
    assert sum(a["attached_by"]["listing_tag"] for a in kept) == expected["r_cote"]
    assert sum(a["attached_by"]["name_in_title"] for a in kept) == expected["r_nom"]
    assert discarded == len(read["l2"]["news"]) - expected["linked"]


def test_seven_listings_fed_and_aixtron_mostly_by_its_tag():
    """Les nombres de R46-0b §5.1 et §5.2, relus par le module de l'application."""
    kept, _ = news_name_search.attach("AIXA.DE", "aixtron", BRUT["reads"]["AIXA.DE"]["l2"]["news"])
    only_tag = [a for a in kept if not a["attached_by"]["name_in_title"]]
    assert (len(kept), len(only_tag)) == (20, 13)
    kept, _ = news_name_search.attach("RIO.L", "rio tinto", BRUT["reads"]["RIO.L"]["l2"]["news"])
    assert kept and not any(a["attached_by"]["listing_tag"] for a in kept)


def test_short_name_is_the_fallback_and_nothing_is_guessed():
    assert news_name_search.pick_name({"shortName": "AIXTRON SE"}) == ("AIXTRON SE", "shortName")
    assert news_name_search.pick_name({"longName": "  ", "shortName": None}) == (None, None)
    assert news_name_search.pick_name(None) == (None, None)


def test_an_article_keeps_the_route_format_and_invents_nothing():
    art = {"uuid": "u", "providerPublishTime": 1794850103, "publisher": "Reuters",
           "title": "Aixtron raises guidance", "relatedTickers": None, "link": "https://x"}
    (out,), discarded = news_name_search.attach("AIXA.DE", "aixtron", [art])
    assert discarded == 0
    assert out == {
        "symbol": "AIXA.DE", "publishedDate": "2026-11-16T17:28:23+00:00",
        "title": "Aixtron raises guidance", "image": None, "site": "Reuters", "text": None,
        "url": "https://x", "attached_by": {"listing_tag": False, "name_in_title": True},
    }


# ---------------------------------------------------------------------------
# la route


AIXA_NEWS = [
    {"uuid": "1", "providerPublishTime": 1794850103, "publisher": "Reuters",
     "title": "European stocks ease as tech and miners drag", "relatedTickers": ["AIXA.DE"], "link": "l1"},
    {"uuid": "2", "providerPublishTime": 1794850000, "publisher": "Simply Wall St",
     "title": "Aixtron shares jump", "relatedTickers": [], "link": "l2"},
    {"uuid": "3", "providerPublishTime": 1794840000, "publisher": "Zacks",
     "title": "Three chip stocks to watch", "relatedTickers": ["NVDA"], "link": "l3"},
]


class _Fmp:
    async def get_news(self, symbol: str, limit: int = 20) -> Any:
        raise SourceUnavailableError("fmp", "rien hors US")


class _Yf:
    def __init__(self, info: Any = None, info_error: Exception | None = None,
                 news: list[dict[str, Any]] | None = None, news_error: Exception | None = None):
        self.info, self.info_error = info, info_error
        self.news, self.news_error = news, news_error
        self.queries: list[str] = []

    async def get_info(self, symbol: str) -> Any:
        if self.info_error:
            raise self.info_error
        return self.info

    async def search_news(self, query: str) -> list[dict[str, Any]]:
        self.queries.append(query)
        if self.news_error:
            raise self.news_error
        return list(self.news or [])


@pytest.fixture
def client() -> Any:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def _get(client: Any, yf: _Yf, symbol: str, limit: int = 20) -> dict[str, Any]:
    client.app.dependency_overrides[get_services] = lambda: (_Fmp(), None, yf)
    response = client.get(f"/api/v1/ticker/{symbol}/news", params={"limit": limit})
    assert response.status_code == 200
    return response.json()


def test_out_of_us_the_name_search_serves_attached_articles(client: Any):
    yf = _Yf(info={"longName": "AIXTRON SE", "shortName": "AIXTRON SE    N"}, news=AIXA_NEWS)
    body = _get(client, yf, "AIXA.DE")
    assert yf.queries == ["aixtron"]
    assert body["source"] == "yahoo_search"
    assert [a["url"] for a in body["data"]] == ["l1", "l2"]
    assert body["data"][0]["attached_by"] == {"listing_tag": True, "name_in_title": False}
    assert body["data"][1]["attached_by"] == {"listing_tag": False, "name_in_title": True}
    assert body["name_search"] == {"query": "aixtron", "name_field": "longName", "status": "read",
                                   "read": 3, "attached": 2, "discarded": 1}
    assert body["name_search_unavailable_reason"] is None


def test_limit_cuts_the_served_list_not_the_counts(client: Any):
    body = _get(client, _Yf(info={"longName": "AIXTRON SE"}, news=AIXA_NEWS), "AIXA.DE", limit=1)
    assert len(body["data"]) == 1
    assert body["name_search"]["attached"] == 2


def test_an_empty_200_is_an_empty_read_never_no_news(client: Any):
    """R46-0b §5.2 : 7203.T rendait 0 en 200, puis 50, 50, 50."""
    body = _get(client, _Yf(info={"longName": "Toyota Motor Corporation"}, news=[]), "7203.T")
    assert body["source"] == "yahoo_search"
    assert body["data"] == []
    assert body["name_search"]["status"] == "empty_read"
    assert body["name_search"]["read"] == 0


def test_nothing_attached_is_a_read_with_its_discards(client: Any):
    body = _get(client, _Yf(info={"longName": "Kokusai Electric Corporation"}, news=AIXA_NEWS[2:]), "6525.T")
    assert body["data"] == []
    assert body["name_search"]["status"] == "read"
    assert (body["name_search"]["read"], body["name_search"]["discarded"]) == (1, 1)


@pytest.mark.parametrize(
    "yf, reason",
    [
        (_Yf(info_error=TickerNotFoundError()), "not_found_by_source"),
        (_Yf(info_error=SourceUnavailableError("yfinance", "429")), "source_unavailable"),
        (_Yf(info={"longName": "AIXTRON SE"}, news_error=SourceUnavailableError("yahoo_search", "HTTP 503")),
         "source_unavailable"),
        (_Yf(info={"symbol": "AIXA.DE"}), "name_unavailable"),
    ],
)
def test_a_failed_fallback_is_named_never_an_empty_list_from_a_source(client: Any, yf: _Yf, reason: str):
    body = _get(client, yf, "AIXA.DE")
    assert body["source"] == "none"
    assert body["data"] == []
    assert body["name_search"] is None
    assert body["name_search_unavailable_reason"] == reason


def test_a_us_listing_never_reaches_the_name_search(client: Any):
    class _FmpUs:
        async def get_news(self, symbol: str, limit: int = 20) -> Any:
            return [{"symbol": symbol, "title": "t"}]

    yf = _Yf(info={"longName": "EOG Resources, Inc."}, news=AIXA_NEWS)
    client.app.dependency_overrides[get_services] = lambda: (_FmpUs(), None, yf)
    body = client.get("/api/v1/ticker/EOG/news").json()
    assert body["source"] == "fmp"
    assert yf.queries == []
    assert body["name_search"] is None
    assert body["name_search_unavailable_reason"] == "not_attempted"


# ---------------------------------------------------------------------------
# le service : un vide n'est jamais mis en cache


class _Cache:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


class _Resp:
    def __init__(self, status: int, news: list[dict[str, Any]]):
        self.status_code, self._news = status, news

    def json(self) -> dict[str, Any]:
        return {"news": self._news}


class _Session:
    def __init__(self, responses: list[_Resp]):
        self.responses, self.calls = responses, 0

    def get(self, url: str, params: dict[str, Any], timeout: int) -> _Resp:
        assert url == yfs.NEWS_SEARCH_URL and params["newsCount"] == 50
        self.calls += 1
        return self.responses.pop(0)


def _service(responses: list[_Resp]) -> tuple[Any, _Session, _Cache]:
    cache = _Cache()
    service = yfs.YFinanceService(cache)
    service.session.close()
    service.session = _Session(responses)
    return service, service.session, cache


def test_an_empty_read_is_not_cached_the_next_request_reads_again():
    service, session, cache = _service([_Resp(200, []), _Resp(200, AIXA_NEWS)])
    assert asyncio.run(service.search_news("toyota motor")) == []
    assert cache.store == {}
    assert len(asyncio.run(service.search_news("toyota motor"))) == 3
    assert asyncio.run(service.search_news("toyota motor"))[0]["link"] == "l1"
    assert session.calls == 2


def test_a_refused_search_raises_and_is_never_an_empty_list():
    service, _, cache = _service([_Resp(429, [])])
    with pytest.raises(SourceUnavailableError):
        asyncio.run(service.search_news("aixtron"))
    assert cache.store == {}

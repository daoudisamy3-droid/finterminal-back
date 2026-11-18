"""Documents du FOMC (Federal Reserve) : logique pure, client, route, outils MCP.

Hors réseau : la page du calendrier et le flux RÉELS du gel de R63-0
(`docs/phase0/fomc-documents-gel.json`, lus le 2026-11-18 à 09:45 UTC). Le gel
ne garde des documents que leur empreinte : leurs pages sont ici synthétiques.
Les textes réels ont été relus par le vrai client le 2026-11-18 à 10:29 UTC,
9 sur 9 identiques aux empreintes du gel (PR de R63-1).
"""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import fomc
from app.services.fomc import FED_LIMITER, FomcClient
from app.services.nyfed import NYFED_LIMITER
from app.services.portwatch import PORTWATCH_LIMITER
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

GEL = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "fomc-documents-gel.json").read_text(encoding="utf-8")
)
HTML, XML = GEL["E1"]["html"], GEL["E2"]["xml"]
TODAY = date(2026, 11, 18)
SITE = "https://www.federalreserve.gov"


def run(coro):
    return asyncio.run(coro)


def calendar() -> dict[str, Any]:
    return {"read_at": "2026-11-18T09:45:17Z", "meetings": fomc.parse_calendar(HTML)}


def feed_ok() -> dict[str, Any]:
    return {"status": "ok", "read_at": "2026-11-18T09:45:17Z",
            "statements": fomc.parse_feed_statements(XML), "unavailable_reason": None}


def meeting(data: dict[str, Any], md: str) -> dict[str, Any]:
    return next(m for m in data["meetings"] if m["meeting_date"] == md)


# --- Logique pure, sur le gel --------------------------------------------------


def test_the_frozen_page_replays_r63_0():
    ms = fomc.parse_calendar(HTML)
    assert len(ms) == 57
    by_year: dict[int, int] = {}
    for m in ms:
        by_year[m["year"]] = by_year.get(m["year"], 0) + 1
    assert by_year == {2021: 8, 2022: 8, 2023: 8, 2024: 8, 2025: 9, 2026: 8, 2027: 8}
    assert all(m["meeting_date"] for m in ms)
    assert sum(m["projections"] for m in ms) == 24
    assert [m["meeting_date"] for m in ms if not m["scheduled"]] == ["2025-08-22"]


def test_the_list_is_served_newest_first_with_held_at_serve_time():
    d = fomc.build_meetings(calendar(), feed_ok(), TODAY)
    assert d["count"] == 57 and d["undated_count"] == 0
    assert d["years"] == [2021, 2022, 2023, 2024, 2025, 2026, 2027]
    assert (d["latest_held"], d["next_meeting"], d["upcoming_count"]) == ("2026-10-28", "2026-12-09", 9)
    dates = [m["meeting_date"] for m in d["meetings"]]
    assert dates == sorted(dates, reverse=True)
    later = fomc.build_meetings(calendar(), feed_ok(), date(2026, 12, 10))
    assert meeting(later, "2026-12-09")["held"] is True
    assert meeting(d, "2026-12-09")["held"] is False


def test_a_held_meeting_carries_its_documents_and_their_dates():
    m = meeting(fomc.build_meetings(calendar(), feed_ok(), TODAY), "2026-01-28")
    assert m["statement_url"] == SITE + "/newsevents/pressreleases/monetary20260128a.htm"
    assert m["statement_source"] == "calendar_page"
    assert m["minutes_url"] == SITE + "/monetarypolicy/fomcminutes20260128.htm"
    assert m["minutes_released"] == "2026-02-18"


def test_the_last_meeting_has_no_minutes_yet_and_the_next_has_nothing():
    d = fomc.build_meetings(calendar(), feed_ok(), TODAY)
    last = meeting(d, "2026-10-28")
    assert last["statement_url"] and last["minutes_url"] is None and last["minutes_released"] is None
    nxt = meeting(d, "2026-12-09")
    assert nxt["projections"] is True
    assert all(nxt[k] is None for k in ("statement_url", "minutes_url", "press_conference_url", "projections_url"))


def test_only_fomc_statements_are_taken_from_the_feed():
    # La forme de lien est celle de TOUT communiqué monétaire (R63-0 §5, C4) :
    # minutes du taux d'escompte, calendrier révisé n'entrent pas.
    st = fomc.parse_feed_statements(XML)
    assert {s["statement_date"] for s in st} >= {"2026-10-28", "2026-09-16", "2026-07-29", "2026-06-17"}
    assert all(s["title"] == "Federal Reserve issues FOMC statement" for s in st)
    assert "/newsevents/pressreleases/monetary20261112a.htm" not in {s["path"] for s in st}
    # Les quatre sont sur la page : aucun ne vient du flux (écart mesuré nul).
    d = fomc.build_meetings(calendar(), feed_ok(), TODAY)
    assert d["feed_only_statements"] == []
    assert {m["statement_source"] for m in d["meetings"]} == {"calendar_page", None}


def test_a_statement_missing_from_the_cached_page_is_served_from_the_feed_and_marked():
    cal = calendar()
    for m in cal["meetings"]:
        if m["meeting_date"] == "2026-10-28":
            m["statement_path"] = None
    m = meeting(fomc.build_meetings(cal, feed_ok(), TODAY), "2026-10-28")
    assert m["statement_url"] == SITE + "/newsevents/pressreleases/monetary20261028a.htm"
    assert m["statement_source"] == "feed"


def test_a_feed_statement_matching_no_meeting_is_listed_apart():
    feed = feed_ok()
    feed["statements"].append({"title": "Federal Reserve issues FOMC statement",
                               "path": "/newsevents/pressreleases/monetary20261120a.htm",
                               "statement_date": "2026-11-20", "pub_date": "Fri, 20 Nov 2026 15:00:00 GMT"})
    d = fomc.build_meetings(calendar(), feed, TODAY)
    assert d["feed_only_statements"] == [{
        "statement_date": "2026-11-20", "title": "Federal Reserve issues FOMC statement",
        "statement_url": SITE + "/newsevents/pressreleases/monetary20261120a.htm",
        "pub_date": "Fri, 20 Nov 2026 15:00:00 GMT",
    }]


def test_a_down_feed_does_not_drop_the_list():
    down = {"status": "unavailable", "read_at": None, "statements": None, "unavailable_reason": "fed_http_error"}
    d = fomc.build_meetings(calendar(), down, TODAY)
    assert d["count"] == 57
    assert d["feed"] == {"status": "unavailable", "read_at": None, "unavailable_reason": "fed_http_error"}


def test_the_list_cites_the_board_and_stays_small():
    d = fomc.build_meetings(calendar(), feed_ok(), TODAY)
    assert d["citation"] == "Board of Governors of the Federal Reserve System"
    assert d["terms_url"] == SITE + "/disclaimer.htm"
    # R63-0 C5 : 25 022 o pour le bloc type ; servi, loin du plafond MCP.
    assert len(json.dumps({"source": "federal_reserve", "data": d}, separators=(",", ":")).encode()) < 40_000


def test_the_text_is_the_article_block_whitespace_normalised():
    page = '<html><body><div id="nav">Menu</div><div id="article"><p>October 28, 2026</p>\n  <p>Federal Reserve issues  FOMC statement</p></div></body></html>'
    assert fomc.extract_text(page) == "October 28, 2026 Federal Reserve issues FOMC statement"
    assert fomc.extract_text("<html><body><p>rien</p></body></html>") is None
    assert fomc.extract_text('<html><body><div id="article">  </div></body></html>') is None


# --- Client, transport rejouant le gel -----------------------------------------


def article(path: str) -> str:
    return f'<html><body><div id="article"><p>Texte de {path}</p></div></body></html>'


class FedReplay:
    def __init__(self, calendar_status: int = 200, feed_status: int = 200, doc_status: int = 200,
                 calendar_html: str | None = None, no_article: bool = False) -> None:
        self.calendar_status, self.feed_status, self.doc_status = calendar_status, feed_status, doc_status
        self.calendar_html, self.no_article = calendar_html, no_article
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/monetarypolicy/fomccalendars.htm":
            return httpx.Response(self.calendar_status, text=self.calendar_html or HTML)
        if path == "/feeds/press_monetary.xml":
            return httpx.Response(self.feed_status, text=XML)
        if self.no_article:
            return httpx.Response(self.doc_status, text="<html><body>maintenance</body></html>")
        return httpx.Response(self.doc_status, text=article(path))


class MemoryCache(FakeCache):
    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key):
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl):
        self.store[key] = json.loads(json.dumps(value))
        self.ttls[key] = ttl


def make_client(replay, cache=None) -> FomcClient:
    client = FomcClient(cache=cache or FakeCache(), limiter=RateLimiter(10_000, capacity=10_000))
    attach_mock(client, replay)
    return client


def test_the_client_reads_page_and_feed_and_caches_them_apart():
    replay, cache = FedReplay(), MemoryCache()
    client = make_client(replay, cache)
    data, reason = run(client.get_meetings(TODAY))
    assert reason is None and data["count"] == 57 and data["feed"]["status"] == "ok"
    assert [r.url.path for r in replay.requests] == ["/monetarypolicy/fomccalendars.htm", "/feeds/press_monetary.xml"]
    assert {r.url.host for r in replay.requests} == {"www.federalreserve.gov"}
    assert sorted(cache.ttls.values()) == sorted([CACHE_TTL["fomc_calendar"], CACHE_TTL["fomc_feed"]]) == [900, 10800]
    run(client.get_meetings(TODAY))
    assert len(replay.requests) == 2  # second appel : le cache


def test_documents_of_a_held_meeting_are_read_and_cached_24h():
    replay, cache = FedReplay(), MemoryCache()
    client = make_client(replay, cache)
    d, reason = run(client.get_documents("2026-01-28", TODAY))
    assert reason is None
    assert d["statement"]["text"] == "Texte de /newsevents/pressreleases/monetary20260128a.htm"
    assert d["statement"]["source"] == "calendar_page" and d["statement"]["unavailable_reason"] is None
    assert d["minutes"]["text"] == "Texte de /monetarypolicy/fomcminutes20260128.htm"
    assert d["minutes"]["released"] == "2026-02-18"
    assert d["minutes"]["chars"] == len(d["minutes"]["text"])
    assert d["meeting"]["meeting_date"] == "2026-01-28"
    assert d["citation"] == "Board of Governors of the Federal Reserve System"
    assert sum(t == CACHE_TTL["fomc_document"] == 86400 for t in cache.ttls.values()) == 2
    n = len(replay.requests)
    run(client.get_documents("2026-01-28", TODAY))
    assert len(replay.requests) == n


def test_a_missing_document_is_named_never_guessed():
    client = make_client(FedReplay())
    last, _ = run(client.get_documents("2026-10-28", TODAY))
    assert last["statement"]["text"] is not None
    assert last["minutes"] == {"url": None, "text": None, "chars": None,
                               "unavailable_reason": "minutes_not_released_yet", "released": None}
    nxt, _ = run(client.get_documents("2026-12-09", TODAY))
    assert nxt["statement"]["unavailable_reason"] == "meeting_not_held_yet"
    assert nxt["minutes"]["unavailable_reason"] == "meeting_not_held_yet"


def test_an_unknown_meeting_date_is_named():
    replay = FedReplay()
    assert run(make_client(replay).get_documents("2026-10-27", TODAY)) == (None, "no_meeting_on_calendar")
    # Aucun document lu : la page seule (et le flux) a été consultée.
    assert all(not r.url.path.startswith("/newsevents") for r in replay.requests)


def test_document_failures_are_named_and_not_cached():
    for replay, why in ((FedReplay(doc_status=404), "fed_http_error"),
                        (FedReplay(no_article=True), "article_block_missing")):
        cache = MemoryCache()
        d, reason = run(make_client(replay, cache).get_documents("2026-01-28", TODAY))
        assert reason is None
        assert d["statement"]["text"] is None and d["statement"]["unavailable_reason"] == why
        assert d["statement"]["url"] is not None
        assert not any(":DOCUMENT:" in k for k in cache.store)


def test_calendar_failures_are_named_never_raised_never_cached():
    for replay, reason in ((FedReplay(calendar_status=503), "fed_http_error"),
                           (FedReplay(calendar_html="<html><body><h4>rien</h4></body></html>"), "fed_calendar_unparsed")):
        cache = MemoryCache()
        assert run(make_client(replay, cache).get_meetings(TODAY)) == (None, reason)
        assert cache.store == {}

    def boom(request):
        raise httpx.ConnectError("dns")

    assert run(make_client(boom).get_meetings(TODAY)) == (None, "fed_unreachable")


def test_a_down_feed_is_named_and_not_cached():
    cache = MemoryCache()
    data, reason = run(make_client(FedReplay(feed_status=500), cache).get_meetings(TODAY))
    assert reason is None and data["count"] == 57
    assert data["feed"]["status"] == "unavailable" and data["feed"]["unavailable_reason"] == "fed_http_error"
    assert list(cache.ttls.values()) == [CACHE_TTL["fomc_calendar"]]


def test_the_fed_limiter_is_its_own():
    assert FED_LIMITER is not NYFED_LIMITER and FED_LIMITER is not PORTWATCH_LIMITER


# --- Route ----------------------------------------------------------------------


def make_app(client: FomcClient | None, monkeypatch) -> TestClient:
    import app.routes.macro as macro

    monkeypatch.setattr(macro, "today_local", lambda: TODAY)
    app = FastAPI()
    app.include_router(router)
    app.state.cache = FakeCache()
    app.state.fomc = client
    return TestClient(app)


def test_the_routes_serve_the_list_and_one_meeting(monkeypatch):
    tc = make_app(make_client(FedReplay()), monkeypatch)
    body = tc.get("/api/v1/macro/fomc/meetings").json()
    assert body["source"] == "federal_reserve" and body["data"]["count"] == 57
    one = tc.get("/api/v1/macro/fomc/meetings/2026-09-16").json()
    assert one["source"] == "federal_reserve"
    assert one["data"]["minutes"]["released"] == "2026-10-07"


def test_the_meeting_route_refuses_422_and_404(monkeypatch):
    replay = FedReplay()
    tc = make_app(make_client(replay), monkeypatch)
    for bad in ("20261028", "2026-10-28x", "2026-02-30"):
        assert tc.get(f"/api/v1/macro/fomc/meetings/{bad}").status_code == 422, bad
    assert replay.requests == []  # refusé avant tout appel
    missing = tc.get("/api/v1/macro/fomc/meetings/2026-10-27")
    assert missing.status_code == 404 and missing.json()["error"] == "data_unavailable"


def test_the_routes_degrade_to_source_none(monkeypatch):
    down = make_app(make_client(FedReplay(calendar_status=503)), monkeypatch)
    assert down.get("/api/v1/macro/fomc/meetings").json() == {
        "source": "none", "data": None, "unavailable_reason": "fed_http_error",
    }
    assert down.get("/api/v1/macro/fomc/meetings/2026-10-28").json()["unavailable_reason"] == "fed_http_error"
    none = make_app(None, monkeypatch)
    assert none.get("/api/v1/macro/fomc/meetings").json() == {
        "source": "none", "data": None, "unavailable_reason": "client_missing",
    }


# --- Outils MCP -----------------------------------------------------------------


def test_the_mcp_tools_are_read_only_and_read_no_tone():
    from app.mcp_server import build_server

    tools = {t.name: t for t in run(build_server().list_tools())}
    lst = tools["macro_fomc_meetings"]
    assert lst.inputSchema.get("properties", {}) == {}
    assert "aucune lecture du ton" in lst.description.lower()
    docs = tools["macro_fomc_documents"]
    assert set(docs.inputSchema["properties"]) == {"meeting_date"}
    assert docs.inputSchema["properties"]["meeting_date"]["pattern"] == r"^\d{4}-\d{2}-\d{2}$"
    assert "minutes_not_released_yet" in docs.description

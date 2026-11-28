"""Splits à venir, monde (Yahoo) : logique pure, client, route, outil MCP.

Hors réseau : le gel RÉEL de R57-0 (`docs/phase0/splits-a-venir-brut.json`,
lu le 2026-11-17 à 22:04:32 UTC, colonnes et lignes telles que Yahoo les sert).
Les nombres attendus sont ceux de R57-0 §5.1 et §5.3, fenêtre `future`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.markets import router
from app.services import yahoo_splits as ys
from app.services.yahoo_splits import YahooSplitsClient
from tests.conftest import FakeCache

GEL = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "splits-a-venir-brut.json").read_text(
        encoding="utf-8"
    )
)
FUTURE = GEL["windows"]["future"]
START, END = date(2026, 11, 17), date(2026, 12, 17)


def run(coro):
    return asyncio.run(coro)


def payload() -> dict[str, Any]:
    data, reason = ys.build_payload(FUTURE["columns"], FUTURE["rows"], FUTURE["total"], START, END, GEL["read_at"])
    assert reason is None
    return data


def line(data: dict[str, Any], symbol: str) -> dict[str, Any]:
    return next(s for s in data["splits"] if s["symbol"] == symbol)


# --- Logique pure, sur le gel --------------------------------------------------


def test_the_frozen_month_replays_r57_0():
    d = payload()
    assert (d["rows_declared"], d["rows_read"], d["complete"]) == (266, 266, True)
    assert d["duplicates_dropped"] == 0
    assert len(d["splits"]) == 266
    assert d["counts"] == {"splits": 81, "reverse_splits": 174, "ratio_unavailable": 11, "places": 37}
    assert d["window"] == {"from": "2026-11-17", "to": "2026-12-17", "days": 31}
    assert d["read_at"] == "2026-11-17T22:04:32Z"


def test_a_reverse_split_is_served_as_such():
    s = line(payload(), "6SJA.F")
    assert s["name"] == "SelectQuote Inc"
    assert (s["place"], s["payable_on"]) == ("F", "2026-11-17")
    assert (s["new_shares"], s["old_shares"], s["ratio"], s["direction"]) == (1, 20, 0.05, "reverse_split")
    assert s["ratio_unavailable_reason"] is None


def test_a_bonus_issue_is_a_split_with_its_exact_ratio():
    s = line(payload(), "4758.KL")
    assert (s["ratio"], s["direction"]) == (1.01, "split")


def test_a_very_strong_reverse_split_never_rounds_to_zero():
    # `3676.T`, relu au MCP le 2026-11-28 : six décimales servaient `ratio: 0`.
    s = ys.shape_row({"ticker": "3676.T", "old_share_worth": 2975211, "share_worth": 1})
    assert (s["ratio"], s["direction"]) == (3.361106e-07, "reverse_split")
    assert s["ratio_unavailable_reason"] is None


def test_a_zero_ratio_is_null_named_never_a_value():
    s = line(payload(), "3008.SR")
    assert (s["old_shares"], s["new_shares"]) == (1, 0)
    assert (s["ratio"], s["direction"], s["ratio_unavailable_reason"]) == (None, None, "zero_value")


def test_one_for_one_is_null_named_never_one():
    d = payload()
    for symbol in ("VABK", "71F.F"):
        s = line(d, symbol)
        assert s["place"] == ("US" if symbol == "VABK" else "F")
        assert (s["ratio"], s["direction"], s["ratio_unavailable_reason"]) == (None, None, "one_for_one")
    # Même société, deux cotations : deux lignes, jamais fusionnées.
    assert line(d, "VABK")["name"] == line(d, "71F.F")["name"]


def test_text_in_a_ratio_is_not_a_number():
    s = ys.shape_row({"ticker": "X", "old_share_worth": "2", "share_worth": 1})
    assert (s["ratio"], s["ratio_unavailable_reason"]) == (None, "not_a_number")


def test_the_reserve_and_the_unofficial_status_are_served():
    d = payload()
    assert d["source_status"] == "unofficial"
    assert "historique de cours de Yahoo lui-même" in d["witness_caveat"]
    assert "pas la date d'annonce" in d["date_meaning"]
    assert "optionable" not in d["splits"][0]


def test_a_missing_column_is_a_shape_change_never_a_guess():
    columns = [c for c in FUTURE["columns"] if c["id"] != "share_worth"]
    assert ys.build_payload(columns, FUTURE["rows"], 266, START, END, "t") == (None, "yahoo_shape_changed")


def test_an_empty_answer_is_never_read_as_no_split():
    assert ys.build_payload(FUTURE["columns"], [], 0, START, END, "t") == (None, "yahoo_empty_response")


def test_duplicates_are_dropped_and_counted():
    rows = FUTURE["rows"][:3] + [FUTURE["rows"][0]]
    d, _ = ys.build_payload(FUTURE["columns"], rows, 4, START, END, "t")
    assert (d["duplicates_dropped"], len(d["splits"]), d["complete"]) == (1, 3, True)


def test_a_short_read_is_incomplete():
    d, _ = ys.build_payload(FUTURE["columns"], FUTURE["rows"][:100], 266, START, END, "t")
    assert d["complete"] is False


def test_the_request_ends_the_day_after_in_new_york():
    body = ys.request_body(START, END, 200)
    assert body["entityIdType"] == "splits"
    assert body["offset"] == 200
    assert body["query"]["operands"][1] == {"operator": "lt", "operands": ["startdatetime", "2026-12-18"]}
    assert set(body["includeFields"]) == set(ys.FIELDS)


# --- Client, session factice rejouant le gel ---------------------------------


class Resp:
    def __init__(self, status: int, body: Any = None, text: str = "") -> None:
        self.status_code, self._body, self.text = status, body, text

    def json(self) -> Any:
        return self._body


class FakeSession:
    """Rend le gel par pages de 100, comme Yahoo ; compte les appels."""

    def __init__(self, crumb_status: int = 200, post_statuses: list[int] | None = None) -> None:
        self.crumb_status = crumb_status
        self.post_statuses = list(post_statuses or [])
        self.gets: list[str] = []
        self.offsets: list[int] = []

    def get(self, url: str, timeout: int) -> Resp:
        self.gets.append(url)
        if url == ys.CRUMB_URL:
            return Resp(self.crumb_status, text="abc" if self.crumb_status == 200 else "<html>")
        return Resp(404)

    def post(self, url: str, params: dict, json: dict, timeout: int) -> Resp:
        if self.post_statuses:
            return Resp(self.post_statuses.pop(0))
        off = json["offset"]
        self.offsets.append(off)
        doc = {"columns": FUTURE["columns"], "rows": FUTURE["rows"][off:off + json["size"]]}
        return Resp(200, {"finance": {"result": [{"total": FUTURE["total"], "documents": [doc]}]}})

    def close(self) -> None:
        pass


class MemoryCache(FakeCache):
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key], self.ttls[key] = value, ttl


def test_the_client_pages_through_and_caches_one_hour():
    session, cache = FakeSession(), MemoryCache()
    client = YahooSplitsClient(cache, session_factory=lambda: session)
    data, reason = run(client.get_splits(START, END))
    assert reason is None
    assert session.offsets == [0, 100, 200]
    assert data["rows_read"] == 266 and data["complete"] is True
    assert list(cache.ttls.values()) == [CACHE_TTL["yahoo_splits"]] == [3600]
    again, _ = run(client.get_splits(START, END))
    assert again == data and session.offsets == [0, 100, 200]


def test_a_refused_crumb_writes_nothing_and_is_named():
    cache = MemoryCache()
    client = YahooSplitsClient(cache, session_factory=lambda: FakeSession(crumb_status=401))
    assert run(client.get_splits(START, END)) == (None, "yahoo_crumb_refused")
    assert cache.store == {}


def test_an_expired_crumb_is_renewed_once():
    session = FakeSession(post_statuses=[401])
    client = YahooSplitsClient(MemoryCache(), session_factory=lambda: session)
    data, reason = run(client.get_splits(START, END))
    assert reason is None and data["rows_read"] == 266
    assert session.gets.count(ys.CRUMB_URL) == 2


def test_a_persistent_http_error_is_named():
    session = FakeSession(post_statuses=[401, 403])
    client = YahooSplitsClient(MemoryCache(), session_factory=lambda: session)
    assert run(client.get_splits(START, END)) == (None, "yahoo_http_error")


def test_a_network_failure_never_raises():
    class Boom(FakeSession):
        def get(self, url: str, timeout: int) -> Resp:
            raise ConnectionError("dns")

    client = YahooSplitsClient(MemoryCache(), session_factory=Boom)
    assert run(client.get_splits(START, END)) == (None, "yahoo_unreachable")


# --- Route et outil -------------------------------------------------------------


def app_with(client: Any) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = FakeCache()
    if client is not None:
        app.state.yahoo_splits = client
    return TestClient(app)


def test_the_route_serves_the_calendar(monkeypatch):
    monkeypatch.setattr(ys, "today_new_york", lambda: START)
    client = YahooSplitsClient(MemoryCache(), session_factory=FakeSession)
    body = app_with(client).get("/api/v1/markets/splits-calendar").json()
    assert body["source"] == "yahoo_visualization"
    assert body["data"]["window"] == {"from": "2026-11-17", "to": "2026-12-17", "days": 31}
    assert len(body["data"]["splits"]) == 266


def test_the_route_bounds_the_window_to_a_month():
    tc = app_with(None)
    assert tc.get("/api/v1/markets/splits-calendar?days=32").status_code == 422
    assert tc.get("/api/v1/markets/splits-calendar?days=6").status_code == 422


def test_the_route_degrades_to_source_none():
    assert app_with(None).get("/api/v1/markets/splits-calendar").json() == {
        "source": "none", "data": None, "unavailable_reason": "client_missing",
    }
    client = YahooSplitsClient(MemoryCache(), session_factory=lambda: FakeSession(crumb_status=403))
    body = app_with(client).get("/api/v1/markets/splits-calendar").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "yahoo_crumb_refused"}


def test_the_mcp_tool_is_read_only_and_names_the_reserve():
    from app.mcp_server import build_server

    tools = {t.name: t for t in run(build_server().list_tools())}
    tool = tools["markets_splits_calendar"]
    assert set(tool.inputSchema.get("properties", {})) == {"days"}
    assert "NON OFFICIELLE" in tool.description
    assert "historique de cours de Yahoo lui-même" in tool.description

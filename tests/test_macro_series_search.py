"""R27-1 — `/macro/us/series/search` : chercher une série FRED, sans la lire.

Ce qui est verrouillé ici, et pourquoi (`docs/phase0/recherche-fred.md`) :

- la requête sortante est EXACTEMENT celle que R27-0 a mesurée ;
- la réponse est PROJETÉE : les `notes` de FRED faisaient 58 060 octets pour
  20 lignes (C4 échoué) ; elles ne sortent jamais ;
- chaque ligne dit si elle est lisible par `/macro/us/series/{clé}`, et une
  série non servie ne se présente jamais comme lisible ;
- une série arrêtée est servie, comptée, jamais filtrée ;
- `limit` est borné par la mesure (`MAX_LIMIT`) et refusé en 422 au-delà,
  AVANT l'appel ;
- une panne sort en `source: "none"`, jamais en 5xx ; une recherche sans
  résultat sort en 200 avec une liste vide (C5) ;
- la route ne se fait pas avaler par `/us/series/{series_key}`.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import macro as macro_routes
from app.routes.macro import router
from app.services import fred_search as fs
from app.services.fred import FredClient
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "recherche-fred-brut.json"
CLOCK_DAY = date(2026, 12, 3)


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(macro_routes, "today_local", lambda: CLOCK_DAY)


def _frozen_body(query: str, order_by: str = "search_rank", limit: int = 20) -> dict:
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    for call in frozen["calls"]:
        if (call["query"], call["order_by"], call["limit"]) == (query, order_by, limit):
            return call["body"]
    raise LookupError(query)


class DictCache(FakeCache):
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value
        self.ttls[key] = ttl


class Harness:
    def __init__(self, handler=None, api_key: str | None = "test") -> None:
        self.requests: list[httpx.Request] = []
        self.cache = DictCache()
        self.fred_cache = DictCache()

        def fred(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if handler is not None:
                return handler(request)
            return httpx.Response(200, json=_frozen_body("unemployment rate"))

        client = FredClient(
            api_key=api_key,
            cache=self.fred_cache,
            limiter=RateLimiter(10_000, capacity=10_000),
        )
        attach_mock(client, fred)
        app = FastAPI()
        app.include_router(router)
        app.state.fred = client
        app.state.cache = self.cache
        self.client = TestClient(app)


URL = "/api/v1/macro/us/series/search"


def test_sends_exactly_the_measured_request():
    h = Harness()
    resp = h.client.get(URL, params={"q": "unemployment rate"})
    assert resp.status_code == 200
    assert len(h.requests) == 1
    sent = h.requests[0]
    assert sent.url.path.endswith("/series/search")
    params = dict(sent.url.params)
    params.pop("api_key")
    assert params == {
        "search_text": "unemployment rate",
        "order_by": "search_rank",
        "limit": "20",
        "file_type": "json",
    }


def test_rows_are_projected_and_notes_never_leave():
    h = Harness()
    body = h.client.get(URL, params={"q": "unemployment rate"}).json()
    assert body["source"] == "fred"
    assert body["returned"] == 20 == len(body["data"])
    assert body["count"] == 53486
    assert set(body["data"][0]) == {*fs.PROJECTED_FIELDS, "series_key"}
    assert "notes" not in json.dumps(body["data"])
    first = body["data"][0]
    assert first["id"] == "UNRATE"
    assert first["seasonal_adjustment_short"] == "SA"
    assert body["query"] == {"q": "unemployment rate", "order_by": "search_rank", "limit": 20}
    assert body["read_at"].endswith("Z")


def test_servable_rows_name_their_key_and_others_are_null():
    h = Harness()
    rows = h.client.get(URL, params={"q": "unemployment rate"}).json()["data"]
    by_id = {r["id"]: r["series_key"] for r in rows}
    assert by_id["UNRATE"] == "UNEMPLOYMENT"
    # Trouvée chez FRED, absente du registre : jamais présentée comme lisible.
    assert "UNRATENSA" not in FredClient.SERIES.values()
    assert by_id["UNRATENSA"] is None
    for r in rows:
        if r["series_key"] is not None:
            assert FredClient.SERIES[r["series_key"]] == r["id"]


def test_stale_series_are_served_and_counted_not_filtered():
    h = Harness()
    body = h.client.get(URL, params={"q": "unemployment rate"}).json()
    raw = _frozen_body("unemployment rate")["seriess"]
    assert [r["id"] for r in body["data"]] == [r["id"] for r in raw]
    expected = sum(1 for r in raw if r["observation_end"] < "2024-12-03")
    assert body["observation_end_over_2y"] == expected


def test_popularity_order_is_passed_through():
    h = Harness(lambda r: httpx.Response(200, json=_frozen_body("unemployment rate", "popularity")))
    body = h.client.get(URL, params={"q": "unemployment rate", "order_by": "popularity"}).json()
    assert dict(h.requests[0].url.params)["order_by"] == "popularity"
    assert body["data"][0]["id"] == "CPIAUCSL"


@pytest.mark.parametrize(
    "params",
    [
        {"q": "x", "limit": fs.MAX_LIMIT + 1},
        {"q": "x", "limit": 0},
        {"q": "x", "order_by": "title"},
        {"q": ""},
        {"q": "   "},
        {},
    ],
)
def test_invalid_params_are_refused_before_any_call(params):
    h = Harness()
    resp = h.client.get(URL, params=params)
    assert resp.status_code == 422
    assert h.requests == []


def test_limit_at_the_bound_is_accepted():
    h = Harness()
    resp = h.client.get(URL, params={"q": "x", "limit": fs.MAX_LIMIT})
    assert resp.status_code == 200
    assert dict(h.requests[0].url.params)["limit"] == str(fs.MAX_LIMIT)


def test_no_match_is_an_empty_200():
    h = Harness(lambda r: httpx.Response(200, json=_frozen_body("zzqxjwv")))
    body = h.client.get(URL, params={"q": "zzqxjwv"}).json()
    assert body["source"] == "fred"
    assert body["count"] == 0
    assert body["data"] == []


@pytest.mark.parametrize("status", [500, 503, 429, 403])
def test_outage_is_source_none_never_5xx(status):
    h = Harness(lambda r: httpx.Response(status, json={}))
    resp = h.client.get(URL, params={"q": "x"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "none"
    assert body["data"] == []
    assert body["count"] is None
    assert h.cache.store == {}


def test_without_key_no_call_is_made():
    h = Harness(api_key=None)
    body = h.client.get(URL, params={"q": "x"}).json()
    assert body["source"] == "none"
    assert h.requests == []


def test_fred_parameter_refusal_is_422():
    h = Harness(
        lambda r: httpx.Response(
            400, json={"error_code": 400, "error_message": "Bad Request.  Variable search_text is bad."}
        )
    )
    resp = h.client.get(URL, params={"q": "x"})
    assert resp.status_code == 422


def test_second_call_is_served_from_the_route_cache_with_its_read_time():
    h = Harness()
    first = h.client.get(URL, params={"q": "Unemployment Rate"}).json()
    second = h.client.get(URL, params={"q": "unemployment rate "}).json()
    assert len(h.requests) == 1
    assert first["cached"] is False and second["cached"] is True
    assert second["read_at"] == first["read_at"]
    assert list(h.cache.ttls.values()) == [300]
    # Le corps brut n'est caché nulle part.
    assert h.fred_cache.store == {}


def _tool_schema() -> dict:
    import asyncio

    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_data import register

    server = FastMCP("test-search")
    register(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    return tools["macro_us_search"].inputSchema


def test_tool_limit_bound_is_the_measured_one():
    """Le schéma MCP recopie `MAX_LIMIT` : il ne doit pas dériver de la route."""
    props = _tool_schema()["properties"]
    bounds = [b for b in props["limit"]["anyOf"] if b.get("type") == "integer"][0]
    assert bounds["maximum"] == fs.MAX_LIMIT
    assert _tool_schema()["required"] == ["q"]


def test_tool_forwards_only_the_params_given(monkeypatch):
    import asyncio

    from mcp.server.fastmcp import FastMCP

    import app.mcp_tools_data as module

    calls: list[tuple] = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-relay")
    module.register(server)
    asyncio.run(server.call_tool("macro_us_search", {"q": "youth unemployment"}))
    asyncio.run(
        server.call_tool("macro_us_search", {"q": "M2", "order_by": "popularity", "limit": 5})
    )
    assert calls == [
        (URL, {"q": "youth unemployment"}),
        (URL, {"q": "M2", "order_by": "popularity", "limit": 5}),
    ]


def test_search_is_not_swallowed_by_the_series_key_route():
    """`/us/series/{series_key}` avec `search` rendrait 400 « Série inconnue »."""
    h = Harness()
    resp = h.client.get(URL, params={"q": "x"})
    assert resp.status_code == 200
    assert "Série inconnue" not in resp.text

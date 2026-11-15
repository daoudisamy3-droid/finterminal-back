"""Lot 10c-1c : la route et l'outil MCP de l'inflation et de la liquidité.

Hors réseau : le client FRED réel sur un `httpx.MockTransport`. Les séries
rejouées sont SYNTHÉTIQUES (une tendance et une oscillation, pas une mesure) :
ce fichier vérifie les LECTURES — lesquelles, combien, à quel TTL — et que la
route sert exactement `describe_axes` sur ce qu'elle a lu. Les percentiles sur
séries réelles sont vérifiés par `tests/test_macro_inflation_liquidity.py` et
par la Phase 0 (`docs/phase0/regime-inflation-liquidite.md`).
"""

from __future__ import annotations

import asyncio
import json
import math
from datetime import date, timedelta
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import macro_extended as mx
from app.services.fred import FRED_MAX_LIMIT, FredClient
from app.services.macro_inflation_liquidity import SERIES, describe_axes
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

PATH = "/api/v1/macro/us/regime/inflation-liquidity"


def _monthly(start: date, end: date) -> list[date]:
    out, y, m = [], start.year, start.month
    while date(y, m, 1) <= end:
        out.append(date(y, m, 1))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _every(start: date, end: date, step: int) -> list[date]:
    out, d = [], start
    while d <= end:
        out.append(d)
        d += timedelta(days=step)
    return out


def _business_days(start: date, end: date) -> list[date]:
    return [d for d in _every(start, end, 1) if d.weekday() < 5]


END = date(2026, 11, 13)
# Mercredis : 2002-12-18 en est un, comme le premier point de WALCL.
WEDNESDAYS = _every(date(2002, 12, 18), END, 7)


def _level(dates: list[date], base: float, growth: float) -> list[list[str]]:
    """Niveau qui croît et oscille : sa variation annuelle franchit sa médiane."""
    return [
        [d.isoformat(), f"{base * (1 + growth) ** i * (1 + 0.05 * math.sin(i / 9)):.4f}"]
        for i, d in enumerate(dates)
    ]


def _rate(dates: list[date]) -> list[list[str]]:
    return [[d.isoformat(), f"{2 + math.sin(i / 40):.4f}"] for i, d in enumerate(dates)]


MONTHS = _monthly(date(1958, 1, 1), date(2026, 9, 1))
DAYS = _business_days(date(2003, 1, 2), END)
SYNTHETIC: dict[str, list[list[str]]] = {
    "CPIAUCSL": _level(MONTHS, 30.0, 0.003),
    "CPILFESL": _level(MONTHS, 30.0, 0.0028),
    "PCEPI": _level(MONTHS, 20.0, 0.0027),
    "M2SL": _level(MONTHS, 300.0, 0.005),
    "T5YIE": _rate(DAYS),
    "T10YIE": _rate(DAYS),
    "T5YIFR": _rate(DAYS),
    "WALCL": _level(WEDNESDAYS, 700_000.0, 0.002),
    "WRESBAL": _level(WEDNESDAYS, 20_000.0, 0.003),
    "WDTGAL": _level(WEDNESDAYS, 50_000.0, 0.001),
    # En MILLIARDS, comme la vraie série (convertie par `compute_net_liquidity`).
    "RRPONTSYD": [[d, "100.0"] for d, _v in _level(WEDNESDAYS, 1.0, 0.0)],
}


class FredReplay:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.fail = fail or set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        q = request.url.params
        sid = q["series_id"]
        if sid in self.fail:
            return httpx.Response(500, json={})
        start = q.get("observation_start")
        obs = [
            {"realtime_start": "2026-11-15", "realtime_end": "2026-11-15", "date": d, "value": v}
            for d, v in SYNTHETIC[sid]
            if start is None or d >= start
        ]
        obs.sort(key=lambda o: o["date"], reverse=True)
        obs = obs[: int(q["limit"])]
        return httpx.Response(200, json={"observations": obs})


class MemoryCache(FakeCache):
    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = json.loads(json.dumps(value))
        self.ttls[key] = ttl


def make_app(replay: FredReplay, cache=None, api_key: str | None = "test") -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = cache or MemoryCache()
    client = FredClient(
        api_key=api_key,
        cache=app.state.cache,
        limiter=RateLimiter(10_000, capacity=10_000),
    )
    attach_mock(client, replay)
    app.state.fred = client
    return TestClient(app)


def _levels(fred_id: str) -> list[tuple[date, float]]:
    return [(date.fromisoformat(d), float(v)) for d, v in SYNTHETIC[fred_id]]


def _expected_raw() -> dict[str, list[tuple[date, float]]]:
    raw = {k: _levels(fid) for k, (_a, fid, _f) in SERIES.items() if k != "NET_LIQUIDITY"}
    points, _skipped = mx.compute_net_liquidity(
        [p for p in _levels("WALCL") if p[0] >= mx.NET_LIQUIDITY_MIN_START],
        [p for p in _levels("WDTGAL") if p[0] >= mx.NET_LIQUIDITY_MIN_START],
        [p for p in _levels("RRPONTSYD") if p[0] >= mx.NET_LIQUIDITY_MIN_START],
    )
    raw["NET_LIQUIDITY"] = [(date.fromisoformat(p["date"]), p["value"]) for p in points]
    return raw


def test_without_key_nothing_is_called_and_the_absence_is_named():
    replay = FredReplay()
    body = make_app(replay, api_key=None).get(PATH).json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "fred_key_missing"}
    assert replay.requests == []


def test_the_twelve_reads_of_the_cost_protocol_and_nothing_else():
    """Phase 0 §3.1 : neuf histoires entières, plus les trois composantes de la
    liquidité nette depuis 2014-01-01. C'est sur CES lectures que la règle « à
    la requête » a été tranchée ; une treizième serait un coût non mesuré."""
    replay = FredReplay()
    body = make_app(replay).get(PATH).json()
    assert body["source"] == "fred"
    full = sorted(
        r.url.params["series_id"]
        for r in replay.requests
        if "observation_start" not in r.url.params
    )
    assert full == sorted(
        fid for k, (_a, fid, _f) in SERIES.items() if k != "NET_LIQUIDITY"
    )
    since_2014 = sorted(
        r.url.params["series_id"]
        for r in replay.requests
        if r.url.params.get("observation_start") == "2014-01-01"
    )
    assert since_2014 == ["RRPONTSYD", "WALCL", "WDTGAL"]
    assert len(replay.requests) == 12
    assert {r.url.params["limit"] for r in replay.requests} == {str(FRED_MAX_LIMIT)}


def test_each_history_is_cached_at_the_ttl_of_its_frequency():
    """Le passage à froid ne se paie qu'une fois par TTL (Phase 0 §4)."""
    cache = MemoryCache()
    make_app(FredReplay(), cache=cache).get(PATH)
    by_id = {
        key.split(":")[3]: ttl
        for key, ttl in cache.ttls.items()
        if f":{FRED_MAX_LIMIT}:-:" in key
    }
    expected = {
        fid: CACHE_TTL[mx.FREQUENCY_TTL_KEY[freq]]
        for k, (_a, fid, freq) in SERIES.items()
        if k != "NET_LIQUIDITY"
    }
    assert by_id == expected
    assert by_id["CPIAUCSL"] == 86_400 and by_id["T5YIE"] == 21_600
    assert by_id["WALCL"] == 43_200


def test_a_warm_request_calls_nothing():
    replay = FredReplay()
    tc = make_app(replay)
    first = tc.get(PATH).json()
    replay.requests.clear()
    assert tc.get(PATH).json() == first
    assert replay.requests == []


def test_the_route_serves_describe_axes_on_what_it_read():
    body = make_app(FredReplay()).get(PATH).json()
    expected = json.loads(json.dumps(describe_axes(_expected_raw())))
    data = body["data"]
    assert data["series_not_read"] == []
    assert {k: data[k] for k in ("inflation", "liquidity")} == expected
    assert data["inflation"]["shared_base"] is True
    assert data["liquidity"]["shared_base"] is False
    nl = data["liquidity"]["series"]["NET_LIQUIDITY"]
    # Lue depuis la borne de 2014, elle perd un an à la variation annuelle.
    assert nl["percentile"] is not None and nl["first_date"] == "2014-12-31"


def test_a_mute_series_is_a_named_null_never_the_whole_request():
    replay = FredReplay(fail={"M2SL"})
    body = make_app(replay).get(PATH).json()
    assert body["source"] == "fred"
    data = body["data"]
    assert data["series_not_read"] == ["M2"]
    m2 = data["liquidity"]["series"]["M2"]
    assert m2["percentile"] is None and m2["value"] is None
    assert m2["unavailable_reason"] == "no_observation"
    assert data["liquidity"]["series"]["RESERVES"]["percentile"] is not None


def test_one_missing_component_mutes_the_net_liquidity_only():
    """Une soustraction à deux termes n'est pas une liquidité nette."""
    body = make_app(FredReplay(fail={"WDTGAL"})).get(PATH).json()
    data = body["data"]
    assert data["series_not_read"] == ["NET_LIQUIDITY"]
    assert data["liquidity"]["series"]["NET_LIQUIDITY"]["percentile"] is None
    assert data["liquidity"]["series"]["FED_BALANCE_SHEET"]["percentile"] is not None


def test_nothing_read_is_source_none():
    replay = FredReplay(fail=set(SYNTHETIC))
    body = make_app(replay).get(PATH).json()
    assert body["source"] == "none"
    assert len(body["data"]["series_not_read"]) == len(SERIES)


def test_the_served_payload_stays_small():
    """3,6 Ko mesurés au module (10c-1a) : la route n'y ajoute qu'une liste."""
    body = make_app(FredReplay()).get(PATH).json()
    assert len(json.dumps(body, separators=(",", ":"))) < 8_000


def test_the_mcp_tool_relays_the_route_and_says_it_is_no_verdict(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    calls: list[tuple[str, Any]] = []

    async def fake_relay(path, params=None, **_kw):
        calls.append((path, params))
        return {"source": "fred", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    tool = {t.name: t for t in asyncio.run(server.list_tools())}[
        "macro_regime_inflation_liquidity"
    ]
    assert tool.inputSchema.get("properties", {}) == {}
    text = tool.description.lower()
    assert "percentile" in text and "verdict" in text and "base" in text
    asyncio.run(server.call_tool("macro_regime_inflation_liquidity", {}))
    assert calls == [(PATH, None)]

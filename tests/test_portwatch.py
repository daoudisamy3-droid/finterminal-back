"""Trafic des détroits et des ports (FMI PortWatch) : logique pure, client, route, outils MCP.

Hors réseau : le gel RÉEL de R60-0 (`docs/phase0/portwatch-gel.json`, lu le
2026-11-18 à 01:18:18 UTC, depuis le 2025-10-14). Les nombres attendus sont
ceux de R60-0 §5.2 et §5.3.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import portwatch as pw
from app.services.nyfed import NYFED_LIMITER
from app.services.portwatch import PORTWATCH_LIMITER, PortWatchClient
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

GEL = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "portwatch-gel.json").read_text(encoding="utf-8")
)
# Lu le 2026-11-18 : la fenêtre de 400 jours part du 2025-10-14, celle du gel.
TODAY = date(2026, 11, 18)
SINCE = GEL["since"]


def run(coro):
    return asyncio.run(coro)


def dicts(block: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(zip(block["fields"], r)) for r in block["rows"]]


CHOKE_ROWS = dicts(GEL["E1"])
PORT_ROWS = {pid: dicts(b) for pid, b in GEL["E3"].items()}


def choke(data: dict[str, Any], name: str) -> dict[str, Any]:
    return next(c for c in data["chokepoints"] if c["name"] == name)


# --- Logique pure, sur le gel --------------------------------------------------


def test_the_frozen_chokepoints_replay_r60_0():
    d = pw.build_chokepoints(CHOKE_ROWS, SINCE)
    assert d["count"] == 28
    assert d["as_of"] == "2026-11-15"
    expected = {
        "Malacca Strait": (1609, -6.83), "Taiwan Strait": (1546, 2.25), "Korea Strait": (1415, -2.48),
        "Dover Strait": (1113, -9.88), "Bohai Strait": (1053, -10.23), "Suez Canal": (323, 2.54),
        "Bab el-Mandeb Strait": (179, -24.47), "Panama Canal": (197, -5.29), "Cape of Good Hope": (525, -7.89),
    }
    for name, (n, ch) in expected.items():
        t = choke(d, name)["passages"]["total"]
        assert (t["last_7d"], t["change_pct"]) == (n, ch), name


def test_hormuz_16_against_559_is_served_as_measured():
    t = choke(pw.build_chokepoints(CHOKE_ROWS, SINCE), "Strait of Hormuz")
    assert (t["passages"]["total"]["last_7d"], t["passages"]["total"]["same_7d_year_ago"]) == (16, 559)
    assert t["passages"]["total"]["change_pct"] == -97.14
    assert t["zero_passage_days"] == 14


def test_the_counts_decompose_the_total_and_the_tonnage_stands_alone():
    for c in pw.build_chokepoints(CHOKE_ROWS, SINCE)["chokepoints"]:
        p = c["passages"]
        assert p["total"]["last_7d"] == p["cargo"]["last_7d"] + p["tanker"]["last_7d"]
        assert set(c["capacity_estimated_t"]) == {"last_7d", "same_7d_year_ago", "change_pct"}
        assert len(c["weekly_passages"]) == 52
        assert c["weekly_passages"][-1] == [c["last_date"], p["total"]["last_7d"]]


def test_zeros_are_published_measures_never_holes():
    d = pw.build_chokepoints(CHOKE_ROWS, SINCE)
    assert choke(d, "Bering Strait")["zero_passage_days"] == 227
    assert choke(d, "Kerch Strait")["zero_passage_days"] == 103


def test_a_missing_day_makes_the_sum_null_never_a_smaller_number():
    rows = [r for r in CHOKE_ROWS if not (r["portid"] == "chokepoint1" and r["date"] == "2026-11-13")]
    suez = next(c for c in pw.build_chokepoints(rows, SINCE)["chokepoints"] if c["id"] == "chokepoint1")
    assert suez["passages"]["total"]["last_7d"] is None
    assert suez["passages"]["total"]["change_pct"] is None
    assert suez["passages"]["total"]["same_7d_year_ago"] is not None


def test_a_zero_base_gives_no_change_never_infinity():
    rows = [{**r, "n_total": 0} if r["portid"] == "chokepoint1" and r["date"] <= "2025-11-20" else r
            for r in CHOKE_ROWS]
    suez = next(c for c in pw.build_chokepoints(rows, SINCE)["chokepoints"] if c["id"] == "chokepoint1")
    assert suez["passages"]["total"]["same_7d_year_ago"] == 0
    assert suez["passages"]["total"]["change_pct"] is None


def test_the_frozen_ports_replay_r60_0():
    dampier = pw.build_port(PORT_ROWS["port276"], "port276", SINCE)
    assert dampier["as_of"] == "2026-11-13"
    p = dampier["port"]
    assert (p["port_calls"]["last_7d"], p["port_calls"]["change_pct"]) == (24, -27.27)
    assert p["export_estimated_t"]["change_pct"] == -37.63
    cc = pw.build_port(PORT_ROWS["port264"], "port264", SINCE)["port"]
    assert (cc["port_calls"]["last_7d"], cc["port_calls"]["change_pct"]) == (36, 28.57)
    assert cc["export_estimated_t"]["change_pct"] == 33.26
    assert pw.build_port(PORT_ROWS["port1091"], "port1091", SINCE)["port"]["zero_port_call_days"] == 119


def test_the_frame_names_the_estimate_and_the_citation():
    d = pw.build_chokepoints(CHOKE_ROWS, SINCE)
    assert d["citation"] == "Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org)"
    assert "ESTIMÉ" in d["tonnage_note"] and "jamais additionné" in d["tonnage_note"]
    assert d["window"] == {"sum_days": 7, "year_ago_offset_days": 364, "weeks": 52}


def test_the_served_blocks_stay_small():
    # R60-0 C8 : 37 309 o pour le bloc type des détroits ; servi avec cargo,
    # pétroliers et le cadre, il doit rester loin du plafond MCP de 200 Ko.
    size = len(json.dumps(pw.build_chokepoints(CHOKE_ROWS, SINCE), separators=(",", ":")).encode())
    assert size < 60_000
    port = len(json.dumps(pw.build_port(PORT_ROWS["port276"], "port276", SINCE), separators=(",", ":")).encode())
    assert port < 10_000


def test_no_rows_is_none():
    assert pw.build_chokepoints([], SINCE) is None
    assert pw.build_port([], "port276", SINCE) is None


def test_the_age_is_computed_at_serve_time():
    d = pw.with_age(pw.build_chokepoints(CHOKE_ROWS, SINCE), TODAY)
    assert d["data_age_days"] == 3


# --- Client, transport rejouant le gel par pages ArcGIS ---------------------------


class ArcGisReplay:
    def __init__(self, status: int = 200, arcgis_error: bool = False) -> None:
        self.status, self.arcgis_error = status, arcgis_error
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, text="down")
        if self.arcgis_error:
            return httpx.Response(200, json={"error": {"code": 400, "message": "Invalid query"}})
        q = {k: v[0] for k, v in parse_qs(request.url.query.decode()).items()}
        if "Chokepoints" in request.url.path:
            rows = CHOKE_ROWS
        else:
            pid = q["where"].split("'")[1]
            rows = PORT_ROWS.get(pid, [])
        off, size = int(q["resultOffset"]), int(q["resultRecordCount"])
        page = rows[off:off + size]
        return httpx.Response(200, json={
            "features": [{"attributes": r} for r in page],
            "exceededTransferLimit": off + size < len(rows),
        })


class MemoryCache(FakeCache):
    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = json.loads(json.dumps(value))
        self.ttls[key] = ttl


def make_client(replay, cache=None) -> PortWatchClient:
    client = PortWatchClient(cache=cache or FakeCache(), limiter=RateLimiter(10_000, capacity=10_000))
    attach_mock(client, replay)
    return client


def test_the_client_pages_and_caches_6h():
    replay, cache = ArcGisReplay(), MemoryCache()
    client = make_client(replay, cache)
    data, reason = run(client.get_chokepoints(TODAY))
    assert reason is None
    assert len(replay.requests) == 2  # 11 144 lignes, pages de 10 000 : R60-0
    assert {r.url.host for r in replay.requests} == {"services9.arcgis.com"}
    q = parse_qs(replay.requests[0].url.query.decode())
    assert q["where"] == ["date >= DATE '2025-10-14'"]
    assert data["count"] == 28 and data["data_age_days"] == 3
    assert list(cache.ttls.values()) == [CACHE_TTL["portwatch"]] == [21600]
    run(client.get_chokepoints(TODAY))
    assert len(replay.requests) == 2  # second appel : le cache


def test_the_client_reads_one_port():
    replay = ArcGisReplay()
    data, reason = run(make_client(replay).get_port("port276", TODAY))
    assert reason is None
    assert data["port"]["name"] == "Dampier"
    assert data["port"]["country"] is None  # absent du gel : null, jamais deviné
    assert len(replay.requests) == 1


def test_an_unknown_port_is_named_and_not_cached():
    cache = MemoryCache()
    assert run(make_client(ArcGisReplay(), cache).get_port("port999999", TODAY)) == (None, "no_rows_in_window")
    assert cache.store == {}


def test_a_malformed_port_id_never_reaches_the_source():
    replay = ArcGisReplay()
    assert run(make_client(replay).get_port("port1' OR '1'='1", TODAY)) == (None, "invalid_port_id")
    assert replay.requests == []


def test_failures_are_named_never_raised_never_cached():
    for replay, reason in ((ArcGisReplay(status=503), "portwatch_http_error"),
                           (ArcGisReplay(arcgis_error=True), "portwatch_error")):
        cache = MemoryCache()
        assert run(make_client(replay, cache).get_chokepoints(TODAY)) == (None, reason)
        assert cache.store == {}

    def boom(request):
        raise httpx.ConnectError("dns")

    assert run(make_client(boom).get_chokepoints(TODAY)) == (None, "portwatch_unreachable")


def test_the_portwatch_limiter_is_its_own():
    assert PORTWATCH_LIMITER is not NYFED_LIMITER


# --- Route ----------------------------------------------------------------------


def make_app(client: PortWatchClient | None, monkeypatch) -> TestClient:
    import app.routes.macro as macro

    monkeypatch.setattr(macro, "today_local", lambda: TODAY)
    app = FastAPI()
    app.include_router(router)
    app.state.cache = FakeCache()
    app.state.portwatch = client
    return TestClient(app)


def test_the_route_serves_the_chokepoints(monkeypatch):
    body = make_app(make_client(ArcGisReplay()), monkeypatch).get("/api/v1/macro/portwatch/chokepoints").json()
    assert body["source"] == "imf_portwatch"
    assert body["data"]["count"] == 28


def test_the_port_route_serves_404_and_422(monkeypatch):
    tc = make_app(make_client(ArcGisReplay()), monkeypatch)
    ok = tc.get("/api/v1/macro/portwatch/ports/port264").json()
    assert ok["source"] == "imf_portwatch" and ok["data"]["port"]["port_calls"]["last_7d"] == 36
    missing = tc.get("/api/v1/macro/portwatch/ports/port999999")
    assert missing.status_code == 404 and missing.json()["error"] == "data_unavailable"
    assert tc.get("/api/v1/macro/portwatch/ports/Dampier").status_code == 422


def test_the_routes_degrade_to_source_none(monkeypatch):
    down = make_app(make_client(ArcGisReplay(status=503)), monkeypatch)
    assert down.get("/api/v1/macro/portwatch/chokepoints").json() == {
        "source": "none", "data": None, "unavailable_reason": "portwatch_http_error",
    }
    none = make_app(None, monkeypatch)
    assert none.get("/api/v1/macro/portwatch/ports/port276").json() == {
        "source": "none", "data": None, "unavailable_reason": "client_missing",
    }


# --- Outils MCP -----------------------------------------------------------------


def test_the_mcp_tools_are_read_only_and_name_the_estimate():
    from app.mcp_server import build_server

    tools = {t.name: t for t in run(build_server().list_tools())}
    cp = tools["macro_chokepoints"]
    assert cp.inputSchema.get("properties", {}) == {}
    assert "ESTIMATION" in cp.description and "pas un signal" in cp.description
    port = tools["macro_port_traffic"]
    assert set(port.inputSchema["properties"]) == {"port_id"}
    assert port.inputSchema["properties"]["port_id"]["pattern"] == r"^port\d{1,6}$"
    assert "ESTIMÉS" in port.description

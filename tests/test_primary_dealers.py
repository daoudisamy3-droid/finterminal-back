"""Positions des primary dealers (NY Fed) : logique pure, client, route, outil MCP.

Hors réseau : le gel RÉEL de R55-0 (`docs/phase0/primary-dealers-gel.json`,
lu le 2026-11-17 à 18:53:59 UTC, rupture `SBN2024` seule, valeurs en chaînes
comme la NY Fed les sert). Les nombres attendus sont ceux de R55-0 §5.3.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import primary_dealers as pd
from app.services.cftc import CFTC_LIMITER
from app.services.nyfed import NYFED_LIMITER, NyFedClient
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

GEL = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "primary-dealers-gel.json").read_text(
        encoding="utf-8"
    )
)
TODAY = date(2026, 11, 17)


def run(coro):
    return asyncio.run(coro)


def raw(keyid: str) -> list[dict[str, Any]]:
    """La réponse brute telle que la NY Fed la sert, rebâtie depuis le gel."""
    return [{"asofdate": d, "keyid": keyid, "value": v} for d, v in GEL["series"][keyid]["rows"].items()]


def gel_series() -> dict[str, dict[str, float | None] | None]:
    return {k: pd.break_rows(raw(k)) for k in pd.KEYIDS}


def line(payload: dict[str, Any], keyid: str) -> dict[str, Any]:
    return next(b for b in payload["lines"] if b["nyfed_keyid"] == keyid)


# --- Logique pure, sur le gel --------------------------------------------------


def test_the_frozen_week_replays_r55_0():
    p = pd.build_payload(gel_series(), TODAY)
    assert p["as_of"] == "2026-11-04"
    assert p["data_age_days"] == 13
    assert p["window"]["weeks"] == 123
    assert p["window"]["from"] == "2024-07-03"
    total = line(p, pd.TOTAL_KEYID)
    assert (total["net_musd"], total["change_1w_musd"], total["percentile_in_break"]) == (467271.0, 14512.0, 75.6)
    bills = line(p, "PDPOSGS-B")
    assert (bills["net_musd"], bills["change_1w_musd"], bills["percentile_in_break"]) == (92044.0, -7813.0, 81.3)
    mbs = line(p, "PDPOSMBS-TOT")
    assert (mbs["net_musd"], mbs["change_1w_musd"], mbs["percentile_in_break"]) == (115529.0, -612.0, 38.2)
    assert line(p, "PDPOSTIPS-L2")["percentile_in_break"] == 100.0
    assert p["unavailable_keyids"] == []
    assert len(p["lines"]) == 19


def test_the_total_is_served_including_tips_and_the_identity_holds():
    p = pd.build_payload(gel_series(), TODAY)
    ident = p["treasury_total"]["identity"]
    assert ident["status"] == "holds"
    assert ident["decomposes_total"] is True
    assert ident["gap_musd"] == 0.0
    assert ident["week"] == "2026-11-04"
    # Le libellé de la NY Fed (« hors TIPS ») n'est jamais le libellé servi.
    assert "y compris TIPS" in p["treasury_total"]["label"]
    assert "y compris TIPS" in line(p, pd.TOTAL_KEYID)["label"]
    assert "excluding" not in line(p, pd.TOTAL_KEYID)["label"].lower()
    assert len(p["treasury_total"]["history"]) == 123


def test_the_identity_holds_on_every_frozen_week_with_tips_and_none_without():
    """R55-0 §5.1, rejoué semaine par semaine : avec les TIPS 123/123, sans 0/123."""
    s = gel_series()
    tips = {k for k in pd.COMPONENT_KEYIDS if k.startswith("PDPOSTIPS")}
    with_tips = without = 0
    for d, tot in s[pd.TOTAL_KEYID].items():
        with_tips += abs(tot - sum(s[k][d] for k in pd.COMPONENT_KEYIDS)) <= pd.IDENTITY_TOL_MUSD
        without += abs(tot - sum(s[k][d] for k in pd.COMPONENT_KEYIDS if k not in tips)) <= pd.IDENTITY_TOL_MUSD
    assert (with_tips, without) == (123, 0)


def test_a_broken_identity_is_named_never_hidden():
    s = gel_series()
    s["PDPOSGS-B"] = {**s["PDPOSGS-B"], "2026-11-04": s["PDPOSGS-B"]["2026-11-04"] + 500}
    ident = pd.build_payload(s, TODAY)["treasury_total"]["identity"]
    assert ident["status"] == "broken"
    assert ident["decomposes_total"] is False
    assert ident["gap_musd"] == -500.0


def test_a_missing_component_makes_the_identity_not_checkable():
    s = gel_series()
    s["PDPOSTIPS-G11"] = None
    p = pd.build_payload(s, TODAY)
    ident = p["treasury_total"]["identity"]
    assert ident["status"] == "not_checkable"
    assert ident["decomposes_total"] is False
    assert ident["missing_keyids"] == ["PDPOSTIPS-G11"]
    assert ident["gap_musd"] is None
    tips = line(p, "PDPOSTIPS-G11")
    assert tips["status"] == "unavailable" and "net_musd" not in tips
    assert p["unavailable_keyids"] == ["PDPOSTIPS-G11"]


def test_a_non_numeric_value_is_null_never_zero():
    rows = [
        {"asofdate": "2026-10-21", "value": "100"},
        {"asofdate": "2026-10-28", "value": "*"},
        {"asofdate": "2026-11-04", "value": "120"},
    ]
    kept = pd.break_rows(rows)
    assert kept["2026-10-28"] is None
    b = pd._line_block(pd.LINES[1], kept)
    # La semaine d'avant n'est pas un nombre : pas de variation, pas de 0.
    assert b["change_1w_musd"] is None
    assert b["weeks_in_break"] == 2
    assert b["non_numeric_in_break"] == 1
    assert b["percentile_in_break"] == 100.0


def test_weeks_before_the_series_break_are_not_stitched():
    rows = [{"asofdate": "2024-06-26", "value": "1"}, {"asofdate": "2024-07-03", "value": "2"}]
    assert pd.break_rows(rows) == {"2024-07-03": 2.0}


# --- Client ---------------------------------------------------------------------


class NyFedReplay:
    def __init__(self, down: set[str] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.down = down or set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        keyid = request.url.path.rsplit("/", 1)[-1].removesuffix(".json")
        if keyid in self.down:
            return httpx.Response(503, text="down")
        return httpx.Response(200, json={"pd": {"timeseries": raw(keyid)}})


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


def make_client(replay, cache=None) -> NyFedClient:
    client = NyFedClient(cache=cache or FakeCache(), limiter=RateLimiter(10_000, capacity=10_000))
    attach_mock(client, replay)
    return client


def test_the_client_reads_19_series_and_caches_each_6h():
    replay = NyFedReplay()
    cache = MemoryCache()
    client = make_client(replay, cache)
    p = run(client.get_positions(TODAY))
    assert len(replay.requests) == 19
    assert {r.url.host for r in replay.requests} == {"markets.newyorkfed.org"}
    assert line(p, pd.TOTAL_KEYID)["net_musd"] == 467271.0
    assert set(cache.ttls.values()) == {CACHE_TTL["nyfed_pd"]} == {21600}
    run(client.get_positions(TODAY))
    assert len(replay.requests) == 19  # second appel : tout vient du cache


def test_one_series_down_only_marks_its_line():
    client = make_client(NyFedReplay(down={"PDPOSABS-TOT"}))
    p = run(client.get_positions(TODAY))
    assert p["unavailable_keyids"] == ["PDPOSABS-TOT"]
    assert line(p, "PDPOSABS-TOT")["unavailable_reason"] == "series_unreachable"
    assert p["treasury_total"]["identity"]["status"] == "holds"


def test_all_series_down_returns_none():
    client = make_client(NyFedReplay(down=set(pd.KEYIDS)))
    assert run(client.get_positions(TODAY)) is None


def test_the_nyfed_limiter_is_its_own():
    assert NYFED_LIMITER is not CFTC_LIMITER


# --- Route ----------------------------------------------------------------------


def make_app(client: NyFedClient | None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = FakeCache()
    app.state.nyfed = client
    return TestClient(app)


def test_the_route_serves_the_positions():
    body = make_app(make_client(NyFedReplay())).get("/api/v1/macro/primary-dealers/positions").json()
    assert body["source"] == "nyfed"
    assert len(body["data"]["lines"]) == 19
    # R55-0 C7 : le bloc servi reste petit (4 735 o mesurés pour le bloc type).
    assert len(json.dumps(body, separators=(",", ":")).encode()) < 30_000


def test_the_route_degrades_to_source_none():
    down = make_client(NyFedReplay(down=set(pd.KEYIDS)))
    body = make_app(down).get("/api/v1/macro/primary-dealers/positions").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "nyfed_unreachable"}
    body = make_app(None).get("/api/v1/macro/primary-dealers/positions").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "client_missing"}


# --- Outil MCP ------------------------------------------------------------------


def test_the_mcp_tool_is_read_only_and_says_including_tips():
    from app.mcp_server import build_server

    tools = {t.name: t for t in run(build_server().list_tools())}
    tool = tools["macro_primary_dealers"]
    assert tool.inputSchema.get("properties", {}) == {}
    assert "Y COMPRIS TIPS" in tool.description
    assert "pas un signal" in tool.description

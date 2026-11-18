"""R59-1 — portefeuille de titres de la Fed (SOMA) : calcul, client, route, outil.

Tout rejoue le gel de R59-0 (`docs/phase0/soma-gel.json`, lu le 2026-11-18 à
01:00 UTC) : les réponses de la NY Fed sont rebâties depuis lui, jamais
écrites à la main. Les nombres attendus sont ceux de `docs/phase0/soma.md` §5.
"""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import soma
from app.services.nyfed import NYFED_LIMITER, NyFedClient
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

GEL = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "soma-gel.json").read_text(encoding="utf-8")
)
TODAY = date(2026, 11, 18)
AS_OF = "2026-11-10"


def run(coro):
    return asyncio.run(coro)


def gel_rows() -> dict[str, dict[str, float | None]]:
    return soma.window_rows(copy.deepcopy(GEL["summary"]))


def gel_detail() -> list[dict[str, Any]]:
    return soma.detail_rows(copy.deepcopy(GEL["tsy_holdings"]))


def payload(rows=None, detail="gel", detail_as_of=AS_OF):
    return soma.build_payload(
        rows if rows is not None else gel_rows(),
        gel_detail() if detail == "gel" else detail,
        detail_as_of,
        TODAY,
    )


def comp(p: dict[str, Any], key: str) -> dict[str, Any]:
    return next(c for c in p["components"] if c["key"] == key)


# --- Logique pure, sur le gel --------------------------------------------------


def test_the_frozen_date_replays_r59_0():
    p = payload()
    assert p["as_of"] == AS_OF
    assert p["data_age_days"] == 8
    assert p["previous_date"] == "2026-11-04"
    assert p["year_ago_date"] == "2025-11-05"
    # §5.2, au dollar près.
    assert p["total"]["value_usd"] == pytest.approx(6_364_922_126_861.20)
    assert p["total"]["change_1w_usd"] == pytest.approx(7_305_000_000, abs=1)
    assert p["total"]["change_1y_usd"] == pytest.approx(212_374_691_501, abs=1)
    assert comp(p, "bills")["change_1y_usd"] == pytest.approx(385_167_000_000, abs=1)
    assert comp(p, "notesbonds")["change_1w_usd"] == 0
    assert comp(p, "tips")["change_1y_usd"] == pytest.approx(-32_060_567_500, abs=1)
    assert comp(p, "mbs")["change_1y_usd"] == pytest.approx(-185_889_274_508, abs=1)


def test_the_window_starts_on_2014_05_21_and_says_it_was_chosen_after_measurement():
    p = payload()
    w = p["window"]
    assert w["from"] == "2014-05-21" and w["to"] == AS_OF
    assert w["weeks"] == 652  # R59-0 §5.1 : 652 dates depuis le 2014-05-21
    assert w["chosen_after_measurement"] is True
    assert "#375" in w["note"]
    assert all(d >= soma.WINDOW_START for d, _ in p["history_total"])
    assert len(p["history_total"]) == soma.HISTORY_WEEKS


def test_no_field_is_empty_inside_the_window():
    # R59-0 §5.1 : 0 vide sur 5 868 valeurs depuis le 2014-05-21. Un vide
    # AVANT la fenêtre ne doit donc jamais atteindre le calcul.
    rows = gel_rows()
    assert sum(v is None for r in rows.values() for v in r.values()) == 0
    assert rows["2014-05-21"]["frn"] == 0.0  # zéro PUBLIÉ, pas un vide
    assert "2014-05-14" not in rows


def test_the_identity_holds_on_every_window_date_and_never_with_tips_compensation():
    rows = gel_rows()
    for d, values in rows.items():
        ident = soma._identity(values)
        assert ident["status"] == "holds", d
        with_comp = values[soma.TOTAL] - sum(values[k] for k, _ in soma.COMPONENTS) - values[soma.TIPS_COMP]
        assert abs(with_comp / values[soma.TOTAL]) > soma.IDENTITY_TOL_REL, d


def test_tips_compensation_is_served_apart_never_in_the_total():
    p = payload()
    t = p["tips_inflation_compensation"]
    assert t["in_total"] is False
    assert t["value_usd"] == pytest.approx(107_553_674_104.0)
    assert soma.TIPS_COMP not in {c["key"] for c in p["components"]}


def test_the_maturity_profile_replays_r59_0():
    mp = payload()["maturity_profile"]
    assert mp["status"] == "ok"
    assert mp["rows"] == 434
    assert mp["total_par_usd"] == pytest.approx(4_479e9, rel=1e-3)
    shares = {b["key"]: b["share_pct"] for b in mp["buckets"]}
    assert shares == {"le_1y": 22.81, "1y_2y": 10.98, "2y_5y": 20.06, "5y_10y": 10.80, "gt_10y": 35.36}
    assert all(abs(r["rel_diff"]) < 1e-12 for r in mp["reconciliation"].values())  # égal au dollar


def test_a_non_numeric_value_is_null_never_zero_and_blocks_the_identity():
    rows = gel_rows()
    rows[AS_OF]["agencies"] = None
    p = payload(rows=rows)
    a = comp(p, "agencies")
    assert a["value_usd"] is None and a["unavailable_reason"] == "non_numeric_value"
    assert a["change_1w_usd"] is None and a["change_1y_usd"] is None
    assert p["identity"]["status"] == "not_checkable"
    assert p["identity"]["missing_fields"] == ["agencies"]
    assert p["identity"]["decomposes_total"] is False


def test_a_broken_identity_is_named_never_hidden():
    rows = gel_rows()
    rows[AS_OF]["mbs"] += 1e9
    ident = payload(rows=rows)["identity"]
    assert ident["status"] == "broken" and ident["decomposes_total"] is False
    assert ident["gap_usd"] == pytest.approx(-1e9, abs=1)


def test_a_missing_previous_week_gives_null_never_zero():
    rows = gel_rows()
    del rows["2026-11-04"]
    p = payload(rows=rows)
    assert p["previous_date"] is None
    assert p["total"]["change_1w_usd"] is None


@pytest.mark.parametrize(
    ("detail", "detail_as_of", "reason"),
    [
        (None, None, "detail_unreachable"),
        ("gel", "2026-11-04", "detail_date_mismatch"),
    ],
)
def test_the_profile_refuses_without_a_same_day_detail(detail, detail_as_of, reason):
    mp = payload(detail=detail if detail is None else gel_detail(), detail_as_of=detail_as_of)["maturity_profile"]
    assert mp["status"] == "unavailable" and mp["unavailable_reason"] == reason
    assert mp["buckets"] is None


def test_the_profile_refuses_a_detail_that_does_not_reconcile():
    detail = gel_detail()
    detail.pop()  # une ligne de moins : le détail ne somme plus au résumé
    mp = payload(detail=detail)["maturity_profile"]
    assert mp["unavailable_reason"] == "detail_does_not_reconcile"
    assert mp["buckets"] is None
    assert any(abs(r["rel_diff"]) > 0 for r in mp["reconciliation"].values())


def test_the_profile_refuses_an_unknown_type_or_a_non_numeric_row():
    detail = gel_detail()
    detail[0]["type"] = "Strips"
    mp = payload(detail=detail)["maturity_profile"]
    assert mp["unavailable_reason"] == "unknown_security_type"
    assert mp["unknown_types"] == ["Strips"]
    detail = gel_detail()
    detail[0]["par"] = None
    mp = payload(detail=detail)["maturity_profile"]
    assert mp["unavailable_reason"] == "non_numeric_detail" and mp["non_numeric_rows"] == 1


def test_an_empty_window_is_none():
    assert soma.build_payload({}, None, None, TODAY) is None


# --- Client ---------------------------------------------------------------------


class SomaReplay:
    """La NY Fed telle qu'elle répond, rebâtie depuis le gel."""

    def __init__(self, down: set[str] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.down = down or set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path.endswith("/soma/summary.json"):
            if "summary" in self.down:
                return httpx.Response(503, text="down")
            return httpx.Response(200, json={"soma": {"summary": copy.deepcopy(GEL["summary"])}})
        if path.endswith(f"/soma/tsy/get/asof/{AS_OF}.json"):
            if "tsy" in self.down:
                return httpx.Response(503, text="down")
            return httpx.Response(200, json={"soma": {"holdings": copy.deepcopy(GEL["tsy_holdings"])}})
        return httpx.Response(404, text="not found")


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


def test_the_client_makes_two_calls_and_caches_each_6h():
    replay = SomaReplay()
    cache = MemoryCache()
    client = make_client(replay, cache)
    p = run(client.get_soma(TODAY))
    assert [r.url.path for r in replay.requests] == ["/api/soma/summary.json", f"/api/soma/tsy/get/asof/{AS_OF}.json"]
    assert {r.url.host for r in replay.requests} == {"markets.newyorkfed.org"}
    assert p == payload()  # le client ne change rien au calcul
    assert set(cache.ttls.values()) == {CACHE_TTL["nyfed_soma"]} == {21600}
    assert run(client.get_soma(TODAY)) == p
    assert len(replay.requests) == 2  # second appel : tout vient du cache


def test_a_mute_summary_returns_none_and_a_mute_detail_only_drops_the_profile():
    assert run(make_client(SomaReplay(down={"summary"})).get_soma(TODAY)) is None
    p = run(make_client(SomaReplay(down={"tsy"})).get_soma(TODAY))
    assert p["total"]["value_usd"] == pytest.approx(6_364_922_126_861.20)
    assert p["maturity_profile"]["unavailable_reason"] == "detail_unreachable"


def test_soma_shares_the_nyfed_limiter():
    assert NyFedClient(cache=FakeCache()).limiter is NYFED_LIMITER


# --- Route ----------------------------------------------------------------------


def make_app(client: NyFedClient | None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = FakeCache()
    app.state.nyfed = client
    return TestClient(app)


def test_the_route_serves_the_holdings_under_the_c8_ceiling():
    body = make_app(make_client(SomaReplay())).get("/api/v1/macro/soma/holdings").json()
    assert body["source"] == "nyfed"
    assert body["data"]["as_of"] == AS_OF
    assert body["data"]["maturity_profile"]["status"] == "ok"
    # R59-0 C8 : bloc type ≤ 30 Ko en JSON compact (4 341 o mesurés).
    assert len(json.dumps(body, separators=(",", ":")).encode()) < 30_000


def test_the_route_degrades_to_source_none():
    down = make_client(SomaReplay(down={"summary"}))
    body = make_app(down).get("/api/v1/macro/soma/holdings").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "nyfed_unreachable"}
    body = make_app(None).get("/api/v1/macro/soma/holdings").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "client_missing"}


# --- Outil MCP ------------------------------------------------------------------


def test_the_mcp_tool_is_read_only_and_says_the_compensation_is_outside_the_total():
    from app.mcp_server import build_server

    tools = {t.name: t for t in run(build_server().list_tools())}
    tool = tools["macro_fed_holdings"]
    assert tool.inputSchema.get("properties", {}) == {}
    assert "HORS du total" in tool.description
    assert "APRÈS la mesure" in tool.description
    assert "pas un signal" in tool.description

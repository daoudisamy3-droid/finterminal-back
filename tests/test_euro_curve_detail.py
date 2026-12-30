"""R89-5c — une maturité de la courbe zone euro en détail : module, route, outil MCP.

Aucun réseau : séries synthétiques, et le gel de la Phase 0 pour la taille.
Décisions : `docs/phase0/detail-serie-niveau-autres.md`, partie BCE.
"""

from __future__ import annotations

import asyncio
import json
import typing
from datetime import date, timedelta
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import euro_curve as ec
from app.services import euro_curve_detail as ecd
from app.services import macro_level_detail as mld
from scripts import measure_detail_serie_niveau_autres as probe
from tests.conftest import FakeCache


def _sessions(values: list[float], start: date = date(2004, 9, 6)) -> list[tuple[date, float]]:
    """Une valeur par jour ouvré, à partir de `start`."""
    out: list[tuple[date, float]] = []
    d = start
    for v in values:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append((d, v))
        d += timedelta(days=1)
    return out


def _years(n: int, level: float = 2.0) -> list[tuple[date, float]]:
    """`n` années de séances, une pente douce qui passe sous zéro au milieu."""
    count = n * 261
    return _sessions([round(level - 3.0 * (i / count) * (1 - i / count) * 4, 4) for i in range(count)])


# --- le module ------------------------------------------------------------------


def test_the_keys_are_the_served_tenors_then_the_two_spreads_and_the_mcp_schema_says_so():
    from app.mcp_tools_data import EuCurveDetailKey, EuCurveVariant

    assert ecd.KEYS[:11] == tuple(t for t, _, _ in ec.CURVE_TENORS)
    assert ecd.KEYS[11:] == ("10Y_2Y", "10Y_3M")
    assert typing.get_args(EuCurveDetailKey) == ecd.KEYS
    assert typing.get_args(EuCurveVariant) == ecd.VARIANTS == tuple(ec.RATING_VARIANTS)
    # Les mêmes que la sonde : les 22 séries et les 4 écarts mesurés.
    assert ecd.KEYS[:11] == probe.EU_TENORS
    assert ecd.SPREADS == probe.EU_SPREADS


def test_a_tenor_is_served_in_points_with_one_rank_and_no_episode():
    rows = _years(12)
    data = ecd.build("aaa", "10Y", {"10Y": rows})
    assert data["kind"] == "tenor" and data["years"] == 10.0
    assert data["unit"] == "percent_per_annum" and data["change_unit"] == "percentage_points"
    assert data["change_pct_unavailable_reason"] == "rate_like"
    assert all("change_pct" not in c for c in data["changes"].values() if c)
    # C2a : UN rang, sur tout l'historique — jamais le second des taux US.
    assert data["percentile_rule"] == "full_history"
    assert set(data["percentile"]) == {"full"}
    assert data["percentile"]["full"]["since"] == "2004-09-06"
    assert data["episodes_below_zero"] is None
    assert data["series_keys"] == ["YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"]
    assert data["method"]["quoted_points"] is False
    assert data["label"].endswith("— 10 ans")


def test_a_change_through_zero_stays_a_difference_in_points():
    rows = _years(12)
    data = ecd.build("all_ratings", "2Y", {"2Y": rows})
    one_year = data["changes"]["1y"]
    assert one_year["change"] == round(rows[-1][1] - one_year["from_value"], 4)
    assert data["extremes"]["min"]["value"] < 0


def test_the_view_is_weekly_and_holes_are_named():
    rows = _years(3)
    rows = rows[:100] + rows[160:]  # un trou de deux mois et demi
    data = ecd.build("aaa", "5Y", {"5Y": rows})
    assert data["sampling"] == "weekly_last"
    assert len(data["points"]) < len(rows) / 4
    assert len(data["gaps"]) == 1 and data["gaps"][0]["days"] > 31


def test_a_spread_is_recomputed_on_common_sessions_only():
    long = _sessions([1.0, 1.1, 1.2, 1.3])
    short = [r for i, r in enumerate(_sessions([1.5, 1.5, 1.0, 1.0])) if i != 2]
    data = ecd.build("aaa", "10Y_2Y", {"10Y": long, "2Y": short})
    # La séance sans 2 ans n'est pas servie : jamais une valeur d'un autre jour.
    assert data["values"] == 3
    assert data["extremes"]["min"] == {"date": "2004-09-06", "value": -0.5}
    assert data["last_date"] == "2004-09-09" and data["last_value"] == 0.3
    assert data["unit"] == "percentage_points" == data["change_unit"]
    assert data["kind"] == "spread" and data["spread_of"] == ["10Y", "2Y"]
    assert data["years"] is None
    assert len(data["series_keys"]) == 2


def test_the_episodes_are_those_of_the_phase_0_probe_and_date_no_recession():
    values = ([0.2] * 5 + [-0.1] * 25 + [0.3] * 15 + [-0.4] * 22 + [0.1] * 40
              + [-0.2] * 3 + [0.5] * 40 + [-0.1] * 30)
    long = _sessions(values)
    short = _sessions([0.0] * len(values))
    rows = probe.spread_rows(long, short)
    expected = [e for e in probe.episodes_below_zero(rows, probe.MERGE_GAP) if e[2] >= 20]
    block = ecd.build("all_ratings", "10Y_3M", {"10Y": long, "3M": short})["episodes_below_zero"]
    assert [[e["start"], e["end"], e["sessions_below_zero"]] for e in block["episodes"]] == expected
    assert block["runs_count"] == len(probe.episodes_below_zero(rows, 0)) == 4
    assert block["merged_count"] == 3
    # Les deux premières suites, séparées de 15 séances, n'en font qu'une.
    assert block["episodes"][0]["sessions_below_zero"] == 47
    assert block["episodes"][-1]["ongoing"] is True
    # C4 : aucune récession datée, et aucun champ qui en suggérerait une.
    assert block["recessions_dated"] is False
    assert all(set(e) == {"start", "end", "sessions_below_zero", "ongoing"} for e in block["episodes"])
    assert "NBER" in block["note"]


def test_a_missing_bound_serves_no_spread():
    assert ecd.build("aaa", "10Y_2Y", {"10Y": _sessions([1.0])}) is None
    assert ecd.build("aaa", "3M", {}) is None


# --- la route -------------------------------------------------------------------


class MemoryCache(FakeCache):
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value
        self.ttls[key] = ttl


class FakeEcb:
    """Sert des séries synthétiques par clé SDMX, et COMPTE ses appels."""

    def __init__(self, fail: set[str] | None = None) -> None:
        self.calls: list[tuple[str, date, date]] = []
        self.fail = fail or set()

    async def get_curve_series_history(self, full_key: str, start: date, end: date):
        self.calls.append((full_key, start, end))
        tenor = full_key.rsplit(".SR_", 1)[1]
        if tenor in self.fail:
            raise TimeoutError("BCE muette")
        return _years(21, level={"10Y": 2.5, "2Y": 2.0, "3M": 1.5}.get(tenor, 2.0))


def make_app(ecb: Any = None, cache: Any = None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = cache or MemoryCache()
    app.state.ecb = ecb
    return TestClient(app)


def path(variant: str, key: str) -> str:
    return f"/api/v1/macro/eu/curve/{variant}/{key}/detail"


def test_an_unknown_key_or_variant_is_refused_before_any_call():
    ecb = FakeEcb()
    client = make_app(ecb)
    for v, k in (("aaa", "1M"), ("aa", "10Y"), ("all_ratings", "SPREAD_10Y_2Y")):
        r = client.get(path(v, k))
        assert r.status_code == 422
        assert r.json()["detail"]["error"] == "unknown_series"
    assert ecb.calls == []


def test_without_the_ecb_client_nothing_is_called():
    body = make_app(None).get(path("aaa", "10Y")).json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "ecb_unavailable"}


def test_a_tenor_reads_its_whole_history_from_the_first_session():
    ecb = FakeEcb()
    body = make_app(ecb).get(path("AAA", "10y")).json()
    assert body["source"] == "ecb" and body["cached"] is False
    assert body["data"]["key"] == "10Y" and body["data"]["variant"] == "aaa"
    assert len(ecb.calls) == 1
    key, start, _ = ecb.calls[0]
    assert key == "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"
    assert start == date(2004, 9, 6) == ecd.FIRST_SESSION


def test_a_spread_reads_its_two_bounds_and_the_payload_is_cached():
    ecb, cache = FakeEcb(), MemoryCache()
    client = make_app(ecb, cache)
    first = client.get(path("all_ratings", "10Y_3M")).json()
    assert {k.rsplit(".", 1)[1] for k, _, _ in ecb.calls} == {"SR_10Y", "SR_3M"}
    assert all(".G_N_C." in k for k, _, _ in ecb.calls)
    assert first["data"]["episodes_below_zero"] is not None
    second = client.get(path("all_ratings", "10Y_3M")).json()
    assert second["cached"] is True and len(ecb.calls) == 2
    assert list(cache.ttls.values()) == [CACHE_TTL["macro"]]


def test_a_mute_bound_is_source_none_and_never_cached():
    cache = MemoryCache()
    body = make_app(FakeEcb(fail={"2Y"}), cache).get(path("aaa", "10Y_2Y")).json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "source_unavailable"}
    assert cache.store == {}


def test_the_heaviest_view_stays_under_the_phase_0_ceiling():
    """C5 : 39 443 octets mesurés (AAA 3 mois), plafond 102 400 ; ici 21 ans."""
    body = make_app(FakeEcb()).get(path("aaa", "3M")).json()
    size = len(json.dumps(body, separators=(",", ":"), ensure_ascii=False))
    assert size < 102_400


# --- l'outil MCP ----------------------------------------------------------------


def test_the_mcp_tool_relays_the_route_and_says_points_and_no_verdict(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    calls: list[str] = []

    async def fake_relay(route, params=None, **_kw):
        calls.append(route)
        return {"source": "ecb", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    tool = {t.name: t for t in asyncio.run(server.list_tools())}["macro_eu_curve_detail"]
    text = tool.description
    assert "points" in text and "VERDICT" in text and "Svensson" in text and "NBER" in text
    asyncio.run(server.call_tool("macro_eu_curve_detail", {"variant": "aaa", "key": "10Y_2Y"}))
    assert calls == [path("aaa", "10Y_2Y")]


def test_the_rank_and_episode_rules_are_those_of_the_level_template():
    assert ecd.RANK_RULE == mld.RANK_RULE_FULL
    assert mld.MERGE_GAP_SESSIONS == probe.MERGE_GAP == 20

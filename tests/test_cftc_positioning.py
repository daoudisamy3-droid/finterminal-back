"""Positionnement CFTC (COT) : client Socrata, logique pure, route.

Hors réseau : lignes RÉELLES des rapports Disaggregated et TFF, figées le
2026-09-17 par `python -m scripts.extract_macro_extended_fixtures` (dernier
rapport : mardi 2026-09-08, publié le vendredi 2026-09-11).
"""

from __future__ import annotations

import asyncio
import gzip
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import cot_positioning as cot
from app.services.cftc import CFTC_LIMITER, COT_CACHE_VERSION, CftcClient
from app.services.fred import FRED_LIMITER
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "macro_extended" / "cftc_rows.json.gz"
with gzip.open(FIXTURE_PATH, "rt", encoding="utf-8") as fh:
    FIXTURE = json.load(fh)
TODAY = date.fromisoformat(FIXTURE["today"])
LAST_MODIFIED = FIXTURE["reports"][cot.REPORT_TFF]["last_modified"]
BY_DATASET = {cot.DATASETS[r]: payload for r, payload in FIXTURE["reports"].items()}


def run(coro):
    return asyncio.run(coro)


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


class SocrataReplay:
    def __init__(self, down: set[str] | None = None, status: int = 503) -> None:
        self.requests: list[httpx.Request] = []
        self.down = down or set()
        self.status = status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        dataset = request.url.path.rsplit("/", 1)[-1].removesuffix(".json")
        if dataset in self.down:
            return httpx.Response(self.status, json={"error": True})
        payload = BY_DATASET[dataset]
        where = request.url.params["$where"]
        rows = [r for r in payload["rows"] if f"'{r['cftc_contract_market_code']}'" in where]
        return httpx.Response(
            200,
            json=rows,
            headers={"x-soda2-truth-last-modified": payload["last_modified"]},
        )


def make_client(replay, cache=None, token: str | None = None) -> CftcClient:
    client = CftcClient(
        cache=cache or FakeCache(),
        app_token=token,
        limiter=RateLimiter(10_000, capacity=10_000),
    )
    attach_mock(client, replay)
    if token:
        client.client.headers["X-App-Token"] = token
    return client


def contract(key: str) -> cot.Contract:
    return next(c for c in cot.CONTRACTS if c.key == key)


def rows_for(key: str) -> list[dict]:
    c = contract(key)
    return [
        r for r in FIXTURE["reports"][c.report]["rows"]
        if r["cftc_contract_market_code"] == c.code
    ]


# --- Contrats et rapports -----------------------------------------------------


def test_the_contract_list_is_explicit_and_measured():
    assert cot.CONTRACT_KEYS == (
        "ES", "NQ", "ZN", "6E", "CL", "NG", "GC", "SI", "HG",
        "ZW", "KE", "ZC", "ZS", "SB", "KC", "CC", "CT", "LE", "GF", "PL", "PA",
    )
    codes = {c.key: c.code for c in cot.CONTRACTS}
    assert codes == {
        "ES": "13874A", "NQ": "209742", "ZN": "043602", "6E": "099741",
        "CL": "067651", "NG": "023651", "GC": "088691", "SI": "084691",
        "HG": "085692",
        # R161 : relus dans le jeu `72hh-3qpy` (docs/phase0/p22-cftc.json)
        "ZW": "001602", "KE": "001612", "ZC": "002602", "ZS": "005602",
        "SB": "080732", "KC": "083731", "CC": "073732", "CT": "033661",
        "LE": "057642", "GF": "061641", "PL": "076651", "PA": "075651",
    }


def test_commodities_use_disaggregated_and_financials_use_tff():
    for c in cot.CONTRACTS:
        expected = cot.REPORT_DISAGGREGATED if c.key not in {"ES", "NQ", "ZN", "6E"} else cot.REPORT_TFF
        assert c.report == expected, c.key
    assert cot.REPORT_FIELDS[cot.REPORT_DISAGGREGATED]["category"] == "managed_money"
    assert cot.REPORT_FIELDS[cot.REPORT_TFF]["category"] == "leveraged_funds"


def test_every_contract_has_three_years_of_real_reports_in_the_fixture():
    for c in cot.CONTRACTS:
        rows = rows_for(c.key)
        assert len(rows) >= cot.PERCENTILE_MIN_REPORTS, c.key
        assert max(r["report_date_as_yyyy_mm_dd"] for r in rows).startswith("2026-09-08")


def test_select_asks_only_for_the_fields_read():
    fields = cot.select_fields(cot.REPORT_TFF).split(",")
    assert "lev_money_positions_long" in fields and "asset_mgr_positions_short" in fields
    assert "leveraged_funds" not in fields
    assert len(fields) == len(cot.BASE_FIELDS) + 4


# --- Logique pure ----------------------------------------------------------------


def test_positioning_matches_the_measured_values():
    es = cot.build_contract_positioning(contract("ES"), rows_for("ES"), TODAY)
    assert es["status"] == "ok"
    assert es["report_date"] == "2026-09-08"
    assert es["typical_release_date"] == "2026-09-11"
    assert es["data_age_days"] == 9
    assert (es["long"], es["short"], es["net"]) == (155517, 496621, -341104)
    assert es["secondary"] == {
        "category": "asset_managers", "long": 1153305, "short": 240944, "net": 912361,
    }
    assert es["open_interest"] == 2071836
    assert es["net_pct_open_interest"] == pytest.approx(-16.46, abs=0.01)
    assert es["percentile_3y"] == 49.0
    assert es["window_3y"]["reports"] == 157

    hg = cot.build_contract_positioning(contract("HG"), rows_for("HG"), TODAY)
    assert hg["net"] == 82154
    assert hg["percentile_3y"] == 100.0  # plus haut de ses 3 ans, mesuré
    assert hg["window_3y"]["net_max"] == 82154
    assert "secondary" not in hg


def test_the_weekly_change_agrees_with_the_cftc_change_fields():
    """Mesuré : 170 couples consécutifs sur 170 concordent, par contrat."""
    c = contract("CL")
    rows = rows_for("CL")
    cl = cot.build_contract_positioning(c, rows, TODAY)
    last = max(rows, key=lambda r: r["report_date_as_yyyy_mm_dd"])
    prev = sorted(rows, key=lambda r: r["report_date_as_yyyy_mm_dd"])[-2]
    net = lambda r: int(r["m_money_positions_long_all"]) - int(r["m_money_positions_short_all"])
    assert cl["net_change_1w"] == net(last) - net(prev) == 13660 - (-3790)


def test_a_monday_report_is_still_consecutive():
    """La CFTC date certains rapports du lundi (2025-11-10) : 6 ou 8 jours."""
    c = contract("GC")
    rows = [r for r in rows_for("GC") if r["report_date_as_yyyy_mm_dd"] <= "2025-11-10T00:00:00.000"]
    gc = cot.build_contract_positioning(c, rows, date(2025, 11, 12))
    assert gc["report_date"] == "2025-11-10"
    assert gc["net_change_1w"] == 3542


def test_a_missing_previous_report_nulls_the_change_with_a_reason():
    c = contract("SI")
    rows = sorted(rows_for("SI"), key=lambda r: r["report_date_as_yyyy_mm_dd"])
    del rows[-2]
    si = cot.build_contract_positioning(c, rows, TODAY)
    assert si["net_change_1w"] is None
    assert si["net_change_unavailable_reason"] == "previous_report_missing"


def test_a_short_history_nulls_the_percentile_with_a_reason():
    c = contract("NG")
    rows = sorted(rows_for("NG"), key=lambda r: r["report_date_as_yyyy_mm_dd"])[-100:]
    ng = cot.build_contract_positioning(c, rows, TODAY)
    assert ng["percentile_3y"] is None
    assert ng["percentile_unavailable_reason"] == "insufficient_history"
    assert ng["net"] is not None


def test_no_rows_is_an_explicit_unavailable():
    out = cot.build_contract_positioning(contract("ZN"), [], TODAY)
    assert out["status"] == "unavailable"
    assert out["unavailable_reason"] == "no_report_rows"


def test_percentile_rank_bounds():
    assert cot.percentile_rank([1, 2, 3, 4], 4) == 100.0
    assert cot.percentile_rank([1, 2, 3, 4], 1) == 25.0
    assert cot.percentile_rank([5, 5, 5], 5) == 100.0
    with pytest.raises(ValueError):
        cot.percentile_rank([], 1)


def test_no_verdict_is_ever_served():
    es = cot.build_contract_positioning(contract("ES"), rows_for("ES"), TODAY)
    text = json.dumps(es).upper()
    for word in ("EXTREME", "BULLISH", "BEARISH", "SIGNAL", "CROWDED"):
        assert word not in text


# --- Client -----------------------------------------------------------------------


def test_a_full_positioning_costs_two_requests_then_none():
    cache = MemoryCache()
    replay = SocrataReplay()
    client = make_client(replay, cache=cache)
    data = run(client.get_positioning(today=TODAY))
    assert len(replay.requests) == 2
    assert [c["key"] for c in data["contracts"]] == list(cot.CONTRACT_KEYS)
    assert all(c["status"] == "ok" for c in data["contracts"])
    assert data["reports"][cot.REPORT_TFF]["dataset_last_modified"] == LAST_MODIFIED
    run(client.get_positioning(today=TODAY))
    assert len(replay.requests) == 2
    assert set(cache.ttls.values()) == {CACHE_TTL["cftc_cot"]}
    assert all(f":{COT_CACHE_VERSION.upper()}:" in k for k in cache.store)


def test_the_request_filters_codes_and_dates_server_side():
    replay = SocrataReplay()
    run(make_client(replay).get_positioning(["GC", "HG"], today=TODAY))
    assert len(replay.requests) == 1
    q = replay.requests[0].url.params
    assert replay.requests[0].url.path.endswith("/72hh-3qpy.json")
    assert "cftc_contract_market_code in('085692','088691')" in q["$where"]
    start = TODAY - timedelta(days=3 * 365 + 60)
    assert f"report_date_as_yyyy_mm_dd >= '{start.isoformat()}T00:00:00'" in q["$where"]
    assert q["$order"] == "report_date_as_yyyy_mm_dd DESC"


def test_the_app_token_is_sent_only_when_configured():
    replay = SocrataReplay()
    run(make_client(replay).get_positioning(["GC"], today=TODAY))
    assert "x-app-token" not in replay.requests[0].headers

    real = CftcClient(cache=FakeCache(), app_token="tok123")
    assert real.client.headers["X-App-Token"] == "tok123"
    assert real.authenticated is True
    anonymous = CftcClient(cache=FakeCache(), app_token=None)
    assert "X-App-Token" not in anonymous.client.headers
    assert anonymous.authenticated is False
    run(real.close())
    run(anonymous.close())


def test_one_report_down_only_degrades_its_contracts():
    replay = SocrataReplay(down={"gpe5-46if"})
    data = run(make_client(replay).get_positioning(today=TODAY))
    status = {c["key"]: c["status"] for c in data["contracts"]}
    assert status["ES"] == "unavailable" and status["CL"] == "ok"
    es = next(c for c in data["contracts"] if c["key"] == "ES")
    assert es["unavailable_reason"] == "report_unreachable"
    assert data["reports"][cot.REPORT_TFF]["available"] is False


def test_both_reports_down_is_a_none_never_an_exception():
    replay = SocrataReplay(down={"gpe5-46if", "72hh-3qpy"}, status=400)
    assert run(make_client(replay).get_positioning(today=TODAY)) is None


def test_a_timeout_is_a_none_never_an_exception():
    def timeout(request):
        raise httpx.ReadTimeout("lent", request=request)

    client = make_client(timeout)
    assert run(client.get_positioning(today=TODAY)) is None


def test_a_non_list_body_is_a_none():
    def odd(request):
        return httpx.Response(200, json={"rows": []})

    assert run(make_client(odd).get_positioning(["CL"], today=TODAY)) is None


def test_the_cftc_budget_is_its_own():
    assert CFTC_LIMITER is not FRED_LIMITER
    from app.services.edgar import SEC_LIMITER
    from app.services.finra import FINRA_LIMITER

    assert CFTC_LIMITER is not SEC_LIMITER and CFTC_LIMITER is not FINRA_LIMITER


# --- Route ------------------------------------------------------------------------


def make_app(client: CftcClient | None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = FakeCache()
    app.state.fred = None
    app.state.cftc = client
    return TestClient(app)


def test_the_route_serves_the_positioning(monkeypatch):
    replay = SocrataReplay()
    client = make_client(replay)
    tc = make_app(client)
    body = tc.get("/api/v1/macro/cftc/positioning?contracts=cl,GC").json()
    assert body["source"] == "cftc"
    assert [c["key"] for c in body["data"]["contracts"]] == ["CL", "GC"]
    assert len(body["data"]["reports"]) == 1


def test_the_route_validates_contracts_before_any_call():
    replay = SocrataReplay()
    tc = make_app(make_client(replay))
    assert tc.get("/api/v1/macro/cftc/positioning?contracts=CL,BTC").status_code == 422
    assert replay.requests == []


def test_the_route_degrades_to_source_none():
    down = SocrataReplay(down={"gpe5-46if", "72hh-3qpy"})
    body = make_app(make_client(down)).get("/api/v1/macro/cftc/positioning").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "cftc_unreachable"}
    body = make_app(None).get("/api/v1/macro/cftc/positioning").json()
    assert body["source"] == "none"


def test_the_whole_payload_is_small():
    body = make_app(make_client(SocrataReplay())).get("/api/v1/macro/cftc/positioning").content
    assert len(body) < 20_000

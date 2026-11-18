"""Simulateur d'objectif (R64-1) : module pur, route, outil MCP.

Les 27 exemples d'Exceljet viennent du gel de R64-0
(`docs/phase0/simulateur-objectif.json`). Le PMT se juge contre le PMT EXACT en
rationnels, jamais par réinjection : la réinjection multiplie l'erreur du
dernier bit par ~2,4e8 sur 1 200 mois à 15 % et rougit une formule juste
(R64-0 §4, C2).
"""

from __future__ import annotations

import asyncio
import json
import math
from fractions import Fraction
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.goal import router
from app.services import goal_simulator as gs

GEL = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "simulateur-objectif.json").read_text(encoding="utf-8")
)


def _rate(expr: str) -> float:
    if "/" in expr:
        a, b = expr.split("/")
        return float(a) / float(b)
    return float(expr)


def _simulate_balance(r: float, n: int, contribution: float, present: float, t: int) -> list[float]:
    """Solde mois par mois, sans aucune formule fermée."""
    b, out = present, [present]
    for _ in range(n):
        b = (b + contribution) * (1 + r) if t else b * (1 + r) + contribution
        out.append(b)
    return out


def _exact_contribution(r: float, n: int, present: float, target: float, t: int) -> Fraction:
    rr, p0 = Fraction(r), Fraction(present)

    def end(c: Fraction) -> Fraction:
        b = p0
        for _ in range(n):
            b = (b + c) * (1 + rr) if t else b * (1 + rr) + c
        return b

    b0, b1 = end(Fraction(0)), end(Fraction(1))
    return (Fraction(target) - b0) / (b1 - b0)


# --- Les 27 exemples d'Exceljet ---------------------------------------------------


@pytest.mark.parametrize("ex", [e for e in GEL["exceljet"]["examples"] if e["fn"] in ("pmt", "fv", "nper", "nper_years")], ids=lambda e: e["id"])
def test_the_exceljet_examples_hold_with_the_expm1_writing(ex):
    r = _rate(ex["rate"])
    fn = ex["fn"]
    if fn == "pmt":
        got = gs._pmt(r, ex["nper"], ex["pv"], ex["fv"], ex["type"])
    elif fn == "fv":
        got = gs._fv(r, ex["nper"], ex["pmt"], ex["pv"], ex["type"])
    else:
        got = gs._nper(r, ex["pmt"], ex["pv"], ex["fv"], ex["type"])
        if got is not None and fn == "nper_years":
            got /= 12
    if ex["expected"] == "#NUM!":
        assert got is None
    else:
        assert got is not None and abs(got - ex["expected"]) <= ex["tol"]


# --- Les formules contre des contrôles indépendants -------------------------------


@pytest.mark.parametrize("annual", [-5.0, 0.0, 3.0, 7.0, 15.0])
@pytest.mark.parametrize("months", [1, 12, 120, 480, 1200])
@pytest.mark.parametrize("timing", ["end", "begin"])
def test_future_value_matches_the_month_by_month_balance(annual, months, timing):
    out = gs.simulate("fv", annual, present_value=1000.0, monthly_contribution=50.0, months=months, timing=timing)
    r = gs.monthly_rate(annual, "effective")
    expected = _simulate_balance(r, months, 50.0, 1000.0, gs.TIMINGS[timing])[-1]
    got = out["result"]["future_value_eur"]
    assert abs(got - expected) <= 1e-6 * max(1.0, abs(expected))
    assert out["result"]["total_paid_in_eur"] == 1000.0 + 50.0 * months


@pytest.mark.parametrize("annual", [-5.0, 0.0, 3.0, 7.0, 15.0])
@pytest.mark.parametrize("months", [1, 12, 120, 1200])
@pytest.mark.parametrize("timing", ["end", "begin"])
@pytest.mark.parametrize("present,target", [(0.0, 10000.0), (1000.0, 1_000_000.0), (50000.0, 10000.0)])
def test_contribution_matches_the_exact_rational_value_not_a_reinjection(annual, months, timing, present, target):
    out = gs.simulate("pmt", annual, present_value=present, target_value=target, months=months, timing=timing)
    r = gs.monthly_rate(annual, "effective")
    exact = float(_exact_contribution(r, months, present, target, gs.TIMINGS[timing]))
    got = out["result"]["monthly_contribution_eur"]
    assert abs(got - exact) <= 1e-9 * max(1.0, abs(exact))
    assert out["result"]["start_alone_reaches_target"] is (got < 0)


@pytest.mark.parametrize("annual", [-5.0, 0.0, 0.1, 3.0, 7.0, 15.0])
@pytest.mark.parametrize("timing", ["end", "begin"])
@pytest.mark.parametrize("present,contrib,target", [(0.0, 50.0, 10000.0), (1000.0, 500.0, 1_000_000.0), (1000.0, 500.0, 10000.0)])
def test_duration_is_reached_at_the_ceiling_and_not_before(annual, timing, present, contrib, target):
    out = gs.simulate("nper", annual, present_value=present, monthly_contribution=contrib, target_value=target, timing=timing)
    res = out["result"]
    r = gs.monthly_rate(annual, "effective")
    balances = _simulate_balance(r, gs.MAX_MONTHS, contrib, present, gs.TIMINGS[timing])
    first = next((k for k, b in enumerate(balances) if b >= target * (1 - 1e-9)), None)
    if res["months_whole"] is None:
        assert res["unavailable_reason"] in (gs.REASON_UNREACHABLE, gs.REASON_BEYOND)
        assert first is None
    else:
        assert first == res["months_whole"]
        assert res["months_exact"] <= res["months_whole"]


def test_the_ceiling_never_rounds_down_a_short_goal():
    # Exceljet : arrondir au plus proche laisse l'objectif court.
    out = gs.simulate("nper", 0.0, present_value=0.0, monthly_contribution=300.0, target_value=1000.0)
    assert out["result"]["months_exact"] == pytest.approx(10 / 3)
    assert out["result"]["months_whole"] == 4


# --- Les refus nommés, jamais un nombre fabriqué ----------------------------------


def test_start_above_target_is_named_before_the_formula_even_under_a_negative_rate():
    # Premier passage de la Phase 0 : la raison sortait inversée sous taux négatif.
    for rate in (-5.0, 0.0, 7.0):
        res = gs.simulate("nper", rate, present_value=50000.0, monthly_contribution=100.0, target_value=10000.0)["result"]
        assert res["months_whole"] is None and res["unavailable_reason"] == gs.REASON_ALREADY


def test_unreachable_goals_are_named():
    res = gs.simulate("nper", -5.0, present_value=0.0, monthly_contribution=10.0, target_value=1_000_000.0)["result"]
    assert res["unavailable_reason"] == gs.REASON_UNREACHABLE
    res = gs.simulate("nper", 0.0, present_value=0.0, monthly_contribution=0.0, target_value=100.0)["result"]
    assert res["unavailable_reason"] == gs.REASON_UNREACHABLE


def test_a_duration_beyond_the_horizon_is_named_not_served():
    res = gs.simulate("nper", 0.0, present_value=0.0, monthly_contribution=1.0, target_value=5000.0)["result"]
    assert res["months_whole"] is None and res["unavailable_reason"] == gs.REASON_BEYOND


def test_the_duration_is_never_negative_and_everything_served_is_finite():
    for annual in (-50.0, -5.0, 0.0, 0.001, 7.0, 100.0):
        for present in (0.0, 500.0, 20000.0):
            for contrib in (0.0, 25.0):
                res = gs.simulate("nper", annual, present_value=present, monthly_contribution=contrib, target_value=10000.0)["result"]
                if res["months_whole"] is not None:
                    assert res["months_whole"] >= 1 and math.isfinite(res["months_exact"]) and res["months_exact"] > 0
                else:
                    assert res["unavailable_reason"]


def test_a_negative_contribution_keeps_its_sign_and_is_named():
    res = gs.simulate("pmt", 7.0, present_value=50000.0, target_value=10000.0, months=12)["result"]
    assert res["monthly_contribution_eur"] < 0 and res["start_alone_reaches_target"] is True


def test_a_zero_rate_takes_the_linear_branch_exactly():
    out = gs.simulate("fv", 0.0, present_value=1000.0, monthly_contribution=100.0, months=24)
    assert out["result"]["future_value_eur"] == 3400.0 and out["result"]["growth_eur"] == 0.0
    assert gs.simulate("pmt", 0.0, present_value=1000.0, target_value=3400.0, months=24)["result"]["monthly_contribution_eur"] == 100.0


def test_near_zero_rates_do_not_lose_the_contributions():
    # C3 : l'écriture naïve d'Excel perd 92 % de la valeur à 1e-16 par période.
    tiny = gs.simulate("fv", 1e-13, present_value=50000.0, monthly_contribution=500.0, months=1200)["result"]["future_value_eur"]
    assert tiny == pytest.approx(50000.0 + 500.0 * 1200, rel=1e-9)


# --- La convention de taux et son témoin ------------------------------------------


def test_the_effective_rate_is_converted_and_exceljet_is_served_as_a_witness():
    out = gs.simulate("fv", 10.0, present_value=327.92, monthly_contribution=150.0, months=360)
    eff, wit = out["result"], out["witness"]
    assert eff["monthly_rate_pct"] == pytest.approx(((1.10) ** (1 / 12) - 1) * 100)
    assert wit["monthly_rate_pct"] == pytest.approx(10 / 12)
    # R64-0 C4 : +9,66 % à 10 % sur 30 ans, sur ce cas réel.
    assert wit["gap_pct"] == pytest.approx(9.66, abs=0.01)
    assert wit["gap_eur"] == pytest.approx(wit["future_value_eur"] - eff["future_value_eur"])


def test_the_witness_gap_for_a_duration_is_in_months():
    out = gs.simulate("nper", 7.0, present_value=0.0, monthly_contribution=500.0, target_value=100000.0)
    assert out["witness"]["gap_months"] == out["witness"]["months_whole"] - out["result"]["months_whole"]
    assert out["witness"]["gap_months"] <= 0  # taux/12 promet plus : il arrive plus tôt


def test_the_payload_states_what_it_leaves_out():
    out = gs.simulate("fv", 7.0, monthly_contribution=100.0, months=12)
    assert out["not_included"] == ["impôt", "frais", "inflation"] and out["shape_version"] == 1
    assert set(out["conventions"]) == {"effective", "exceljet"}


# --- Les entrées -------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs,fragment",
    [
        (dict(solve="fv", annual_rate_pct=7.0, months=12), "monthly_contribution"),
        (dict(solve="pmt", annual_rate_pct=7.0, months=12), "target_value"),
        (dict(solve="nper", annual_rate_pct=7.0, monthly_contribution=10.0), "target_value"),
        (dict(solve="fv", annual_rate_pct=-99.0, monthly_contribution=1.0, months=12), "annual_rate_pct"),
        (dict(solve="fv", annual_rate_pct=100.5, monthly_contribution=1.0, months=12), "annual_rate_pct"),
        (dict(solve="fv", annual_rate_pct=float("nan"), monthly_contribution=1.0, months=12), "fini"),
        (dict(solve="fv", annual_rate_pct=7.0, monthly_contribution=1.0, months=1201), "months"),
        (dict(solve="fv", annual_rate_pct=7.0, monthly_contribution=1.0, months=0), "months"),
        (dict(solve="x", annual_rate_pct=7.0), "solve"),
        (dict(solve="fv", annual_rate_pct=7.0, monthly_contribution=1.0, months=12, timing="middle"), "timing"),
    ],
)
def test_bad_inputs_raise_naming_the_parameter(kwargs, fragment):
    with pytest.raises(ValueError, match=fragment):
        gs.simulate(**kwargs)


# --- Route et outil MCP -------------------------------------------------------------


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_the_route_serves_the_three_resolutions():
    tc = _client()
    fv = tc.get("/api/v1/goal/simulate", params={"solve": "fv", "annual_rate_pct": 7, "monthly_contribution": 150, "months": 240, "present_value": 327.92}).json()
    assert fv["source"] == "computed" and fv["data"]["result"]["future_value_eur"] > 150 * 240
    pm = tc.get("/api/v1/goal/simulate", params={"solve": "pmt", "annual_rate_pct": 7, "target_value": 100000, "months": 240}).json()
    assert pm["data"]["result"]["monthly_contribution_eur"] > 0
    nper = tc.get("/api/v1/goal/simulate", params={"solve": "nper", "annual_rate_pct": 7, "monthly_contribution": 200, "target_value": 100000}).json()
    assert nper["data"]["result"]["months_whole"] >= 1


def test_the_route_refuses_without_a_rate_and_never_proposes_one():
    tc = _client()
    r = tc.get("/api/v1/goal/simulate", params={"solve": "fv", "monthly_contribution": 100, "months": 12})
    assert r.status_code == 422


def test_the_route_turns_a_missing_parameter_into_a_422_that_names_it():
    r = _client().get("/api/v1/goal/simulate", params={"solve": "pmt", "annual_rate_pct": 7, "months": 12})
    assert r.status_code == 422 and "target_value" in r.json()["detail"]
    assert _client().get("/api/v1/goal/simulate", params={"solve": "fv", "annual_rate_pct": 7, "monthly_contribution": 1, "months": 1201}).status_code == 422


def test_the_mcp_tool_relays_only_the_parameters_given(monkeypatch):
    import app.mcp_tools_data as tools_mod
    from app.mcp_server import build_server

    seen: dict = {}

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        seen.update(path=path, params=params)
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(tools_mod, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("goal_simulator", {"solve": "pmt", "annual_rate_pct": 7, "target_value": 1000, "months": 12}))
    assert seen["path"] == "/api/v1/goal/simulate"
    assert seen["params"] == {"solve": "pmt", "annual_rate_pct": 7, "present_value": 0.0, "timing": "end", "months": 12, "target_value": 1000}
    assert "monthly_contribution" not in seen["params"]


def test_the_mcp_tool_is_a_read():
    from app.mcp_server import build_server

    names = {t.name for t in asyncio.run(build_server().list_tools())}
    assert "goal_simulator" in names

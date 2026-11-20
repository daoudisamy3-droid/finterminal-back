"""Projection des versements (R50-1) : module pur.

Les nombres de référence sont ceux de la Phase 0 R50-0
(`docs/phase0/projection-versements.json`), rejoués sur les mêmes clôtures
figées, la même fenêtre et la même graine : le module doit les retrouver au
centime, sinon il ne calcule pas ce qui a été mesuré.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.services import dca_projection as dp
from app.services import goal_simulator as gs
from scripts import measure_projection_versements as m

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RESULT = json.loads((PHASE0 / "projection-versements.json").read_text(encoding="utf-8"))
FROZEN = json.loads((PHASE0 / "projection-versements-brut.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def series() -> dict[date, float]:
    dates, r = m.portfolio_returns(FROZEN, m.WEIGHTS, *m.WINDOW)
    return {date.fromisoformat(d): float(x) for d, x in zip(dates, r)}


def _project(series, rate, **kw):
    args = {"present_value": 319.0, "monthly_contribution": 150.0, "months": 36} | kw
    return dp.project(series, rate, **args)


def _band(block: dict) -> dict:
    return {k: round(block[k], 2) for k in ("p10_eur", "p50_eur", "p90_eur", "below_paid_in_pct")}


@pytest.mark.parametrize("law", RESULT["laws"], ids=lambda law: f"{law['rate_pct']}%")
def test_phase0_replay_and_witness_reproduced(series, law):
    out = _project(series, law["rate_pct"])
    assert out["unavailable_reason"] is None
    assert _band(out["replay"]) == {k: law["replay"][k] for k in _band(out["replay"])}
    witness = out["witness_normal"]
    assert _band(witness) == {k: law["normal"][k] for k in _band(witness)}
    assert round(out["goal_simulator_fv_eur"], 2) == law["goal_simulator_fv_eur"]
    # L'écart du témoin se lit contre la fourchette servie (Phase 0, en sens inverse).
    assert witness["p10_gap_pct"] == pytest.approx((law["normal"]["p10_eur"] / law["replay"]["p10_eur"] - 1) * 100, abs=1e-2)
    assert witness["below_paid_in_gap_pt"] == pytest.approx(law["normal"]["below_paid_in_pct"] - law["replay"]["below_paid_in_pct"], abs=1e-2)


def test_window_and_sigma_match_phase0(series):
    out = _project(series, 7.0)
    w = out["window"]
    assert (w["first_session"], w["last_session"], w["sessions"]) == ("2024-12-13", "2026-11-18", 474)
    assert w["blocks"] == 474 - dp.BLOCK_SESSIONS + 1
    assert round(out["witness_normal"]["sigma_annualized_pct"], 2) == round(RESULT["c0"]["sigma_pct"], 2)


def test_sensitivity_reproduces_s1_and_s3(series):
    sens = _project(series, 7.0)["sensitivity"]
    s1, s3 = RESULT["s1"], RESULT["s3"]
    assert sens["rolling_sessions"] == 126 and sens["windows"] == s1["windows"]
    for key, served in (("sigma_min", "min"), ("sigma_max", "max")):
        row = sens[key]
        assert round(row["sigma_annualized_pct"], 2) == s1[f"{served}_pct"]
        assert row["window_last_session"] == s1[f"{served}_ends"]
        assert _band(row) == {k: s3[key][k] for k in _band(row)}
    # 126 séances, bornes comprises.
    first = date.fromisoformat(sens["sigma_min"]["window_first_session"])
    last = date.fromisoformat(sens["sigma_min"]["window_last_session"])
    assert sum(first <= d <= last for d in series) == 126


def test_past_return_never_enters():
    """Une série qui monte de 1 % par séance, sans dispersion : tous les chemins
    retombent sur le chiffre du simulateur au taux SAISI, pas sur la tendance."""
    start = date(2024, 1, 1)
    flat = {start + timedelta(days=i): 0.01 for i in range(300)}
    out = dp.project(flat, 5.0, present_value=1000.0, monthly_contribution=100.0, months=24)
    fv = gs.simulate("fv", 5.0, present_value=1000.0, monthly_contribution=100.0, months=24)["result"]["future_value_eur"]
    for k in ("p10_eur", "p50_eur", "p90_eur"):
        assert out["replay"][k] == pytest.approx(fv, rel=1e-12)
    assert out["goal_simulator_fv_eur"] == pytest.approx(fv, rel=1e-12)


def test_same_seed_same_band_and_draws_independent_of_chunking(series):
    a = _project(series, 7.0, draws=25_000)
    b = _project(series, 7.0, draws=25_000)
    assert a["replay"] == b["replay"]
    assert a["draws"] == 25_000 and a["seed"] == dp.SEED


def test_insufficient_history_is_null_with_reason():
    start = date(2024, 1, 1)
    short = {start + timedelta(days=i): 0.001 * (-1) ** i for i in range(dp.MIN_SESSIONS - 1)}
    out = dp.project(short, 7.0, present_value=319.0, monthly_contribution=150.0, months=36)
    assert out["unavailable_reason"] == dp.REASON_INSUFFICIENT
    assert out["replay"] is None and out["witness_normal"] is None and out["sensitivity"] is None
    assert out["window"]["sessions"] == dp.MIN_SESSIONS - 1
    # Le chiffre du simulateur ne dépend pas de l'historique : il reste servi.
    assert out["goal_simulator_fv_eur"] == pytest.approx(gs.simulate(
        "fv", 7.0, present_value=319.0, monthly_contribution=150.0, months=36)["result"]["future_value_eur"])


def test_nothing_paid_in_has_no_probability(series):
    out = dp.project(series, 7.0, present_value=0.0, monthly_contribution=0.0, months=12, draws=1_000)
    assert out["paid_in_eur"] == 0.0
    assert out["replay"]["below_paid_in_pct"] is None
    assert out["witness_normal"]["below_paid_in_gap_pt"] is None


@pytest.mark.parametrize("kw, message", [
    ({"annual_rate_pct": -99.0}, "annual_rate_pct"),
    ({"annual_rate_pct": 100.5}, "annual_rate_pct"),
    ({"annual_rate_pct": float("nan")}, "annual_rate_pct"),
    ({"present_value": -1.0}, "present_value"),
    ({"monthly_contribution": -1.0}, "monthly_contribution"),
    ({"months": 0}, "months"),
    ({"months": dp.MAX_MONTHS + 1}, "months"),
    ({"draws": 999}, "draws"),
    ({"draws": dp.MAX_DRAWS + 1}, "draws"),
])
def test_bad_inputs_raise_naming_the_parameter(series, kw, message):
    args = {"annual_rate_pct": 7.0, "present_value": 319.0, "monthly_contribution": 150.0, "months": 36} | kw
    rate = args.pop("annual_rate_pct")
    with pytest.raises(ValueError, match=message):
        dp.project(series, rate, **args)


def test_labels_say_what_it_is_not(series):
    out = _project(series, 7.0, draws=1_000)
    assert out["law"] == "replay"
    assert "jamais une prévision" in out["hypothesis"]
    assert "composition du jour" in out["composition"]
    assert out["not_included"] == gs.NOT_INCLUDED

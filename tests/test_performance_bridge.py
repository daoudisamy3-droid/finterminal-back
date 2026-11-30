"""Lot 18-1 — le pont du TWR servi, rejoué sur le gel du lot 18-0.

Le gel (`docs/phase0/pont-performance-served.json` et `-series.json`) porte
les 23 flux et le TWR servi par le MCP le 2026-11-29 (31,0074 %), avec les
clôtures, le change yfinance et le fixing BCE qui le redonnent à 0 près. Les
nombres attendus sont ceux de `docs/phase0/pont-performance.md`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.services import performance_bridge as PB
from app.services.portfolio_history import build_history
from app.services.portfolio_service import PortfolioService

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
SPEC = json.loads((PHASE0 / "pont-performance-served.json").read_text(encoding="utf-8"))
FROZEN = json.loads((PHASE0 / "pont-performance-series.json").read_text(encoding="utf-8"))
CUTOFF = date.fromisoformat(SPEC["served"]["as_of"])
SERVED_TWR = SPEC["served"]["twr_cumulative_pct"]


def _dates(raw: dict[str, float]) -> dict[date, float]:
    return {date.fromisoformat(d): float(v) for d, v in raw.items()}


def _inputs() -> dict[str, Any]:
    orders = [t for t in SPEC["transactions"] if t["transaction_type"] in PB.ORDERS]
    return {
        "orders": orders,
        "closes": {t: _dates(s) for t, s in FROZEN["closes"].items()},
        "fx": _dates(FROZEN["fx_yfinance"]),
        "splits": {t: [(date.fromisoformat(d), f) for d, f in p] for t, p in FROZEN["splits"].items()},
        "currencies": {t["ticker"]: t["currency"].upper() for t in orders},
    }


def _curve(inp: dict[str, Any]) -> dict[date, float]:
    hist = build_history(
        inp["orders"], inp["closes"], inp["fx"], splits=inp["splits"],
        currencies=inp["currencies"], until=CUTOFF,
    )
    return {date.fromisoformat(p["date"]): p["value_eur"] for p in hist["points"]}


def _bridge(**overrides: Any) -> dict[str, Any]:
    inp = _inputs()
    kwargs: dict[str, Any] = dict(
        splits=inp["splits"], currencies=inp["currencies"], curve=_curve(inp),
        served_twr_pct=SERVED_TWR, ecb_rates=_dates(FROZEN["fx_ecb"]),
    )
    kwargs.update(overrides)
    txs = kwargs.pop("transactions", SPEC["transactions"])
    return PB.build_bridge(txs, inp["closes"], inp["fx"], **kwargs)


@pytest.fixture(scope="module")
def bridge() -> dict[str, Any]:
    return _bridge()


def test_the_bridge_closes_on_the_served_twr(bridge: dict):
    assert bridge["unavailable_reason"] is None
    assert bridge["states_twr_pct"]["net_of_fees"] == pytest.approx(SERVED_TWR, abs=1e-9)
    assert sum(bridge["steps_pp"].values()) == pytest.approx(SERVED_TWR, abs=1e-9)


def test_the_steps_are_those_measured_at_18_0(bridge: dict):
    steps = bridge["steps_pp"]
    assert list(steps) == list(PB.STEP_ORDER) == bridge["order"]
    assert steps["price_local_gross"] == pytest.approx(35.0080, abs=5e-5)
    assert steps["dividends"] == pytest.approx(1.2560, abs=5e-5)
    assert steps["fx"] == pytest.approx(6.9972, abs=5e-5)
    assert steps["fees"] == pytest.approx(-12.2539, abs=5e-5)
    assert bridge["fees_eur"] == pytest.approx(13.9858, abs=5e-5)
    assert (bridge["orders_with_fees"], bridge["orders"]) == (14, 19)
    assert bridge["dividends_eur"] == pytest.approx(1.0336, abs=5e-5)


def test_each_step_is_the_difference_of_two_real_twr(bridge: dict):
    s, p = bridge["states_twr_pct"], bridge["steps_pp"]
    assert s["price_local_gross"] == pytest.approx(p["price_local_gross"], abs=1e-12)
    assert s["plus_dividends"] - s["price_local_gross"] == pytest.approx(p["dividends"], abs=1e-12)
    assert s["plus_fx"] - s["plus_dividends"] == pytest.approx(p["fx"], abs=1e-12)
    assert s["net_of_fees"] - s["plus_fx"] == pytest.approx(p["fees"], abs=1e-12)


def test_the_range_by_order_is_served_with_each_effect(bridge: dict):
    # Le piège de 18-0 : « les frais coûtent 12,25 points » n'est vrai que
    # dans cet ordre. Sans l'étendue, la marche se lirait comme un fait.
    r = bridge["range_by_order_pp"]
    assert r["fees"]["min"] == pytest.approx(-12.2539, abs=5e-5)
    assert r["fees"]["max"] == pytest.approx(-11.5507, abs=5e-5)
    assert r["fx"]["min"] == pytest.approx(6.3441, abs=5e-5)
    assert r["fx"]["max"] == pytest.approx(6.9972, abs=5e-5)
    assert r["dividends"]["range"] == pytest.approx(1.3188 - 1.1486, abs=1e-4)
    for effect, block in r.items():
        assert block["min"] <= block["served"] <= block["max"]
        assert block["served"] == bridge["steps_pp"][effect]


def test_fx_by_line_sums_to_the_fx_step(bridge: dict):
    lines = bridge["fx_by_line_pp"]
    assert sum(lines.values()) == pytest.approx(bridge["steps_pp"]["fx"], abs=1e-9)
    assert lines["TTAN"] == pytest.approx(1.98, abs=5e-3)
    assert lines["EOG"] == pytest.approx(1.67, abs=5e-3)
    # Une ligne en euros n'a pas d'effet de change : 0 MESURÉ, pas absent.
    assert lines["AIXA.DE"] == 0.0


def test_the_ecb_fixing_is_served_beside_with_its_gap(bridge: dict):
    ecb = bridge["ecb_fixing"]
    assert ecb["unavailable_reason"] is None
    assert ecb["twr_net_pct"] == pytest.approx(30.6707, abs=5e-5)
    assert ecb["gap_vs_served_twr_pp"] == pytest.approx(-0.3367, abs=5e-5)
    assert ecb["steps_pp"]["fx"] == pytest.approx(6.6589, abs=5e-5)
    assert sum(ecb["fx_by_line_pp"].values()) == pytest.approx(ecb["steps_pp"]["fx"], abs=1e-9)
    assert ecb["rate_gap_max_pct"] == pytest.approx(1.1546, abs=5e-4)
    # Le pont principal reste celui du TWR servi, jamais celui du fixing.
    assert bridge["states_twr_pct"]["net_of_fees"] != pytest.approx(ecb["twr_net_pct"], abs=0.1)


def test_without_ecb_the_bridge_stays_and_names_the_missing_fixing():
    out = _bridge(ecb_rates=None)
    assert out["unavailable_reason"] is None
    assert out["ecb_fixing"] == {"unavailable_reason": PB.REASON_ECB_UNAVAILABLE}


def test_a_bridge_that_does_not_close_is_refused():
    out = _bridge(served_twr_pct=SERVED_TWR + 0.01)
    assert out["unavailable_reason"] == PB.REASON_DOES_NOT_CLOSE
    assert "steps_pp" not in out


def test_a_curve_from_other_inputs_is_refused():
    curve = _curve(_inputs())
    last = max(curve)
    curve[last] += 0.01
    out = _bridge(curve=curve)
    assert out["unavailable_reason"] == PB.REASON_CURVE_MISMATCH


def test_a_held_line_without_closes_is_refused_not_valued_at_zero():
    inp = _inputs()
    closes = dict(inp["closes"])
    closes.pop("TTAN")
    out = PB.build_bridge(
        SPEC["transactions"], closes, inp["fx"], splits=inp["splits"],
        currencies=inp["currencies"], curve=_curve(inp), served_twr_pct=SERVED_TWR, ecb_rates=None,
    )
    assert out["unavailable_reason"] == PB.REASON_INPUTS_UNAVAILABLE


def test_a_fee_without_conversion_rate_is_refused():
    txs = [dict(t) for t in SPEC["transactions"]]
    order = next(t for t in txs if t["transaction_type"] == "BUY" and t["fees"])
    order["fx_rate_to_eur"] = None
    assert PB.gross_flows(txs) is None


def test_an_euro_only_portfolio_has_an_fx_step_of_exactly_zero():
    rows = [
        {"id": 1, "date": "2026-03-02", "transaction_type": "BUY", "ticker": "AIXA",
         "quantity": 2.0, "unit_price": 10.0, "currency": "EUR", "fees": 1.0,
         "net_cash_flow": -21.0, "fx_rate_to_eur": 1.0, "dividend_amount": None},
    ]
    closes = {"AIXA": {date(2026, 3, 2): 10.0, date(2026, 3, 3): 11.0, date(2026, 3, 4): 12.0}}
    curve = {d: 2.0 * v for d, v in closes["AIXA"].items()}
    # Achat de 21 € (frais compris) puis 24 € : TWR net = 24/21 − 1.
    out = PB.build_bridge(
        rows, closes, {}, splits=None, currencies={"AIXA": "EUR"}, curve=curve,
        served_twr_pct=(24 / 21 - 1) * 100, ecb_rates=None,
    )
    assert out["unavailable_reason"] is None
    assert out["steps_pp"]["fx"] == 0.0
    assert out["steps_pp"]["price_local_gross"] == pytest.approx(20.0, abs=1e-9)
    assert out["steps_pp"]["fees"] == pytest.approx((24 / 21 - 1.2) * 100, abs=1e-9)
    assert out["fx_by_line_pp"] == {"AIXA": 0.0}


# --- Le service ------------------------------------------------------------------------


class _FakeECB:
    def __init__(self, rates: dict[str, float] | None, fail: bool = False) -> None:
        self.rates, self.fail = rates, fail

    async def get_eurusd_reference_rates(self, start: date, end: date, **_: Any):
        if self.fail:
            raise RuntimeError("BCE muette")
        return self.rates


class _Service(PortfolioService):
    def __init__(self) -> None:
        super().__init__(cache=None, fx=None, yfinance=None)

    async def _history_inputs(self, orders: Any, as_of: date) -> dict[str, Any]:
        inp = _inputs()
        return {**inp, "tickers": sorted(inp["closes"]), "period": "1y", "silent": []}


def _points() -> list[dict[str, Any]]:
    return [{"date": d.isoformat(), "value_eur": v} for d, v in sorted(_curve(_inputs()).items())]


def _service_bridge(ecb: Any, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {"unavailable_reason": None, "twr": {"cumulative_pct": SERVED_TWR}}
    return asyncio.run(
        _Service()._bridge_block(
            payload, _points(), SPEC["transactions"], ecb,
            first=date(2026, 3, 3), cutoff=CUTOFF,
        )
    )


def test_the_service_serves_the_bridge_on_the_history_inputs():
    out = _service_bridge(_FakeECB(FROZEN["fx_ecb"]))
    assert out["unavailable_reason"] is None
    assert out["steps_pp"]["fees"] == pytest.approx(-12.2539, abs=5e-5)
    assert out["ecb_fixing"]["gap_vs_served_twr_pp"] == pytest.approx(-0.3367, abs=5e-5)


def test_a_failing_ecb_leaves_the_bridge_served():
    out = _service_bridge(_FakeECB(None, fail=True))
    assert out["unavailable_reason"] is None
    assert out["ecb_fixing"]["unavailable_reason"] == PB.REASON_ECB_UNAVAILABLE


def test_a_refused_performance_refuses_the_bridge_with_its_reason():
    out = _service_bridge(None, {"unavailable_reason": "incomplete_valuation"})
    assert out["unavailable_reason"] == "incomplete_valuation"
    assert out["order"] == list(PB.STEP_ORDER)


def test_the_bridge_is_small(bridge: dict):
    assert len(json.dumps(bridge, separators=(",", ":"))) < 4_000

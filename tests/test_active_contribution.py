"""Lot 19-1 — la contribution de chaque ligne à l'écart avec ISDW, rejouée sur le gel 19-0.

Le gel 18-0 (ordres, clôtures, change) et la série ISDW.L figée à 19-0
redonnent le TWR servi le 2026-11-29 (31,0074 %) et le TWR ISDW servi
(12,2335 %, à 7,1e-6 point : la série a été relue chez yfinance après la
réponse). Les nombres attendus sont ceux de `docs/phase0/contribution-ecart.md`.
"""

from __future__ import annotations

import asyncio
import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.services import active_contribution as AC
from app.services.portfolio_history import build_history
from app.services.portfolio_service import PortfolioService

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
SPEC = json.loads((PHASE0 / "pont-performance-served.json").read_text(encoding="utf-8"))
FROZEN = json.loads((PHASE0 / "pont-performance-series.json").read_text(encoding="utf-8"))
BENCH = json.loads((PHASE0 / "contribution-ecart-served.json").read_text(encoding="utf-8"))
ISDW = json.loads((PHASE0 / "contribution-ecart-isdw.json").read_text(encoding="utf-8"))
CUTOFF = date.fromisoformat(SPEC["served"]["as_of"])
SERVED_TWR = SPEC["served"]["twr_cumulative_pct"]
SERVED_ISDW = BENCH["served"]["benchmark"]["twr_cumulative_pct"]
AIXTRON = "DE000A0WMPJ6"


def _dates(raw: dict[str, float]) -> dict[date, float]:
    return {date.fromisoformat(d): float(v) for d, v in raw.items()}


def _inputs() -> dict[str, Any]:
    orders = [t for t in SPEC["transactions"] if t["transaction_type"] in ("BUY", "SELL")]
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


def _gel_isdw_twr() -> float:
    """Le TWR ISDW que le gel redonne : 7,1e-6 point du servi (19-0, C1)."""
    chain, _, _ = AC.benchmark_chain(
        sorted(_curve(_inputs())), _dates(ISDW["closes"]), _dates(FROZEN["fx_yfinance"]),
        currency="USD",
    )
    return (math.prod(1 + r for _, r in chain) - 1) * 100


def _block(**overrides: Any) -> dict[str, Any]:
    inp = _inputs()
    kwargs: dict[str, Any] = dict(
        splits=inp["splits"], currencies=inp["currencies"], curve=_curve(inp),
        benchmark_closes=_dates(ISDW["closes"]), benchmark_fx=inp["fx"],
        benchmark_currency="USD", served_twr_pct=SERVED_TWR,
        served_benchmark_twr_pct=_gel_isdw_twr(),
    )
    kwargs.update(overrides)
    txs = kwargs.pop("transactions", SPEC["transactions"])
    return AC.build_active_contribution(txs, inp["closes"], inp["fx"], **kwargs)


@pytest.fixture(scope="module")
def block() -> dict[str, Any]:
    return _block()


def _line(block: dict, ticker: str) -> dict[str, Any]:
    return next(line for line in block["lines"] if line["ticker"] == ticker)


def test_the_gel_redoes_the_served_isdw():
    # C1 de 19-0 : sans cette garde, le test suivant contrôlerait le bloc
    # contre lui-même.
    assert _gel_isdw_twr() == pytest.approx(SERVED_ISDW, abs=1e-5)


def test_the_lines_close_on_the_served_gap(block: dict):
    assert block["unavailable_reason"] is None
    assert block["link"] == "carino"
    assert block["sessions"] == 193
    assert block["portfolio_twr_pct"] == pytest.approx(SERVED_TWR, abs=1e-9)
    assert block["active_gap_pp"] == pytest.approx(18.7739, abs=5e-5)
    assert sum(line["active_carino_pp"] for line in block["lines"]) == pytest.approx(
        block["active_gap_pp"], abs=1e-9
    )
    assert block["sums"]["active_menchero_pp"] == pytest.approx(block["active_gap_pp"], abs=1e-9)
    # Ce que la ligne a rapporté redonne le TWR, pas l'écart : deux grandeurs.
    assert block["sums"]["absolute_carino_pp"] == pytest.approx(SERVED_TWR, abs=1e-9)


def test_the_lines_are_those_measured_at_19_0(block: dict):
    expected = {
        "TTAN": 11.8057, "TMDX": 10.2474, "NVO": 3.3531, "EOG": 2.8840, "CRWD": 2.1797,
        "AIXA": 0.8270, "AIXA.DE": -3.2937,
    }
    for ticker, value in expected.items():
        assert _line(block, ticker)["active_carino_pp"] == pytest.approx(value, abs=5e-5)
    assert _line(block, "VOXR")["active_carino_pp"] == pytest.approx(-5.84, abs=5e-3)
    assert [line["ticker"] for line in block["lines"]] == [
        "TTAN", "TMDX", "NVO", "EOG", "CRWD", "AIXA", "AIXA.DE", "RIO", "VOXR",
    ]
    rio = _line(block, "RIO")
    # La lecture de 19-0 : RIO a rapporté au portefeuille, mais moins que l'indice.
    assert rio["active_carino_pp"] == pytest.approx(-3.39, abs=5e-3)
    assert rio["absolute_carino_pp"] == pytest.approx(2.72, abs=5e-3)
    assert rio["sessions_exposed"] == 191
    assert _line(block, "TTAN")["mean_exposed_weight_pct"] == pytest.approx(7.2810, abs=5e-4)
    assert _line(block, "CRWD")["sessions_exposed"] == 3


def test_the_link_gap_is_served_and_the_worst_is_named(block: dict):
    aixa = _line(block, "AIXA")
    assert aixa["active_menchero_pp"] == pytest.approx(1.8366, abs=5e-5)
    assert aixa["carino_minus_menchero_pp"] == pytest.approx(-1.0095, abs=5e-5)
    assert block["worst_link_gap"]["ticker"] == "AIXA"
    assert block["worst_link_gap"]["carino_minus_menchero_pp"] == pytest.approx(-1.0095, abs=5e-5)
    assert block["comparison_link"] == "menchero"


def test_the_unlinked_sum_and_its_residual_are_served(block: dict):
    assert block["sums"]["unlinked_pp"] == pytest.approx(18.0167, abs=5e-5)
    assert block["sums"]["unlinked_residual_pp"] == pytest.approx(0.7571, abs=5e-5)


def test_two_lines_of_one_isin_are_grouped_beside_never_merged():
    txs = [dict(t) for t in SPEC["transactions"]]
    for t in txs:
        if t["ticker"] in ("AIXA", "AIXA.DE"):
            t["isin"] = AIXTRON
    out = _block(transactions=txs)
    assert [line["ticker"] for line in out["lines"]].count("AIXA") == 1
    merged = out["by_isin"]["merged"]
    assert [m["isin"] for m in merged] == [AIXTRON]
    assert merged[0]["tickers"] == ["AIXA", "AIXA.DE"]
    # 19-0 : regroupé, −2,47 points (Carino).
    assert merged[0]["active_carino_pp"] == pytest.approx(-2.47, abs=5e-3)
    assert "AIXA" not in out["by_isin"]["lines_without_isin"]


def test_without_isin_nothing_is_grouped_and_the_lines_are_named(block: dict):
    assert block["by_isin"]["merged"] == []
    assert sorted(block["by_isin"]["lines_without_isin"]) == sorted(
        line["ticker"] for line in block["lines"]
    )


def test_a_gap_that_is_not_the_served_one_is_refused():
    out = _block(served_benchmark_twr_pct=SERVED_ISDW + 0.01)
    assert out["unavailable_reason"] == AC.REASON_BENCHMARK_MISMATCH
    assert "lines" not in out
    out = _block(served_twr_pct=SERVED_TWR + 0.01)
    assert out["unavailable_reason"] == AC.REASON_PORTFOLIO_MISMATCH


def test_lines_valued_on_other_closes_are_refused_not_served():
    inp = _inputs()
    closes = {t: dict(s) for t, s in inp["closes"].items()}
    day = sorted(closes["RIO"])[-3]
    closes["RIO"][day] *= 1.01
    out = AC.build_active_contribution(
        SPEC["transactions"], closes, inp["fx"], splits=inp["splits"],
        currencies=inp["currencies"], curve=_curve(inp),
        benchmark_closes=_dates(ISDW["closes"]), benchmark_fx=inp["fx"],
        benchmark_currency="USD", served_twr_pct=SERVED_TWR,
        served_benchmark_twr_pct=_gel_isdw_twr(),
    )
    assert out["unavailable_reason"] == AC.REASON_LINES_DO_NOT_SUM


def test_a_missing_benchmark_is_named():
    out = _block(benchmark_closes={})
    assert out["unavailable_reason"] == AC.REASON_NO_BENCHMARK


def test_a_session_without_exposed_capital_is_refused():
    # Tout vendu le 4, racheté le 6 : le 5 a un rendement d'indice et aucun
    # rendement de portefeuille ; l'écart du jour ne se répartirait sur rien.
    rows = [
        {"id": 1, "date": "2026-03-03", "transaction_type": "BUY", "ticker": "AIXA",
         "quantity": 1.0, "unit_price": 10.0, "currency": "EUR", "fees": 0,
         "net_cash_flow": -10.0, "fx_rate_to_eur": 1.0, "dividend_amount": None},
        {"id": 2, "date": "2026-03-04", "transaction_type": "SELL", "ticker": "AIXA",
         "quantity": 1.0, "unit_price": 11.0, "currency": "EUR", "fees": 0,
         "net_cash_flow": 11.0, "fx_rate_to_eur": 1.0, "dividend_amount": None},
        {"id": 3, "date": "2026-03-06", "transaction_type": "BUY", "ticker": "AIXA",
         "quantity": 1.0, "unit_price": 12.0, "currency": "EUR", "fees": 0,
         "net_cash_flow": -12.0, "fx_rate_to_eur": 1.0, "dividend_amount": None},
    ]
    days = [date(2026, 3, d) for d in (3, 4, 5, 6)]
    closes = {"AIXA": dict(zip(days, (10.0, 11.0, 11.5, 12.0)))}
    curve = {days[0]: 10.0, days[1]: 0.0, days[2]: 0.0, days[3]: 12.0}
    bench = {date(2026, 3, 2): 100.0, **dict(zip(days, (101.0, 102.0, 103.0, 104.0)))}
    out = AC.build_active_contribution(
        rows, closes, {}, splits=None, currencies={"AIXA": "EUR"}, curve=curve,
        benchmark_closes=bench, benchmark_fx={}, benchmark_currency="EUR",
        served_twr_pct=10.0, served_benchmark_twr_pct=4.0,
    )
    assert out["unavailable_reason"] == AC.REASON_SKIPPED_SESSIONS


def test_a_single_euro_line_carries_the_whole_gap():
    rows = [
        {"id": 1, "date": "2026-03-03", "transaction_type": "BUY", "ticker": "AIXA",
         "quantity": 2.0, "unit_price": 10.0, "currency": "EUR", "fees": 1.0,
         "net_cash_flow": -21.0, "fx_rate_to_eur": 1.0, "dividend_amount": None},
    ]
    days = [date(2026, 3, d) for d in (3, 4, 5)]
    closes = {"AIXA": dict(zip(days, (10.0, 11.0, 12.0)))}
    curve = {d: 2.0 * v for d, v in closes["AIXA"].items()}
    bench = {date(2026, 3, 2): 100.0, **dict(zip(days, (101.0, 99.0, 102.0)))}
    out = AC.build_active_contribution(
        rows, closes, {}, splits=None, currencies={"AIXA": "EUR"}, curve=curve,
        benchmark_closes=bench, benchmark_fx={}, benchmark_currency="EUR",
        served_twr_pct=(24 / 21 - 1) * 100, served_benchmark_twr_pct=2.0,
    )
    assert out["unavailable_reason"] is None
    (line,) = out["lines"]
    gap = (24 / 21 - 1) * 100 - 2.0
    assert line["active_carino_pp"] == pytest.approx(gap, abs=1e-9)
    assert line["active_menchero_pp"] == pytest.approx(gap, abs=1e-9)
    assert line["mean_exposed_weight_pct"] == pytest.approx(100.0, abs=1e-9)


# --- Le service ------------------------------------------------------------------------


class _Service(PortfolioService):
    def __init__(self) -> None:
        super().__init__(cache=None, fx=None, yfinance=None)

    async def _history_inputs(self, orders: Any, as_of: date) -> dict[str, Any]:
        inp = _inputs()
        return {**inp, "tickers": sorted(inp["closes"]), "period": "1y", "silent": []}


def _points() -> list[dict[str, Any]]:
    return [{"date": d.isoformat(), "value_eur": v} for d, v in sorted(_curve(_inputs()).items())]


def _service_block(payload: dict[str, Any]) -> dict[str, Any]:
    return asyncio.run(
        _Service()._active_contribution_block(
            payload, _points(), SPEC["transactions"], cutoff=CUTOFF,
            benchmark_closes=_dates(ISDW["closes"]), benchmark_fx=_dates(FROZEN["fx_yfinance"]),
        )
    )


def test_the_service_serves_the_block_on_the_served_chains():
    out = _service_block({
        "unavailable_reason": None,
        "twr": {"cumulative_pct": SERVED_TWR},
        "benchmark": {"currency": "USD", "twr_cumulative_pct": _gel_isdw_twr(),
                      "unavailable_reason": None},
    })
    assert out["unavailable_reason"] is None
    assert _line(out, "TTAN")["active_carino_pp"] == pytest.approx(11.8057, abs=5e-5)


def test_a_refused_performance_refuses_the_block_with_its_reason():
    out = _service_block({"unavailable_reason": "incomplete_valuation"})
    assert out["unavailable_reason"] == "incomplete_valuation"


def test_a_benchmark_not_served_refuses_the_block():
    out = _service_block({
        "unavailable_reason": None,
        "twr": {"cumulative_pct": SERVED_TWR},
        "benchmark": {"currency": "USD", "unavailable_reason": "benchmark_unavailable"},
    })
    assert out["unavailable_reason"] == AC.REASON_NO_BENCHMARK


def test_the_block_is_small(block: dict):
    assert len(json.dumps(block, separators=(",", ":"))) < 4_000

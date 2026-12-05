"""`/ticker/{symbol}/risk-metrics` — hors réseau, séries réelles figées.

Fixtures : `python -m scripts.extract_risk_metrics_fixtures --cutoff 2026-09-16`
(AAPL, RIO.L en pence, AIXA.DE, et leurs indices). Aucune série synthétique
pour les chiffres ; les seuls jeux fabriqués ici exercent un MÉCANISME (un
détachement sans clôture, une série trop courte), jamais un résultat.

Chaque valeur servie est recalculée INDÉPENDAMMENT dans le test, par pandas ou
numpy, sans passer par les fonctions du module : un test qui réutiliserait le
code testé ne prouverait que sa cohérence avec lui-même.
"""

from __future__ import annotations

import asyncio
import json
import math
from datetime import date
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import OutOfCoverageError, TickerNotFoundError
from app.main import out_of_coverage_handler
from app.routes.ticker import router
from app.services import risk_metrics as rm
from app.services.risk import RiskService
from tests.conftest import FakeCache

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "risk_metrics"
AS_OF = date(2026, 9, 16)


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _load(symbol: str) -> dict[str, Any]:
    name = symbol.replace("^", "IDX_").replace(".", "_")
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _series(mapping: dict[str, float]) -> dict[date, float]:
    return {date.fromisoformat(k): v for k, v in mapping.items()}


def _pd(mapping: dict[str, float]) -> pd.Series:
    s = pd.Series(mapping, dtype=float)
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def _payload(symbol: str, index: str | None, **benchmark: Any) -> dict[str, Any]:
    raw = _load(symbol)
    bench = rm.select_benchmark(symbol, raw["meta"]["market"])
    bench.update(benchmark)
    return rm.ticker_risk_metrics_payload(
        symbol,
        price_closes=_series(raw["closes"]),
        dividends=_series(raw["dividends"]),
        meta=raw["meta"],
        benchmark=bench,
        benchmark_closes=_series(_load(index)["closes"]) if index else None,
    )


@pytest.fixture(scope="module")
def aapl() -> dict[str, Any]:
    return _payload("AAPL", "^GSPC")


@pytest.fixture(scope="module")
def rio() -> dict[str, Any]:
    return _payload("RIO.L", "^FTSE")


def _reference_total_return(symbol: str) -> pd.Series:
    """Rendement total recalculé à la pandas : facteur cumulé inversé."""
    raw = _load(symbol)
    close = _pd(raw["closes"])
    div = _pd(raw["dividends"]).reindex(close.index).fillna(0.0)
    factor = (1 - div / close.shift(1)).fillna(1.0)
    # Chaque détachement ajuste les séances STRICTEMENT antérieures.
    cumulative = factor[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
    return close * cumulative


# --- Le rendement total est reconstruit, et c'est mesuré ----------------------------


def test_rebuilt_total_return_matches_the_source_where_the_source_is_right():
    """AAPL : la reconstruction recoupe `Adj Close` à ~1e-6 par séance.

    C'est ce qui autorise à remplacer la série de la source partout, et pas
    seulement sur les lignes fautives : une règle unique, validée là où la
    source a juste.
    """
    raw = _load("AAPL")
    rebuilt = rm.total_return_levels(_series(raw["closes"]), _series(raw["dividends"]))
    adj = _series(raw["adj_closes_not_used"])
    days = sorted(adj)
    worst = max(
        abs((rebuilt[b] / rebuilt[a]) / (adj[b] / adj[a]) - 1)
        for a, b in zip(days, days[1:])
    )
    assert len(raw["dividends"]) == 40
    assert worst < 5e-6


def test_the_source_total_return_is_wrong_by_a_factor_100_on_a_pence_line():
    """RIO.L : `Adj Close` traite le coupon en livres sur un cours en pence.

    Sur 5 ans, la série « dividendes réinvestis » de la source rend à peine
    plus que le prix seul ; la reconstruction rend le vrai rendement total.
    Le facteur du dernier détachement le prouve directement.
    """
    raw = _load("RIO.L")
    assert raw["meta"]["currency"] == "GBp"
    closes = _series(raw["closes"])
    adj = _series(raw["adj_closes_not_used"])
    rebuilt = rm.total_return_levels(closes, _series(raw["dividends"]))
    days = sorted(closes)
    start = max(d for d in days if d <= date(2021, 9, 16))

    price = closes[AS_OF] / closes[start] - 1
    source = adj[AS_OF] / adj[start] - 1
    ours = rebuilt[AS_OF] / rebuilt[start] - 1
    assert abs(source - price) < 0.01  # la source ≈ le prix seul
    assert ours - price > 0.5  # plus de 50 points de coupons réinvestis

    ex_day = date(2026, 8, 13)
    previous = max(d for d in days if d < ex_day)
    coupon = raw["dividends"]["2026-08-13"]
    source_factor = (adj[previous] / closes[previous]) / (adj[ex_day] / closes[ex_day])
    assert source_factor == pytest.approx(1 - coupon / (100 * closes[previous]), abs=1e-6)
    ours_factor = (rebuilt[previous] / closes[previous]) / (rebuilt[ex_day] / closes[ex_day])
    assert ours_factor == pytest.approx(1 - coupon / closes[previous], rel=1e-12)


def test_rebuilt_series_matches_an_independent_pandas_computation():
    mine = rm.total_return_levels(
        _series(_load("RIO.L")["closes"]), _series(_load("RIO.L")["dividends"])
    )
    ref = _reference_total_return("RIO.L")
    for ts, value in ref.items():
        assert mine[ts.date()] == pytest.approx(value, rel=1e-12)


def test_a_dividend_on_a_day_without_close_is_carried_to_the_next_session():
    """Mécanisme : un coupon daté d'un jour absent n'est pas perdu."""
    closes = {date(2026, 1, 5): 100.0, date(2026, 1, 7): 100.0}
    levels = rm.total_return_levels(closes, {date(2026, 1, 6): 2.0})
    assert levels[date(2026, 1, 5)] == pytest.approx(98.0)
    assert levels[date(2026, 1, 7)] == 100.0


# --- Drawdown -----------------------------------------------------------------------


def test_max_drawdown_matches_an_independent_cummax(aapl: dict):
    tr = _reference_total_return("AAPL")
    dd = tr / tr.cummax() - 1
    trough = dd.idxmin()
    peak = tr[:trough].idxmax()
    recovery = tr[trough:][tr[trough:] >= tr[peak]].index[0]
    block = aapl["drawdown"]

    assert block["max_drawdown_pct"] == pytest.approx(dd.min() * 100, rel=1e-9)
    assert block["trough_date"] == trough.date().isoformat()
    assert block["peak_date"] == peak.date().isoformat()
    assert block["recovered"] is True
    assert block["recovery_date"] == recovery.date().isoformat()
    assert block["recovery_sessions"] == len(tr[trough:recovery]) - 1
    assert block["current_drawdown_pct"] == pytest.approx(dd.iloc[-1] * 100, rel=1e-9)
    # Valeurs réelles au 2026-09-16, pour que la doc puisse les citer.
    assert (block["peak_date"], block["trough_date"]) == ("2018-10-03", "2019-01-03")
    assert round(block["max_drawdown_pct"], 2) == -38.52


def test_an_unrecovered_drawdown_says_so():
    levels = {date(2026, 1, d): v for d, v in ((1, 100.0), (2, 80.0), (3, 90.0))}
    block = rm.drawdown_block(levels)
    assert block["max_drawdown_pct"] == pytest.approx(-20.0)
    assert block["recovered"] is False
    assert block["recovery_date"] is None
    assert block["current_drawdown_pct"] == pytest.approx(-10.0)


def test_a_series_that_never_fell_has_a_zero_drawdown_and_nothing_to_recover():
    """0 est un fait mesuré ; `recovered` est `null` — rien n'a été perdu."""
    block = rm.drawdown_block({date(2026, 1, 1): 1.0, date(2026, 1, 2): 2.0})
    assert block["max_drawdown_pct"] == 0.0
    assert block["recovered"] is None
    assert block["peak_date"] is None


def test_the_weekly_underwater_series_keeps_the_trough_and_fits_the_mcp_ceiling(aapl: dict):
    points = aapl["drawdown"]["underwater"]["points"]
    assert min(p[1] for p in points) == pytest.approx(aapl["drawdown"]["max_drawdown_pct"])
    assert len(points) == 522
    size = len(json.dumps({"data": aapl}))
    # Mesuré : 26 à 27 Ko sur les trois titres ; plafond MCP 200 Ko.
    assert size < 40_000


# --- VaR / CVaR ------------------------------------------------------------------------


def test_historical_var_is_an_order_statistic_recomputed_by_hand(aapl: dict):
    tr = _reference_total_return("AAPL")
    window = tr[tr.index >= pd.Timestamp("2021-09-16")]
    returns = np.sort((window / window.shift(1) - 1).dropna().to_numpy())
    n = len(returns)
    for label, level in (("95", Fraction(95, 100)), ("99", Fraction(99, 100))):
        k = math.ceil((1 - level) * n)
        block = aapl["var"]["levels"][label]
        assert block["tail_observations"] == k
        assert block["var_pct"] == pytest.approx(-returns[k - 1] * 100, rel=1e-9)
        assert block["cvar_pct"] == pytest.approx(-returns[:k].mean() * 100, rel=1e-9)
    assert n == 1254
    assert aapl["var"]["levels"]["95"]["tail_observations"] == 63


def test_var_is_null_below_its_own_threshold():
    returns = [(-1) ** i * 0.01 * i for i in range(300)]
    assert rm.historical_var(returns, 0.95)["var_pct"] is not None
    ninety_nine = rm.historical_var(returns, 0.99)
    assert ninety_nine["var_pct"] is None
    assert ninety_nine["unavailable_reason"] == "insufficient_history"
    assert ninety_nine["observations_required"] == rm.MIN_SESSIONS_TAIL_99


def test_there_is_no_ten_day_var_and_the_payload_says_why(aapl: dict):
    assert aapl["var"]["ten_day"] is None
    assert aapl["var"]["ten_day_unavailable_reason"] == "not_defensible"
    assert "−10 % à +32 %" in aapl["var"]["ten_day_note"]


# --- Régression ------------------------------------------------------------------------


def _aligned(symbol: str, index: str) -> tuple[pd.Series, pd.Series]:
    s = _pd(_load(symbol)["closes"])
    i = _pd(_load(index)["closes"])
    s = s[s.index >= pd.Timestamp("2021-09-16")]
    i = i[i.index >= pd.Timestamp("2021-09-16")]
    common = s.index.intersection(i.index)
    return s[common], i[common]


def test_daily_beta_matches_numpy_polyfit(aapl: dict):
    s, i = _aligned("AAPL", "^GSPC")
    y = (s / s.shift(1) - 1).dropna().to_numpy()
    x = (i / i.shift(1) - 1).dropna().to_numpy()
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - intercept - slope * x
    se = math.sqrt((resid**2).sum() / (len(y) - 2) / ((x - x.mean()) ** 2).sum())
    daily = aapl["regression"]["daily"]

    assert daily["observations"] == len(y) == 1254
    assert daily["beta"]["value"] == pytest.approx(slope, rel=1e-9)
    assert daily["beta_standard_error"]["value"] == pytest.approx(se, rel=1e-9)
    assert daily["beta_blume"]["value"] == pytest.approx(0.67 * slope + 0.33, rel=1e-9)
    assert daily["r_squared"]["value"] == pytest.approx(np.corrcoef(x, y)[0, 1] ** 2, rel=1e-9)
    assert daily["alpha_annualized_pct"]["value"] == pytest.approx(intercept * 252 * 100, rel=1e-6)
    assert round(daily["beta"]["value"], 3) == 1.183


def test_weekly_beta_uses_the_last_common_session_of_each_iso_week(aapl: dict):
    s, i = _aligned("AAPL", "^GSPC")
    frame = pd.DataFrame({"s": s, "i": i})
    iso = frame.index.isocalendar()
    weekly = frame.groupby([iso.year, iso.week]).tail(1)
    y = (weekly["s"] / weekly["s"].shift(1) - 1).dropna().to_numpy()
    x = (weekly["i"] / weekly["i"].shift(1) - 1).dropna().to_numpy()
    slope, _ = np.polyfit(x, y, 1)
    block = aapl["regression"]["weekly"]
    assert block["observations"] == len(y)
    assert block["beta"]["value"] == pytest.approx(slope, rel=1e-9)


def test_regression_reads_price_only_and_the_index_alignment_is_served(rio: dict):
    alignment = rio["regression"]["alignment"]
    assert rio["regression"]["price_series"] == "close_split_adjusted_only"
    assert alignment["rule"] == "intersection"
    assert alignment["sessions_dropped_benchmark"] == 1
    assert alignment["common_sessions"] - 1 == rio["regression"]["daily"]["observations"]


def test_regression_thresholds_null_each_estimator_on_its_own():
    """400 séances : le bêta sort (≥ 378), l'alpha non (< 756)."""
    s, i = _aligned("AAPL", "^GSPC")
    y = list((s / s.shift(1) - 1).dropna())[:400]
    x = list((i / i.shift(1) - 1).dropna())[:400]
    block = rm.regression_block(
        y, x, periods_per_year=252,
        min_regression=rm.MIN_SESSIONS_REGRESSION, min_mean=rm.MIN_SESSIONS_MEAN,
    )
    assert block["beta"]["value"] is not None
    assert block["alpha_annualized_pct"]["value"] is None
    assert block["alpha_annualized_pct"]["unavailable_reason"] == "insufficient_history"
    assert block["alpha_annualized_pct"]["observations"] == 400
    assert block["alpha_annualized_pct"]["observations_required"] == 756


def test_a_flat_index_has_no_beta_and_says_it():
    block = rm.regression_block(
        [0.01, -0.02] * 200, [0.0] * 400, periods_per_year=252,
        min_regression=10, min_mean=10,
    )
    assert block["beta"]["value"] is None
    assert block["beta"]["unavailable_reason"] == "degenerate_series"


# --- Rendements glissants -------------------------------------------------------------


def test_trailing_returns_are_recomputed_by_hand(aapl: dict):
    tr = _reference_total_return("AAPL")
    price = _pd(_load("AAPL")["closes"])
    index = _pd(_load("^GSPC")["closes"])
    for years in (1, 3, 5):
        target = pd.Timestamp(date(2026 - years, 9, 16))
        start = tr[:target].index[-1]
        block = aapl["trailing_returns"][f"{years}y"]
        days = (pd.Timestamp(AS_OF) - start).days
        cum = tr.iloc[-1] / tr[start] - 1
        assert block["total_return"]["start_date"] == start.date().isoformat()
        assert block["total_return"]["cumulative_pct"] == pytest.approx(cum * 100, rel=1e-9)
        assert block["total_return"]["annualized_pct"] == pytest.approx(
            ((1 + cum) ** (365 / days) - 1) * 100, rel=1e-9
        )
        p = price.iloc[-1] / price[start] - 1
        b = index[: pd.Timestamp(AS_OF)].iloc[-1] / index[:start].iloc[-1] - 1
        assert block["price_return"]["cumulative_pct"] == pytest.approx(p * 100, rel=1e-9)
        assert block["benchmark_price_return"]["cumulative_pct"] == pytest.approx(b * 100, rel=1e-9)
        assert block["relative"]["relative_strength_pct"] == pytest.approx(
            ((1 + p) / (1 + b) - 1) * 100, rel=1e-9
        )


def test_the_five_year_return_needs_more_than_five_years_loaded():
    """La raison du `10y` : borne de départ AVANT la première séance ⇒ null."""
    closes = _series(_load("AAPL")["closes"])
    five_years = {d: v for d, v in closes.items() if d >= date(2021, 9, 17)}
    block = rm.trailing_return(five_years, AS_OF, 5)
    assert block["cumulative_pct"] is None
    assert block["unavailable_reason"] == "insufficient_history"


def test_the_start_bound_is_never_carried_beyond_ten_days():
    closes = {date(2020, 1, 1): 1.0, date(2026, 1, 2): 2.0}
    assert rm.trailing_return(closes, date(2026, 1, 2), 1)["cumulative_pct"] is None


# --- L'indice : règle servie, jamais devinée ----------------------------------------


@pytest.mark.parametrize(
    "symbol,market,expected,selection",
    [
        ("AAPL", "us_market", "^GSPC", "market_rule"),
        ("RIO.L", "gb_market", "^FTSE", "market_rule"),
        ("MC.PA", "fr_market", "^FCHI", "market_rule"),
        ("AIXA.DE", "de_market", "^GDAXI", "portfolio_mapping"),
        ("RIO", "us_market", "^FTSE", "portfolio_mapping"),
    ],
)
def test_benchmark_selection_rule(symbol: str, market: str, expected: str, selection: str):
    chosen = rm.select_benchmark(symbol, market)
    assert (chosen["symbol"], chosen["selection"]) == (expected, selection)
    assert chosen["unavailable_reason"] is None


def test_the_caller_wins_and_an_unknown_market_has_no_benchmark():
    assert rm.select_benchmark("AAPL", "us_market", "^ixic")["symbol"] == "^IXIC"
    assert rm.select_benchmark("AAPL", "us_market", "^ixic")["selection"] == "caller"
    crypto = rm.select_benchmark("BTC-USD", "ccc_market")
    assert crypto["symbol"] is None
    assert crypto["unavailable_reason"] == "no_benchmark_rule"


def test_an_index_is_not_regressed_on_itself():
    assert rm.select_benchmark("^GSPC", "us_market")["unavailable_reason"] == "benchmark_is_symbol"


def test_a_missing_benchmark_nulls_the_regression_and_keeps_the_rest():
    payload = _payload("AAPL", None, unavailable_reason="benchmark_unavailable")
    assert payload["regression"]["daily"] is None
    assert payload["regression"]["unavailable_reason"] == "benchmark_unavailable"
    assert payload["drawdown"]["max_drawdown_pct"] is not None
    assert payload["trailing_returns"]["1y"]["relative"] is None


def test_pence_and_pounds_are_the_same_currency():
    assert rm.normalize_currency("GBp") == rm.normalize_currency("GBP") == "GBP"


# --- Orchestration, cache, route ------------------------------------------------------


class FakeYFinance:
    """Rejoue les fixtures sous la forme exacte de `get_history`."""

    def __init__(self, missing: set[str] | None = None) -> None:
        self.calls: list[tuple[str, str, bool]] = []
        self.missing = missing or set()

    async def get_info(self, symbol: str) -> dict[str, Any]:
        try:
            return _load(symbol)["meta"]
        except FileNotFoundError:
            raise TickerNotFoundError()

    async def get_history(
        self, symbol: str, period: str = "max", interval: str = "1d", *, auto_adjust: bool = True
    ) -> list[dict[str, Any]]:
        self.calls.append((symbol, period, auto_adjust))
        if symbol in self.missing:
            raise TickerNotFoundError()
        raw = _load(symbol)
        return [
            {
                "Date": f"{d}T00:00:00-04:00",
                "Close": c,
                "Dividends": raw["dividends"].get(d, 0.0),
            }
            for d, c in raw["closes"].items()
        ]


class RecordingCache(FakeCache):
    def __init__(self) -> None:
        self.keys: list[str] = []

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.keys.append(key)


def test_the_service_makes_one_unadjusted_call_per_symbol_and_caches_under_its_key():
    yf = FakeYFinance()
    cache = RecordingCache()
    service = RiskService(cache=cache, yfinance=yf, ecb=None)
    payload = run(service.compute_ticker_risk_metrics("aixa.de"))

    assert sorted(yf.calls) == [("AIXA.DE", "10y", False), ("^GDAXI", "10y", False)]
    assert payload["benchmark"]["selection"] == "portfolio_mapping"
    assert payload["benchmark"]["currency"] == "EUR"
    assert payload["benchmark"]["currency_mismatch"] is False
    assert payload["benchmark"]["close_time_mismatch"] is False
    assert cache.keys and cache.keys[0].startswith("ticker:RISK_METRICS:V2:AIXA.DE:^GDAXI:")


def test_a_different_currency_and_clock_are_flagged():
    service = RiskService(cache=FakeCache(), yfinance=FakeYFinance(), ecb=None)
    payload = run(service.compute_ticker_risk_metrics("AAPL", "^FTSE"))
    assert payload["benchmark"]["currency_mismatch"] is True
    assert payload["benchmark"]["close_time_mismatch"] is True
    assert any("fuseau" in line for line in payload["assumptions"])


def test_a_silent_benchmark_degrades_to_200_and_is_not_cached():
    """Une panne passagère ne doit pas figer la séance entière en mode dégradé."""
    cache = RecordingCache()
    service = RiskService(cache=cache, yfinance=FakeYFinance(missing={"^GSPC"}), ecb=None)
    payload = run(service.compute_ticker_risk_metrics("AAPL"))
    assert payload["benchmark"]["unavailable_reason"] == "benchmark_unavailable"
    assert payload["regression"]["daily"] is None
    assert cache.keys == []


def test_cache_key_carries_version_benchmark_and_session():
    a = rm.build_risk_metrics_cache_key("aapl", "^gspc", date(2026, 9, 16))
    assert a == "ticker:RISK_METRICS:V2:AAPL:^GSPC:2026-09-16"
    assert a != rm.build_risk_metrics_cache_key("AAPL", "^IXIC", date(2026, 9, 16))
    assert a != rm.build_risk_metrics_cache_key("AAPL", "^GSPC", date(2026, 9, 17))
    assert rm.TICKER_RISK_METRICS_SHAPE_VERSION.upper() in a


def _client(service: Any) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.risk = service
    return TestClient(app)


def test_route_serves_the_ticker_envelope_and_passes_the_benchmark():
    service = RiskService(cache=FakeCache(), yfinance=FakeYFinance(), ecb=None)
    response = _client(service).get("/api/v1/ticker/aapl/risk-metrics?benchmark=^GDAXI")
    assert response.status_code == 200
    body = response.json()
    assert (body["source"], body["symbol"], body["family"]) == ("yfinance", "AAPL", "risk_metrics")
    assert body["data"]["benchmark"]["symbol"] == "^GDAXI"


def test_route_unknown_symbol_is_a_bare_404():
    service = RiskService(cache=FakeCache(), yfinance=FakeYFinance(missing={"ZZZZ"}), ecb=None)
    response = _client(service).get("/api/v1/ticker/ZZZZ/risk-metrics")
    assert response.status_code == 404
    assert "error" not in response.json()


def test_route_single_session_is_out_of_coverage():
    class OneBar(FakeYFinance):
        async def get_history(self, symbol: str, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
            rows = await super().get_history(symbol, *args, **kwargs)
            return rows[-1:]

    service = RiskService(cache=FakeCache(), yfinance=OneBar(), ecb=None)
    response = _client(service).get("/api/v1/ticker/AAPL/risk-metrics")
    assert response.status_code == 404
    assert response.json()["error"] == "out_of_coverage"


def test_route_source_down_is_a_503():
    class Down(FakeYFinance):
        async def get_history(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
            raise RuntimeError("panne")

    service = RiskService(cache=FakeCache(), yfinance=Down(), ecb=None)
    assert _client(service).get("/api/v1/ticker/AAPL/risk-metrics").status_code == 503

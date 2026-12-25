"""`/portfolio/performance` — TWR hors flux et risque, sur le portefeuille RÉEL.

Fixture : `tests/fixtures/risk_metrics/portfolio.json`, extraite le 2026-09-17
par `scripts.extract_risk_metrics_fixtures` — la courbe de `/portfolio/history`
et les 46 transactions servies en production, ISDW.L en rendement total, la
série EUR/USD de `/history` et l'€STR de la BCE.

Le piège que ce fichier verrouille avant tout : **la courbe de valeur monte
quand on verse**. Mesuré : +314 % de variation de valeur pour +23,30 % de
performance. Les rendements servis doivent être hors flux, et chaque chiffre
ci-dessous est recalculé à la main, sans les fonctions du module.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.services import portfolio_performance as pp
from app.services import risk_metrics as rm
from app.services.portfolio_engine import typed_portfolio_cash_flows
from app.services.portfolio_history import parse_closes
from app.services.portfolio_service import PortfolioService

FIXTURE = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "risk_metrics" / "portfolio.json").read_text(
        encoding="utf-8"
    )
)
AS_OF = date(2026, 9, 16)
BENCH = {"symbol": "ISDW.L", "name": "iShares MSCI World Islamic", "currency": "USD"}


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _flows() -> list[tuple[date, float, str]]:
    flows, reason, _ = typed_portfolio_cash_flows(FIXTURE["transactions"])
    assert reason is None
    return flows


def _bench() -> dict[date, float]:
    return parse_closes([{"Date": d, "Close": c} for d, c in FIXTURE["benchmark"]["closes"].items()])


def _fx() -> dict[date, float]:
    return {date.fromisoformat(d): v for d, v in FIXTURE["fx_eurusd"].items()}


def _estr() -> list[tuple[date, float]]:
    return [(date.fromisoformat(d), v) for d, v in FIXTURE["estr"]]


def _build(points: list[dict] | None = None, **overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = dict(
        as_of=AS_OF,
        benchmark_closes=_bench(),
        fx_series=_fx(),
        benchmark=BENCH,
        estr=_estr(),
    )
    kwargs.update(overrides)
    return pp.build_performance(
        points if points is not None else FIXTURE["history"]["points"], _flows(), **kwargs
    )


@pytest.fixture(scope="module")
def payload() -> dict[str, Any]:
    return _build()


def _points() -> list[dict]:
    return [p for p in FIXTURE["history"]["points"] if p["date"] <= AS_OF.isoformat()]


def _hand_chain() -> list[tuple[date, float]]:
    """TWR recalculé à la main, transaction par transaction."""
    buys: dict[str, float] = {}
    ends: dict[str, float] = {}
    for tx in FIXTURE["transactions"]:
        kind = tx["transaction_type"]
        if kind not in ("BUY", "SELL", "DIVIDEND"):
            continue
        day = tx["date"][:10]
        amount = tx["net_cash_flow"] * tx["fx_rate_to_eur"]
        if kind == "BUY":
            buys[day] = buys.get(day, 0.0) - amount
        else:
            ends[day] = ends.get(day, 0.0) + amount
    out = []
    previous = 0.0
    for p in _points():
        d = p["date"]
        out.append((date.fromisoformat(d), (p["value_eur"] + ends.get(d, 0.0)) / (previous + buys.get(d, 0.0)) - 1))
        previous = p["value_eur"]
    return out


# --- Le piège, chiffré ---------------------------------------------------------------


def test_the_value_curve_is_not_a_performance(payload: dict):
    """+314 % de valeur, +23,30 % de performance : l'écart, ce sont les versements."""
    points = _points()
    assert payload["value_change"]["change_pct"] == pytest.approx(
        (points[-1]["value_eur"] / points[0]["value_eur"] - 1) * 100
    )
    assert round(payload["value_change"]["change_pct"], 1) == 314.2
    assert round(payload["twr"]["cumulative_pct"], 2) == 23.30


def test_naive_returns_would_fabricate_a_crash_and_a_139pct_volatility():
    """Ce qu'on servirait sans la correction des flux — verrouillé pour mémoire."""
    values = np.array([p["value_eur"] for p in _points()])
    naive = values[1:] / values[:-1] - 1
    assert round(naive.std(ddof=1) * math.sqrt(252) * 100, 1) == 138.9
    assert round(naive.min() * 100, 1) == -52.4  # la vente NVO du 16/03
    assert round(naive.max() * 100, 1) == 45.2  # un achat


def test_twr_is_recomputed_by_hand_from_the_transactions(payload: dict):
    chain = _hand_chain()
    cumulative = math.prod(1 + r for _, r in chain) - 1
    days = (AS_OF - date(2026, 3, 3)).days
    assert payload["twr"]["cumulative_pct"] == pytest.approx(cumulative * 100, rel=1e-12)
    assert payload["twr"]["window_days"] == days == 197
    assert payload["twr"]["annualized_pct"] == pytest.approx(
        ((1 + cumulative) ** (365 / days) - 1) * 100, rel=1e-12
    )
    assert payload["twr"]["horizon_warning"] is True


def test_a_sale_is_placed_at_the_end_of_the_session():
    """16/03 : vente NVO de 85,77 € sur 159,85 €. Seule la fin de séance est exacte.

    (V_t + produit) / V_{t-1} − 1 = +1,23 %. La convention « tout en début de
    séance » rendrait +2,65 % — le produit retiré d'un capital encore exposé.
    """
    chain = dict(_hand_chain())
    served = dict(
        pp.twr_chain(
            {date.fromisoformat(p["date"]): p["value_eur"] for p in _points()},
            *pp.flows_on_calendar(_flows(), [date.fromisoformat(p["date"]) for p in _points()])[:2],
        )[0]
    )
    day = date(2026, 3, 16)
    assert served[day] == pytest.approx(chain[day], rel=1e-12)
    assert round(served[day] * 100, 2) == 1.23


def test_a_purchase_is_placed_at_the_start_of_the_session():
    """Premier jour : aucun capital la veille, le rendement est V / coût − 1."""
    points = _points()
    cost = sum(
        -tx["net_cash_flow"] * tx["fx_rate_to_eur"]
        for tx in FIXTURE["transactions"]
        if tx["transaction_type"] == "BUY" and tx["date"][:10] == "2026-03-03"
    )
    chain = _hand_chain()
    assert chain[0][1] == pytest.approx(points[0]["value_eur"] / cost - 1)
    assert round(chain[0][1] * 100, 2) == -0.63


def test_deposits_and_withdrawals_never_enter_the_chain():
    flows = _flows()
    assert {kind for _, _, kind in flows} == {"BUY", "SELL", "DIVIDEND"}
    assert len(flows) == 23


# --- Calendrier, fusion, borne de séance ----------------------------------------------


def test_the_session_in_progress_is_excluded(payload: dict):
    """La fixture porte le point du 17/09, séance en cours : il n'entre pas."""
    assert FIXTURE["history"]["points"][-1]["date"] == "2026-09-17"
    assert payload["coverage"]["last_session"] == "2026-09-16"
    assert payload["as_of"] == "2026-09-16"


def test_stale_sessions_are_merged_not_dropped(payload: dict):
    chain = _hand_chain()[1:]
    stale = {date.fromisoformat(p["date"]) for p in _points() if p["stale_lines"]}
    merged, growth = [], 1.0
    for day, r in chain:
        growth *= 1 + r
        if day not in stale:
            merged.append(growth - 1)
            growth = 1.0
    coverage = payload["coverage"]
    assert coverage["statistics_returns"] == len(merged) == 134
    assert coverage["merged_sessions"] == len(stale) == 5
    assert coverage["pending_tail_sessions"] == 0
    # La fusion CONSERVE le rendement composé, à la séance près.
    assert math.prod(1 + r for r in merged) == pytest.approx(
        math.prod(1 + r for _, r in chain), rel=1e-12
    )


def test_merge_keeps_a_stale_tail_pending():
    chain = [(date(2026, 1, d), 0.01) for d in (1, 2, 3)]
    merged, folded, pending = pp.merge_stale(chain, {date(2026, 1, 2), date(2026, 1, 3)})
    assert [d for d, _ in merged] == [date(2026, 1, 1)]
    assert merged[0][1] == pytest.approx(0.01)
    assert (folded, pending) == (0, 2)


def test_a_flow_on_a_closed_day_moves_to_the_next_session():
    calendar = [date(2026, 3, 6), date(2026, 3, 9)]
    buys, ends, moved, outside = pp.flows_on_calendar(
        [(date(2026, 3, 7), -10.0, "BUY"), (date(2026, 3, 10), 5.0, "SELL")], calendar
    )
    assert buys == {date(2026, 3, 9): 10.0}
    assert ends == {}
    assert (moved, outside) == (1, 1)


def test_an_incomplete_point_refuses_the_whole_chain():
    points = copy.deepcopy(FIXTURE["history"]["points"])
    points[40]["complete"] = False
    out = _build(points)
    assert out["unavailable_reason"] == "incomplete_valuation"
    assert out["incomplete_dates"] == [points[40]["date"]]
    assert "twr" not in out


def test_a_value_without_capital_is_an_undefined_return():
    chain, reason = pp.twr_chain({date(2026, 1, 2): 10.0}, {}, {})
    assert chain is None and reason == "undefined_return"


def test_a_liquidated_portfolio_skips_the_empty_sessions():
    values = {date(2026, 1, 1): 100.0, date(2026, 1, 2): 0.0, date(2026, 1, 3): 0.0, date(2026, 1, 4): 50.0}
    chain, reason = pp.twr_chain(
        values, {date(2026, 1, 1): 90.0, date(2026, 1, 4): 40.0}, {date(2026, 1, 2): 99.0}
    )
    assert reason is None
    assert [d.day for d, _ in chain] == [1, 2, 4]
    assert chain[1][1] == pytest.approx(99 / 100 - 1)
    assert chain[2][1] == pytest.approx(50 / 40 - 1)


def test_no_point_is_a_reason_not_an_error():
    out = _build([])
    assert out["unavailable_reason"] == "no_valuation"


# --- Seuils : le portefeuille réel est trop jeune, et c'est dit ------------------------


def test_every_estimator_below_its_threshold_is_null_with_both_counts(payload: dict):
    own = payload["portfolio"]
    assert own["volatility_annualized_pct"] == {
        "value": None,
        "unavailable_reason": "insufficient_history",
        "observations": 134,
        "observations_required": 189,
    }
    for key in ("sharpe", "sortino", "calmar"):
        assert own[key]["value"] is None
        assert own[key]["observations_required"] == 756
    assert own["var"]["levels"]["95"]["var_pct"] is None
    relative = payload["relative"]
    assert relative["observations"] == 131
    assert relative["beta"]["observations_required"] == 378
    assert relative["tracking_error_pct"]["observations_required"] == 189
    for key in ("information_ratio", "jensen_alpha_pct", "treynor"):
        assert relative[key]["value"] is None


def test_drawdown_has_no_threshold_and_reads_the_twr_wealth_index(payload: dict):
    chain = _hand_chain()[1:]
    stale = {date.fromisoformat(p["date"]) for p in _points() if p["stale_lines"]}
    level, peak, worst = 1.0, None, 0.0
    growth = 1.0
    for day, r in chain:
        growth *= 1 + r
        if day in stale:
            continue
        level *= growth
        growth = 1.0
        peak = level if peak is None else max(peak, level)
        worst = min(worst, level / peak - 1)
    block = payload["portfolio"]["drawdown"]
    assert block["max_drawdown_pct"] == pytest.approx(worst * 100, rel=1e-12)
    assert (block["peak_date"], block["trough_date"]) == ("2026-06-03", "2026-07-28")
    assert block["recovered"] is False
    assert round(block["max_drawdown_pct"], 2) == -20.66


# --- Les ratios, sur une série assez longue (réelle) -----------------------------------


def _long_returns() -> tuple[np.ndarray, np.ndarray]:
    """AAPL contre ^GSPC sur 5 ans : de quoi dépasser tous les seuils."""
    def load(name: str) -> dict[str, float]:
        path = Path(__file__).resolve().parent / "fixtures" / "risk_metrics" / name
        return json.loads(path.read_text(encoding="utf-8"))["closes"]

    a, i = load("AAPL.json"), load("IDX_GSPC.json")
    days = sorted(d for d in set(a) & set(i) if d >= "2021-09-16")
    pa = np.array([a[d] for d in days])
    pi = np.array([i[d] for d in days])
    return pa[1:] / pa[:-1] - 1, pi[1:] / pi[:-1] - 1


def test_relative_ratios_match_their_textbook_formulas():
    p, b = _long_returns()
    rf = np.full(len(p), 0.02 / 252)
    out = pp.relative_block(list(p), list(b), list(rf))
    beta = np.cov(p, b, ddof=1)[0, 1] / np.var(b, ddof=1)
    te = np.std(p - b, ddof=1) * math.sqrt(252)
    assert out["beta"]["value"] == pytest.approx(beta, rel=1e-9)
    assert out["correlation"]["value"] == pytest.approx(np.corrcoef(p, b)[0, 1], rel=1e-9)
    assert out["tracking_error_pct"]["value"] == pytest.approx(te * 100, rel=1e-9)
    assert out["information_ratio"]["value"] == pytest.approx((p - b).mean() * 252 / te, rel=1e-9)
    jensen = ((p - rf).mean() - beta * (b - rf).mean()) * 252
    assert out["jensen_alpha_pct"]["value"] == pytest.approx(jensen * 100, rel=1e-9)
    assert out["treynor"]["value"] == pytest.approx((p - rf).mean() * 252 / beta, rel=1e-9)


def test_own_ratios_match_their_textbook_formulas():
    p, _ = _long_returns()
    rf = np.full(len(p), 0.02 / 252)
    days = [date(2021, 9, 17) + timedelta(days=k) for k in range(len(p))]
    out = pp.own_block(list(zip(days, p)), list(rf), annualized_return=0.18)
    ex = p - rf
    assert out["volatility_annualized_pct"]["value"] == pytest.approx(
        p.std(ddof=1) * math.sqrt(252) * 100, rel=1e-9
    )
    assert out["sharpe"]["value"] == pytest.approx(ex.mean() / ex.std(ddof=1) * math.sqrt(252), rel=1e-9)
    downside = math.sqrt((np.minimum(ex, 0) ** 2).mean()) * math.sqrt(252)
    assert out["sortino"]["value"] == pytest.approx(ex.mean() * 252 / downside, rel=1e-9)
    wealth = np.cumprod(1 + p)
    mdd = (wealth / np.maximum.accumulate(wealth) - 1).min()
    assert out["calmar"]["value"] == pytest.approx(0.18 / abs(mdd), rel=1e-9)
    assert out["var"]["levels"]["99"]["var_pct"] is not None


def test_without_risk_free_the_rf_ratios_say_so_and_the_others_stay():
    p, b = _long_returns()
    out = pp.relative_block(list(p), list(b), None)
    assert out["jensen_alpha_pct"]["unavailable_reason"] == "risk_free_unavailable"
    assert out["treynor"]["unavailable_reason"] == "risk_free_unavailable"
    assert out["information_ratio"]["value"] is not None


def test_a_negative_beta_has_no_treynor():
    p, b = _long_returns()
    out = pp.relative_block(list(-p), list(b), list(np.zeros(len(p))))
    assert out["beta"]["value"] < 0
    assert out["treynor"]["unavailable_reason"] == "beta_not_positive"


# --- Benchmark et taux sans risque -----------------------------------------------------


def test_benchmark_twr_is_the_eur_price_ratio_from_the_prior_close(payload: dict):
    closes, fx = _bench(), _fx()

    def eur(day: date) -> float:
        p = closes[max(d for d in closes if d <= day)]
        r = fx[max(d for d in fx if d <= day)]
        return p / r

    first = date(2026, 3, 3)
    expected = eur(AS_OF) / eur(first - timedelta(days=1)) - 1
    block = payload["benchmark"]
    assert block["twr_cumulative_pct"] == pytest.approx(expected * 100, rel=1e-12)
    assert block["reference_close_date"] == "2026-03-02"
    assert block["price_series"] == "close_total_return"
    assert block["converted_to"] == "EUR"


def test_risk_free_is_estr_compounded_act_360_per_calendar_day():
    estr = _estr()
    start, end = date(2026, 3, 6), date(2026, 3, 9)  # vendredi -> lundi : 3 jours
    rate = dict(estr)[date(2026, 3, 6)]
    served = pp.risk_free_by_period(estr, [(start, end)])[0]
    assert served == pytest.approx((1 + rate / 36000) ** 3 - 1, rel=1e-12)


def test_risk_free_block_names_the_series_and_its_mean(payload: dict):
    rf = payload["risk_free"]
    window = [v for d, v in _estr() if date(2026, 3, 3) <= d <= AS_OF]
    assert rf["series"] == "EST.B.EU000A2X2A25.WT"
    assert rf["day_count"] == "ACT/360"
    assert rf["mean_annual_pct"] == pytest.approx(sum(window) / len(window))
    assert rf["unavailable_reason"] is None


def test_a_rate_before_the_first_publication_is_never_invented():
    assert pp.risk_free_by_period([(date(2026, 3, 5), 2.0)], [(date(2026, 3, 1), date(2026, 3, 6))]) is None


def test_a_silent_benchmark_nulls_the_relative_block_only():
    out = _build(benchmark_closes={})
    assert out["relative"] == {"unavailable_reason": "benchmark_unavailable"}
    assert out["benchmark"]["unavailable_reason"] == "benchmark_unavailable"
    assert out["twr"]["cumulative_pct"] is not None


def test_every_assumption_is_served(payload: dict):
    text = " ".join(payload["assumptions"])
    for needle in ("TWR", "€STR", "ACT/360", "Sharpe", "Jensen", "Treynor", "√252", "PAIEMENT"):
        assert needle in text, needle
    assert payload["method"]["flow_timing"] == {
        "BUY": "start_of_session",
        "SELL": "end_of_session",
        "DIVIDEND": "end_of_session",
    }


def test_the_payload_is_small(payload: dict):
    assert len(json.dumps(payload)) < 20_000


# --- Orchestration ---------------------------------------------------------------------


class _FakeYF:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def get_history(self, symbol: str, period: str = "max", interval: str = "1d", **_: Any):
        self.calls.append((symbol, period))
        return [{"Date": d, "Close": c} for d, c in FIXTURE["benchmark"]["closes"].items()]


class _FakeFX:
    async def get_eurusd_daily_series(self, period: str) -> dict[str, float]:
        return FIXTURE["fx_eurusd"]


class _FakeECB:
    def __init__(self) -> None:
        self.starts: list[date] = []

    async def get_series_observations(self, key: str, last_n: Any = None, *, start_period: date):
        self.starts.append(start_period)
        rows = FIXTURE["estr"]
        return {
            "dataSets": [{"series": {"0": {"observations": {str(i): [v] for i, (_, v) in enumerate(rows)}}}}],
            "structure": {"dimensions": {"observation": [{"values": [{"id": d} for d, _ in rows]}]}},
        }


class _Service(PortfolioService):
    def __init__(self) -> None:
        super().__init__(cache=None, fx=_FakeFX(), yfinance=_FakeYF())
        self.history_until: date | None = None

    async def get_portfolio_history(self, db: Any, *, until: date | None = None) -> dict[str, Any]:
        self.history_until = until
        return FIXTURE["history"]

    async def _load_transactions(self, db: Any) -> list[dict[str, Any]]:
        return FIXTURE["transactions"]

    async def get_portfolio_summary(self, db: Any, *, valuation_date: date | None = None):
        return {"totals": {"xirr": 0.1731265200718074, "xirr_window_days": 198, "xirr_valuation_date": "2026-09-17"}}


def test_the_service_bounds_history_reads_the_xirr_and_loads_estr():
    service = _Service()
    ecb = _FakeECB()
    out = run(service.get_portfolio_performance(None, ecb, as_of=AS_OF))

    assert service.history_until == AS_OF
    # Le benchmark d'abord, puis (lot 18-1) les séries des lignes que le pont
    # relit par `_history_inputs`, le chemin de la courbe — en cache derrière
    # `get_history` en production. Toutes bornées à la même période, jamais `max`.
    assert service.yfinance.calls[0] == ("ISDW.L", "1y")
    assert {period for _, period in service.yfinance.calls} == {"1y"}
    assert "ISDW.L" not in {s for s, _ in service.yfinance.calls[1:]}
    assert ecb.starts == [date(2026, 3, 3) - timedelta(days=14)]
    assert out["money_weighted"]["xirr"] == 0.1731265200718074
    assert out["money_weighted"]["source"] == "/portfolio/summary"
    assert out["history_source"]["price_series"] == "close_split_adjusted_only"
    assert out["fx_source"] == "yfinance"
    assert out["twr"]["cumulative_pct"] == pytest.approx(_build()["twr"]["cumulative_pct"], rel=1e-12)


def test_the_service_without_ecb_serves_the_twr_and_names_the_missing_rate():
    out = run(_Service().get_portfolio_performance(None, None, as_of=AS_OF))
    assert out["risk_free"]["unavailable_reason"] == "risk_free_unavailable"
    assert out["twr"]["cumulative_pct"] is not None


def test_the_service_with_no_transaction_is_a_200_reason():
    class Empty(_Service):
        async def get_portfolio_history(self, db: Any, *, until: date | None = None):
            return {"points": [], "unavailable_reason": "no_transaction"}

        async def _load_transactions(self, db: Any):
            return []

    out = run(Empty().get_portfolio_performance(None, None, as_of=AS_OF))
    assert out["unavailable_reason"] == "no_transaction"
    assert out["money_weighted"]["source"] == "/portfolio/summary"
    # Le bloc du pont est toujours servi, avec la raison de la performance.
    assert out["bridge"]["unavailable_reason"] == "no_transaction"


# --- D91-2 : les deux TWR arrêtés à la même séance -----------------------------------
#
# Mesuré le 2026-12-05 à 06:16 UTC au MCP : `as_of` 2026-12-04, la courbe porte
# AIXA et AIXA.DE reportées (Xetra a coté, −2,81 % à la cotation officielle) et
# ISDW.L n'a pas de clôture du 04 (Londres a coté, −1,58 %). Le TWR composait le
# 04 des lignes américaines contre un indice plat : `active_gap_pp` 18,06.


def _tail(stale_last: list[str]) -> list[dict]:
    days = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    return [
        {"date": d, "value_eur": 100.0, "complete": True,
         "stale_lines": stale_last if d == days[-1] else []}
        for d in days
    ]


def _closes(*days: str) -> dict[date, float]:
    return {date.fromisoformat(d): 64.0 for d in days}


def _always(*_: Any) -> bool:
    return True


def _never(*_: Any) -> bool:
    return False


def test_a_line_and_the_index_behind_move_the_comparison_to_the_last_common_session():
    seen: list[tuple] = []

    def line_missed(ticker: str, last: date, day: date) -> bool:
        seen.append((ticker, last, day))
        return True

    out = pp.settled_session(
        _tail(["AIXA", "AIXA.DE"]), date(2026, 12, 4),
        benchmark_closes=_closes("2026-12-02", "2026-12-03"),
        line_missed=line_missed, benchmark_missed=_always,
    )
    assert out["requested_session"] == "2026-12-04"
    assert out["settled_session"] == "2026-12-03"
    assert out["sessions_excluded"] == [
        {"date": "2026-12-04", "lines_behind": ["AIXA", "AIXA.DE"], "benchmark_behind": True}
    ]
    assert out["complete"] is False
    # Jugée depuis SA dernière clôture fraîche, pas depuis la veille supposée.
    assert seen == [("AIXA", date(2026, 12, 3), date(2026, 12, 4)),
                    ("AIXA.DE", date(2026, 12, 3), date(2026, 12, 4))]


def test_the_index_alone_behind_is_enough():
    out = pp.settled_session(
        _tail([]), date(2026, 12, 4),
        benchmark_closes=_closes("2026-12-03"),
        line_missed=_always, benchmark_missed=_always,
    )
    assert out["settled_session"] == "2026-12-03"
    assert out["sessions_excluded"][0]["lines_behind"] == []


def test_a_holiday_is_not_a_late_close():
    # Férié de Londres et de Francfort : les reports sont des valeurs justes.
    out = pp.settled_session(
        _tail(["AIXA"]), date(2026, 12, 4),
        benchmark_closes=_closes("2026-12-03"),
        line_missed=_never, benchmark_missed=_never,
    )
    assert out["settled_session"] == "2026-12-04"
    assert out["sessions_excluded"] == []
    assert out["complete"] is True


def test_a_hole_inside_the_index_series_is_not_a_late_close():
    # Une clôture POSTÉRIEURE existe : la séance manquante est un trou de la
    # source (fixture du 2026-09-17), pas une clôture pas encore écrite.
    out = pp.settled_session(
        _tail([]), date(2026, 12, 4),
        benchmark_closes=_closes("2026-12-03", "2026-12-07"),
        line_missed=_always, benchmark_missed=_always,
    )
    assert out["settled_session"] == "2026-12-04"


def test_an_exchange_that_cannot_be_judged_is_named_and_cuts_nothing():
    out = pp.settled_session(
        _tail(["RIO.L"]), date(2026, 12, 4),
        benchmark_closes=_closes("2026-12-04"),
        line_missed=lambda *_: None, benchmark_missed=_always,
    )
    assert out["settled_session"] == "2026-12-04"
    assert out["lines_not_checked"] == [
        {"date": "2026-12-04", "ticker": "RIO.L", "reason": "exchange_not_judged"}
    ]
    assert out["complete"] is None


def test_a_silent_index_is_not_judged_and_cuts_nothing():
    out = pp.settled_session(
        _tail([]), date(2026, 12, 4), benchmark_closes={},
        line_missed=_always, benchmark_missed=_always,
    )
    assert out["settled_session"] == "2026-12-04"
    assert out["benchmark_not_checked"] == "no_series"
    assert out["complete"] is None


def test_the_service_compares_both_twr_at_the_last_common_session():
    # Le dernier point de la fixture (16/09) porte AIXA reportée, et la série
    # de l'indice s'arrête au 15/09 : la comparaison entière recule au 15/09.
    history = copy.deepcopy(FIXTURE["history"])
    history["points"] = [p for p in history["points"] if p["date"] <= AS_OF.isoformat()]
    history["points"][-1]["stale_lines"] = ["AIXA"]
    closes = {d: c for d, c in FIXTURE["benchmark"]["closes"].items() if d < AS_OF.isoformat()}

    class Late(_Service):
        def __init__(self) -> None:
            super().__init__()

            class YF(_FakeYF):
                async def get_history(self, symbol: str, period: str = "max", interval: str = "1d", **_: Any):
                    rows = await super().get_history(symbol, period, interval)
                    return [r for r in rows if r["Date"] in closes] if symbol == "ISDW.L" else rows

                async def get_info(self, symbol: str) -> dict[str, Any]:
                    return {"exchangeTimezoneName": "Europe/Berlin"}

            self.yfinance = YF()

        async def get_portfolio_history(self, db: Any, *, until: date | None = None):
            return history

    out = run(Late().get_portfolio_performance(None, None, as_of=AS_OF))
    previous = date(2026, 9, 15)
    assert out["as_of"] == previous.isoformat()
    assert out["session_check"]["requested_session"] == AS_OF.isoformat()
    assert out["session_check"]["sessions_excluded"] == [
        {"date": AS_OF.isoformat(), "lines_behind": ["AIXA"], "benchmark_behind": True}
    ]
    expected = _build(history["points"], as_of=previous, benchmark_closes=parse_closes(
        [{"Date": d, "Close": c} for d, c in closes.items()]), estr=None)
    assert out["twr"]["cumulative_pct"] == pytest.approx(expected["twr"]["cumulative_pct"], rel=1e-12)
    assert out["benchmark"]["twr_cumulative_pct"] == pytest.approx(
        expected["benchmark"]["twr_cumulative_pct"], rel=1e-12)
    assert out["coverage"]["pending_tail_sessions"] == 0
    assert out["shape_version"] == "v6"


def test_the_service_on_a_settled_session_names_it_complete():
    out = run(_Service().get_portfolio_performance(None, None, as_of=AS_OF))
    # Fixture : la série de l'indice saute le 16/09 mais porte le 17/09.
    assert out["session_check"]["settled_session"] == AS_OF.isoformat()
    assert out["session_check"]["sessions_excluded"] == []
    assert out["as_of"] == AS_OF.isoformat()


def test_the_route_is_registered():
    from app.routes.portfolio import router

    assert "/api/v1/portfolio/performance" in {r.path for r in router.routes}

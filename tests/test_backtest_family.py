"""Lot 6b-1 — le moteur pur du backtest de la famille.

Tout est hors réseau et sur séries SYNTHÉTIQUES à valeur connue : aucun
rendement d'actif réel n'est lu avant le passage unique du lot 6b-2
(`docs/phase0/backtest-famille.md`). Chaque test ferme une porte par où le
futur, une valeur inventée ou un doublon entrerait dans le résultat.
"""

import math
from datetime import date, timedelta

import numpy as np
import pytest

from app.services import backtest_family as bf

SYMBOLS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")


def _sessions(n: int, first: date = date(2000, 1, 3)) -> list[date]:
    out, day = [], first
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def _closes(days, returns_by_symbol):
    """Clôtures à partir de 100, rendement `returns_by_symbol[s][j]` à la séance j+1."""
    out = {}
    for s, r in returns_by_symbol.items():
        level, series = 100.0, {days[0]: 100.0}
        for j, day in enumerate(days[1:]):
            level *= 1.0 + r[j]
            series[day] = level
        out[s] = series
    return out


def _noise(n, scales, seed=7):
    rng = np.random.default_rng(seed)
    return {s: rng.standard_normal(n - 1) * sc for s, sc in zip(SYMBOLS, scales)}


def _rates(days, pct=5.0):
    return {d: pct for d in days}


def _calm(days):
    return {d: False for d in bf.fridays(days[0], days[-1])}


N = 420  # 252 de chauffe, puis ~8 mois mesurés
DAYS = _sessions(N)


def test_family_is_the_phase0_family():
    assert len(bf.MEMBERS) == 8
    assert bf.BENCHMARK == "equal/none/none"
    assert bf.BENCHMARK in bf.MEMBERS


def test_month_ends_never_include_the_open_month():
    days = [date(2024, 1, 30), date(2024, 1, 31), date(2024, 2, 1), date(2024, 2, 2)]
    assert bf.month_end_indices(days) == {1}


def test_aligned_returns_drops_a_session_for_every_line_and_counts_it():
    days = _sessions(5)
    closes = {"A": {d: 100.0 + i for i, d in enumerate(days)},
              "B": {d: 50.0 for d in days}}
    del closes["B"][days[2]]
    common, symbols, rets, dropped = bf.aligned_returns(closes)
    assert dropped == 1
    assert days[2] not in common
    # Le rendement suivant couvre les deux séances, pour A comme pour B.
    assert rets[1][0] == pytest.approx(103.0 / 101.0 - 1)


def test_equal_returns_make_every_risky_member_one_candidate():
    # Neuf lignes identiques : 1/σ = 1/N, le plafond ne mord pas, et seul le
    # filtre (jamais déclenché ici) pourrait distinguer — il ne le fait pas.
    r = np.random.default_rng(1).standard_normal(N - 1) * 0.01
    closes = _closes(DAYS, {s: r for s in SYMBOLS})
    out = bf.run_family(closes, _rates(DAYS), _calm(DAYS), spa_reps=50)
    assert out["candidates_distinct"] == []
    assert out["duplicates"][bf.BENCHMARK] == list(bf.MEMBERS)
    assert out["spa"] is None
    bench = np.array(out["returns"][bf.BENCHMARK])
    np.testing.assert_allclose(bench, r[-len(bench):], atol=1e-14)


def test_inverse_vol_weights_follow_one_over_sigma_with_no_cap():
    sigma = np.array([10.0, 20.0, 20.0, 20.0, 20.0, 20.0, 20.0, 20.0, 40.0])
    w, binding = bf.target_weights("inverse_vol", "none", sigma, SYMBOLS)
    inv = 1 / sigma
    np.testing.assert_allclose(w, inv / inv.sum(), atol=1e-7)
    assert binding == []
    assert w[0] > bf.LINE_CAP  # 0,2105 : le plafond mordrait ici


def test_line_cap_binds_at_twenty_percent_and_redistributes():
    sigma = np.array([10.0, 20.0, 20.0, 20.0, 20.0, 20.0, 20.0, 20.0, 40.0])
    w, binding = bf.target_weights("inverse_vol", "line_20", sigma, SYMBOLS)
    assert w[0] == pytest.approx(0.20, abs=1e-8)
    assert w.sum() == pytest.approx(1.0)
    assert binding == ["line:XLB"]


def test_infeasible_cap_is_refused_not_left_uninvested():
    with pytest.raises(ValueError, match="infaisable"):
        bf.target_weights("equal", "line_20", np.ones(3), ("A", "B", "C"))


def test_cap_binding_separates_candidates_four_and_five():
    scales = [0.002] + [0.01] * 7 + [0.02]  # XLB très calme : 1/σ > 20 %
    closes = _closes(DAYS, _noise(N, scales))
    out = bf.run_family(closes, _rates(DAYS), _calm(DAYS), spa_reps=50)
    st = out["strategies"]
    assert st["inverse_vol/line_20/none"]["cap_binding_rebalances"] > 0
    assert st["inverse_vol/none/none"]["cap_binding_rebalances"] == 0
    assert "inverse_vol/line_20/none" in out["candidates_distinct"]
    assert "inverse_vol/none/none" in out["candidates_distinct"]
    # Aucun stress : chaque variante filtrée EST sa variante non filtrée.
    assert out["duplicates"]["inverse_vol/none/none"] == [
        "inverse_vol/none/none", "inverse_vol/none/stress_cash"]
    assert out["spa"]["k"] == 2


def test_sigma_is_rolling_and_never_reads_the_future():
    # XLB devient 10 fois plus volatile APRÈS la première fin de mois mesurée :
    # le poids de la première décision ne doit pas le savoir.
    noise = _noise(N, [0.01] * 9)
    first = min(m for m in bf.month_end_indices(DAYS) if m >= bf.SIGMA_WINDOW)
    noise["XLB"][first:] *= 10
    calm = bf.run_family(_closes(DAYS, _noise(N, [0.01] * 9)), _rates(DAYS),
                         _calm(DAYS), spa_reps=50)
    shocked = bf.run_family(_closes(DAYS, noise), _rates(DAYS), _calm(DAYS),
                            spa_reps=50)
    # Jusqu'à la fin de mois suivante, mêmes poids : les rendements ne diffèrent
    # que par la ligne choquée, au poids de la PREMIÈRE décision.
    a = calm["returns"]["inverse_vol/none/none"][0]
    b = shocked["returns"]["inverse_vol/none/none"][0]
    w0 = (b - a) / (noise["XLB"][first] - noise["XLB"][first] / 10)
    assert w0 == pytest.approx(1 / 9, rel=0.2)


def test_stress_moves_to_cash_from_the_next_session_at_yesterdays_rate():
    closes = _closes(DAYS, _noise(N, [0.01] * 9))
    signals = _calm(DAYS)
    first = min(m for m in bf.month_end_indices(DAYS) if m >= bf.SIGMA_WINDOW)
    friday = next(f for f in sorted(signals) if f > DAYS[first + 30])
    for f in signals:
        if f >= friday:
            signals[f] = True
    rates = _rates(DAYS, 5.0)
    out = bf.run_family(closes, rates, signals, spa_reps=50)
    dates = [date.fromisoformat(d) for d in out["dates"]]
    r = out["returns"]["equal/none/stress_cash"]
    b = out["returns"][bf.BENCHMARK]
    k = dates.index(friday)
    # Le vendredi lui-même est encore investi : décidé à la clôture de la veille.
    assert r[k] == pytest.approx(b[k], abs=1e-15)
    # Dès la séance suivante, la trésorerie au taux de la veille / 252.
    assert r[k + 1] == pytest.approx(0.05 / 252, abs=1e-15)
    assert r[-1] == pytest.approx(0.05 / 252, abs=1e-15)
    st = out["strategies"]["equal/none/stress_cash"]
    assert 0 < st["stressed_share"] < 1
    # Une sortie complète = une rotation d'un aller de 1, plus les fins de mois.
    assert st["turnover_annual"] > out["strategies"][bf.BENCHMARK]["turnover_annual"]


def test_missing_signal_keeps_previous_state_and_is_counted():
    closes = _closes(DAYS, _noise(N, [0.01] * 9))
    signals = _calm(DAYS)
    late = [f for f in sorted(signals) if f > DAYS[300]]
    signals[late[0]] = True
    signals[late[1]] = None  # ajustement sans résultat : on reste en trésorerie
    out = bf.run_family(closes, _rates(DAYS), signals, spa_reps=50)
    dates = [date.fromisoformat(d) for d in out["dates"]]
    r = out["returns"]["equal/none/stress_cash"]
    k = dates.index(late[1])
    assert r[k + 1] == pytest.approx(0.05 / 252, abs=1e-15)
    assert out["signal_missing_dates"] == 1


def test_stale_cash_rate_is_refused_not_carried():
    closes = _closes(DAYS, _noise(N, [0.01] * 9))
    signals = {f: True for f in bf.fridays(DAYS[0], DAYS[-1])}
    rates = {d: 5.0 for d in DAYS[:260]}  # le taux s'arrête en pleine fenêtre
    with pytest.raises(ValueError, match="DGS3MO muet"):
        bf.run_family(closes, rates, signals, spa_reps=50)


def test_benchmark_alone_never_needs_a_cash_rate():
    closes = _closes(DAYS, _noise(N, [0.01] * 9))
    out = bf.run_family(closes, {}, _calm(DAYS), spa_reps=50)
    assert out["observations"] > 0


def test_window_waits_for_a_known_regime_state():
    closes = _closes(DAYS, _noise(N, [0.01] * 9))
    fr = bf.fridays(DAYS[0], DAYS[-1])
    signals = {f: (None if f < DAYS[340] else False) for f in fr}
    out = bf.run_family(closes, _rates(DAYS), signals, spa_reps=50)
    assert date.fromisoformat(out["evaluation_start"]) > DAYS[340]
    # Les huit membres sur les MÊMES séances.
    lengths = {len(v) for v in out["returns"].values()}
    assert lengths == {out["observations"]}


def test_spa_rejects_a_large_known_edge():
    rng = np.random.default_rng(3)
    n = 2000
    bench = rng.standard_normal(n) * 0.01
    edge = bench + 0.002 + rng.standard_normal(n) * 0.002  # IR ≈ 15
    noise = bench + rng.standard_normal(n) * 0.002
    shown = bf.spa_test(bench, {"edge": edge, "noise": noise}, reps=200)
    assert shown["rejected"] is True
    assert shown["conclusion"] == bf.CONCLUSION_SHOWN
    assert shown["k"] == 2 and shown["observations"] == n
    assert shown["pvalue_type"] == "consistent"
    assert set(shown["pvalues"]) == {"lower", "consistent", "upper"}


def test_spa_never_says_does_not_beat():
    rng = np.random.default_rng(4)
    bench = rng.standard_normal(500) * 0.01
    worse = bench - 0.001
    out = bf.spa_test(bench, {"worse": worse}, reps=200)
    assert out["rejected"] is False
    assert out["conclusion"] == "not_demonstrated"


def test_min_detectable_ir_matches_phase0_analytic_bound():
    # Phase 0 §4 : 6 233 séances pour 80 % à IR 0,5 (test t, un candidat).
    assert bf.min_detectable_ir(6233) == pytest.approx(0.5, abs=1e-3)
    assert bf.min_detectable_ir(0) is None


def test_identical_series_has_no_information_ratio():
    r = np.random.default_rng(5).standard_normal(100) * 0.01
    assert bf._active(r, r)["information_ratio"] is None


def test_stress_signal_refits_on_published_observations_only():
    rows = [((date(2020, 1, 3) + timedelta(days=7 * i)).isoformat(), float(i))
            for i in range(10)]
    seen = {}

    def fit(visible):
        seen[len(seen)] = visible[-1][0] if visible else None
        last = visible[-1][1] if visible else None
        return {"regime": None if last is None else
                ("stressed" if last >= 5 else "calm")}

    decisions = [date(2020, 2, 7), date(2020, 2, 14)]  # observations 5 et 6
    out = bf.stress_signal_as_of(rows, decisions, publication_lag_days=5, fit=fit)
    # Au 7 février, l'observation du 7 n'est pas publiée : la dernière vue est
    # celle du 31 janvier (indice 4) — le futur d'une semaine n'entre pas.
    assert seen[0] == "2020-01-31"
    assert out[date(2020, 2, 7)] is False
    assert seen[1] == "2020-02-07"
    assert out[date(2020, 2, 14)] is True


def test_stress_signal_passes_through_a_failed_fit_as_null():
    rows = [("2020-01-03", 1.0)]
    out = bf.stress_signal_as_of(rows, [date(2020, 1, 31)], 5,
                                 fit=lambda v: {"regime": None})
    assert out[date(2020, 1, 31)] is None


def test_fridays_are_fridays():
    fr = bf.fridays(date(2026, 11, 1), date(2026, 11, 30))
    assert [f.day for f in fr] == [6, 13, 20, 27]
    assert all(f.weekday() == 4 for f in fr)


def test_no_member_reads_a_return_before_its_decision():
    # Une ligne explose le JOUR de la première séance mesurée : la référence en
    # prend 1/9, pas plus, et pas la veille.
    noise = _noise(N, [0.01] * 9)
    first = min(m for m in bf.month_end_indices(DAYS) if m >= bf.SIGMA_WINDOW)
    base = bf.run_family(_closes(DAYS, noise), _rates(DAYS), _calm(DAYS),
                         spa_reps=50)
    noise["XLE"][first] += 0.9
    jump = bf.run_family(_closes(DAYS, noise), _rates(DAYS), _calm(DAYS),
                         spa_reps=50)
    d = np.array(jump["returns"][bf.BENCHMARK]) - np.array(base["returns"][bf.BENCHMARK])
    assert d[0] == pytest.approx(0.9 / 9, rel=1e-9)
    assert base["evaluation_start"] == jump["evaluation_start"]
    assert math.isfinite(d[1])

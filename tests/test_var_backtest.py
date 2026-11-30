"""Lot 17-1 — la VaR 95 % servie, rejouée hors échantillon et servie.

Hors réseau. Trois juges, tous fixés AVANT le code (Phase 0,
`docs/phase0/var-backtest.md` §7) :

- les trois cas R 4.6.1 / rugarch 1.5.6 que le test d'arch 9 transcrit
  (`docs/phase0/var-backtest-references.json`) ;
- la Table 2 de Bâle (BCBS 1996 : 250 jours, p = 0,01, vert 0-4, jaune 5-9,
  rouge 10+) ;
- le gel de la série servie (`docs/phase0/var-backtest-series.json`), qui doit
  redonner les chiffres de la Phase 0 : 15 et 16 exceptions sur 291 jours.

Et deux pièges nommés : `traffic_light` d'arch prend `p = 0.01` par défaut
(celui d'une VaR 99 %, rouge à coup sûr sur une VaR 95 % juste), et un test sur
100 jours ne voit rien (puissance 55 % contre une VaR dépassée une fois sur 10).
"""

from __future__ import annotations

import inspect
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from app.services import var_backtest as vb
from app.services.risk import covariance_block
from app.services.risk_metrics import MIN_SESSIONS_DISPERSION, REASON_INSUFFICIENT_HISTORY

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
REFERENCES = json.loads((PHASE0 / "var-backtest-references.json").read_text(encoding="utf-8"))
FROZEN = json.loads((PHASE0 / "var-backtest-series.json").read_text(encoding="utf-8"))


def _sessions(n: int) -> list[date]:
    start = date(2024, 1, 1)
    return [start + timedelta(days=i) for i in range(n)]


@pytest.mark.parametrize("name", sorted(REFERENCES["cases"]))
def test_the_port_matches_rugarch_on_the_three_cases_arch_transcribes(name):
    case = REFERENCES["cases"][name]
    flags = [-r > v for r, v in zip(case["returns"], case["var"])]
    assert sum(flags) == case["nexc"]

    uc = vb.lr_pof(sum(flags), len(flags), case["p"])
    ind = vb.lr_independence(flags)
    assert uc == pytest.approx(case["rugarch_uc"][0], abs=1e-12)
    assert float(stats.chi2.sf(uc, 1)) == pytest.approx(case["rugarch_uc"][1], abs=1e-12)
    assert ind == pytest.approx(case["rugarch_ind"], abs=1e-12)
    assert uc + ind == pytest.approx(case["rugarch_cc"][0], abs=1e-12)
    assert float(stats.chi2.sf(uc + ind, 2)) == pytest.approx(case["rugarch_cc"][1], abs=1e-12)


def test_basel_table_2_zones_at_250_days_and_p_001():
    zones = [
        vb.traffic_light([True] * k + [False] * (250 - k), 0.01, 250)["zone"]
        for k in range(16)
    ]
    assert zones == ["green"] * 5 + ["yellow"] * 5 + ["red"] * 6


def test_traffic_light_has_no_default_probability():
    """Le piège d'arch : un défaut à 0,01 ferait passer une VaR 95 % au rouge."""
    signature = inspect.signature(vb.traffic_light)
    assert all(
        param.default is inspect.Parameter.empty for param in signature.parameters.values()
    )


@pytest.mark.parametrize(
    "block, exceptions, kupiec_p, basel_exceptions",
    [("portfolio", 15, 0.904124, 12), ("portfolio_eur", 16, 0.701, 14)],
)
def test_the_served_block_replays_phase0_on_the_frozen_series(
    block, exceptions, kupiec_p, basel_exceptions
):
    returns = FROZEN["blocks"][block]["returns"]
    sessions = [date.fromisoformat(s) for s in FROZEN["blocks"][block]["sessions"]]
    served = vb.var_backtest(returns, sessions)

    assert served["unavailable_reason"] is None
    assert served["tested_days"] == 291
    assert served["first_tested_session"] == "2025-09-25"
    assert served["last_tested_session"] == "2026-11-27"
    assert served["exceptions"] == exceptions
    assert served["expected_exceptions"] == pytest.approx(14.55)
    assert served["kupiec"]["pvalue"] == pytest.approx(kupiec_p, abs=1e-3)
    assert served["basel"]["zone"] == "green"
    assert served["basel"]["exceptions"] == basel_exceptions
    assert served["basel"]["p"] == 0.05
    assert served["basel"]["window"] == 250
    # La région d'acceptation et la puissance de la Phase 0 §6.
    assert served["acceptance"]["exceptions_from"] == 8
    assert served["acceptance"]["exceptions_to"] == 22
    assert served["power"]["0.075"] == pytest.approx(0.428, abs=1e-3)
    assert served["power"]["0.1"] == pytest.approx(0.905, abs=1e-3)

    # Le piège, mesuré : à p = 0,01 la même série serait rouge.
    flags = vb.exception_flags(returns)
    assert vb.traffic_light(flags, 0.01, 250)["zone"] == "red"


def test_the_backtest_is_null_and_named_below_250_tested_days():
    """À 100 jours, une VaR dépassée une fois sur 10 passe le test une fois sur deux."""
    rng = np.random.default_rng(17)
    n_min = MIN_SESSIONS_DISPERSION + vb.MIN_TESTED_DAYS
    returns = list(rng.normal(0, 0.01, n_min))

    below = vb.var_backtest(returns[:-1], _sessions(n_min - 1))
    assert below["unavailable_reason"] == REASON_INSUFFICIENT_HISTORY
    assert below["tested_days"] == vb.MIN_TESTED_DAYS - 1
    assert below["tested_days_required"] == vb.MIN_TESTED_DAYS
    for field in ("exceptions", "kupiec", "basel", "acceptance", "power", "first_tested_session"):
        assert below[field] is None, field

    at = vb.var_backtest(returns, _sessions(n_min))
    assert at["unavailable_reason"] is None
    assert at["tested_days"] == vb.MIN_TESTED_DAYS

    # Sous la fenêtre elle-même : zéro jour testé, jamais un nombre négatif.
    assert vb.var_backtest(returns[:10], _sessions(10))["tested_days"] == 0


def test_an_exception_is_a_loss_strictly_above_the_var():
    """Convention d'arch 9 : `−r_t > VaR_t`. Une perte ÉGALE n'est pas une exception."""
    window = [0.01 * (i % 7 - 3) for i in range(MIN_SESSIONS_DISPERSION)]
    # Le rendement même qui fait la VaR (k = ⌈0,05 × 189⌉ = 10) : perte égale.
    at_var = sorted(window)[9]
    assert -at_var * 100 == vb.historical_var(window, 0.95)["var_pct"]
    equal = window + [at_var]
    above = window + [at_var - 1e-6]
    assert vb.exception_flags(equal) == [False]
    assert vb.exception_flags(above) == [True]


def test_covariance_block_serves_the_backtest_of_the_same_weighted_series():
    """Aucune seconde construction : le backtest lit `weights @ matrix`."""
    rng = np.random.default_rng(5)
    n = 500
    sessions = _sessions(n)
    returns = {
        t: dict(zip(sessions, rng.normal(0, 0.012, n))) for t in ("AAA", "BBB")
    }
    weights = {"AAA": 0.7, "BBB": 0.3}
    block = covariance_block(returns, weights, ["AAA", "BBB"])
    served = block["value_at_risk"]["backtest"]

    series = [0.7 * returns["AAA"][d] + 0.3 * returns["BBB"][d] for d in sessions]
    expected = vb.var_backtest(series, sessions)
    assert served["exceptions"] == expected["exceptions"]
    assert served["tested_days"] == n - MIN_SESSIONS_DISPERSION
    assert served["basis"] == "current_weights_applied_to_history"
    assert served["window_kind"] == "rolling"
    assert served["window"] == MIN_SESSIONS_DISPERSION
    assert served["level"] == 0.95

"""La VaR 95 % servie, rejouée hors échantillon (lot 17-1).

Pour chaque séance `t` après les 189 premières, la VaR 95 % est recalculée sur
les 189 séances qui la précèdent (`historical_var`, la fonction servie) puis
comparée à la perte réalisée en `t`. Exception : `−r_t > VaR_t`, au sens
strict, comme arch 9.

CE N'EST PAS LA VaR ANNONCÉE jour après jour : aucune VaR passée n'est gardée.
C'est la méthode servie appliquée aux POIDS ACTUELS sur l'historique de cette
composition (`basis`), et le payload le dit.

Kupiec, Christoffersen et le feu de Bâle sont recopiés d'arch 9.0.0
(`arch/univariate/backtest.py`, licence NCSA) : le dépôt épingle arch 8.0.0,
qui ne les a pas. Portage jugé en Phase 0 contre rugarch (écart 1,42e-14) et
la Table 2 de Bâle (`docs/phase0/var-backtest.md` §3).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Sequence

import numpy as np
from scipy import stats
from scipy.special import xlogy

from app.services.risk_metrics import (
    MIN_SESSIONS_DISPERSION,
    REASON_INSUFFICIENT_HISTORY,
    historical_var,
)

LEVEL = 0.95
EXCEPTION_PROBABILITY = 0.05
WINDOW = MIN_SESSIONS_DISPERSION
# Servi à partir de 250 jours testés : à 100 jours, une VaR dépassée une fois
# sur 10 passe Kupiec une fois sur deux (puissance 55 %, Phase 0 §6).
MIN_TESTED_DAYS = 250
TEST_SIZE = 0.05
BASEL_WINDOW = 250
# BCBS 1996 : jaune dès que P(X ≤ x) atteint 95 %, rouge à 99,99 %.
BASEL_YELLOW, BASEL_RED = 0.95, 0.9999
# Taux d'exception réels contre lesquels la puissance est servie.
POWER_ALTERNATIVES: tuple[float, ...] = (0.075, 0.10)
BASIS = "current_weights_applied_to_history"


def lr_pof(exceptions: int, nobs: int, p: float) -> float:
    """Kupiec : `_lr_pof` d'arch 9, `xlogy` donnant 0·log 0 = 0."""
    x, t = float(exceptions), float(nobs)
    stat = 2.0 * (xlogy(x, x / (t * p)) + xlogy(t - x, (t - x) / (t * (1.0 - p))))
    return max(float(stat), 0.0)


def lr_independence(flags: Sequence[bool]) -> float:
    """Christoffersen (1998), chaîne de Markov d'ordre 1 : `_lr_independence`."""
    prev, cur = flags[:-1], flags[1:]
    n11 = float(sum(a and b for a, b in zip(prev, cur)))
    n10 = float(sum(a and not b for a, b in zip(prev, cur)))
    n01 = float(sum((not a) and b for a, b in zip(prev, cur)))
    n00 = float(sum((not a) and (not b) for a, b in zip(prev, cur)))
    from_clear, from_exc = n00 + n01, n10 + n11
    pooled = (n01 + n11) / (from_clear + from_exc)
    pi01 = n01 / from_clear if from_clear > 0 else 0.0
    pi11 = n11 / from_exc if from_exc > 0 else 0.0
    markov = xlogy(n00, 1 - pi01) + xlogy(n01, pi01) + xlogy(n10, 1 - pi11) + xlogy(n11, pi11)
    iid = xlogy(n00 + n10, 1 - pooled) + xlogy(n01 + n11, pooled)
    return max(float(2.0 * (markov - iid)), 0.0)


def traffic_light(flags: Sequence[bool], p: float, window: int) -> dict[str, Any]:
    """Zone de Bâle des `window` dernières séances : `traffic_light` d'arch 9.

    SANS valeur par défaut pour `p` : celle d'arch (0,01) est celle d'une VaR
    99 %, et met notre VaR 95 % au rouge (12 exceptions sur 250 en USD, 14 en
    EUR, alors que Kupiec ne rejette pas : Phase 0 §5).
    """
    count = int(sum(flags[-window:]))
    probability = float(stats.binom.cdf(count, window, p))
    if count == 0 or probability < BASEL_YELLOW:
        zone = "green"
    elif probability < BASEL_RED:
        zone = "yellow"
    else:
        zone = "red"
    return {
        "zone": zone, "exceptions": count, "window": window, "p": p,
        "probability": probability,
        "type1_error": float(stats.binom.sf(count - 1, window, p)),
    }


def kupiec_power(nobs: int, p: float, alternatives: Sequence[float]) -> dict[str, Any]:
    """Région d'acceptation, taille exacte et puissance de Kupiec (loi binomiale)."""
    critical = float(stats.chi2.ppf(1 - TEST_SIZE, 1))
    counts = np.arange(nobs + 1)
    reject = np.array([lr_pof(int(x), nobs, p) > critical for x in counts])
    accept = counts[~reject]

    def rejection_probability(q: float) -> float:
        return float(stats.binom.pmf(counts[reject], nobs, q).sum())

    return {
        "nobs": nobs, "p": p, "size_nominal": TEST_SIZE, "critical_value": critical,
        "accept_exceptions_from": int(accept.min()), "accept_exceptions_to": int(accept.max()),
        "size_exact": rejection_probability(p),
        "power": {f"{q:g}": rejection_probability(q) for q in alternatives},
    }


def exception_flags(returns: Sequence[float]) -> list[bool]:
    """Une exception par séance testée : VaR glissante sur les `WINDOW` d'avant."""
    return [
        -returns[t] * 100 > historical_var(returns[t - WINDOW:t], LEVEL)["var_pct"]
        for t in range(WINDOW, len(returns))
    ]


def var_backtest(returns: Sequence[float], sessions: Sequence[date]) -> dict[str, Any]:
    """Le bloc servi sous `value_at_risk.backtest`.

    `returns` et `sessions` sont la série du portefeuille (`weights @ matrix`)
    et ses séances, alignées. Sous `MIN_TESTED_DAYS` jours testés, chaque
    mesure sort `null` et la cause est nommée.
    """
    tested = max(len(returns) - WINDOW, 0)
    block: dict[str, Any] = {
        "basis": BASIS,
        "level": LEVEL,
        "window": WINDOW,
        "window_kind": "rolling",
        "tested_days": tested,
        "tested_days_required": MIN_TESTED_DAYS,
        "first_tested_session": None,
        "last_tested_session": None,
        "exceptions": None,
        "expected_exceptions": None,
        "exception_rate": None,
        "consecutive_exceptions": None,
        "kupiec": None,
        "christoffersen_independence": None,
        "christoffersen_conditional": None,
        "basel": None,
        "acceptance": None,
        "power": None,
        "unavailable_reason": None,
    }
    if tested < MIN_TESTED_DAYS:
        block["unavailable_reason"] = REASON_INSUFFICIENT_HISTORY
        return block

    flags = exception_flags([float(r) for r in returns])
    p = EXCEPTION_PROBABILITY
    nexc = sum(flags)
    uc, ind = lr_pof(nexc, tested, p), lr_independence(flags)
    basel = traffic_light(flags, p, BASEL_WINDOW)
    power = kupiec_power(tested, p, POWER_ALTERNATIVES)
    block.update({
        "first_tested_session": sessions[WINDOW].isoformat(),
        "last_tested_session": sessions[-1].isoformat(),
        "exceptions": nexc,
        "expected_exceptions": tested * p,
        "exception_rate": nexc / tested,
        "consecutive_exceptions": sum(a and b for a, b in zip(flags[:-1], flags[1:])),
        "kupiec": {"stat": uc, "pvalue": float(stats.chi2.sf(uc, 1))},
        "christoffersen_independence": {"stat": ind, "pvalue": float(stats.chi2.sf(ind, 1))},
        "christoffersen_conditional": {
            "stat": uc + ind, "pvalue": float(stats.chi2.sf(uc + ind, 2)),
        },
        "basel": {k: basel[k] for k in ("zone", "exceptions", "window", "p", "probability")},
        "acceptance": {
            "test_size": TEST_SIZE,
            "exceptions_from": power["accept_exceptions_from"],
            "exceptions_to": power["accept_exceptions_to"],
            "size_exact": power["size_exact"],
        },
        "power": power["power"],
    })
    return block

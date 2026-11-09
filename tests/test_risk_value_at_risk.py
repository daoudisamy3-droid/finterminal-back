"""VaR et CVaR sur les POIDS ACTUELS (lot 5b) — hors réseau, fixtures réelles.

Le bloc `value_at_risk` vit dans `covariance_block`, donc dans `portfolio` ET
`portfolio_eur` : il applique les poids d'aujourd'hui à l'historique de chaque
ligne, là où `portfolio_performance` mesure la courbe du portefeuille tel qu'il
a été tenu (168 séances au 2026-11-09, contre 456 rendements ici — Phase 0
`equipe-fonds.md` §3).

Le seuil par niveau est celui du dépôt (`MIN_SESSIONS_BY_VAR_LEVEL`), jamais
réécrit ici : 189 observations pour le 95 %, 504 pour le 99 %. Sous le seuil,
le niveau sort en `null` avec sa cause, et `levels_served` dit lesquels sont
servis.
"""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path
from statistics import NormalDist

import pytest

from app.services.risk import (
    MIN_SESSIONS_PORTFOLIO,
    convert_to_usd,
    covariance_block,
    intersect_sessions,
    simple_returns,
)
from app.services.risk_metrics import (
    MIN_SESSIONS_BY_VAR_LEVEL,
    MIN_SESSIONS_TAIL_99,
    REASON_INSUFFICIENT_HISTORY,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "risk"
WEIGHTS = {"EOG": 0.6, "AIXA": 0.4}


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _usd_returns() -> dict[str, dict[date, float]]:
    rates = _load("ecb_eurusd.json")["rates"]

    def closes(name: str) -> dict[date, float]:
        return {date.fromisoformat(k): v for k, v in _load(name)["closes"].items()}

    eog, _ = convert_to_usd(closes("closes_EOG.json"), "USD", rates)
    aixa, _ = convert_to_usd(closes("closes_AIXA_DE.json"), "EUR", rates)
    return {"EOG": simple_returns(eog), "AIXA": simple_returns(aixa)}


def _last(returns: dict[str, dict[date, float]], n: int) -> dict[str, dict[date, float]]:
    """Les `n` dernières séances COMMUNES, pour descendre sous un seuil."""
    keep = set(intersect_sessions(returns, list(returns))[-n:])
    return {t: {d: r for d, r in s.items() if d in keep} for t, s in returns.items()}


def _portfolio_series(returns, weights) -> list[float]:
    sessions = intersect_sessions(returns, list(weights))
    return [sum(weights[t] * returns[t][d] for t in weights) for d in sessions]


def test_historical_var_and_cvar_are_the_order_statistic_of_the_weighted_series():
    """Chaque chiffre se refait à la main : k = ⌈(1−q)·n⌉, sans interpolation."""
    returns = _usd_returns()
    block = covariance_block(returns, WEIGHTS, ["EOG", "AIXA"])["value_at_risk"]
    series = sorted(_portfolio_series(returns, WEIGHTS))
    n = len(series)
    assert n == 1234

    for key, level in (("95", 0.95), ("99", 0.99)):
        served = block["by_level"][key]
        k = math.ceil(round((1 - level) * n, 9))
        assert served["observations"] == n
        assert served["tail_observations"] == k
        assert served["var_pct"] == pytest.approx(-series[k - 1] * 100, rel=1e-12)
        assert served["cvar_pct"] == pytest.approx(-sum(series[:k]) / k * 100, rel=1e-12)
        # La CVaR est la moyenne de la queue : jamais sous la VaR.
        assert served["cvar_pct"] >= served["var_pct"]
        assert served["unavailable_reason"] is None

    assert block["levels_served"] == ["95", "99"]


def test_parametric_var_is_z_times_the_portfolio_sigma_already_served():
    """Pas de seconde estimation de σ : c'est `volatility.daily_pct`, au bit près."""
    returns = _usd_returns()
    full = covariance_block(returns, WEIGHTS, ["EOG", "AIXA"])
    sigma_pct = full["volatility"]["daily_pct"]

    for key, level in (("95", 0.95), ("99", 0.99)):
        served = full["value_at_risk"]["by_level"][key]["parametric_var_pct"]
        assert served == pytest.approx(NormalDist().inv_cdf(level) * sigma_pct, rel=1e-12)


def test_the_99_level_is_null_and_named_below_its_own_threshold():
    """Entre 250 et 503 séances : le bloc existe, le 95 % sort, le 99 % non.

    C'est le cas du portefeuille réel au 2026-11-09 : 456 rendements communs,
    contraints par TTAN (cotée depuis le 2024-12-12), soit 47 séances de moins
    que les 504 du 99 %.
    """
    returns = _last(_usd_returns(), 456)
    block = covariance_block(returns, WEIGHTS, ["EOG", "AIXA"])
    assert block["degraded_reason"] is None
    assert block["n_sessions"] == 456

    var = block["value_at_risk"]
    assert var["levels_served"] == ["95"]

    high = var["by_level"]["99"]
    assert high["unavailable_reason"] == REASON_INSUFFICIENT_HISTORY
    assert high["observations_required"] == MIN_SESSIONS_TAIL_99
    # `null`, jamais `0` : une VaR non mesurée n'est pas une perte nulle.
    assert high["var_pct"] is None
    assert high["cvar_pct"] is None
    assert high["parametric_var_pct"] is None

    low = var["by_level"]["95"]
    assert low["observations_required"] == MIN_SESSIONS_BY_VAR_LEVEL[0.95]
    assert low["var_pct"] is not None and low["var_pct"] > 0
    assert low["parametric_var_pct"] is not None


def test_a_line_split_in_two_identical_columns_does_not_move_the_var():
    """Le doublon AIXA / AIXA.DE, mesuré en Phase 0 §3 : il fausse la
    concentration (lot 5a), PAS la VaR — un actif coupé en deux moitiés
    parfaitement corrélées donne la même série de portefeuille."""
    returns = _usd_returns()
    merged = covariance_block(returns, WEIGHTS, ["EOG", "AIXA"])["value_at_risk"]
    split = covariance_block(
        {**returns, "AIXA.DE": returns["AIXA"]},
        {"EOG": 0.6, "AIXA": 0.2, "AIXA.DE": 0.2},
        ["EOG", "AIXA", "AIXA.DE"],
    )["value_at_risk"]

    for key in ("95", "99"):
        for field in ("var_pct", "cvar_pct", "parametric_var_pct"):
            assert split["by_level"][key][field] == pytest.approx(
                merged["by_level"][key][field], rel=1e-9
            )


def test_a_degraded_block_serves_a_null_var_not_an_absent_key():
    returns = _last(_usd_returns(), MIN_SESSIONS_PORTFOLIO - 1)
    block = covariance_block(returns, WEIGHTS, ["EOG", "AIXA"])
    assert block["degraded_reason"] == "insufficient_intersection"
    assert "value_at_risk" in block
    assert block["value_at_risk"] is None


def test_the_block_names_its_horizon_its_weights_and_its_parametric_assumption():
    block = covariance_block(_usd_returns(), WEIGHTS, ["EOG", "AIXA"])["value_at_risk"]
    assert block["horizon"] == "H+1"
    assert block["weights"] == "current"
    assert block["method"] == "historical_order_statistic"
    assert block["parametric"] == "normal_zero_mean"

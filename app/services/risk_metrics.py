"""Mesures de risque et de performance sur des séries DÉJÀ chargées.

Module pur : aucun appel réseau, aucune horloge implicite. Il sert deux
payloads qui ne se confondent pas :

- `/api/v1/ticker/{symbol}/risk-metrics` — un titre contre un indice
  (`ticker_risk_metrics_payload`, orchestré par `RiskService`) ;
- `/api/v1/portfolio/performance` — le portefeuille contre ISDW.L
  (`portfolio_performance.py`, qui réutilise les briques d'ici).

Mesures datées dans `docs/phase0/risk-performance.md`, décision dans
`docs/risk-performance.md`. Les points qui ne se devinent pas :

## Des seuils MESURÉS, un par famille d'estimateur

Un chiffre calculé sur trop peu de séances n'est pas une mesure moins précise,
c'est du bruit avec une apparence de mesure. Même doctrine que
`MIN_SESSIONS_GARCH`, et même méthode : on a mesuré la dispersion de chaque
estimateur en fonction de la taille d'échantillon (bootstrap par blocs de 21
séances, 400 tirages, cinq titres réels — AAPL, EOG, TMDX, RIO.L, AIXA.DE,
fenêtre 5 ans) et on sert `null` + raison sous le seuil.

| famille | critère | seuil |
|---|---|---|
| volatilité, tracking error, VaR/CVaR 95 % | CV ≤ 20 % sur le pire titre | **189** |
| VaR/CVaR 99 % | CV ≤ 20 % sur le pire titre | **504** |
| bêta, corrélation, R² | écart-type du bêta ≤ 0,25 sur le pire titre | **378** |
| ratios fondés sur une MOYENNE (Sharpe, Sortino, Calmar, IR, alphas, Treynor) | convention 36 mois ; écart-type du Sharpe 0,53-0,61 | **756** |

Les ratios de moyenne ont un seuil de convention et non de critère, et c'est
dit : l'écart-type d'un Sharpe annualisé vaut encore ~1,0 à 252 séances
(mesuré 0,91-1,02) — un Sharpe de 0,7 y est indiscernable de zéro. 756 séances
(36 mois) est la fenêtre conventionnelle du Calmar ; la mesure dit ce qu'elle
achète (0,53-0,61), elle ne prétend pas la dériver.

Le drawdown et les rendements réalisés n'ont PAS de seuil : ce ne sont pas des
estimateurs mais des faits sur la fenêtre servie, et la fenêtre est servie.

## VaR historique : une statistique d'ordre, pas une interpolation

`VaR_q = −r_(k)` avec `k = ⌈(1−q)·n⌉`, `CVaR_q = −moyenne(r_(1..k))`. Aucun
`numpy.quantile` à méthode implicite : le choix d'interpolation change le
chiffre sans que le payload le dise. `k` est servi (`tail_observations`).

**Pas de VaR 10 jours.** Mesuré sur 5 ans : `√10 × VaR 1 j` s'écarte de la
VaR 10 jours empirique de **−10 % à +32 %** au niveau 99 %, et la VaR
empirique sur rendements 10 jours chevauchants ne repose que sur ~125
observations indépendantes (13 dans la queue, fortement autocorrélées). Aucune
des deux n'est défendable ; l'horizon 10 jours est `null` avec sa raison.

## Rendements simples, séances intersectées, comme `/portfolio/risk`

Un rendement titre/indice n'existe que sur une séance où LES DEUX cotent : la
régression porte sur les séances intersectées, et le nombre de séances
écartées de chaque côté est servi.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any, Mapping, Sequence

import numpy as np

from app.cache import Cache
from app.config_portfolio import (
    MARKET_INDEX_RULE,
    PORTFOLIO_INDEX_MAPPING,
    index_display_name,
)
from app.services.portfolio_history import MAX_CARRY_FORWARD_DAYS
from app.services.ticker_mapping import PORTFOLIO_TICKER_TO_QUOTE

# --- Versions et constantes ----------------------------------------------------

# Entre dans la clé de cache (`build_risk_metrics_cache_key`) : la bumper est
# OBLIGATOIRE à tout changement de forme ou de contenu servi.
TICKER_RISK_METRICS_SHAPE_VERSION = "v1"

ANNUALIZATION_FACTOR = 252
WEEKS_PER_YEAR = 52

# 10 ans et pas les 5 de `/volatility`, pour UNE raison mesurée : `period=5y`
# rend une première séance datée exactement d'il y a cinq ans (AAPL :
# 2016-09-19 pour `10y` demandé le 2026-09-17, même règle à 5 ans). Le
# rendement glissant 5 ans part de `as_of − 5 ans`, et `as_of` est la VEILLE
# tant que la séance du jour n'est pas close : la borne de départ tombe alors
# avant la première séance chargée, et le rendement 5 ans serait `null` une
# bonne partie de chaque journée. 10 ans lève la contrainte et donne au
# drawdown les régimes 2020 et 2022.
LOOKBACK_PERIOD = "10y"

# Fenêtre des ESTIMATEURS (VaR, régression) : 5 ans calendaires, la même que
# `/volatility`. Le drawdown, lui, porte sur toute la série chargée.
ESTIMATION_WINDOW_YEARS = 5

TRAILING_HORIZONS_YEARS: tuple[int, ...] = (1, 3, 5)

VAR_LEVELS: tuple[float, ...] = (0.95, 0.99)
VAR_METHOD = "historical_order_statistic"

# Seuils mesurés (cf. docstring du module et `docs/phase0/risk-performance.md`).
MIN_SESSIONS_DISPERSION = 189
MIN_SESSIONS_TAIL_99 = 504
MIN_SESSIONS_REGRESSION = 378
MIN_SESSIONS_MEAN = 756
# Mêmes durées, en semaines : 378 séances ≈ 18 mois, 756 ≈ 36 mois.
MIN_WEEKS_REGRESSION = 78
MIN_WEEKS_MEAN = 156

MIN_SESSIONS_BY_VAR_LEVEL: dict[float, int] = {
    0.95: MIN_SESSIONS_DISPERSION,
    0.99: MIN_SESSIONS_TAIL_99,
}

# Coefficients de Blume (1971) : β_ajusté = 0,67·β + 0,33.
BLUME_WEIGHT = 0.67

PRICE_SERIES_TOTAL_RETURN = "close_total_return"
PRICE_SERIES_PRICE_ONLY = "close_split_adjusted_only"

REASON_INSUFFICIENT_HISTORY = "insufficient_history"
REASON_NO_BENCHMARK_RULE = "no_benchmark_rule"
REASON_BENCHMARK_UNAVAILABLE = "benchmark_unavailable"
REASON_BENCHMARK_IS_SYMBOL = "benchmark_is_symbol"
REASON_DEGENERATE = "degenerate_series"
REASON_TEN_DAY_NOT_DEFENSIBLE = "not_defensible"

TEN_DAY_VAR_NOTE = (
    "Pas de VaR 10 jours : mesuré sur 5 ans (AAPL, RIO.L, AIXA.DE, EOG, TMDX), "
    "√10 × VaR 1 jour s'écarte de la VaR 10 jours empirique de −10 % à +32 % "
    "au niveau 99 %, et la VaR sur rendements 10 jours chevauchants ne repose "
    "que sur ~125 observations indépendantes. Aucune des deux méthodes n'est "
    "défendable."
)


# --- Petits outils ---------------------------------------------------------------


def shift_years(day: date, years: int) -> date:
    """`day` décalé de `years` années calendaires. Le 29 février devient le 28."""
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        return day.replace(year=day.year + years, day=28)


def metric(value: float | None, available: int, required: int) -> dict[str, Any]:
    """Une mesure et son contrat de seuil, toujours sous la même forme.

    Sous le seuil, `value` est `null` et la raison est nommée, avec les deux
    comptes : le lecteur sait ce qui manque et combien. Un champ qui apparaît
    et disparaît selon le cas force le consommateur à tester sa présence avant
    sa valeur — c'est là que naissent les `?? 0`.
    """
    if available < required:
        return {
            "value": None,
            "unavailable_reason": REASON_INSUFFICIENT_HISTORY,
            "observations": available,
            "observations_required": required,
        }
    if value is None or not math.isfinite(value):
        return {
            "value": None,
            "unavailable_reason": REASON_DEGENERATE,
            "observations": available,
            "observations_required": required,
        }
    return {
        "value": float(value),
        "unavailable_reason": None,
        "observations": available,
        "observations_required": required,
    }


def close_on_or_before(
    series: Mapping[date, float], when: date, *, max_days: int | None = None
) -> tuple[float | None, date | None]:
    """Clôture du jour ou la dernière connue AVANT (jamais après).

    `max_days` borne le report en jours calendaires ; au-delà, `(None, None)`.
    Même invariant que la PR #40 : une valeur n'est jamais datée après sa
    propre date de référence.
    """
    if when in series:
        return series[when], when
    best: date | None = None
    for day in series:
        if day < when and (best is None or day > best):
            best = day
    if best is None:
        return None, None
    if max_days is not None and (when - best).days > max_days:
        return None, None
    return series[best], best


def simple_returns_on(
    closes: Mapping[date, float], days: Sequence[date]
) -> list[float]:
    """Rendements simples entre dates consécutives de `days` (triées)."""
    return [closes[b] / closes[a] - 1.0 for a, b in zip(days, days[1:])]


def normalize_currency(code: str | None) -> str | None:
    """`GBp` → `GBP`, `ZAc` → `ZAR`, `ILA` → `ILS` : l'unité n'est pas la devise.

    RIO.L cote en pence et `^FTSE` en livres. Un rendement est un rapport, donc
    le facteur 100 disparaît : ce n'est PAS une devise différente, et le
    signaler comme telle serait une fausse alerte.
    """
    if not code:
        return None
    mapping = {"GBp": "GBP", "GBX": "GBP", "ZAc": "ZAR", "ILA": "ILS"}
    return mapping.get(code, code.upper())


# --- Rendement total reconstruit ----------------------------------------------------

TOTAL_RETURN_RULE = "rebuilt_from_close_and_dividends"


def parse_dividends(rows: Sequence[Mapping[str, Any]], until: date) -> dict[date, float]:
    """Dividendes par date de détachement, depuis les enregistrements `get_history`."""
    out: dict[date, float] = {}
    for row in rows:
        raw_date = row.get("Date", row.get("date"))
        raw = row.get("Dividends")
        if raw_date is None or raw is None:
            continue
        try:
            day = datetime.fromisoformat(str(raw_date)[:19]).date()
            amount = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(amount) and amount > 0 and day <= until:
            out[day] = amount
    return out


def total_return_levels(
    closes: Mapping[date, float], dividends: Mapping[date, float]
) -> dict[date, float]:
    """Série de rendement total, reconstruite depuis les clôtures et les coupons.

    ## Pourquoi on ne lit PAS `Adj Close`

    yfinance ajuste les lignes cotées en PENCE avec un facteur cent fois trop
    petit : mesuré le 2026-09-17 sur RIO.L, BP.L et VOD.L, le facteur du jour
    de détachement vaut `1 − d/(100·P)` au lieu de `1 − d/P` (RIO.L : 0,999792
    contre 0,979181 attendu). Le coupon est traité en livres, le cours est en
    pence. Conséquence : RIO.L sort à **+50,8 %** sur 5 ans « dividendes
    réinvestis » contre **+112,2 %** réellement — soit, à 0,5 point près, le
    rendement de PRIX. Rien dans la série ne le signale.

    ## La règle, et sa validation

    Même règle que yfinance : chaque détachement multiplie toutes les clôtures
    ANTÉRIEURES par `1 − d / clôture de la veille`. Reconstruite ainsi, la
    série recoupe `Adj Close` à **4,2e-6** près par rendement quotidien sur
    AAPL, RIO (NYSE), AIXA.DE et ISDW.L — là où yfinance a juste. Une seule
    règle pour tous les titres, plutôt qu'une branche par devise qui
    supposerait qu'on connaît toutes les lignes fautives.

    Un détachement sans clôture antérieure dans la série est ignoré : il n'a
    rien à ajuster.
    """
    days = sorted(closes)
    # Un détachement daté d'un jour sans clôture exploitable (NaN servi ce
    # jour-là) est porté sur la première séance qui suit : l'omettre
    # retirerait un coupon entier de la série, sans signal.
    on_session: dict[date, float] = {}
    for ex_day, amount in dividends.items():
        target = next((d for d in days if d >= ex_day), None)
        if target is not None:
            on_session[target] = on_session.get(target, 0.0) + amount
    factor = 1.0
    out: dict[date, float] = {}
    for index in range(len(days) - 1, -1, -1):
        day = days[index]
        out[day] = closes[day] * factor
        amount = on_session.get(day)
        if amount and index > 0:
            previous = closes[days[index - 1]]
            if previous > 0 and amount < previous:
                factor *= 1.0 - amount / previous
    return out


# --- Drawdown --------------------------------------------------------------------


def drawdown_block(levels: Mapping[date, float]) -> dict[str, Any]:
    """Drawdown maximal, dates, récupération et drawdown courant.

    `levels` est une série de NIVEAUX (clôtures ou indice de richesse). Le
    drawdown d'une date est `niveau / plus haut antérieur − 1`. Le pic retenu
    est le DERNIER plus haut atteint avant le creux ; la récupération est la
    première séance postérieure au creux où le niveau revient au pic.
    """
    days = sorted(levels)
    empty = {
        "first_session": days[0].isoformat() if days else None,
        "last_session": days[-1].isoformat() if days else None,
        "sessions": len(days),
        "max_drawdown_pct": None,
        "peak_date": None,
        "trough_date": None,
        "recovered": None,
        "recovery_date": None,
        "recovery_sessions": None,
        "peak_to_recovery_days": None,
        "current_drawdown_pct": None,
        "current_peak_date": None,
    }
    if len(days) < 2:
        return {**empty, "unavailable_reason": REASON_INSUFFICIENT_HISTORY}

    peak_value = levels[days[0]]
    peak_day = days[0]
    worst = 0.0
    worst_peak = days[0]
    worst_trough = days[0]
    for day in days:
        value = levels[day]
        if value >= peak_value:
            peak_value, peak_day = value, day
            continue
        dd = value / peak_value - 1.0
        if dd < worst:
            worst, worst_peak, worst_trough = dd, peak_day, day

    current = levels[days[-1]] / peak_value - 1.0

    recovery: date | None = None
    recovery_sessions: int | None = None
    if worst < 0:
        target = levels[worst_peak]
        after = [d for d in days if d > worst_trough]
        for index, day in enumerate(after, start=1):
            if levels[day] >= target:
                recovery, recovery_sessions = day, index
                break

    return {
        **empty,
        # Un drawdown nul est un FAIT (série qui n'a jamais reculé), pas une
        # absence : il sort à 0.0, et `recovered` à `null` — rien à récupérer.
        "max_drawdown_pct": worst * 100,
        "peak_date": worst_peak.isoformat() if worst < 0 else None,
        "trough_date": worst_trough.isoformat() if worst < 0 else None,
        "recovered": (recovery is not None) if worst < 0 else None,
        "recovery_date": recovery.isoformat() if recovery else None,
        "recovery_sessions": recovery_sessions,
        "peak_to_recovery_days": (recovery - worst_peak).days if recovery else None,
        "current_drawdown_pct": current * 100,
        "current_peak_date": peak_day.isoformat(),
        "unavailable_reason": None,
    }


def underwater_weekly(levels: Mapping[date, float]) -> list[list[Any]]:
    """Série « underwater » compacte : un point par semaine ISO.

    Chaque point vaut le PIRE drawdown de la semaine, daté de la dernière
    séance de la semaine. Le minimum et non la dernière valeur : un
    échantillonnage en fin de semaine peut enjamber le creux, et la courbe
    remonterait moins bas que `max_drawdown_pct` servi juste à côté. Forme
    `[date, pct]` plutôt qu'un objet par point : 520 points sur 10 ans, et le
    payload doit tenir sous le plafond MCP.
    """
    days = sorted(levels)
    out: dict[tuple[int, int], list[Any]] = {}
    peak = -math.inf
    for day in days:
        peak = max(peak, levels[day])
        dd = (levels[day] / peak - 1.0) * 100
        iso = day.isocalendar()
        key = (iso[0], iso[1])
        point = out.get(key)
        if point is None:
            out[key] = [day.isoformat(), dd]
        else:
            point[0] = day.isoformat()
            point[1] = min(point[1], dd)
    return [out[k] for k in sorted(out)]


# --- VaR / CVaR historiques --------------------------------------------------------


def historical_var(returns: Sequence[float], level: float) -> dict[str, Any]:
    """VaR et CVaR historiques 1 séance, en % de perte (nombres positifs).

    Statistique d'ordre sans interpolation : `k = ⌈(1−q)·n⌉`. Le seuil
    d'observations dépend du niveau (`MIN_SESSIONS_BY_VAR_LEVEL`).
    """
    n = len(returns)
    required = MIN_SESSIONS_BY_VAR_LEVEL[level]
    k = max(1, math.ceil(round((1 - level) * n, 9))) if n else 0
    base = {"level": level, "observations": n, "observations_required": required}
    if n < required:
        return {
            **base,
            "var_pct": None,
            "cvar_pct": None,
            "tail_observations": k,
            "unavailable_reason": REASON_INSUFFICIENT_HISTORY,
        }
    ordered = sorted(returns)
    tail = ordered[:k]
    return {
        **base,
        "var_pct": float(-ordered[k - 1] * 100),
        "cvar_pct": float(-(sum(tail) / k) * 100),
        "tail_observations": k,
        "unavailable_reason": None,
    }


# --- Régression --------------------------------------------------------------------


def ols(y: Sequence[float], x: Sequence[float]) -> dict[str, float] | None:
    """Régression `y = α + β·x` par moindres carrés, avec erreurs-types iid.

    `None` si la variance de `x` est nulle ou si n < 3 : un bêta sans
    dispersion de l'indice n'est pas défini.
    """
    n = len(y)
    if n < 3 or n != len(x):
        return None
    ya = np.asarray(y, dtype=float)
    xa = np.asarray(x, dtype=float)
    xm, ym = xa.mean(), ya.mean()
    sxx = float(((xa - xm) ** 2).sum())
    syy = float(((ya - ym) ** 2).sum())
    if sxx <= 0 or syy <= 0:
        return None
    sxy = float(((xa - xm) * (ya - ym)).sum())
    beta = sxy / sxx
    alpha = ym - beta * xm
    resid = ya - alpha - beta * xa
    s2 = float((resid**2).sum()) / (n - 2)
    beta_se = math.sqrt(s2 / sxx)
    alpha_se = math.sqrt(s2 * (1.0 / n + xm**2 / sxx))
    corr = sxy / math.sqrt(sxx * syy)
    return {
        "beta": beta,
        "alpha": float(alpha),
        "beta_se": beta_se,
        "alpha_se": alpha_se,
        "correlation": corr,
        "r_squared": corr * corr,
        "n": n,
    }


def regression_block(
    y: Sequence[float],
    x: Sequence[float],
    *,
    periods_per_year: int,
    min_regression: int,
    min_mean: int,
) -> dict[str, Any]:
    """Bloc bêta/alpha, chaque grandeur sous son propre seuil.

    L'alpha est l'ORDONNÉE À L'ORIGINE annualisée (×`periods_per_year`) d'une
    régression sur rendements BRUTS — pas un alpha de Jensen, qui demanderait
    un taux sans risque dans la devise du titre. Le payload le dit.
    """
    n = len(y)
    fit = ols(y, x)
    beta = fit["beta"] if fit else None
    alpha = fit["alpha"] * periods_per_year if fit else None
    return {
        "observations": n,
        "beta": metric(beta, n, min_regression),
        "beta_standard_error": metric(fit["beta_se"] if fit else None, n, min_regression),
        "beta_blume": metric(
            BLUME_WEIGHT * beta + (1 - BLUME_WEIGHT) if beta is not None else None,
            n,
            min_regression,
        ),
        "correlation": metric(fit["correlation"] if fit else None, n, min_regression),
        "r_squared": metric(fit["r_squared"] if fit else None, n, min_regression),
        "alpha_annualized_pct": metric(
            alpha * 100 if alpha is not None else None, n, min_mean
        ),
        "alpha_annualized_standard_error_pct": metric(
            fit["alpha_se"] * periods_per_year * 100 if fit else None, n, min_mean
        ),
    }


def last_session_per_week(days: Sequence[date]) -> list[date]:
    """Dernière date de chaque semaine ISO, triée."""
    weeks: dict[tuple[int, int], date] = {}
    for day in sorted(days):
        iso = day.isocalendar()
        weeks[(iso[0], iso[1])] = day
    return [weeks[k] for k in sorted(weeks)]


# --- Rendements glissants ------------------------------------------------------------


def trailing_return(
    closes: Mapping[date, float], as_of: date, years: int
) -> dict[str, Any]:
    """Rendement réalisé sur `years` ans jusqu'à `as_of`, cumulé et annualisé.

    La borne de départ est la dernière séance ≤ `as_of − years`, reportée au
    plus de `MAX_CARRY_FORWARD_DAYS` jours (même plafond que
    `/portfolio/history`) : au-delà, l'historique ne couvre pas l'horizon et
    le rendement est `null`. Annualisation `ACT/365F`, comme le XIRR.
    """
    target = shift_years(as_of, -years)
    end_value, end_day = close_on_or_before(closes, as_of, max_days=MAX_CARRY_FORWARD_DAYS)
    start_value, start_day = close_on_or_before(
        closes, target, max_days=MAX_CARRY_FORWARD_DAYS
    )
    if start_value is None or end_value is None or start_day is None or end_day is None:
        return {
            "start_date": None,
            "end_date": end_day.isoformat() if end_day else None,
            "cumulative_pct": None,
            "annualized_pct": None,
            "unavailable_reason": REASON_INSUFFICIENT_HISTORY,
        }
    cumulative = end_value / start_value - 1.0
    days = (end_day - start_day).days
    annualized = (1.0 + cumulative) ** (365.0 / days) - 1.0 if days > 0 else None
    return {
        "start_date": start_day.isoformat(),
        "end_date": end_day.isoformat(),
        "cumulative_pct": cumulative * 100,
        "annualized_pct": annualized * 100 if annualized is not None else None,
        "unavailable_reason": None,
    }


def relative_strength(
    stock: Mapping[str, Any], index: Mapping[str, Any]
) -> dict[str, Any]:
    """Force relative `(1 + R_titre) / (1 + R_indice) − 1`, en %.

    Calculée seulement quand les deux bornes sont LES MÊMES dates des deux
    côtés : comparer un titre sur 5 ans à un indice sur 4 ans et 51 semaines
    serait une force relative fausse d'un décalage que personne ne verrait.
    """
    if stock.get("cumulative_pct") is None or index.get("cumulative_pct") is None:
        return {"relative_strength_pct": None, "unavailable_reason": REASON_INSUFFICIENT_HISTORY}
    ratio = (1 + stock["cumulative_pct"] / 100) / (1 + index["cumulative_pct"] / 100) - 1
    return {
        "relative_strength_pct": ratio * 100,
        "excess_return_pt": stock["cumulative_pct"] - index["cumulative_pct"],
        "unavailable_reason": None,
    }


# --- Choix de l'indice ---------------------------------------------------------------


def select_benchmark(
    symbol: str, market: str | None, override: str | None = None
) -> dict[str, Any]:
    """Indice de référence d'un titre, et la règle qui l'a choisi.

    Trois étages dans l'ordre (cf. `MARKET_INDEX_RULE`) : l'appelant, le
    mapping du portefeuille, le marché servi par yfinance. Aucun repli
    silencieux au-delà : un marché non tabulé rend `symbol: null` et
    `no_benchmark_rule`.
    """
    symbol = symbol.upper()
    chosen: str | None = None
    selection: str | None = None
    rule_key: str | None = None
    if override:
        chosen, selection, rule_key = override.upper(), "caller", None
    else:
        portfolio_keys = [symbol] + [
            ticker for ticker, quote in PORTFOLIO_TICKER_TO_QUOTE.items()
            if quote.upper() == symbol
        ]
        for key in portfolio_keys:
            if key in PORTFOLIO_INDEX_MAPPING:
                chosen, selection, rule_key = (
                    PORTFOLIO_INDEX_MAPPING[key], "portfolio_mapping", key
                )
                break
        if chosen is None and market in MARKET_INDEX_RULE:
            chosen, selection, rule_key = MARKET_INDEX_RULE[market], "market_rule", market

    reason: str | None = None
    if chosen is None:
        reason = REASON_NO_BENCHMARK_RULE
    elif chosen == symbol:
        reason = REASON_BENCHMARK_IS_SYMBOL
    return {
        "symbol": chosen,
        "name": index_display_name(chosen) if chosen else None,
        "selection": selection,
        "rule_key": rule_key,
        "symbol_market": market,
        "unavailable_reason": reason,
    }


def build_risk_metrics_cache_key(
    symbol: str, benchmark: str | None, cutoff: date
) -> str:
    """Clé : famille, version de forme, titre, indice, dernière séance close.

    L'indice est DANS la clé : `?benchmark=` change la réponse, et deux
    réponses différentes sous une même clé se serviraient l'une pour l'autre.
    """
    return Cache.build_key(
        "ticker",
        "risk_metrics",
        TICKER_RISK_METRICS_SHAPE_VERSION,
        symbol.upper(),
        (benchmark or "none").upper(),
        cutoff.isoformat(),
    )


# --- Payload titre -----------------------------------------------------------------


def _window_days(days: Sequence[date], as_of: date, years: int) -> list[date]:
    start = shift_years(as_of, -years)
    return [d for d in days if start <= d <= as_of]


def ticker_risk_metrics_payload(
    symbol: str,
    *,
    price_closes: Mapping[date, float],
    dividends: Mapping[date, float],
    meta: Mapping[str, Any],
    benchmark: Mapping[str, Any],
    benchmark_closes: Mapping[date, float] | None,
) -> dict[str, Any]:
    """Payload complet d'un titre. Fonction pure, testable sur séries figées.

    - `price_closes` : série ajustée des seuls splits (`auto_adjust=False`)
      → tout ce qui se COMPARE à l'indice, lui-même un indice de PRIX.
    - `dividends` : détachements de la même réponse. Le rendement total en est
      RECONSTRUIT (`total_return_levels`) → drawdown, VaR, rendements
      glissants « rendement total ». `Adj Close` n'est pas lu : il est faux
      d'un facteur 100 sur les lignes en pence.
    - `benchmark` : la sélection d'indice déjà résolue (symbole, règle,
      devise, fuseau) — la sélection n'est pas refaite ici.
    """
    symbol = symbol.upper()
    total_return_closes = total_return_levels(price_closes, dividends)
    tr_days = sorted(total_return_closes)
    as_of = tr_days[-1]

    # --- Titre seul -------------------------------------------------------
    window = _window_days(tr_days, as_of, ESTIMATION_WINDOW_YEARS)
    returns = simple_returns_on(total_return_closes, window)
    var_block = {
        "horizon_sessions": 1,
        "price_series": PRICE_SERIES_TOTAL_RETURN,
        "method": VAR_METHOD,
        "window_first_session": window[0].isoformat() if window else None,
        "window_last_session": window[-1].isoformat() if window else None,
        "levels": {
            f"{round(level * 100)}": historical_var(returns, level)
            for level in VAR_LEVELS
        },
        "ten_day": None,
        "ten_day_unavailable_reason": REASON_TEN_DAY_NOT_DEFENSIBLE,
        "ten_day_note": TEN_DAY_VAR_NOTE,
    }

    drawdown = drawdown_block(total_return_closes)
    drawdown["price_series"] = PRICE_SERIES_TOTAL_RETURN
    drawdown["underwater"] = {
        "frequency": "weekly",
        "rule": "pire drawdown de la semaine ISO, daté de sa dernière séance",
        "points": underwater_weekly(total_return_closes),
    }

    # --- Rendements réalisés ------------------------------------------------
    price_as_of = max(price_closes) if price_closes else as_of
    trailing: dict[str, Any] = {}
    for years in TRAILING_HORIZONS_YEARS:
        key = f"{years}y"
        entry: dict[str, Any] = {
            "total_return": trailing_return(total_return_closes, as_of, years),
            "price_return": trailing_return(price_closes, price_as_of, years)
            if price_closes
            else None,
        }
        if benchmark_closes and price_closes:
            bench = _benchmark_trailing(benchmark_closes, entry["price_return"])
            entry["benchmark_price_return"] = bench
            entry["relative"] = relative_strength(entry["price_return"], bench)
        else:
            entry["benchmark_price_return"] = None
            entry["relative"] = None
        trailing[key] = entry

    # --- Régression --------------------------------------------------------
    regression: dict[str, Any] | None = None
    alignment: dict[str, Any] | None = None
    if benchmark_closes and price_closes and benchmark.get("unavailable_reason") is None:
        start = shift_years(price_as_of, -ESTIMATION_WINDOW_YEARS)
        own = {d for d in price_closes if start <= d <= price_as_of}
        idx = {d for d in benchmark_closes if start <= d <= price_as_of}
        common = sorted(own & idx)
        daily_y = simple_returns_on(price_closes, common)
        daily_x = simple_returns_on(benchmark_closes, common)
        weeks = last_session_per_week(common)
        weekly_y = simple_returns_on(price_closes, weeks)
        weekly_x = simple_returns_on(benchmark_closes, weeks)
        alignment = {
            "rule": "intersection",
            "window_first_session": common[0].isoformat() if common else None,
            "window_last_session": common[-1].isoformat() if common else None,
            "common_sessions": len(common),
            "sessions_dropped_symbol": len(own) - len(common),
            "sessions_dropped_benchmark": len(idx) - len(common),
        }
        regression = {
            "price_series": PRICE_SERIES_PRICE_ONLY,
            "return_type": "simple",
            "excess_of_risk_free": False,
            "alignment": alignment,
            "daily": regression_block(
                daily_y,
                daily_x,
                periods_per_year=ANNUALIZATION_FACTOR,
                min_regression=MIN_SESSIONS_REGRESSION,
                min_mean=MIN_SESSIONS_MEAN,
            ),
            # Vue HEBDOMADAIRE : la parade classique aux clôtures non
            # synchrones. Mesuré sur RIO (NYSE) contre ^FTSE (Londres) : bêta
            # quotidien 0,927 contre 1,083 en hebdomadaire — l'asynchronisme
            # écrase le bêta quotidien de ~14 %. Servie à côté, jamais à la
            # place : sur AIXA.DE/^GDAXI, même place, les deux divergent aussi
            # (1,315 contre 1,065) pour une raison qui n'est pas l'horloge.
            "weekly": {
                "rule": "dernière séance commune de chaque semaine ISO",
                **regression_block(
                    weekly_y,
                    weekly_x,
                    periods_per_year=WEEKS_PER_YEAR,
                    min_regression=MIN_WEEKS_REGRESSION,
                    min_mean=MIN_WEEKS_MEAN,
                ),
            },
            "unavailable_reason": None,
        }
    else:
        regression = {
            "price_series": PRICE_SERIES_PRICE_ONLY,
            "alignment": None,
            "daily": None,
            "weekly": None,
            "unavailable_reason": benchmark.get("unavailable_reason")
            or REASON_BENCHMARK_UNAVAILABLE,
        }

    currency = meta.get("currency")
    return {
        "symbol": symbol,
        "as_of": as_of.isoformat(),
        "computed_at": datetime.now(tz=timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "currency": currency,
        "exchange_timezone": meta.get("exchangeTimezoneName"),
        "shape_version": TICKER_RISK_METRICS_SHAPE_VERSION,
        "params": {
            "lookback_period": LOOKBACK_PERIOD,
            "estimation_window_years": ESTIMATION_WINDOW_YEARS,
            "return_type": "simple",
            "annualization_factor": ANNUALIZATION_FACTOR,
            "fx_converted": False,
            "total_return_rule": TOTAL_RETURN_RULE,
            "dividends_loaded": len(dividends),
            "min_observations": {
                "var_95": MIN_SESSIONS_DISPERSION,
                "var_99": MIN_SESSIONS_TAIL_99,
                "regression_daily": MIN_SESSIONS_REGRESSION,
                "alpha_daily": MIN_SESSIONS_MEAN,
                "regression_weekly": MIN_WEEKS_REGRESSION,
                "alpha_weekly": MIN_WEEKS_MEAN,
            },
        },
        "coverage": {
            "sessions": len(tr_days),
            "first_session": tr_days[0].isoformat(),
            "last_session": as_of.isoformat(),
        },
        "benchmark": dict(benchmark),
        "drawdown": drawdown,
        "var": var_block,
        "regression": regression,
        "trailing_returns": trailing,
        "assumptions": _ticker_assumptions(benchmark),
    }


def _benchmark_trailing(
    closes: Mapping[date, float], stock: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Rendement de l'indice sur les MÊMES bornes que le titre.

    Chaque borne est la dernière clôture de l'indice à la date du titre ou
    avant (report plafonné) — jamais une clôture postérieure.
    """
    empty = {
        "start_date": None,
        "end_date": None,
        "cumulative_pct": None,
        "annualized_pct": None,
        "unavailable_reason": REASON_INSUFFICIENT_HISTORY,
    }
    if not stock or stock.get("start_date") is None:
        return empty
    start = date.fromisoformat(stock["start_date"])
    end = date.fromisoformat(stock["end_date"])
    v0, d0 = close_on_or_before(closes, start, max_days=MAX_CARRY_FORWARD_DAYS)
    v1, d1 = close_on_or_before(closes, end, max_days=MAX_CARRY_FORWARD_DAYS)
    if v0 is None or v1 is None or d0 is None or d1 is None:
        return empty
    cumulative = v1 / v0 - 1.0
    days = (end - start).days
    return {
        "start_date": d0.isoformat(),
        "end_date": d1.isoformat(),
        "cumulative_pct": cumulative * 100,
        # Annualisé sur la durée du TITRE : les deux taux doivent partager
        # leur dénominateur pour se comparer.
        "annualized_pct": ((1 + cumulative) ** (365.0 / days) - 1) * 100 if days > 0 else None,
        "unavailable_reason": None,
    }


def _ticker_assumptions(benchmark: Mapping[str, Any]) -> list[str]:
    out = [
        "Drawdown, VaR et rendement total sur une série de RENDEMENT TOTAL "
        "reconstruite depuis les clôtures et les coupons (`Adj Close` de la "
        "source est faux d'un facteur 100 sur les lignes cotées en pence) ; "
        "tout ce qui se compare à l'indice — bêta, alpha, "
        "force relative — sur la série ajustée des SEULS splits, parce que "
        "l'indice de référence est un indice de PRIX. Mesuré : sur 5 ans, AAPL "
        "fait +132,3 % en rendement total contre +126,6 % en prix seul.",
        "Alpha = ordonnée à l'origine annualisée d'une régression sur "
        "rendements BRUTS, sans taux sans risque : ce n'est pas un alpha de "
        "Jensen. Il est biaisé de rf·(1−β) par an.",
        "Rendements simples, séances intersectées titre/indice : une séance "
        "où l'un des deux ne cote pas est écartée des deux côtés.",
        "Aucune conversion de change : titre et indice sont lus chacun dans "
        "sa devise de cotation (cf. `benchmark.currency_mismatch`).",
    ]
    if benchmark.get("close_time_mismatch"):
        out.append(
            "Titre et indice ne clôturent pas dans le même fuseau : le bêta "
            "QUOTIDIEN est écrasé par l'asynchronisme (mesuré RIO/^FTSE : 0,927 "
            "contre 1,083 en hebdomadaire). Lire `regression.weekly`."
        )
    if benchmark.get("currency_mismatch"):
        out.append(
            "Titre et indice ne cotent pas dans la même devise : le bêta "
            "mélange le risque du titre et celui du change entre les deux."
        )
    return out

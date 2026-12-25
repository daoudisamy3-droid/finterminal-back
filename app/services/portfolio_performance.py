"""Performance et risque du portefeuille, HORS FLUX, contre ISDW.L.

Module pur : il reçoit la courbe de `/portfolio/history`, les flux typés des
transactions, la série du benchmark, le change et l'€STR, et ne va rien
chercher lui-même. Mesures datées dans `docs/phase0/risk-performance.md`,
décision dans `docs/risk-performance.md`.

## Le piège : la courbe de VALEUR n'est pas une performance

`/portfolio/history` monte quand on verse. Mesuré au 2026-09-16 : **+316,1 %**
entre le premier et le dernier point, dont l'essentiel est de l'argent
apporté. Des rendements lus sur cette courbe donnent une volatilité annualisée
de **138,9 %**, un drawdown de **−55,2 %** (la vente NVO du 16/03, lue comme
un krach) et un meilleur jour à **+45,2 %** (un achat). Tout ce qui s'en
déduirait — Sharpe, bêta, VaR — serait faux.

## Le rendement d'une séance, corrigé des flux du jour (TWR)

    r_t = (V_t + S_t) / (V_{t-1} + B_t) − 1

`B_t` = achats du jour (frais compris) placés en DÉBUT de séance, `S_t` =
ventes et dividendes du jour placés en FIN de séance, en euros au taux de la
transaction (`typed_portfolio_cash_flows`, le même calcul que le XIRR).

Trois conventions ont été mesurées sur les 23 flux réels :

| convention | TWR cumulé | volatilité |
|---|---|---|
| tous les flux en fin de séance | +21,56 % | 32,45 % |
| tous les flux en début de séance | +25,37 % | 32,17 % |
| **achats au début, ventes et dividendes à la fin** | **+23,85 %** | 32,00 % |

La première n'a pas de premier jour (`V_0 = 0`, division par zéro) et ne sait
pas rouvrir un portefeuille liquidé. La deuxième retire le produit d'une vente
du capital exposé AVANT la séance où il l'était encore : le 16/03, vente NVO
de 85,77 € sur 159,85 €, elle rend **+2,65 %** là où l'arithmétique exacte de
la vente donne **+1,23 %**. La troisième est EXACTE sur un jour d'achat pur
(`V_t / (V_{t-1} + coût)`) comme sur un jour de vente pure
(`(V_t + produit) / V_{t-1}`), et son dénominateur ne s'annule jamais tant
qu'un capital est exposé.

Les frais sont dans le coût : le TWR est net de frais, comme le XIRR.

## Les séances reportées sont FUSIONNÉES, pas écartées

La courbe suit un calendrier UNION avec report (`stale_lines`) : un jour férié
XETRA, AIXA garde sa clôture de la veille et la ligne rend 0 %. Ce zéro n'est
pas une observation. Pour les STATISTIQUES, le rendement d'une séance reportée
est composé avec celui de la séance fraîche suivante — un rendement n'existe
qu'entre deux bornes cotées, la règle de `/portfolio/risk`. Mesuré contre
ISDW.L :

| règle | n | vol. ptf | bêta | ISDW cumulé |
|---|---|---|---|---|
| union (zéros gardés) | 139 | 32,10 % | 1,130 | +17,03 % |
| **fusion** | 131 | 33,09 % | 1,171 | +16,92 % |
| exclusion | 131 | 32,94 % | 1,145 | **+14,29 %** |

L'exclusion PERD du rendement (−2,6 points sur ISDW) ; la fusion le conserve
à la séance près. Le TWR cumulé, lui, compose toute la chaîne : il ne dépend
pas de la règle.

## Le premier jour n'entre que dans le TWR

Son rendement va du PRIX D'ACHAT à la clôture, pas d'une clôture à l'autre :
il n'est comparable ni aux autres séances ni à la séance du benchmark. Les
statistiques partent donc de la deuxième séance.

## Base EUR, donc €STR

Le portefeuille est tenu et valorisé en euros ; ISDW.L cote en dollars et est
converti en euros au change de `/portfolio/history` (même règle que
`/portfolio/benchmark`). Le taux sans risque cohérent est donc l'**€STR**
(BCE, `EST.B.EU000A2X2A25.WT`), capitalisé jour calendaire par jour
calendaire en ACT/360 — pas un taux américain.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from app.services.risk_metrics import (
    ANNUALIZATION_FACTOR,
    MIN_SESSIONS_DISPERSION,
    MIN_SESSIONS_MEAN,
    MIN_SESSIONS_REGRESSION,
    MIN_SESSIONS_TAIL_99,
    REASON_DEGENERATE,
    REASON_INSUFFICIENT_HISTORY,
    VAR_LEVELS,
    VAR_METHOD,
    close_on_or_before,
    dates_triees,
    drawdown_block,
    historical_var,
    metric,
    ols,
)
from app.services import mirr as mirr_module
from app.services.xirr import DAY_COUNT_CONVENTION, HORIZON_WARNING_BELOW_DAYS

# Payload non caché (reconstruit à chaque appel, comme `/history` et
# `/benchmark`) : version DOCUMENTAIRE, elle n'entre dans aucune clé.
#
# v2 : bloc `mirr_*` dans `money_weighted`, plus `terminal_value_eur` et
# `xirr_first_cash_flow` recopiés de `/summary`. Forme additive — aucun champ
# retiré, aucun champ changé de sens.
#
# ET UN NUMÉRO DE FORME N'EST PAS UN COMPTEUR LOCAL À UNE BRANCHE : le 04/10,
# `DCF_SHAPE_VERSION` est passé en `v2` par DEUX branches en parallèle, git a
# AUTO-FUSIONNÉ la ligne de valeur et n'a signalé que le désaccord des
# commentaires. Avant de bumper, relire la valeur sur `main`, pas dans sa
# propre branche.
#
# v3 (lot 18-1) : bloc `bridge`, le TWR servi décomposé en cours, dividendes,
# change et frais (`performance_bridge.py`). Additif, posé par le service.
#
# v4 (lot 19-1) : bloc `active_contribution`, l'écart avec l'indice réparti
# ligne par ligne (`active_contribution.py`). Additif, posé par le service.
#
# v5 (D91-2) : bloc `session_check`, et `as_of` recule à la dernière séance où
# ni une ligne ni l'indice n'attend sa clôture (`settled_session`). Le SENS de
# `as_of` change un jour de retard : d'où le bump, pas seulement l'ajout.
#
# v6 (D267) : les deux taux du MIRR changent de VALEUR. L'€STR moyen est publié
# en ACT/360 simple et le MIRR capitalise en ACT/365F : il est désormais
# converti en taux annuel EFFECTIF avant d'entrer dans le calcul. Mesuré en
# production le 2026-12-25, 2,184890 % devient 2,239885 % (5,500 pb) et le MIRR
# passe de 11,5260347428 % à 11,5577523599 % (3,172 pb). `risk_free`
# n'est pas touché — il sert le taux de la BCE — et l'hypothèse non plus. Seuls
# `mirr_finance_rate` et `mirr_reinvestment_rate` bougent.
PERFORMANCE_SHAPE_VERSION = "v7"

ESTR_SERIES = "EST.B.EU000A2X2A25.WT"
ESTR_DAY_COUNT = "ACT/360"

FLOW_TIMING: dict[str, str] = {
    "BUY": "start_of_session",
    "SELL": "end_of_session",
    "DIVIDEND": "end_of_session",
}

REASON_NO_VALUATION = "no_valuation"
REASON_INCOMPLETE_VALUATION = "incomplete_valuation"
REASON_UNDEFINED_RETURN = "undefined_return"
REASON_NO_BENCHMARK = "benchmark_unavailable"
REASON_NO_RISK_FREE = "risk_free_unavailable"
REASON_NEGATIVE_BETA = "beta_not_positive"

ASSUMPTIONS: tuple[str, ...] = (
    "Rendements HORS FLUX (TWR quotidien) : r = (V_t + ventes et dividendes du "
    "jour) / (V_{t-1} + achats du jour) − 1. Achats placés en début de séance, "
    "ventes et dividendes en fin de séance ; montants en euros au taux de la "
    "transaction, frais compris.",
    "La valeur du portefeuille est celle de /portfolio/history : clôtures "
    "ajustées des seuls splits, change EUR/USD yfinance de fin de journée, "
    "dividendes comptés à "
    "leur date de PAIEMENT saisie (la baisse de cours du détachement tombe "
    "donc un autre jour que le coupon).",
    "Versements et retraits n'entrent pas : ils déplacent de la trésorerie, "
    "pas des titres. La performance mesurée est celle des TITRES.",
    "Statistiques sur rendements de clôture à clôture, à partir de la "
    "deuxième séance ; les séances où une ligne (ou le benchmark) est "
    "reportée sont composées avec la séance fraîche suivante.",
    "Annualisation par √252 par observation, y compris pour une observation "
    "fusionnée sur deux séances.",
    "Benchmark ISDW.L en rendement total (distributions réinvesties, série "
    "yfinance — ligne en USD, non concernée par le défaut des lignes en "
    "pence), converti en euros au change de /portfolio/history.",
    "Taux sans risque : €STR (BCE), capitalisé par jour calendaire en ACT/360, "
    "dernier taux publié à la date ou avant. Base EUR, donc pas de taux "
    "américain. Les ratios le capitalisent jour par jour dans sa base ; le "
    "MIRR, qui capitalise en ACT/365F, le convertit d'abord en taux annuel "
    "EFFECTIF. Les deux conventions sont nommées là où elles s'appliquent, "
    "jamais mélangées dans un même quotient.",
    "Sharpe = moyenne(r − rf) / écart-type(r − rf) × √252 ; Sortino = "
    "moyenne(r − rf) × 252 / (√(moyenne(min(r − rf, 0)²)) × √252) ; Calmar = "
    "TWR annualisé / |drawdown maximal| ; bêta et corrélation sur rendements "
    "BRUTS ; tracking error = écart-type(r_p − r_b) × √252 ; ratio "
    "d'information = moyenne(r_p − r_b) × 252 / tracking error ; alpha de "
    "Jensen = [moyenne(r_p − rf) − β × moyenne(r_b − rf)] × 252 ; Treynor = "
    "moyenne(r_p − rf) × 252 / β.",
    "Drawdown mesuré à partir de la clôture de la première séance, sur "
    "l'indice de richesse du TWR — jamais sur la courbe de valeur.",
    "MIRR : taux de financement ET taux de réinvestissement posés à l'€STR "
    "moyen de la fenêtre, celui que `risk_free.mean_annual_pct` sert dans ce "
    "même payload. Deux hypothèses distinctes qui prennent la même valeur pour "
    "deux raisons mesurées : les achats sont financés par de la trésorerie en "
    "euros (aucun emprunt, aucun levier dans le modèle de transactions), et "
    "les produits de vente et dividendes ne sont PAS replacés "
    "automatiquement — ils dorment en liquidités sur le compte. Les deux taux "
    "sont surchargeables par requête, et le taux servi reste dans la réponse. "
    "L'€STR est publié en ACT/360 SIMPLE et ce calcul capitalise en ACT/365F : "
    "le taux posé est donc l'équivalent annuel EFFECTIF de la moyenne servie, "
    "et non cette moyenne telle quelle (D267 — mesuré le 2026-12-25, "
    "2,184890 % devient 2,239885 %, soit 5,500 pb, et le MIRR gagne 3,172 pb). "
    "`risk_free.mean_annual_pct` et `mirr_rate_assumption.mean_annual_pct` "
    "servent le taux de la BCE, NON converti ; `mirr_finance_rate` et "
    "`mirr_reinvestment_rate` servent celui qui entre dans le quotient. "
    "Mesures : docs/phase0/portfolio-mirr.md et "
    "docs/phase0/d267-mirr-base-de-taux.md.",
    "MIRR et XIRR lisent les MÊMES flux (`typed_portfolio_cash_flows`), la "
    "MÊME valeur terminale et la MÊME date de valorisation, toutes relues de "
    "/portfolio/summary et jamais redérivées ici. Quand les deux taux posés "
    "valent le XIRR, le MIRR vaut le XIRR : l'écart des deux mesures est donc "
    "la distance entre les taux déclarés et le taux interne, et rien d'autre.",
)


# --- Flux sur le calendrier ---------------------------------------------------------


def flows_on_calendar(
    flows: Sequence[tuple[date, float, str]], calendar: Sequence[date]
) -> tuple[dict[date, float], dict[date, float], int, int]:
    """Achats (montant positif) et ventes+dividendes par séance du calendrier.

    Un flux daté d'un jour sans séance (week-end, férié des deux places) est
    porté sur la PREMIÈRE séance qui suit : c'est à cette clôture que la
    position achetée apparaît dans la courbe. Un flux postérieur à la
    dernière séance n'entre pas (il est hors fenêtre) et il est compté.

    Rend `(achats, sorties, déplacés, hors_fenêtre)`.
    """
    buys: dict[date, float] = {}
    ends: dict[date, float] = {}
    moved = 0
    outside = 0
    ordered = sorted(calendar)
    for when, amount, kind in flows:
        target = next((d for d in ordered if d >= when), None)
        if target is None:
            outside += 1
            continue
        if target != when:
            moved += 1
        if kind == "BUY":
            # Montant de l'investisseur négatif à l'achat : le coût est son opposé.
            buys[target] = buys.get(target, 0.0) - amount
        else:
            ends[target] = ends.get(target, 0.0) + amount
    return buys, ends, moved, outside


def twr_chain(
    values: Mapping[date, float],
    buys: Mapping[date, float],
    ends: Mapping[date, float],
) -> tuple[list[tuple[date, float]] | None, str | None]:
    """Rendements quotidiens hors flux, dans l'ordre du calendrier.

    Une séance sans capital exposé ni avant ni après (portefeuille liquidé,
    aucun achat) n'a pas de rendement : elle est sautée, ce n'est pas une
    erreur. Un dénominateur nul face à une valeur non nulle, si : la chaîne
    est refusée entière (`undefined_return`).
    """
    chain: list[tuple[date, float]] = []
    previous = 0.0
    for day in sorted(values):
        value = values[day]
        base = previous + buys.get(day, 0.0)
        gain = value + ends.get(day, 0.0)
        if base <= 0:
            if abs(gain) <= 1e-12:
                previous = value
                continue
            return None, REASON_UNDEFINED_RETURN
        chain.append((day, gain / base - 1.0))
        previous = value
    return chain, None


def merge_stale(
    chain: Sequence[tuple[date, float]], stale: set[date]
) -> tuple[list[tuple[date, float]], int, int]:
    """Compose le rendement d'une séance reportée avec la séance fraîche suivante.

    Rend `(chaîne fusionnée, séances fusionnées, séances en attente)`. Les
    séances reportées EN FIN de chaîne n'ont pas encore de séance fraîche où
    se fondre : elles restent en attente, comptées, hors statistiques.
    """
    merged: list[tuple[date, float]] = []
    growth = 1.0
    pending = 0
    folded = 0
    for day, value in chain:
        growth *= 1.0 + value
        if day in stale:
            pending += 1
            continue
        if pending:
            folded += pending
        merged.append((day, growth - 1.0))
        growth = 1.0
        pending = 0
    return merged, folded, pending


# --- La séance commune --------------------------------------------------------------


def settled_session(
    points: Sequence[Mapping[str, Any]],
    as_of: date,
    *,
    benchmark_closes: Mapping[date, float],
    line_missed: Callable[[str, date, date], bool | None],
    benchmark_missed: Callable[[date, date], bool | None],
) -> dict[str, Any]:
    """La dernière séance où ni une ligne ni l'indice n'attend sa clôture.

    D91-2, mesuré le 2026-12-05 à 06:16 UTC : au 04/12, la courbe reportait
    AIXA et AIXA.DE (Xetra avait coté, −2,81 %) et ISDW.L n'avait pas sa
    clôture (Londres avait coté, −1,58 %). Le TWR composait le 04 des lignes
    américaines contre un indice plat. Les deux côtés sont des CLÔTURES : on
    n'en prend pas une à la cotation pour l'indice seul, ce qui déplacerait le
    biais sans l'ôter. La séance en retard sort de TOUTE la comparaison, et
    revient dès que la source l'a écrite.

    Un report un jour où la place n'a pas coté (férié) est une valeur juste,
    pas un retard. Une clôture POSTÉRIEURE dans la série de l'indice fait de
    la séance manquante un trou de la source, pas un retard. Une place qu'on
    ne sait pas juger (`None`) est nommée et ne retire rien.

    `line_missed(ticker, dernière clôture fraîche, séance)` et
    `benchmark_missed(dernière clôture, séance)` : la place a-t-elle coté
    entre les deux, au calendrier publié.
    """
    window = [p for p in points if p.get("date") and date.fromisoformat(p["date"]) <= as_of]
    excluded: list[dict[str, Any]] = []
    not_checked: list[dict[str, Any]] = []
    bench_last = max(benchmark_closes) if benchmark_closes else None
    settled: date | None = None
    for index in range(len(window) - 1, -1, -1):
        day = date.fromisoformat(window[index]["date"])
        behind: list[str] = []
        for ticker in window[index].get("stale_lines") or []:
            last_fresh = next(
                (
                    date.fromisoformat(p["date"])
                    for p in reversed(window[:index])
                    if ticker not in (p.get("stale_lines") or [])
                ),
                None,
            )
            missed = None if last_fresh is None else line_missed(ticker, last_fresh, day)
            if missed is None:
                not_checked.append(
                    {"date": day.isoformat(), "ticker": ticker, "reason": "exchange_not_judged"}
                )
            elif missed:
                behind.append(ticker)
        bench_behind = False
        if bench_last is not None and bench_last < day:
            missed = benchmark_missed(bench_last, day)
            if missed is None:
                not_checked.append(
                    {"date": day.isoformat(), "ticker": None, "reason": "exchange_not_judged"}
                )
            bench_behind = bool(missed)
        if behind or bench_behind:
            excluded.append(
                {"date": day.isoformat(), "lines_behind": behind, "benchmark_behind": bench_behind}
            )
            continue
        settled = day
        break
    bench_unchecked = "no_series" if bench_last is None else None
    unchecked = bool(not_checked) or bench_unchecked is not None
    return {
        "requested_session": window[-1]["date"] if window else None,
        "settled_session": settled.isoformat() if settled else None,
        "rule": "published_exchange_calendar",
        "sessions_excluded": excluded,
        "lines_not_checked": not_checked,
        "benchmark_not_checked": bench_unchecked,
        # `null` et non `true` quand une place n'a pas pu être jugée (D90).
        "complete": False if excluded else (None if unchecked else True),
    }


# --- Taux sans risque ---------------------------------------------------------------


def risk_free_by_period(
    estr: Sequence[tuple[date, float]], periods: Sequence[tuple[date, date]]
) -> list[float] | None:
    """Rendement sans risque de chaque période `(début exclu, fin incluse)`.

    Chaque jour calendaire `d` de `[début, fin[` porte le dernier €STR publié à
    `d` ou avant, capitalisé en ACT/360. `None` si un jour n'a aucun taux
    antérieur : un Sharpe au taux inventé serait pire qu'un Sharpe absent.
    """
    if not estr:
        return None
    series = {d: v for d, v in estr}
    # D253 : les dates triées UNE fois. La boucle ci-dessous avance jour
    # calendaire par jour calendaire ; sans préparation, chaque jour reparcourait
    # toute la série €STR — mesuré, doubler la profondeur multipliait le temps
    # par 3,5 à 4,4. Ce balayage n'est nommé par aucun des neuf constats de
    # l'audit D253 : il a été trouvé en mesurant, pas en relisant.
    jours = dates_triees(series)
    out: list[float] = []
    for start, end in periods:
        growth = 1.0
        cursor = start
        while cursor < end:
            rate, _ = close_on_or_before(series, cursor, keys=jours)
            if rate is None:
                return None
            growth *= 1.0 + rate / 100.0 / 360.0
            cursor += timedelta(days=1)
        out.append(growth - 1.0)
    return out


# --- Mesures -----------------------------------------------------------------------


def annualization_for(observations: int, sessions_covered: int) -> float:
    """`252 × observations / séances couvertes` (D281).

    `merge_stale` compose une séance reportée avec la séance fraîche suivante :
    la chaîne compte alors MOINS d'observations que de séances, et chacune couvre
    PLUS d'une séance. Les annualiser toutes par √252 sur-annualise d'un facteur
    `√(séances / observations)`.

    Mesuré en production le 2026-12-25, fenêtre 1 an, séance du 2026-12-24 :
    **212 séances, 203 observations, 7 fondues, 1 EN ATTENTE**, donc **210 séances
    couvertes** (203 + 7) et 1,0345 séance par observation. Effet sur les deux
    chiffres servis : **+1,71 %** sur la volatilité du portefeuille (31,984383 %
    servi contre 31,446793 %, écart **0,538 point**) et **+2,73 %** sur l'écart de
    suivi (199 observations, 26,771890 % contre 26,061291 %, écart **0,711 point**).

    **La dette annonçait 211 séances, et elle se trompait d'une.** 211 est la
    longueur de la chaîne de statistiques (212 moins la première, qui n'a pas de
    rendement) : elle compte la séance EN ATTENTE, que précisément aucune
    observation ne couvre. D'où `len(stats_chain) - own_pending` au point d'appel,
    et un effet servi plus PETIT que prédit — 0,538 point au lieu de 0,612.

    **Sans fusion, le facteur vaut 252 au bit près** — `observations ==
    sessions_covered`, donc le quotient vaut exactement 1,0 et le produit est
    `252 * 1.0`, identique à l'entier. C'est ce qui garantit qu'aucun chiffre de
    l'indice ne bouge (205 observations pour 205 séances, aucune fusion), et un
    test compare les deux empreintes flottantes.

    Garde : sans observation ou sans séance couverte, on rend le facteur nu —
    il n'y a alors aucune statistique à annualiser, et un quotient par zéro
    remplacerait une absence par une erreur.
    """
    if observations <= 0 or sessions_covered <= 0:
        return float(ANNUALIZATION_FACTOR)
    return ANNUALIZATION_FACTOR * observations / sessions_covered


def _annualized(cumulative: float, days: int) -> float | None:
    if days <= 0 or cumulative <= -1:
        return None
    return (1.0 + cumulative) ** (365.0 / days) - 1.0


def _wealth(chain: Sequence[tuple[date, float]]) -> dict[date, float]:
    level = 1.0
    out: dict[date, float] = {}
    for day, value in chain:
        level *= 1.0 + value
        out[day] = level
    return out


def own_block(
    chain: Sequence[tuple[date, float]],
    rf: Sequence[float] | None,
    *,
    annualized_return: float | None,
    annualization: float | None = None,
) -> dict[str, Any]:
    """Volatilité, drawdown, VaR, Sharpe, Sortino, Calmar d'une chaîne.

    `annualization` est le facteur EFFECTIF de la chaîne (D281) : `252` quand
    aucune séance n'est fusionnée, moins sinon. Omis, on retombe sur `252` —
    le défaut sert les appelants qui n'ont pas de fusion à déclarer.
    """
    facteur = float(ANNUALIZATION_FACTOR) if annualization is None else annualization
    returns = np.array([v for _, v in chain], dtype=float)
    n = len(returns)
    vol = float(returns.std(ddof=1) * math.sqrt(facteur)) if n >= 2 else None

    drawdown = drawdown_block(_wealth(chain))

    sharpe = sortino = None
    rf_reason: str | None = None
    if rf is None:
        rf_reason = REASON_NO_RISK_FREE
    elif n >= 2:
        excess = returns - np.asarray(rf, dtype=float)
        sd = float(excess.std(ddof=1))
        if sd > 0:
            sharpe = float(excess.mean()) / sd * math.sqrt(facteur)
        downside = math.sqrt(float((np.minimum(excess, 0.0) ** 2).mean()))
        if downside > 0:
            sortino = (
                float(excess.mean())
                * facteur
                / (downside * math.sqrt(facteur))
            )

    calmar = None
    mdd = drawdown.get("max_drawdown_pct")
    if annualized_return is not None and mdd is not None and mdd < 0:
        calmar = annualized_return / abs(mdd / 100.0)

    return {
        "observations": n,
        "volatility_annualized_pct": metric(
            vol * 100 if vol is not None else None, n, MIN_SESSIONS_DISPERSION
        ),
        "drawdown": drawdown,
        "var": {
            "horizon_sessions": 1,
            "method": VAR_METHOD,
            "levels": {
                f"{round(level * 100)}": historical_var(list(returns), level)
                for level in VAR_LEVELS
            },
            "ten_day": None,
            "ten_day_unavailable_reason": "not_defensible",
        },
        "sharpe": _with_rf(metric(sharpe, n, MIN_SESSIONS_MEAN), rf_reason),
        "sortino": _with_rf(metric(sortino, n, MIN_SESSIONS_MEAN), rf_reason),
        "calmar": metric(calmar, n, MIN_SESSIONS_MEAN),
    }


def _with_rf(block: dict[str, Any], rf_reason: str | None) -> dict[str, Any]:
    """Un ratio calculable par le nombre d'observations mais pas par le taux."""
    if rf_reason and block["unavailable_reason"] != REASON_INSUFFICIENT_HISTORY:
        return {**block, "value": None, "unavailable_reason": rf_reason}
    return block


def relative_block(
    portfolio: Sequence[float],
    benchmark: Sequence[float],
    rf: Sequence[float] | None,
    *,
    annualization: float | None = None,
) -> dict[str, Any]:
    """Bêta, corrélation, tracking error, IR, alpha de Jensen, Treynor.

    `annualization` : le facteur EFFECTIF de la chaîne JOINTE (D281). C'est
    elle qui porte le plus de fusions, les deux côtés devant être frais.
    """
    facteur = float(ANNUALIZATION_FACTOR) if annualization is None else annualization
    n = len(portfolio)
    p = np.asarray(portfolio, dtype=float)
    b = np.asarray(benchmark, dtype=float)
    fit = ols(p, b)
    beta = fit["beta"] if fit else None

    te = info = None
    if n >= 2:
        diff = p - b
        te_daily = float(diff.std(ddof=1))
        te = te_daily * math.sqrt(facteur)
        if te > 0:
            info = float(diff.mean()) * facteur / te

    jensen = treynor = None
    rf_reason: str | None = None
    if rf is None:
        rf_reason = REASON_NO_RISK_FREE
    elif n >= 2 and beta is not None:
        r = np.asarray(rf, dtype=float)
        ep = float((p - r).mean())
        eb = float((b - r).mean())
        jensen = (ep - beta * eb) * facteur
        if beta > 0:
            treynor = ep * facteur / beta

    treynor_block = _with_rf(metric(treynor, n, MIN_SESSIONS_MEAN), rf_reason)
    if treynor_block["unavailable_reason"] == REASON_DEGENERATE and beta is not None and beta <= 0:
        # Un Treynor sur un bêta négatif ou nul change de sens (ou divise par
        # zéro) : ce n'est pas un chiffre à servir, et la raison le dit.
        treynor_block = {**treynor_block, "unavailable_reason": REASON_NEGATIVE_BETA}

    return {
        "observations": n,
        "beta": metric(beta, n, MIN_SESSIONS_REGRESSION),
        "beta_standard_error": metric(fit["beta_se"] if fit else None, n, MIN_SESSIONS_REGRESSION),
        "correlation": metric(fit["correlation"] if fit else None, n, MIN_SESSIONS_REGRESSION),
        "r_squared": metric(fit["r_squared"] if fit else None, n, MIN_SESSIONS_REGRESSION),
        "tracking_error_pct": metric(
            te * 100 if te is not None else None, n, MIN_SESSIONS_DISPERSION
        ),
        "information_ratio": metric(info, n, MIN_SESSIONS_MEAN),
        "jensen_alpha_pct": _with_rf(
            metric(jensen * 100 if jensen is not None else None, n, MIN_SESSIONS_MEAN),
            rf_reason,
        ),
        "treynor": treynor_block,
    }


# --- Payload ------------------------------------------------------------------------


def benchmark_eur_levels(
    calendar: Sequence[date],
    closes: Mapping[date, float],
    fx_series: Mapping[date, float],
    *,
    currency: str,
) -> tuple[dict[date, float], set[date], float | None, date | None]:
    """Cours du benchmark en EUR à chaque séance, et les séances reportées.

    Recherche vers l'ARRIÈRE uniquement, comme `/portfolio/benchmark`. Rend
    aussi le niveau de RÉFÉRENCE (la dernière clôture STRICTEMENT antérieure à
    la première séance), qui ouvre le rendement du premier jour.
    """
    currency = (currency or "EUR").upper()
    levels: dict[date, float] = {}
    carried: set[date] = set()
    # D253 : une préparation par SÉRIE, hors de la boucle. `_eur` est appelée
    # deux fois par séance du calendrier et lit deux séries ; sans cela, chaque
    # séance reparcourait les clôtures ET le change. Même défaut que
    # `build_history` (F34, F138), sur une route que l'audit ne nomme pas.
    jours_closes = dates_triees(closes)
    jours_fx = dates_triees(fx_series)

    def _eur(day: date, strict_before: bool) -> tuple[float | None, date | None]:
        probe = day - timedelta(days=1) if strict_before else day
        price, price_day = close_on_or_before(closes, probe, keys=jours_closes)
        if price is None or price <= 0:
            return None, None
        if currency == "EUR":
            return price, price_day
        rate, _ = close_on_or_before(fx_series, probe, keys=jours_fx)
        if not rate:
            return None, None
        return price / rate, price_day

    for day in calendar:
        value, price_day = _eur(day, False)
        if value is None:
            continue
        levels[day] = value
        if price_day != day:
            carried.add(day)
    reference, reference_day = (None, None)
    if calendar:
        reference, reference_day = _eur(calendar[0], True)
    return levels, carried, reference, reference_day


def money_weighted_with_mirr(
    money_weighted: Mapping[str, Any] | None,
    flows: Sequence[tuple[date, float, str]],
    risk_free: Mapping[str, Any],
    *,
    finance_override: float | None = None,
    reinvestment_override: float | None = None,
) -> dict[str, Any] | None:
    """`money_weighted` enrichi du bloc `mirr_*`. Fonction pure.

    **Les flux ne sont PAS redérivés, et la valeur terminale non plus.** Les
    flux arrivent de `typed_portfolio_cash_flows`, le même appel qui alimente
    le TWR et le XIRR ; la valeur terminale et la date de valorisation sont
    relues dans `money_weighted`, que `/summary` a remplies. Une seconde
    lecture de l'un des trois divergerait un jour sans crier — c'est
    exactement ce que l'écart de 7,8e-6 € entre la valeur de `/summary` et le
    dernier point de `/history` rendrait indétectable.

    **Le taux posé est celui que `risk_free.mean_annual_pct` SERT**, jamais
    une seconde moyenne calculée ici : deux moyennes d'€STR dans un même
    payload seraient deux hypothèses sous un seul nom.
    """
    if not money_weighted:
        return None
    block = dict(money_weighted)
    raw_valuation = block.get("xirr_valuation_date")
    terminal = block.get("terminal_value_eur")
    mean_pct = risk_free.get("mean_annual_pct")
    # D267 : l'€STR est publié en ACT/360 SIMPLE et le MIRR capitalise en
    # ACT/365F. La moyenne servie était prise TELLE QUELLE pour un taux annuel
    # effectif, mélangeant deux conventions dans un même quotient — et la
    # contradiction était écrite dans le payload, qui sert `day_count:
    # "ACT/360"` à côté de `mirr_day_count: "ACT/365F"`. Le Sharpe de la même
    # réponse capitalise bien `rate / 100 / 360` jour par jour.
    #
    # Mesuré en production le 2026-12-25 : 2,184890 % servi contre 2,239885 %
    # effectifs (**5,500 pb**), et le MIRR passe de 11,5260347428 % à
    # 11,5577523599 % (**3,172 pb**).
    #
    # Le taux SERVI dans `risk_free.mean_annual_pct` n'est pas touché : c'est
    # celui de la BCE, et le convertir là le ferait mentir sur sa source. Seul
    # le taux qui ENTRE dans le calcul est converti, et il reste visible dans
    # `mirr_finance_rate` / `mirr_reinvestment_rate`.
    reference = (
        None
        if mean_pct is None
        else mirr_module.effective_annual_from_act360(mean_pct / 100.0)
    )

    if not raw_valuation or terminal is None:
        # Sans date de valorisation ou sans valeur terminale, le dernier flux
        # du calcul pondéré par l'argent est inconnu. Le MIRR ne le fabrique
        # pas : il se refuse, et la raison dit lequel des deux manque.
        reason = (
            mirr_module.REASON_MONEY_WEIGHTED_UNAVAILABLE
            if not raw_valuation
            else mirr_module.REASON_NO_VALUATION
        )
        block.update(
            {
                "mirr": None,
                "mirr_unavailable_reason": reason,
                "mirr_window_days": None,
                "mirr_first_cash_flow": None,
                "mirr_cash_flows": 0,
                "mirr_valuation_date": raw_valuation,
                "mirr_day_count": None,
                "mirr_annualized": True,
                "mirr_horizon_warning": None,
                "mirr_horizon_warning_below_days": HORIZON_WARNING_BELOW_DAYS,
                "mirr_finance_rate": None,
                "mirr_reinvestment_rate": None,
                "mirr_vs_xirr_pp": None,
            }
        )
        return block

    valuation = date.fromisoformat(str(raw_valuation))
    # La valeur terminale est le DERNIER flux du calcul, exactement comme
    # `/summary` la pose avant d'appeler le XIRR.
    amounts = [(when, amount) for when, amount, _ in flows]
    amounts.append((valuation, float(terminal)))

    finance = reference if finance_override is None else finance_override
    reinvestment = reference if reinvestment_override is None else reinvestment_override
    block.update(
        mirr_module.build_payload(
            amounts,
            valuation_date=valuation,
            finance_rate=finance,
            reinvestment_rate=reinvestment,
            finance_rate_overridden=finance_override is not None,
            reinvestment_rate_overridden=reinvestment_override is not None,
            reference_rate=reference,
        reference_rate_as_published=(None if mean_pct is None else mean_pct / 100.0),
            reference_first_date=risk_free.get("first_date"),
            reference_last_date=risk_free.get("last_date"),
            xirr=block.get("xirr"),
        )
    )
    return block


def build_performance(
    points: Sequence[Mapping[str, Any]],
    flows: Sequence[tuple[date, float, str]],
    *,
    as_of: date,
    benchmark_closes: Mapping[date, float],
    fx_series: Mapping[date, float],
    benchmark: Mapping[str, str],
    estr: Sequence[tuple[date, float]] | None,
    money_weighted: Mapping[str, Any] | None = None,
    mirr_finance_rate: float | None = None,
    mirr_reinvestment_rate: float | None = None,
) -> dict[str, Any]:
    """Payload complet de `/portfolio/performance`. Fonction pure."""
    window = [p for p in points if p.get("date") and date.fromisoformat(p["date"]) <= as_of]
    base: dict[str, Any] = {
        "shape_version": PERFORMANCE_SHAPE_VERSION,
        "base_currency": "EUR",
        "as_of": as_of.isoformat(),
        "computed_at": datetime.now(tz=timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "method": {
            "returns": "time_weighted_daily",
            "formula": "r_t = (V_t + S_t) / (V_{t-1} + B_t) - 1",
            "flow_timing": dict(FLOW_TIMING),
            "statistics_calendar": "union_then_merged",
            "annualization_factor": ANNUALIZATION_FACTOR,
            # D281 : le facteur NOMINAL. Celui réellement appliqué est servi dans
            # chaque bloc sous `annualization_factor_effective`, et il est plus
            # petit dès qu'une séance reportée a été fusionnée.
            "annualization_factor_note": (
                "252 est le facteur nominal. Une observation fusionnée couvre plus d'une séance, "
                "donc chaque bloc annualise par 252 × observations / séances couvertes et sert ce "
                "facteur sous `annualization_factor_effective`."
            ),
            "day_count": DAY_COUNT_CONVENTION,
            "min_observations": {
                "volatility_tracking_error_var_95": MIN_SESSIONS_DISPERSION,
                "var_99": MIN_SESSIONS_TAIL_99,
                "beta_correlation": MIN_SESSIONS_REGRESSION,
                "mean_based_ratios": MIN_SESSIONS_MEAN,
            },
        },
        "benchmark": {
            "symbol": benchmark.get("symbol"),
            "name": benchmark.get("name"),
            "currency": benchmark.get("currency"),
            "price_series": "close_total_return",
            "converted_to": "EUR",
        },
        "risk_free": {
            "series": ESTR_SERIES,
            "name": "€STR",
            "source": "ECB",
            "day_count": ESTR_DAY_COUNT,
            "mean_annual_pct": None,
            "first_date": None,
            "last_date": None,
            "unavailable_reason": None,
        },
        "money_weighted": dict(money_weighted) if money_weighted else None,
        "assumptions": list(ASSUMPTIONS),
    }
    # Les chemins de REFUS portent eux aussi le bloc `mirr_*` : sans moyenne
    # d'€STR servie, il sort `null` avec sa raison nommée. Un refus qui perd
    # des champs obligerait l'appelant à tester leur présence avant leur
    # valeur, et c'est précisément ce que la structure toujours servie évite.
    base["money_weighted"] = money_weighted_with_mirr(
        money_weighted,
        flows,
        base["risk_free"],
        finance_override=mirr_finance_rate,
        reinvestment_override=mirr_reinvestment_rate,
    )

    if not window:
        return {**base, "unavailable_reason": REASON_NO_VALUATION}
    incomplete = [p["date"] for p in window if not p.get("complete") or p.get("value_eur") is None]
    if incomplete:
        # Une valeur amputée d'une ligne fabrique un faux rendement de la taille
        # de la ligne : la chaîne est refusée plutôt que composée à travers.
        return {
            **base,
            "unavailable_reason": REASON_INCOMPLETE_VALUATION,
            "incomplete_dates": incomplete,
        }

    calendar = [date.fromisoformat(p["date"]) for p in window]
    values = {date.fromisoformat(p["date"]): float(p["value_eur"]) for p in window}
    stale_portfolio = {date.fromisoformat(p["date"]) for p in window if p.get("stale_lines")}

    buys, ends, moved, outside = flows_on_calendar(flows, calendar)
    chain, reason = twr_chain(values, buys, ends)
    if chain is None or not chain:
        return {**base, "unavailable_reason": reason or REASON_NO_VALUATION}

    first, last = calendar[0], calendar[-1]
    window_days = (last - first).days
    cumulative = math.prod(1.0 + v for _, v in chain) - 1.0
    annualized = _annualized(cumulative, window_days)

    # --- Chaînes de statistiques (deuxième séance incluse et au-delà) --------
    stats_chain = chain[1:] if chain[0][0] == first else list(chain)
    own, own_folded, own_pending = merge_stale(stats_chain, stale_portfolio)
    # D281 : les séances de la queue en attente ne sont couvertes par aucune
    # observation — les compter gonflerait le dénominateur et SOUS-annualiserait.
    own_annualization = annualization_for(len(own), len(stats_chain) - own_pending)

    b_levels, b_carried, b_reference, b_reference_day = benchmark_eur_levels(
        calendar, benchmark_closes, fx_series, currency=benchmark.get("currency") or "EUR"
    )
    bench_available = len(b_levels) == len(calendar) and b_reference is not None
    bench_block: dict[str, Any]
    relative: dict[str, Any]
    bench_cumulative = bench_annualized = None
    joint_folded = joint_pending = 0
    periods_joint: list[tuple[date, date]] = []
    if bench_available:
        b_chain_full: list[tuple[date, float]] = []
        previous = b_reference
        for day in calendar:
            b_chain_full.append((day, b_levels[day] / previous - 1.0))
            previous = b_levels[day]
        bench_cumulative = math.prod(1.0 + v for _, v in b_chain_full) - 1.0
        bench_annualized = _annualized(bench_cumulative, window_days)
        b_stats = b_chain_full[1:]
        b_own, _, b_pending = merge_stale(b_stats, b_carried)
        bench_annualization = annualization_for(len(b_own), len(b_stats) - b_pending)

        # Chaîne JOINTE : une séance n'est une observation que si les deux
        # côtés sont frais. Les deux séries sont fusionnées sur le MÊME
        # ensemble de séances, sinon elles ne s'aligneraient plus.
        joint_stale = stale_portfolio | b_carried
        p_by_day = dict(stats_chain)
        b_by_day = dict(b_stats)
        common = [d for d, _ in stats_chain if d in b_by_day]
        p_joint, joint_folded, joint_pending = merge_stale(
            [(d, p_by_day[d]) for d in common], joint_stale
        )
        b_joint, _, _ = merge_stale([(d, b_by_day[d]) for d in common], joint_stale)
        joint_annualization = annualization_for(len(p_joint), len(common) - joint_pending)
        periods_joint = _periods([d for d, _ in p_joint], first)
        rf_joint = risk_free_by_period(estr or [], periods_joint) if estr else None
        rf_bench_own = (
            risk_free_by_period(estr or [], _periods([d for d, _ in b_own], first))
            if estr
            else None
        )
        bench_block = {
            **base["benchmark"],
            "reference_close_date": b_reference_day.isoformat() if b_reference_day else None,
            "carried_forward_sessions": len(b_carried),
            "twr_cumulative_pct": bench_cumulative * 100,
            "twr_annualized_pct": bench_annualized * 100 if bench_annualized is not None else None,
            **own_block(
                b_own,
                rf_bench_own,
                annualized_return=bench_annualized,
                annualization=bench_annualization,
            ),
            "annualization_factor_effective": bench_annualization,
            "unavailable_reason": None,
        }
        relative = {
            "merged_sessions": joint_folded,
            "pending_tail_sessions": joint_pending,
            "annualization_factor_effective": joint_annualization,
            **relative_block(
                [v for _, v in p_joint],
                [v for _, v in b_joint],
                rf_joint,
                annualization=joint_annualization,
            ),
        }
    else:
        bench_block = {**base["benchmark"], "unavailable_reason": REASON_NO_BENCHMARK}
        relative = {"unavailable_reason": REASON_NO_BENCHMARK}

    own_periods = _periods([d for d, _ in own], first)
    rf_own = risk_free_by_period(estr or [], own_periods) if estr else None
    risk_free = dict(base["risk_free"])
    if not estr:
        risk_free["unavailable_reason"] = REASON_NO_RISK_FREE
    else:
        in_window = [(d, v) for d, v in estr if first <= d <= last]
        if in_window:
            risk_free["mean_annual_pct"] = sum(v for _, v in in_window) / len(in_window)
            risk_free["first_date"] = in_window[0][0].isoformat()
            risk_free["last_date"] = in_window[-1][0].isoformat()
        if rf_own is None:
            risk_free["unavailable_reason"] = REASON_NO_RISK_FREE

    horizon_warning = window_days < HORIZON_WARNING_BELOW_DAYS
    return {
        **base,
        "unavailable_reason": None,
        # Recalculé avec le `risk_free` DÉFINITIF : c'est ici seulement que la
        # moyenne d'€STR de la fenêtre existe, et le MIRR doit poser le taux
        # que le payload sert, pas un autre.
        "money_weighted": money_weighted_with_mirr(
            money_weighted,
            flows,
            risk_free,
            finance_override=mirr_finance_rate,
            reinvestment_override=mirr_reinvestment_rate,
        ),
        "coverage": {
            "first_session": first.isoformat(),
            "last_session": last.isoformat(),
            "sessions": len(calendar),
            "twr_returns": len(chain),
            "statistics_returns": len(own),
            "merged_sessions": own_folded,
            "pending_tail_sessions": own_pending,
            "cash_flows": len([f for f in flows if f[0] <= last]),
            "cash_flows_moved_to_next_session": moved,
            "cash_flows_after_window": outside,
        },
        "twr": {
            "cumulative_pct": cumulative * 100,
            "annualized_pct": annualized * 100 if annualized is not None else None,
            "window_days": window_days,
            "annualized": True,
            "horizon_warning": horizon_warning,
            "horizon_warning_below_days": HORIZON_WARNING_BELOW_DAYS,
        },
        # LE CONTRASTE, servi pour qu'il ne se refasse pas à la main : la
        # variation de la courbe de valeur inclut les versements.
        "value_change": {
            "first_value_eur": values[first],
            "last_value_eur": values[last],
            "change_pct": (values[last] / values[first] - 1.0) * 100,
            "note": (
                "Variation de la courbe de VALEUR, versements compris : ce "
                "n'est PAS une performance. La performance est `twr`."
            ),
        },
        "risk_free": risk_free,
        "portfolio": {
            # D281 : le facteur EFFECTIVEMENT employé, à côté du 252 nominal que
            # `method.annualization_factor` déclare. Les deux sont servis parce
            # qu'ils diffèrent dès qu'une séance est fusionnée, et qu'un lecteur
            # doit pouvoir refaire le calcul depuis `coverage`.
            "annualization_factor_effective": own_annualization,
            **own_block(
                own,
                rf_own,
                annualized_return=annualized,
                annualization=own_annualization,
            ),
        },
        "benchmark": bench_block,
        "relative": relative,
    }


def _periods(days: Sequence[date], first: date) -> list[tuple[date, date]]:
    """Périodes `(borne précédente, borne)` d'une chaîne qui démarre après `first`."""
    out: list[tuple[date, date]] = []
    previous = first
    for day in days:
        out.append((previous, day))
        previous = day
    return out

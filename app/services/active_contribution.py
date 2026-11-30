"""La contribution de chaque ligne à l'écart avec l'indice.

Module pur, branché dans `/portfolio/performance` (bloc `active_contribution`).
Mesures et décision : `docs/phase0/contribution-ecart.md` (lot 19-0), que la
sonde `scripts/measure_contribution_ecart.py` rejoue en important CE module.

L'écart servi est arithmétique : `TWR portefeuille − TWR ISDW`, même fenêtre,
même calendrier. Le jour `t`, la ligne `i` contribue

    c_i,t = (V_i,t + S_i,t − V_i,t−1 − B_i,t) / (V_t−1 + B_t)

au rendement du jour (la formule servie, ligne par ligne), et
`a_i,t = c_i,t − w_i,t · r_b,t` à l'écart du jour, `w_i,t = (V_i,t−1 + B_i,t)
/ (V_t−1 + B_t)` étant son poids dans le capital exposé. Les jours sont liés
par Carino (`performance_bridge.carino_lines`).

Le choix du lien déplace une ligne d'un point (AIXA : +0,83 par Carino, +1,84
par Menchero, mesuré à 19-0) : la contribution Menchero et l'écart des deux
sont donc servis avec chaque ligne, le pire nommé — sans eux, « AIXA +0,83
point » se lirait comme un fait.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Mapping, Sequence

from app.services import performance_bridge as PB
from app.services.portfolio_engine import typed_portfolio_cash_flows
from app.services.portfolio_performance import benchmark_eur_levels, flows_on_calendar, twr_chain

# Mesuré à 19-0 : les lignes redonnent le rendement du jour à 3,7e-16, le lien
# de Carino redonne l'écart à 2,1e-14 point. Au-delà, les entrées ne sont plus
# celles de la chaîne servie : le bloc se refuse plutôt que d'expliquer un
# autre écart que celui affiché (même règle que le pont du lot 18).
DAY_TOLERANCE = 1e-9
GAP_TOLERANCE_PP = 1e-6

REASON_INPUTS_UNAVAILABLE = "contribution_inputs_unavailable"
REASON_FLOWS_NOT_CONVERTIBLE = "flows_not_convertible"
REASON_NO_BENCHMARK = "benchmark_unavailable"
REASON_SKIPPED_SESSIONS = "chain_skips_sessions"
REASON_PORTFOLIO_MISMATCH = "portfolio_twr_mismatch"
REASON_BENCHMARK_MISMATCH = "benchmark_twr_mismatch"
REASON_LINES_DO_NOT_SUM = "lines_do_not_sum"
REASON_DOES_NOT_CLOSE = "contribution_does_not_close"

LINK = "carino"
COMPARISON_LINK = "menchero"

NOTE = (
    "Écart = TWR du portefeuille − TWR de l'indice, en points. Chaque ligne y "
    "contribue pour son rendement du jour moins celui de l'indice sur l'argent "
    "qu'elle immobilisait, jours liés par Carino : la somme des lignes redonne "
    "l'écart. Le lien de Menchero, aussi publié, répartit autrement : l'écart "
    "des deux est servi par ligne. `absolute_carino_pp` est ce que la ligne a "
    "rapporté au TWR : une autre grandeur, jamais à additionner à l'écart. "
    "Lignes telles que saisies ; deux lignes d'un même ISIN sont regroupées à "
    "côté, jamais en silence."
)


# --- Chaînes ------------------------------------------------------------------------


def benchmark_chain(
    calendar: Sequence[date],
    closes: Mapping[date, float],
    fx: Mapping[date, float],
    *,
    currency: str,
) -> tuple[list[tuple[date, float]] | None, set[date], date | None]:
    """La chaîne de l'indice servie : `benchmark_eur_levels`, clôture sur clôture.

    `None` si une séance manque ou si la clôture de référence manque, comme
    `build_performance` qui ne sert alors pas l'indice.
    """
    levels, carried, reference, reference_day = benchmark_eur_levels(
        calendar, closes, fx, currency=currency
    )
    if len(levels) != len(calendar) or reference is None:
        return None, carried, reference_day
    out: list[tuple[date, float]] = []
    previous = reference
    for day in calendar:
        out.append((day, levels[day] / previous - 1.0))
        previous = levels[day]
    return out, carried, reference_day


def daily_lines(
    transactions: Sequence[Mapping[str, Any]],
    closes: Mapping[str, Mapping[date, float]],
    fx: Mapping[date, float],
    *,
    splits: Mapping[str, Any] | None,
    currencies: Mapping[str, str],
    calendar: Sequence[date],
) -> tuple[dict[date, dict[str, float]], dict[date, dict[str, float]]] | str:
    """Par séance et par ligne : contribution au rendement du jour, et poids exposé.

    Les flux d'une ligne sont `typed_portfolio_cash_flows` appliqué à ses
    seules transactions : la somme des lignes est le flux servi. Rend la
    raison du refus si une ligne détenue n'a ni clôture ni change, ou si un
    flux n'est pas convertible.
    """
    orders = [t for t in transactions if str(t.get("transaction_type", "")).upper() in PB.ORDERS]
    lines = PB.line_values(
        orders, closes, fx, splits=splits, currencies=currencies, calendar=calendar
    )
    if lines is None:
        return REASON_INPUTS_UNAVAILABLE
    tickers = sorted({str(t["ticker"]) for t in transactions if t.get("ticker")})
    per_line: dict[str, tuple[dict[date, float], dict[date, float]]] = {}
    for ticker in tickers:
        flows, reason, _ = typed_portfolio_cash_flows(
            [t for t in transactions if t.get("ticker") == ticker]
        )
        if reason is not None:
            return REASON_FLOWS_NOT_CONVERTIBLE
        buys, ends, _, _ = flows_on_calendar(flows, calendar)
        per_line[ticker] = (buys, ends)
    flows, reason, _ = typed_portfolio_cash_flows(list(transactions))
    if reason is not None:
        return REASON_FLOWS_NOT_CONVERTIBLE
    buys_all, _, _, _ = flows_on_calendar(flows, calendar)

    contrib: dict[date, dict[str, float]] = {}
    weight: dict[date, dict[str, float]] = {}
    previous: dict[str, float] = {}
    for day in calendar:
        today = {t: v for t, (v, _) in lines[day].items()}
        base = sum(previous.values()) + buys_all.get(day, 0.0)
        if base > 0:
            c_day: dict[str, float] = {}
            w_day: dict[str, float] = {}
            for ticker in tickers:
                b_i = per_line[ticker][0].get(day, 0.0)
                s_i = per_line[ticker][1].get(day, 0.0)
                v0 = previous.get(ticker, 0.0)
                v1 = today.get(ticker, 0.0)
                if v0 == 0 and v1 == 0 and b_i == 0 and s_i == 0:
                    continue
                c_day[ticker] = (v1 + s_i - v0 - b_i) / base
                w_day[ticker] = (v0 + b_i) / base
            contrib[day] = c_day
            weight[day] = w_day
        previous = today
    return contrib, weight


def menchero_lines(
    active: Mapping[date, Mapping[str, float]],
    p_chain: Sequence[tuple[date, float]],
    b_chain: Sequence[tuple[date, float]],
) -> dict[str, float]:
    """Lien de Menchero (2000) : facteur commun M et correction quadratique."""
    rp, rb = PB.cumulative(p_chain), PB.cumulative(b_chain)
    n = len(p_chain)
    b_by_day = dict(b_chain)
    diffs = [(d, r - b_by_day[d]) for d, r in p_chain]
    spread = (1 + rp) ** (1 / n) - (1 + rb) ** (1 / n)
    # Rp = Rb : la limite de M est (1 + R)^((n−1)/n), sans division par zéro.
    big_m = (1 + rp) ** ((n - 1) / n) if abs(spread) < 1e-15 else (rp - rb) / (n * spread)
    total = sum(a for _, a in diffs)
    squares = sum(a * a for _, a in diffs)
    out: dict[str, float] = {}
    for day, a in diffs:
        correction = ((rp - rb) - big_m * total) / squares * a if squares > 0 else 0.0
        factor = big_m + correction
        for ticker, x in active.get(day, {}).items():
            out[ticker] = out.get(ticker, 0.0) + x * factor
    return out


# --- Le bloc ------------------------------------------------------------------------


def contribution_unavailable(reason: str) -> dict[str, Any]:
    return {"unavailable_reason": reason, "link": LINK, "note": NOTE}


def build_active_contribution(
    transactions: Sequence[Mapping[str, Any]],
    closes: Mapping[str, Mapping[date, float]],
    fx: Mapping[date, float],
    *,
    splits: Mapping[str, Any] | None,
    currencies: Mapping[str, str],
    curve: Mapping[date, float],
    benchmark_closes: Mapping[date, float],
    benchmark_fx: Mapping[date, float],
    benchmark_currency: str,
    served_twr_pct: float,
    served_benchmark_twr_pct: float,
) -> dict[str, Any]:
    """Le bloc `active_contribution` de `/portfolio/performance`. Fonction pure.

    `curve` est la courbe servie, `benchmark_closes` et `benchmark_fx` les
    entrées mêmes de l'indice servi : le bloc redonne les deux TWR servis et
    leur écart, ou se refuse.
    """
    calendar = sorted(curve)
    b_chain, _, _ = benchmark_chain(
        calendar, benchmark_closes, benchmark_fx, currency=benchmark_currency
    )
    if b_chain is None:
        return contribution_unavailable(REASON_NO_BENCHMARK)
    flows, reason, _ = typed_portfolio_cash_flows(list(transactions))
    if reason is not None:
        return contribution_unavailable(REASON_FLOWS_NOT_CONVERTIBLE)
    buys, ends, _, _ = flows_on_calendar(flows, calendar)
    p_chain, why = twr_chain(curve, buys, ends)
    if p_chain is None:
        return contribution_unavailable(why or REASON_INPUTS_UNAVAILABLE)
    if [d for d, _ in p_chain] != calendar:
        # Une séance sans capital exposé n'a pas de rendement du portefeuille
        # mais en a un de l'indice : l'écart du jour ne se répartirait sur
        # aucune ligne et la somme ne fermerait pas.
        return contribution_unavailable(REASON_SKIPPED_SESSIONS)
    rp, rb = PB.cumulative(p_chain), PB.cumulative(b_chain)
    if abs(rp * 100 - served_twr_pct) > GAP_TOLERANCE_PP:
        return contribution_unavailable(REASON_PORTFOLIO_MISMATCH)
    if abs(rb * 100 - served_benchmark_twr_pct) > GAP_TOLERANCE_PP:
        return contribution_unavailable(REASON_BENCHMARK_MISMATCH)

    daily = daily_lines(
        transactions, closes, fx, splits=splits, currencies=currencies, calendar=calendar
    )
    if isinstance(daily, str):
        return contribution_unavailable(daily)
    contrib, weight = daily
    for day, r in p_chain:
        if abs(sum(contrib.get(day, {}).values()) - r) > DAY_TOLERANCE:
            return contribution_unavailable(REASON_LINES_DO_NOT_SUM)

    rb_by_day = dict(b_chain)
    active = {
        d: {t: c - weight[d][t] * rb_by_day[d] for t, c in contrib.get(d, {}).items()}
        for d in calendar
    }
    gap_pp = (rp - rb) * 100
    carino = {t: v * 100 for t, v in PB.carino_lines(active, p_chain, b_chain).items()}
    if abs(sum(carino.values()) - gap_pp) > GAP_TOLERANCE_PP:
        return contribution_unavailable(REASON_DOES_NOT_CLOSE)
    zero = [(d, 0.0) for d in calendar]
    absolute = {t: v * 100 for t, v in PB.carino_lines(contrib, p_chain, zero).items()}
    menchero = {t: v * 100 for t, v in menchero_lines(active, p_chain, b_chain).items()}
    unlinked: dict[str, float] = {}
    for d in calendar:
        for t, x in active[d].items():
            unlinked[t] = unlinked.get(t, 0.0) + x * 100
    n = len(calendar)

    lines = [
        {
            "ticker": t,
            "active_carino_pp": carino[t],
            "active_menchero_pp": menchero[t],
            "carino_minus_menchero_pp": carino[t] - menchero[t],
            "absolute_carino_pp": absolute[t],
            "mean_exposed_weight_pct": sum(weight.get(d, {}).get(t, 0.0) for d in calendar) / n * 100,
            "sessions_exposed": sum(1 for d in calendar if t in weight.get(d, {})),
        }
        for t in sorted(carino, key=lambda k: (-carino[k], k))
    ]
    worst = max(lines, key=lambda line: abs(line["carino_minus_menchero_pp"]))
    return {
        "unavailable_reason": None,
        "link": LINK,
        "comparison_link": COMPARISON_LINK,
        "sessions": n,
        "portfolio_twr_pct": rp * 100,
        "benchmark_twr_pct": rb * 100,
        "active_gap_pp": gap_pp,
        "lines": lines,
        "sums": {
            "active_carino_pp": sum(carino.values()),
            "active_menchero_pp": sum(menchero.values()),
            "absolute_carino_pp": sum(absolute.values()),
            "unlinked_pp": sum(unlinked.values()),
            "unlinked_residual_pp": gap_pp - sum(unlinked.values()),
        },
        "worst_link_gap": {
            "ticker": worst["ticker"],
            "carino_minus_menchero_pp": worst["carino_minus_menchero_pp"],
        },
        "by_isin": _by_isin(transactions, lines),
        "note": NOTE,
    }


def _by_isin(
    transactions: Sequence[Mapping[str, Any]], lines: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Les lignes d'un même ISIN additionnées, à côté des lignes saisies.

    Même règle que `concentration.by_isin` de `/summary` : une ligne sans ISIN
    n'est jamais rapprochée d'une autre, et elle est nommée. Les sommes restent
    exactes : chaque lien est linéaire dans les contributions.
    """
    isin_of: dict[str, str] = {}
    for tx in transactions:
        if tx.get("ticker") and tx.get("isin"):
            isin_of[str(tx["ticker"])] = str(tx["isin"])
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for line in lines:
        isin = isin_of.get(line["ticker"])
        if isin:
            groups.setdefault(isin, []).append(line)
    keys = ("active_carino_pp", "active_menchero_pp", "absolute_carino_pp", "mean_exposed_weight_pct")
    return {
        "merged": [
            {
                "isin": isin,
                "tickers": [line["ticker"] for line in members],
                **{k: sum(line[k] for line in members) for k in keys},
            }
            for isin, members in sorted(groups.items())
            if len(members) > 1
        ],
        "lines_without_isin": [line["ticker"] for line in lines if line["ticker"] not in isin_of],
    }

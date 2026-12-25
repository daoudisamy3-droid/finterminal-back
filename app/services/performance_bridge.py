"""Le pont de performance : du rendement des cours au TWR servi.

Module pur, branché dans `/portfolio/performance` (bloc `bridge`). Mesures et
décision : `docs/phase0/pont-performance.md` (lot 18-0), que la sonde
`scripts/measure_pont_performance.py` rejoue en important CE module.

Le TWR servi est NET (frais dans le coût), en EUR (change yfinance de fin de
journée) et dividendes compris. Le pont le refait sous quatre états, chacun un
VRAI TWR lisible seul, dans un ordre nommé :

    A  cours seuls, en devise locale, bruts de frais
    B  + dividendes
    C  + change
    D  − frais observés (`transactions.fees`)  = le TWR servi

« En devise locale » : la séance `t` est valorisée aux cours de `t` mais au
change de la séance PRÉCÉDENTE ; l'écart avec la valorisation au change de `t`
est l'effet de change du jour, ligne par ligne.

Un pont composé n'est pas additif : mesuré à 18-0, l'ordre des marches bouge
les frais de 0,70 point et le change de 0,65. L'étendue de chaque effet sur
les quatre états des deux autres facteurs est donc servie avec la marche —
sans elle, « les frais coûtent 12,25 points » se lirait comme un fait.

Le change au FIXING BCE (14 h 15, Francfort, avant la clôture américaine) est
servi À CÔTÉ, avec son écart au TWR servi (−0,34 point à 18-0) : un pont au
fixing ne fermerait pas sur le TWR affiché, et rien ne le dirait.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Mapping, Sequence

from app.services.portfolio_engine import typed_portfolio_cash_flows
from app.services.portfolio_history import (
    _carry,
    _held_on,
    dates_triees,
    quantities_by_day,
)
from app.services.portfolio_performance import flows_on_calendar

ORDERS = ("BUY", "SELL")

STEP_ORDER: tuple[str, ...] = ("price_local_gross", "dividends", "fx", "fees")

# Le pont doit redonner la courbe servie et le TWR servi. Mesuré à 18-0 :
# courbe à 5,7e-14 €, TWR à 0 près. Un écart au-delà dit que les entrées ne
# sont plus celles de la courbe (source qui a bougé entre deux lectures) :
# le pont se refuse plutôt que d'expliquer un autre TWR que celui affiché.
CURVE_TOLERANCE_EUR = 1e-6
TWR_TOLERANCE_PP = 1e-6

REASON_CURVE_MISMATCH = "bridge_curve_mismatch"
REASON_DOES_NOT_CLOSE = "bridge_does_not_close"
REASON_INPUTS_UNAVAILABLE = "bridge_inputs_unavailable"
REASON_FEES_NOT_CONVERTIBLE = "fees_not_convertible"
REASON_ECB_UNAVAILABLE = "ecb_rates_unavailable"
REASON_ECB_INCOMPLETE = "ecb_rates_incomplete"

NOTE = (
    "Quatre TWR réels, dans cet ordre : cours seuls en devise locale bruts de "
    "frais, + dividendes, + change, − frais = le TWR servi. Chaque marche est "
    "la différence de deux TWR. Un pont composé n'est pas additif : la taille "
    "d'une marche dépend de l'ordre, d'où `range_by_order_pp`. Change au "
    "change yfinance de fin de journée, celui du TWR servi ; le fixing BCE est "
    "servi à côté avec son écart, il ne remplace pas la chaîne."
)


# --- Valeurs par ligne --------------------------------------------------------------


def line_values(
    orders: Sequence[Mapping[str, Any]],
    closes: Mapping[str, Mapping[date, float]],
    fx: Mapping[date, float],
    *,
    splits: Mapping[str, Any] | None,
    currencies: Mapping[str, str],
    calendar: Sequence[date],
) -> dict[date, dict[str, tuple[float, float]]] | None:
    """Par séance et par ligne : (valeur au change du jour, au change de la veille).

    Même quantité, même clôture reportée et même change reporté que
    `build_history` : la somme des lignes au change du jour redonne la courbe.
    `None` si une ligne détenue n'a ni clôture ni change : le pont ne
    s'invente pas une valeur.
    """
    steps = quantities_by_day(orders, splits)
    # D253 : les dates triées, une fois par série, hors de la boucle. Le pont
    # lit les MÊMES séries que `build_history` et doit les lire de la même
    # façon — deux reports écrits différemment finiraient par diverger sur le
    # cas limite, et aucun test ne le dirait.
    fx_keys = dates_triees(fx)
    close_keys = {ticker: dates_triees(series) for ticker, series in closes.items()}
    out: dict[date, dict[str, tuple[float, float]]] = {}
    previous_rate: float | None = None
    for day in calendar:
        rate, _ = _carry(fx, day, fx_keys)
        prior = previous_rate if previous_rate is not None else rate
        lines: dict[str, tuple[float, float]] = {}
        for ticker in sorted(steps):
            qty = _held_on(steps[ticker], day)
            if abs(qty) <= 1e-9:
                continue
            close, _ = _carry(closes.get(ticker) or {}, day, close_keys.get(ticker))
            if close is None:
                return None
            native = qty * close
            if currencies.get(ticker, "EUR") == "EUR":
                lines[ticker] = (native, native)
            elif rate is None or prior is None:
                return None
            else:
                lines[ticker] = (native / rate, native / prior)
        out[day] = lines
        if rate is not None:
            previous_rate = rate
    return out


def gross_flows(
    txs: Sequence[Mapping[str, Any]],
) -> tuple[list[tuple[date, float, str]], float] | None:
    """Les flux servis, frais observés rendus : (flux bruts, frais en EUR).

    Frais de la colonne `fees` (jamais le barème), convertis au taux de la
    transaction. `None` si un ordre porte des frais sans taux de conversion.
    """
    flows, reason, _ = typed_portfolio_cash_flows(list(txs))
    if reason is not None:
        return None
    fees_by_key: dict[tuple[date, str], float] = {}
    total = 0.0
    for tx in txs:
        if str(tx.get("transaction_type", "")).upper() not in ORDERS:
            continue
        fee = float(tx.get("fees") or 0)
        rate = tx.get("fx_rate_to_eur")
        if fee and rate is None:
            return None
        fee_eur = fee * float(rate) if fee else 0.0
        key = (date.fromisoformat(str(tx["date"])[:10]), str(tx["transaction_type"]).upper())
        fees_by_key[key] = fees_by_key.get(key, 0.0) + fee_eur
        total += fee_eur
    out: list[tuple[date, float, str]] = []
    seen: set[tuple[date, str]] = set()
    for when, amount, kind in flows:
        key = (when, kind)
        if kind in ORDERS and key not in seen:
            # Les frais du jour et du type, rendus une fois : un achat coûte
            # moins, une vente rapporte plus. Le jour reste le même, donc le
            # placement dans la séance aussi.
            amount += fees_by_key.get(key, 0.0)
            seen.add(key)
        out.append((when, amount, kind))
    return out, total


# --- Chaînes ------------------------------------------------------------------------


def chain(
    calendar: Sequence[date],
    end_values: Mapping[date, float],
    prev_values: Mapping[date, float],
    flows: Sequence[tuple[date, float, str]],
) -> list[tuple[date, float]]:
    """La formule servie, avec une valeur de fin de séance au choix.

    r_t = (Vfin_t + S_t) / (V_{t-1} + B_t) − 1, où `V_{t-1}` est TOUJOURS la
    valeur EUR de la veille (au change de la veille) et `Vfin_t` la valeur du
    jour au change choisi.
    """
    buys, ends, _, _ = flows_on_calendar(flows, calendar)
    out: list[tuple[date, float]] = []
    previous = 0.0
    for day in calendar:
        base = previous + buys.get(day, 0.0)
        gain = end_values[day] + ends.get(day, 0.0)
        if base > 0:
            out.append((day, gain / base - 1.0))
        previous = prev_values[day]
    return out


def cumulative(c: Sequence[tuple[date, float]]) -> float:
    return math.prod(1 + r for _, r in c) - 1


def carino_lines(
    contributions: Mapping[date, Mapping[str, float]],
    with_effect: Sequence[tuple[date, float]],
    without: Sequence[tuple[date, float]],
) -> dict[str, float]:
    """Contributions quotidiennes par ligne, liées par Carino sur l'écart des deux chaînes."""
    rp, rb = cumulative(with_effect), cumulative(without)

    def k(a: float, b: float) -> float:
        return 1.0 / (1 + a) if abs(a - b) < 1e-15 else (math.log1p(a) - math.log1p(b)) / (a - b)

    big_k = k(rp, rb)
    b_by_day = dict(without)
    out: dict[str, float] = {}
    for day, r in with_effect:
        kt = k(r, b_by_day[day])
        for ticker, c in contributions.get(day, {}).items():
            out[ticker] = out.get(ticker, 0.0) + c * kt / big_k
    return out


# --- Le pont ------------------------------------------------------------------------


def measure(
    transactions: Sequence[Mapping[str, Any]],
    closes: Mapping[str, Mapping[date, float]],
    fx: Mapping[date, float],
    *,
    splits: Mapping[str, Any] | None,
    currencies: Mapping[str, str],
    calendar: Sequence[date],
) -> dict[str, Any] | str:
    """Les huit TWR (devise × dividendes × frais), le change par ligne, les frais.

    Rend le dictionnaire de mesures, ou la raison du refus.
    """
    orders = [t for t in transactions if str(t.get("transaction_type", "")).upper() in ORDERS]
    lines = line_values(
        orders, closes, fx, splits=splits, currencies=currencies, calendar=calendar
    )
    if lines is None:
        return REASON_INPUTS_UNAVAILABLE
    v_eur = {d: sum(v for v, _ in lines[d].values()) for d in calendar}
    v_loc = {d: sum(v for _, v in lines[d].values()) for d in calendar}

    net, reason, _ = typed_portfolio_cash_flows(list(transactions))
    gross = gross_flows(transactions)
    if reason is not None or gross is None:
        return REASON_FEES_NOT_CONVERTIBLE
    gross_list, fees_eur = gross
    variants = {"net": net, "gross": gross_list}
    chains: dict[str, list[tuple[date, float]]] = {}
    for fees in ("gross", "net"):
        for div in ("div", "nodiv"):
            flows = [f for f in variants[fees] if div == "div" or f[2] != "DIVIDEND"]
            for cur in ("local", "eur"):
                end = v_loc if cur == "local" else v_eur
                chains[f"{cur}_{div}_{fees}"] = chain(calendar, end, v_eur, flows)
    cum = {name: cumulative(c) * 100 for name, c in chains.items()}

    # Effet de change par ligne : écart des valeurs de fin de séance rapporté
    # au capital exposé du jour, puis lié par Carino sur l'écart des chaînes
    # avec et sans change de la marche C (brutes de frais, dividendes compris) :
    # la somme des lignes redonne alors la marche C elle-même (1e-9, à 18-0).
    buys, _, _, _ = flows_on_calendar(gross_list, calendar)
    contributions: dict[date, dict[str, float]] = {}
    previous = 0.0
    for day in calendar:
        base = previous + buys.get(day, 0.0)
        if base > 0:
            contributions[day] = {t: (eur - loc) / base for t, (eur, loc) in lines[day].items()}
        previous = v_eur[day]
    fx_lines = carino_lines(contributions, chains["eur_div_gross"], chains["local_div_gross"])

    return {
        "v_eur": v_eur,
        "chains": chains,
        "cum": cum,
        "fx_by_line_pp": {t: v * 100 for t, v in sorted(fx_lines.items())},
        "fees_eur": fees_eur,
        "orders": len(orders),
        "orders_with_fees": sum(1 for t in orders if float(t.get("fees") or 0) > 0),
        "dividends_eur": sum(a for _, a, k in net if k == "DIVIDEND"),
    }


def steps_pp(cum: Mapping[str, float]) -> dict[str, float]:
    """Les quatre marches dans l'ordre servi ; leur somme est le TWR net."""
    return {
        "price_local_gross": cum["local_nodiv_gross"],
        "dividends": cum["local_div_gross"] - cum["local_nodiv_gross"],
        "fx": cum["eur_div_gross"] - cum["local_div_gross"],
        "fees": cum["eur_div_net"] - cum["eur_div_gross"],
    }


def effect_by_state(cum: Mapping[str, float]) -> dict[str, dict[str, float]]:
    """Chaque effet mesuré dans les quatre états des deux autres facteurs."""
    out: dict[str, dict[str, float]] = {"dividends": {}, "fx": {}, "fees": {}}
    for b in ("div", "nodiv"):
        for c in ("gross", "net"):
            out["fx"][f"{b}_{c}"] = cum[f"eur_{b}_{c}"] - cum[f"local_{b}_{c}"]
    for a in ("local", "eur"):
        for c in ("gross", "net"):
            out["dividends"][f"{a}_{c}"] = cum[f"{a}_div_{c}"] - cum[f"{a}_nodiv_{c}"]
        for b in ("div", "nodiv"):
            out["fees"][f"{a}_{b}"] = cum[f"{a}_{b}_net"] - cum[f"{a}_{b}_gross"]
    return out


def bridge_unavailable(reason: str) -> dict[str, Any]:
    return {"unavailable_reason": reason, "order": list(STEP_ORDER), "note": NOTE}


def build_bridge(
    transactions: Sequence[Mapping[str, Any]],
    closes: Mapping[str, Mapping[date, float]],
    fx: Mapping[date, float],
    *,
    splits: Mapping[str, Any] | None,
    currencies: Mapping[str, str],
    curve: Mapping[date, float],
    served_twr_pct: float,
    ecb_rates: Mapping[date, float] | None,
) -> dict[str, Any]:
    """Le bloc `bridge` de `/portfolio/performance`. Fonction pure.

    `curve` est la courbe servie (séances de la fenêtre), `served_twr_pct` le
    TWR cumulé servi : le pont les redonne, ou se refuse.
    """
    calendar = sorted(curve)
    m = measure(
        transactions, closes, fx, splits=splits, currencies=currencies, calendar=calendar
    )
    if isinstance(m, str):
        return bridge_unavailable(m)
    worst = max(abs(m["v_eur"][d] - curve[d]) for d in calendar)
    if worst > CURVE_TOLERANCE_EUR:
        return bridge_unavailable(REASON_CURVE_MISMATCH)
    cum = m["cum"]
    if abs(cum["eur_div_net"] - served_twr_pct) > TWR_TOLERANCE_PP:
        return bridge_unavailable(REASON_DOES_NOT_CLOSE)

    steps = steps_pp(cum)
    spread = effect_by_state(cum)
    return {
        "unavailable_reason": None,
        "order": list(STEP_ORDER),
        "fx_source": "yfinance",
        "states_twr_pct": {
            "price_local_gross": cum["local_nodiv_gross"],
            "plus_dividends": cum["local_div_gross"],
            "plus_fx": cum["eur_div_gross"],
            "net_of_fees": cum["eur_div_net"],
        },
        "steps_pp": steps,
        "range_by_order_pp": {
            effect: {
                "served": steps[effect],
                "min": min(states.values()),
                "max": max(states.values()),
                "range": max(states.values()) - min(states.values()),
            }
            for effect, states in spread.items()
        },
        "fees_eur": m["fees_eur"],
        "fees_source": "transactions.fees",
        "orders": m["orders"],
        "orders_with_fees": m["orders_with_fees"],
        "dividends_eur": m["dividends_eur"],
        "fx_by_line_pp": m["fx_by_line_pp"],
        "fx_by_line_link": "carino",
        "ecb_fixing": _ecb_block(
            transactions, closes, ecb_rates, fx,
            splits=splits, currencies=currencies, calendar=calendar, served=cum,
        ),
        "note": NOTE,
    }


def _ecb_block(
    transactions: Sequence[Mapping[str, Any]],
    closes: Mapping[str, Mapping[date, float]],
    ecb_rates: Mapping[date, float] | None,
    fx: Mapping[date, float],
    *,
    splits: Mapping[str, Any] | None,
    currencies: Mapping[str, str],
    calendar: Sequence[date],
    served: Mapping[str, float],
) -> dict[str, Any]:
    """Le même pont au fixing BCE, avec son écart au TWR servi."""
    if not ecb_rates:
        return {"unavailable_reason": REASON_ECB_UNAVAILABLE}
    m = measure(
        transactions, closes, ecb_rates, splits=splits, currencies=currencies, calendar=calendar
    )
    if isinstance(m, str):
        return {"unavailable_reason": REASON_ECB_INCOMPLETE}
    cum = m["cum"]
    first, last = calendar[0], calendar[-1]
    common = sorted(d for d in set(fx) & set(ecb_rates) if first <= d <= last)
    gaps = sorted(abs(fx[d] / ecb_rates[d] - 1) * 100 for d in common)
    return {
        "unavailable_reason": None,
        "fx_source": "ecb_reference_rate",
        "twr_net_pct": cum["eur_div_net"],
        "gap_vs_served_twr_pp": cum["eur_div_net"] - served["eur_div_net"],
        "steps_pp": steps_pp(cum),
        "fx_by_line_pp": m["fx_by_line_pp"],
        "rate_days_compared": len(common),
        "rate_gap_median_pct": gaps[len(gaps) // 2] if gaps else None,
        "rate_gap_max_pct": gaps[-1] if gaps else None,
    }

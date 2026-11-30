"""Lot 18-0 — Phase 0 : le pont de performance, du rendement des cours au TWR servi.

Le TWR de `/portfolio/performance` est NET (frais dans le coût), en EUR (change
yfinance de fin de journée) et dividendes compris. Ce script le DÉCOMPOSE en
rejouant la même chaîne (`flows_on_calendar`, `twr_chain`, `build_history` :
les fonctions servies) sous quatre états, et mesure ce que chaque marche vaut :

    cours seuls, en devise locale, bruts de frais    (A)
    + dividendes                                      (B)
    + change                                          (C)
    − frais observés (`transactions.fees`)            (D = le TWR servi)

« En devise locale » : la séance `t` est valorisée aux cours de `t` mais au
change de la séance PRÉCÉDENTE ; l'écart avec la valorisation au change de `t`
est l'effet de change du jour, ligne par ligne, et la somme des lignes le
redonne exactement. Les lignes sont liées dans le temps par Carino (le même
lien que le lot 19).

Les marches d'un pont composé dépendent de l'ORDRE dans lequel on les pose :
chaque effet est donc mesuré dans les quatre états des deux autres facteurs,
et l'étendue est servie. Puis la même chaîne est refaite au FIXING BCE
(14 h 15, Francfort) au lieu du change yfinance de fin de journée, que le lot
demande : l'écart entre les deux TWR est mesuré, pas supposé.

Usage :

    python -m scripts.measure_pont_performance --freeze   # sur le poste : yfinance + BCE
    python -m scripts.measure_pont_performance            # relit le gel, rend les mesures

Codes de sortie : 0 mesuré ; 2 le gel ne redonne pas le TWR servi (rien
d'écrit) ; 3 une source ne répond pas (rien d'écrit).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.services.portfolio_engine import typed_portfolio_cash_flows
from app.services.portfolio_history import (
    _carry,
    _held_on,
    build_history,
    quantities_by_day,
)
from app.services.portfolio_performance import flows_on_calendar, twr_chain

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
SERVED = PHASE0 / "pont-performance-served.json"
SERIES = PHASE0 / "pont-performance-series.json"
RESULTS = PHASE0 / "pont-performance.json"

# Point de % de TWR cumulé : le gel doit redonner le TWR servi à ce près. Les
# clôtures de la source bougent au 7e chiffre d'un appel à l'autre (mesuré au
# lot 17-0) ; une séance décalée ou un flux perdu coûte des dixièmes de point.
TOLERANCE_PP = 1e-3
ORDERS = ("BUY", "SELL")


# --- Gel ---------------------------------------------------------------------


async def freeze() -> int:
    from app.cache import Cache
    from app.services.ecb import EcbClient
    from app.services.fx import FXService
    from app.services.portfolio_service import PortfolioService, load_split_map
    from app.services.yfinance_service import YFinanceService

    spec = json.loads(SERVED.read_text(encoding="utf-8"))
    served = spec["served"]
    cutoff = date.fromisoformat(served["as_of"])
    first = date.fromisoformat(served["first_session"])
    period = served["period_requested"]
    tickers = sorted({tx["ticker"] for tx in spec["transactions"] if tx["transaction_type"] in ORDERS})

    cache = Cache()  # sans connect() : no-op, on part de la SOURCE
    ecb = EcbClient(cache=cache)
    yf = YFinanceService(cache=cache)
    fx = FXService(cache=cache, ecb=ecb)
    service = PortfolioService(cache=cache, fx=fx, yfinance=yf)
    splits, fx_yf, ecb_rates, *series = await asyncio.gather(
        load_split_map(yf, tickers),
        fx.get_eurusd_daily_series(period),
        ecb.get_eurusd_reference_rates(first - timedelta(days=14), cutoff),
        *(service._load_close_series(t, period) for t in tickers),
    )
    if not fx_yf or not ecb_rates or any(not s for s in series):
        print("source muette (BCE, change ou cours) : rien d'ecrit")
        return 3
    low = first - timedelta(days=14)
    frozen = {
        "frozen_for": served["as_of"],
        "period": period,
        "splits": {t: [[d.isoformat(), f] for d, f in plan] for t, plan in splits.items()},
        "fx_yfinance": {d: r for d, r in sorted(fx_yf.items()) if low.isoformat() <= d <= cutoff.isoformat()},
        "fx_ecb": dict(sorted(ecb_rates.items())),
        "closes": {
            t: {d.isoformat(): v for d, v in sorted(s.items()) if low <= d <= cutoff}
            for t, s in zip(tickers, series)
        },
    }
    check = reproduce(spec, frozen)
    print(f"TWR rejoue {check['twr_pct']:.6f} % sert {served['twr_cumulative_pct']:.6f} % "
          f"ecart {check['gap_pp']:.2e} pp, {check['sessions']} seances")
    if not check["ok"]:
        print("le gel ne redonne pas le TWR servi : rien d'ecrit")
        return 2
    SERIES.write_text(json.dumps(frozen, separators=(",", ":")) + "\n", encoding="utf-8")
    return 0


# --- Chaînes -----------------------------------------------------------------


def _dates(raw: Mapping[str, float]) -> dict[date, float]:
    return {date.fromisoformat(d): float(v) for d, v in raw.items()}


def _inputs(spec: Mapping[str, Any], frozen: Mapping[str, Any]) -> dict[str, Any]:
    txs = spec["transactions"]
    orders = [tx for tx in txs if tx["transaction_type"] in ORDERS]
    splits = {t: [(date.fromisoformat(d), f) for d, f in plan] for t, plan in frozen["splits"].items()}
    closes = {t: _dates(s) for t, s in frozen["closes"].items()}
    currencies = {tx["ticker"]: tx["currency"].upper() for tx in orders}
    return {
        "txs": txs, "orders": orders, "splits": splits, "closes": closes,
        "currencies": currencies, "cutoff": date.fromisoformat(spec["served"]["as_of"]),
    }


def _history(inp: Mapping[str, Any], fx: Mapping[date, float]) -> dict[str, Any]:
    return build_history(
        inp["orders"], inp["closes"], fx, splits=inp["splits"],
        currencies=inp["currencies"], until=inp["cutoff"],
    )


def reproduce(spec: Mapping[str, Any], frozen: Mapping[str, Any]) -> dict[str, Any]:
    """Le TWR servi, refait par les fonctions servies sur le gel."""
    inp = _inputs(spec, frozen)
    hist = _history(inp, _dates(frozen["fx_yfinance"]))
    points = [p for p in hist["points"] if date.fromisoformat(p["date"]) <= inp["cutoff"]]
    values = {date.fromisoformat(p["date"]): p["value_eur"] for p in points}
    flows, reason, _ = typed_portfolio_cash_flows(inp["txs"])
    buys, ends, _, _ = flows_on_calendar(flows, sorted(values))
    chain, why = twr_chain(values, buys, ends)
    twr = (math.prod(1 + r for _, r in chain) - 1) * 100 if chain else float("nan")
    served = spec["served"]
    gap = abs(twr - served["twr_cumulative_pct"])
    ok = (
        reason is None and why is None and len(points) == served["sessions"]
        and points[0]["date"] == served["first_session"] and points[-1]["date"] == served["last_session"]
        and all(p["complete"] for p in points) and gap <= TOLERANCE_PP
    )
    return {"twr_pct": twr, "gap_pp": gap, "sessions": len(points), "ok": ok}


def line_values(
    inp: Mapping[str, Any], calendar: Sequence[date], fx: Mapping[date, float]
) -> dict[date, dict[str, tuple[float, float]]]:
    """Par séance et par ligne : (valeur au change du jour, au change de la veille).

    Même quantité, même clôture reportée et même change reporté que
    `build_history` : la somme des lignes au change du jour redonne la courbe.
    """
    steps = quantities_by_day(inp["orders"], inp["splits"])
    out: dict[date, dict[str, tuple[float, float]]] = {}
    previous_rate: float | None = None
    for day in calendar:
        rate, _ = _carry(fx, day)
        prior = previous_rate if previous_rate is not None else rate
        lines: dict[str, tuple[float, float]] = {}
        for ticker in sorted(steps):
            qty = _held_on(steps[ticker], day)
            if abs(qty) <= 1e-9:
                continue
            close, _ = _carry(inp["closes"][ticker], day)
            native = qty * close
            if inp["currencies"][ticker] == "EUR":
                lines[ticker] = (native, native)
            else:
                lines[ticker] = (native / rate, native / prior)
        out[day] = lines
        previous_rate = rate
    return out


def gross_flows(txs: Sequence[Mapping[str, Any]]) -> tuple[list[tuple[date, float, str]], float]:
    """Les flux servis, frais observés rendus : (flux bruts, frais en EUR)."""
    flows, _, _ = typed_portfolio_cash_flows(list(txs))
    fees_by_key: dict[tuple[date, str], float] = {}
    total = 0.0
    for tx in txs:
        if tx["transaction_type"] not in ORDERS:
            continue
        fee = float(tx.get("fees") or 0) * float(tx["fx_rate_to_eur"])
        key = (date.fromisoformat(tx["date"]), tx["transaction_type"])
        fees_by_key[key] = fees_by_key.get(key, 0.0) + fee
        total += fee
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
        if base <= 0:
            previous = prev_values[day]
            continue
        out.append((day, gain / base - 1.0))
        previous = prev_values[day]
    return out


def _cum(c: Sequence[tuple[date, float]]) -> float:
    return math.prod(1 + r for _, r in c) - 1


def carino_lines(
    contributions: Mapping[date, Mapping[str, float]],
    with_effect: Sequence[tuple[date, float]],
    without: Sequence[tuple[date, float]],
) -> dict[str, float]:
    """Contributions quotidiennes par ligne, liées par Carino sur l'écart des deux chaînes."""
    rp, rb = _cum(with_effect), _cum(without)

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


def bridge(spec: Mapping[str, Any], frozen: Mapping[str, Any], fx_key: str) -> dict[str, Any]:
    inp = _inputs(spec, frozen)
    fx = _dates(frozen[fx_key])
    hist = _history(inp, fx)
    points = [p for p in hist["points"] if date.fromisoformat(p["date"]) <= inp["cutoff"]]
    calendar = [date.fromisoformat(p["date"]) for p in points]
    curve = {date.fromisoformat(p["date"]): p["value_eur"] for p in points}
    lines = line_values(inp, calendar, fx)
    v_eur = {d: sum(v for v, _ in lines[d].values()) for d in calendar}
    v_loc = {d: sum(v for _, v in lines[d].values()) for d in calendar}
    worst_gap = max(abs(v_eur[d] - curve[d]) for d in calendar)

    net, _, _ = typed_portfolio_cash_flows(inp["txs"])
    gross, fees_eur = gross_flows(inp["txs"])
    variants = {"net": net, "gross": gross}
    chains: dict[str, list[tuple[date, float]]] = {}
    for fees in ("gross", "net"):
        for div in ("div", "nodiv"):
            flows = [f for f in variants[fees] if div == "div" or f[2] != "DIVIDEND"]
            for cur in ("local", "eur"):
                end = v_loc if cur == "local" else v_eur
                chains[f"{cur}_{div}_{fees}"] = chain(calendar, end, v_eur, flows)
    cum = {name: _cum(c) * 100 for name, c in chains.items()}

    # Contrôle : la chaîne EUR, dividendes, nette, est la chaîne servie.
    served_chain, _ = twr_chain(curve, *flows_on_calendar(net, calendar)[:2])
    served_gap = abs(_cum(served_chain) * 100 - cum["eur_div_net"])

    def spread(effect: str) -> dict[str, float]:
        """L'effet d'un facteur mesuré dans chacun des quatre états des deux autres."""
        out: dict[str, float] = {}
        for a in ("local", "eur"):
            for b in ("div", "nodiv"):
                for c in ("gross", "net"):
                    if effect == "fx" and a == "eur":
                        out[f"{b}_{c}"] = cum[f"eur_{b}_{c}"] - cum[f"local_{b}_{c}"]
                    if effect == "dividends" and b == "div":
                        out[f"{a}_{c}"] = cum[f"{a}_div_{c}"] - cum[f"{a}_nodiv_{c}"]
                    if effect == "fees" and c == "net":
                        out[f"{a}_{b}"] = cum[f"{a}_{b}_net"] - cum[f"{a}_{b}_gross"]
        return out

    # Effet de change par ligne : écart des valeurs de fin de séance rapporté
    # au capital exposé du jour, puis lié par Carino sur l'écart des chaînes
    # avec et sans change de la marche C (brutes de frais, dividendes compris) :
    # la somme des lignes redonne alors la marche C elle-même.
    buys, _, _, _ = flows_on_calendar(gross, calendar)
    contributions: dict[date, dict[str, float]] = {}
    previous = 0.0
    for day in calendar:
        base = previous + buys.get(day, 0.0)
        if base > 0:
            contributions[day] = {
                t: (eur - loc) / base for t, (eur, loc) in lines[day].items()
            }
        previous = v_eur[day]
    fx_lines = carino_lines(contributions, chains["eur_div_gross"], chains["local_div_gross"])

    # Le même pont, marche par marche CHAQUE JOUR puis lié par Carino : les
    # marches quotidiennes s'additionnent exactement au rendement du jour, et
    # le lien les additionne exactement au TWR — sans ordre entre les jours.
    states = ("local_nodiv_gross", "local_div_gross", "eur_div_gross", "eur_div_net")
    by_day = {s: dict(chains[s]) for s in states}
    days = [d for d, _ in chains["eur_div_net"] if all(d in by_day[s] for s in states)]
    total = _cum(chains["eur_div_net"])
    big_k = math.log1p(total) / total
    linked = {s: 0.0 for s in states}
    for day in days:
        r = by_day["eur_div_net"][day]
        kt = 1.0 if abs(r) < 1e-15 else math.log1p(r) / r
        previous = 0.0
        for s in states:
            linked[s] += (by_day[s][day] - previous) * kt / big_k
            previous = by_day[s][day]
    carino_bridge = {
        "A_price_local_gross": linked["local_nodiv_gross"] * 100,
        "B_plus_dividends": linked["local_div_gross"] * 100,
        "C_plus_fx": linked["eur_div_gross"] * 100,
        "D_minus_fees": linked["eur_div_net"] * 100,
        "sum": sum(linked.values()) * 100,
        "days_aligned": len(days),
        "days_in_net_chain": len(chains["eur_div_net"]),
    }

    dividends_eur = sum(a for _, a, k in net if k == "DIVIDEND")
    return {
        "fx_source": fx_key,
        "sessions": len(calendar),
        "curve_rebuilt_worst_gap_eur": worst_gap,
        "served_chain_gap_pp": served_gap,
        "fees_eur": fees_eur,
        "orders_with_fees": sum(1 for t in inp["orders"] if float(t.get("fees") or 0) > 0),
        "orders": len(inp["orders"]),
        "dividends_eur": dividends_eur,
        "twr_cumulative_pct": cum,
        "bridge_pp": {
            "A_price_local_gross": cum["local_nodiv_gross"],
            "B_plus_dividends": cum["local_div_gross"] - cum["local_nodiv_gross"],
            "C_plus_fx": cum["eur_div_gross"] - cum["local_div_gross"],
            "D_minus_fees": cum["eur_div_net"] - cum["eur_div_gross"],
            "total_net": cum["eur_div_net"],
        },
        "bridge_carino_daily_pp": carino_bridge,
        "effect_by_state_pp": {e: spread(e) for e in ("dividends", "fx", "fees")},
        "fx_by_line_pp": {t: v * 100 for t, v in sorted(fx_lines.items())},
        "fx_by_line_sum_pp": sum(fx_lines.values()) * 100,
    }


def measure() -> int:
    spec = json.loads(SERVED.read_text(encoding="utf-8"))
    frozen = json.loads(SERIES.read_text(encoding="utf-8"))
    check = reproduce(spec, frozen)
    if not check["ok"]:
        print(f"le gel ne redonne plus le TWR servi (ecart {check['gap_pp']:.2e} pp)")
        return 2
    yf = bridge(spec, frozen, "fx_yfinance")
    ecb = bridge(spec, frozen, "fx_ecb")
    fx_yf, fx_ecb = _dates(frozen["fx_yfinance"]), _dates(frozen["fx_ecb"])
    common = sorted(set(fx_yf) & set(fx_ecb))
    gaps = sorted(abs(fx_yf[d] / fx_ecb[d] - 1) * 100 for d in common)
    results = {
        "frozen_for": frozen["frozen_for"],
        "served_twr_pct": spec["served"]["twr_cumulative_pct"],
        "reproduced": check,
        "yfinance_end_of_day": yf,
        "ecb_fixing": ecb,
        "ecb_vs_yfinance": {
            "twr_net_gap_pp": ecb["twr_cumulative_pct"]["eur_div_net"] - yf["twr_cumulative_pct"]["eur_div_net"],
            "fx_effect_gap_pp": ecb["bridge_pp"]["C_plus_fx"] - yf["bridge_pp"]["C_plus_fx"],
            "rate_days_compared": len(common),
            "rate_gap_median_pct": gaps[len(gaps) // 2] if gaps else None,
            "rate_gap_max_pct": gaps[-1] if gaps else None,
            "ecb_days_missing_in_window": sum(
                1 for d in fx_yf if d >= date.fromisoformat(spec["served"]["first_session"]) and d not in fx_ecb
            ),
        },
    }
    RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, r in (("yfinance", yf), ("BCE", ecb)):
        b = r["bridge_pp"]
        print(f"{name} : A {b['A_price_local_gross']:.4f} + div {b['B_plus_dividends']:.4f} + change "
              f"{b['C_plus_fx']:.4f} + frais {b['D_minus_fees']:.4f} = {b['total_net']:.4f} pp ; "
              f"courbe {r['curve_rebuilt_worst_gap_eur']:.2e} EUR, chaine {r['served_chain_gap_pp']:.2e} pp")
        c = r["bridge_carino_daily_pp"]
        print(f"   Carino quotidien : A {c['A_price_local_gross']:.4f} + div {c['B_plus_dividends']:.4f} + change "
              f"{c['C_plus_fx']:.4f} + frais {c['D_minus_fees']:.4f} = {c['sum']:.4f} pp "
              f"({c['days_aligned']}/{c['days_in_net_chain']} jours)")
        print(f"   frais {r['fees_eur']:.4f} EUR sur {r['orders_with_fees']}/{r['orders']} ordres, "
              f"dividendes {r['dividends_eur']:.4f} EUR ; change par ligne somme {r['fx_by_line_sum_pp']:.4f}")
        for e, s in r["effect_by_state_pp"].items():
            print(f"   {e} : de {min(s.values()):.4f} a {max(s.values()):.4f} pp selon l'etat")
    g = results["ecb_vs_yfinance"]
    print(f"BCE - yfinance : TWR {g['twr_net_gap_pp']:.4f} pp, effet change {g['fx_effect_gap_pp']:.4f} pp, "
          f"taux mediane {g['rate_gap_median_pct']:.4f} %, max {g['rate_gap_max_pct']:.4f} %")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        return asyncio.run(freeze())
    return measure()


if __name__ == "__main__":
    sys.exit(main())

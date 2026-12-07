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

from app.services import performance_bridge as PB
from app.services.performance_bridge import cumulative as _cum
from app.services.portfolio_engine import typed_portfolio_cash_flows
from app.services.portfolio_history import build_history
from app.services.portfolio_performance import flows_on_calendar, twr_chain

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
SERVED = PHASE0 / "pont-performance-served.json"
SERIES = PHASE0 / "pont-performance-series.json"
RESULTS = PHASE0 / "pont-performance.json"

# Point de % de TWR cumulé : le gel doit redonner le TWR servi à ce près. Les
# clôtures de la source bougent au 7e chiffre d'un appel à l'autre (mesuré au
# lot 17-0) ; une séance décalée ou un flux perdu coûte des dixièmes de point.
TOLERANCE_PP = 1e-3
ORDERS = PB.ORDERS
# Les noms des marches dans le JSON du gel 18-0, dans l'ordre de `PB.STEP_ORDER`.
STEP_KEYS = ("A_price_local_gross", "B_plus_dividends", "C_plus_fx", "D_minus_fees")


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
        load_split_map(yf, tickers, set()),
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


def bridge(spec: Mapping[str, Any], frozen: Mapping[str, Any], fx_key: str) -> dict[str, Any]:
    inp = _inputs(spec, frozen)
    fx = _dates(frozen[fx_key])
    hist = _history(inp, fx)
    points = [p for p in hist["points"] if date.fromisoformat(p["date"]) <= inp["cutoff"]]
    calendar = [date.fromisoformat(p["date"]) for p in points]
    curve = {date.fromisoformat(p["date"]): p["value_eur"] for p in points}
    m = PB.measure(
        inp["txs"], inp["closes"], fx, splits=inp["splits"],
        currencies=inp["currencies"], calendar=calendar,
    )
    if isinstance(m, str):
        raise SystemExit(f"pont refuse : {m}")
    v_eur, chains, cum = m["v_eur"], m["chains"], m["cum"]
    worst_gap = max(abs(v_eur[d] - curve[d]) for d in calendar)

    # Contrôle : la chaîne EUR, dividendes, nette, est la chaîne servie.
    net, _, _ = typed_portfolio_cash_flows(inp["txs"])
    served_chain, _ = twr_chain(curve, *flows_on_calendar(net, calendar)[:2])
    served_gap = abs(_cum(served_chain) * 100 - cum["eur_div_net"])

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

    return {
        "fx_source": fx_key,
        "sessions": len(calendar),
        "curve_rebuilt_worst_gap_eur": worst_gap,
        "served_chain_gap_pp": served_gap,
        "fees_eur": m["fees_eur"],
        "orders_with_fees": m["orders_with_fees"],
        "orders": m["orders"],
        "dividends_eur": m["dividends_eur"],
        "twr_cumulative_pct": cum,
        "bridge_pp": {
            **dict(zip(STEP_KEYS, PB.steps_pp(cum).values())),
            "total_net": cum["eur_div_net"],
        },
        "bridge_carino_daily_pp": carino_bridge,
        "effect_by_state_pp": PB.effect_by_state(cum),
        "fx_by_line_pp": m["fx_by_line_pp"],
        "fx_by_line_sum_pp": sum(m["fx_by_line_pp"].values()),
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

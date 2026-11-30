"""Lot 19-0 — Phase 0 : la contribution de chaque ligne à l'écart avec ISDW.

L'écart servi par `/portfolio/performance` est `TWR portefeuille − TWR ISDW`.
Ce script le DÉCOMPOSE ligne par ligne : le jour `t`, la ligne `i` contribue

    c_i,t = (V_i,t + S_i,t − V_i,t−1 − B_i,t) / (V_t−1 + B_t)

au rendement du jour (la formule servie, ligne par ligne), et
`a_i,t = c_i,t − w_i,t · r_b,t` à l'écart du jour, `w_i,t` étant son poids
dans le capital exposé. Les jours sont liés par Carino
(`performance_bridge.carino_lines`), puis par Menchero pour mesurer ce que le
choix du lien déplace. Protocole et critères : `docs/phase0/contribution-ecart.md` §0.

Les ordres, dividendes, clôtures et change sont ceux du gel 18-0 ; seule la
série ISDW.L est figée ici, par le chemin du service (`get_history` +
`parse_closes`), puis convertie par `benchmark_eur_levels`.

Usage :

    python -m scripts.measure_contribution_ecart --freeze   # sur le poste : ISDW.L par yfinance
    python -m scripts.measure_contribution_ecart            # relit les gels, rend les mesures

Codes de sortie : 0 mesuré ; 2 les gels ne redonnent pas le servi (rien
d'écrit) ; 3 la source ne répond pas (rien d'écrit).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date, timedelta
from typing import Any, Mapping, Sequence

from app.services import performance_bridge as PB
from app.services.portfolio_engine import typed_portfolio_cash_flows
from app.services.portfolio_performance import benchmark_eur_levels, flows_on_calendar, twr_chain
from scripts.measure_pont_performance import PHASE0, SERIES, SERVED, _dates, _history, _inputs, reproduce

BENCH_SERVED = PHASE0 / "contribution-ecart-served.json"
BENCH_SERIES = PHASE0 / "contribution-ecart-isdw.json"
RESULTS = PHASE0 / "contribution-ecart.json"

TOLERANCE_PP = 1e-3  # C1
DAY_TOLERANCE = 1e-12  # C2
LINK_TOLERANCE_PP = 1e-9  # C3
LINK_CHOICE_PP = 0.10  # C4


def _load(*, with_isdw: bool = True) -> tuple[dict, dict, dict, dict | None]:
    """Les deux gels 18-0, le servi relu au MCP et, sauf au gel, ISDW figé."""
    return (
        json.loads(SERVED.read_text(encoding="utf-8")),
        json.loads(SERIES.read_text(encoding="utf-8")),
        json.loads(BENCH_SERVED.read_text(encoding="utf-8")),
        json.loads(BENCH_SERIES.read_text(encoding="utf-8")) if with_isdw else None,
    )


# --- Gel ---------------------------------------------------------------------


async def freeze() -> int:
    from app.cache import Cache
    from app.services.portfolio_history import parse_closes
    from app.services.yfinance_service import YFinanceService

    spec, frozen, bench_spec, _ = _load(with_isdw=False)
    b = bench_spec["served"]["benchmark"]
    yf = YFinanceService(cache=Cache())  # sans connect() : no-op, on part de la SOURCE
    try:
        rows = await yf.get_history(b["symbol"], period=frozen["period"], interval="1d")
    except Exception as e:  # noqa: BLE001 — une source muette sort en 3
        print(f"source muette ({type(e).__name__}) : rien d'ecrit")
        return 3
    closes = parse_closes(rows)
    if not closes:
        print("source muette (aucune cloture) : rien d'ecrit")
        return 3
    low = date.fromisoformat(spec["served"]["first_session"]) - timedelta(days=14)
    cutoff = date.fromisoformat(spec["served"]["as_of"])
    bench_frozen = {
        "frozen_for": spec["served"]["as_of"],
        "symbol": b["symbol"],
        "closes": {d.isoformat(): v for d, v in sorted(closes.items()) if low <= d <= cutoff},
    }
    check = reproduce_benchmark(spec, frozen, bench_spec, bench_frozen)
    print(f"ISDW rejoue {check['twr_pct']:.6f} % sert {b['twr_cumulative_pct']:.6f} % "
          f"ecart {check['gap_pp']:.2e} pp, {check['carried']} reportees")
    if not check["ok"]:
        print("le gel ne redonne pas le TWR ISDW servi : rien d'ecrit")
        return 2
    BENCH_SERIES.write_text(json.dumps(bench_frozen, separators=(",", ":")) + "\n", encoding="utf-8")
    return 0


# --- Chaînes -----------------------------------------------------------------


def _calendar(spec: Mapping[str, Any], frozen: Mapping[str, Any]) -> tuple[list[date], dict[date, float]]:
    inp = _inputs(spec, frozen)
    hist = _history(inp, _dates(frozen["fx_yfinance"]))
    points = [p for p in hist["points"] if date.fromisoformat(p["date"]) <= inp["cutoff"]]
    curve = {date.fromisoformat(p["date"]): p["value_eur"] for p in points}
    return sorted(curve), curve


def benchmark_chain(
    calendar: Sequence[date], fx: Mapping[date, float], bench_frozen: Mapping[str, Any], currency: str
) -> tuple[list[tuple[date, float]] | None, set[date], date | None]:
    """La chaîne ISDW servie : `benchmark_eur_levels` puis clôture sur clôture."""
    levels, carried, reference, reference_day = benchmark_eur_levels(
        calendar, _dates(bench_frozen["closes"]), fx, currency=currency
    )
    if len(levels) != len(calendar) or reference is None:
        return None, carried, reference_day
    out: list[tuple[date, float]] = []
    previous = reference
    for day in calendar:
        out.append((day, levels[day] / previous - 1.0))
        previous = levels[day]
    return out, carried, reference_day


def reproduce_benchmark(
    spec: Mapping[str, Any], frozen: Mapping[str, Any],
    bench_spec: Mapping[str, Any], bench_frozen: Mapping[str, Any],
) -> dict[str, Any]:
    calendar, _ = _calendar(spec, frozen)
    b = bench_spec["served"]["benchmark"]
    chain, carried, reference_day = benchmark_chain(
        calendar, _dates(frozen["fx_yfinance"]), bench_frozen, b["currency"]
    )
    if chain is None:
        return {"twr_pct": float("nan"), "gap_pp": float("inf"), "carried": len(carried), "ok": False}
    twr = PB.cumulative(chain) * 100
    gap = abs(twr - b["twr_cumulative_pct"])
    ok = (
        gap <= TOLERANCE_PP
        and len(carried) == b["carried_forward_sessions"]
        and reference_day is not None and reference_day.isoformat() == b["reference_close_date"]
    )
    return {"twr_pct": twr, "gap_pp": gap, "carried": len(carried), "ok": ok}


def line_contributions(
    spec: Mapping[str, Any], frozen: Mapping[str, Any]
) -> tuple[dict[date, dict[str, float]], dict[date, dict[str, float]], list[tuple[date, float]]]:
    """Par jour et par ligne : contribution au rendement du jour, et poids exposé.

    Rend aussi la chaîne SERVIE (`twr_chain` sur la courbe), contre laquelle
    la somme des lignes se contrôle (C2).
    """
    inp = _inputs(spec, frozen)
    fx = _dates(frozen["fx_yfinance"])
    calendar, curve = _calendar(spec, frozen)
    lines = PB.line_values(
        inp["orders"], inp["closes"], fx, splits=inp["splits"],
        currencies=inp["currencies"], calendar=calendar,
    )
    if lines is None:
        raise SystemExit("une ligne detenue sans cloture ni change")
    txs = inp["txs"]
    tickers = sorted({tx["ticker"] for tx in txs if tx.get("ticker")})
    per_line: dict[str, tuple[dict[date, float], dict[date, float]]] = {}
    for t in tickers:
        flows, reason, _ = typed_portfolio_cash_flows([tx for tx in txs if tx.get("ticker") == t])
        if reason is not None:
            raise SystemExit(f"flux de {t} non convertibles")
        buys, ends, _, _ = flows_on_calendar(flows, calendar)
        per_line[t] = (buys, ends)
    flows, _, _ = typed_portfolio_cash_flows(txs)
    buys_all, ends_all, _, _ = flows_on_calendar(flows, calendar)
    served_chain, why = twr_chain(curve, buys_all, ends_all)
    if why is not None:
        raise SystemExit(f"chaine servie refusee : {why}")

    contrib: dict[date, dict[str, float]] = {}
    weight: dict[date, dict[str, float]] = {}
    previous: dict[str, float] = {}
    for day in calendar:
        today = {t: v for t, (v, _) in lines[day].items()}
        base = sum(previous.values()) + buys_all.get(day, 0.0)
        if base > 0:
            c_day: dict[str, float] = {}
            w_day: dict[str, float] = {}
            for t in tickers:
                b_i = per_line[t][0].get(day, 0.0)
                s_i = per_line[t][1].get(day, 0.0)
                v0 = previous.get(t, 0.0)
                v1 = today.get(t, 0.0)
                if v0 == 0 and v1 == 0 and b_i == 0 and s_i == 0:
                    continue
                c_day[t] = (v1 + s_i - v0 - b_i) / base
                w_day[t] = (v0 + b_i) / base
            contrib[day] = c_day
            weight[day] = w_day
        previous = today
    return contrib, weight, served_chain


def menchero(
    active: Mapping[date, Mapping[str, float]],
    p_chain: Sequence[tuple[date, float]],
    b_chain: Sequence[tuple[date, float]],
) -> dict[str, float]:
    """Lien de Menchero (2000) : facteur commun M et correction quadratique."""
    rp, rb = PB.cumulative(p_chain), PB.cumulative(b_chain)
    n = len(p_chain)
    b_by_day = dict(b_chain)
    diffs = [(d, r - b_by_day[d]) for d, r in p_chain]
    big_m = (rp - rb) / (n * ((1 + rp) ** (1 / n) - (1 + rb) ** (1 / n)))
    total = sum(a for _, a in diffs)
    squares = sum(a * a for _, a in diffs)
    out: dict[str, float] = {}
    for day, a in diffs:
        factor = big_m + ((rp - rb) - big_m * total) / squares * a
        for t, x in active.get(day, {}).items():
            out[t] = out.get(t, 0.0) + x * factor
    return out


def contribution(
    spec: Mapping[str, Any], frozen: Mapping[str, Any],
    bench_spec: Mapping[str, Any], bench_frozen: Mapping[str, Any],
) -> dict[str, Any]:
    calendar, _ = _calendar(spec, frozen)
    b = bench_spec["served"]["benchmark"]
    b_chain, _, _ = benchmark_chain(calendar, _dates(frozen["fx_yfinance"]), bench_frozen, b["currency"])
    contrib, weight, p_chain = line_contributions(spec, frozen)
    rb_by_day = dict(b_chain)
    p_days = [d for d, _ in p_chain]
    if p_days != sorted(rb_by_day):
        raise SystemExit("calendriers portefeuille et ISDW differents")

    # C2 : les lignes redonnent le rendement du jour servi.
    day_gaps = [abs(sum(contrib[d].values()) - r) for d, r in p_chain]
    weight_gaps = [abs(sum(weight[d].values()) - 1.0) for d in p_days]

    active = {d: {t: c - weight[d][t] * rb_by_day[d] for t, c in contrib[d].items()} for d in p_days}
    rp, rb = PB.cumulative(p_chain), PB.cumulative(b_chain)
    gap_pp = (rp - rb) * 100

    carino = {t: v * 100 for t, v in PB.carino_lines(active, p_chain, b_chain).items()}
    zero = [(d, 0.0) for d in p_days]
    carino_abs = {t: v * 100 for t, v in PB.carino_lines(contrib, p_chain, zero).items()}
    mench = {t: v * 100 for t, v in menchero(active, p_chain, b_chain).items()}
    unlinked: dict[str, float] = {}
    for d in p_days:
        for t, x in active[d].items():
            unlinked[t] = unlinked.get(t, 0.0) + x * 100
    days_held = {t: sum(1 for d in p_days if t in weight[d]) for t in carino}
    mean_weight = {t: sum(weight[d].get(t, 0.0) for d in p_days) / len(p_days) * 100 for t in carino}
    first = p_days[0]

    lines = {
        t: {
            "active_carino_pp": carino[t],
            "active_menchero_pp": mench[t],
            "carino_minus_menchero_pp": carino[t] - mench[t],
            "active_unlinked_pp": unlinked[t],
            "absolute_carino_pp": carino_abs[t],
            "mean_exposed_weight_pct": mean_weight[t],
            "sessions_exposed": days_held[t],
            "first_day_active_pp": active[first].get(t, 0.0) * 100,
        }
        for t in sorted(carino, key=lambda k: -carino[k])
    }
    worst_link = max(abs(v["carino_minus_menchero_pp"]) for v in lines.values())
    return {
        "sessions": len(p_days),
        "portfolio_twr_pct": rp * 100,
        "benchmark_twr_pct": rb * 100,
        "active_gap_pp": gap_pp,
        "geometric_excess_pct": ((1 + rp) / (1 + rb) - 1) * 100,
        "c2_worst_day_gap": max(day_gaps),
        "c2_worst_weight_gap": max(weight_gaps),
        "c3_carino_sum_pp": sum(carino.values()),
        "c3_carino_gap_pp": abs(sum(carino.values()) - gap_pp),
        "menchero_sum_pp": sum(mench.values()),
        "absolute_carino_sum_pp": sum(carino_abs.values()),
        "unlinked_sum_pp": sum(unlinked.values()),
        "unlinked_residual_pp": gap_pp - sum(unlinked.values()),
        "c4_worst_link_gap_pp": worst_link,
        "c4_carino_alone": worst_link <= LINK_CHOICE_PP,
        "first_day": {
            "date": first.isoformat(),
            "portfolio_pct": p_chain[0][1] * 100,
            "benchmark_pct": rb_by_day[first] * 100,
        },
        "lines": lines,
    }


def measure() -> int:
    spec, frozen, bench_spec, bench_frozen = _load()
    p = reproduce(spec, frozen)
    b = reproduce_benchmark(spec, frozen, bench_spec, bench_frozen)
    if not (p["ok"] and b["ok"]):
        print(f"les gels ne redonnent plus le servi (ptf {p['gap_pp']:.2e}, ISDW {b['gap_pp']:.2e} pp)")
        return 2
    r = contribution(spec, frozen, bench_spec, bench_frozen)
    results = {
        "frozen_for": spec["served"]["as_of"],
        "reproduced": {"portfolio": p, "benchmark": b},
        "criteria": {
            "C1": p["ok"] and b["ok"],
            "C2": r["c2_worst_day_gap"] <= DAY_TOLERANCE,
            "C3": r["c3_carino_gap_pp"] <= LINK_TOLERANCE_PP,
            "C4_carino_alone": r["c4_carino_alone"],
        },
        **r,
    }
    RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"ptf {r['portfolio_twr_pct']:.4f} % - ISDW {r['benchmark_twr_pct']:.4f} % = ecart "
          f"{r['active_gap_pp']:.4f} pp ; geometrique {r['geometric_excess_pct']:.4f} %")
    print(f"C2 jour {r['c2_worst_day_gap']:.2e}, poids {r['c2_worst_weight_gap']:.2e} ; "
          f"C3 Carino {r['c3_carino_sum_pp']:.6f} (ecart {r['c3_carino_gap_pp']:.2e}) ; "
          f"C4 pire Carino-Menchero {r['c4_worst_link_gap_pp']:.4f} pp")
    print(f"non lie {r['unlinked_sum_pp']:.4f} pp, residu {r['unlinked_residual_pp']:.4f} ; "
          f"absolu Carino {r['absolute_carino_sum_pp']:.4f}")
    for t, v in r["lines"].items():
        print(f"  {t:8s} ecart {v['active_carino_pp']:+8.4f}  Menchero {v['active_menchero_pp']:+8.4f}  "
              f"non lie {v['active_unlinked_pp']:+8.4f}  absolu {v['absolute_carino_pp']:+8.4f}  "
              f"poids {v['mean_exposed_weight_pct']:6.2f} %  {v['sessions_exposed']} seances")
    print(f"criteres {results['criteria']}")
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

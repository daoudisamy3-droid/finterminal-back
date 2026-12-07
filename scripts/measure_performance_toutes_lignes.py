"""D131 — Phase 0 : la performance « totale » du portefeuille oublie les ventes.

`totals.total_pnl_eur` somme les lignes OUVERTES. Deux façons de compter aussi
les lignes vendues, rejouées sur le livre réel :

- **A, la somme des champs servis** : total des lignes ouvertes + `realized_pnl_eur`
  + dividendes des lignes vendues. Le réalisé y est converti au change du jour de
  la LECTURE.
- **B, les flux** : ce que les ventes et dividendes ont rendu, plus la valeur
  d'aujourd'hui, moins ce que les achats ont coûté, chaque mouvement au change
  enregistré le jour de son opération. Ce sont les flux du XIRR, sans leurs dates.

Critères :

- C1 : le total retenu redonne, à 2 centimes, le compte vu par ses versements :
  (solde des flux + valeur des titres) - (versements - retraits).
- C2 : il ne bouge pas avec le change du jour pour la part déjà vendue.
- C3 : sa base de pourcentage redonne `total_pnl_pct` quand rien n'a été vendu.

Gels : `docs/phase0/contrat-transactions-served.json` (lot 22-0) et
`docs/phase0/performance-toutes-lignes-servi.json`. Aucun réseau.

Usage :

    python -m scripts.measure_performance_toutes_lignes

Codes de sortie : 0 mesuré ; 2 gels incohérents entre eux (rien d'écrit).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.services.portfolio_engine import typed_portfolio_cash_flows

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
TRANSACTIONS = PHASE0 / "contrat-transactions-served.json"
SERVED = PHASE0 / "performance-toutes-lignes-servi.json"
RESULTS = PHASE0 / "performance-toutes-lignes.json"

TOLERANCE_EUR = 0.02


def flows_by_ticker(transactions: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Par titre : achats, ventes et dividendes en euros, au change de leur jour."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tx in transactions:
        grouped[tx["ticker"]].append(tx)
    result: dict[str, dict[str, float]] = {}
    for ticker, rows in grouped.items():
        flows, reason, _ = typed_portfolio_cash_flows(rows)
        if reason is not None:
            raise ValueError(f"{ticker} : {reason}")
        if flows:
            sums = {"BUY": 0.0, "SELL": 0.0, "DIVIDEND": 0.0}
            for _, amount, kind in flows:
                sums[kind] += amount
            result[ticker] = sums
    return result


def measure(transactions: list[dict[str, Any]], served: dict[str, Any]) -> dict[str, Any]:
    flows = flows_by_ticker(transactions)
    totals = served["totals"]
    cash = totals["cash_diagnostics"]
    value = totals["current_value_eur"]
    spot = 1 / served["fx_rate_eurusd"]

    purchases = -sum(f["BUY"] for f in flows.values())
    if abs(purchases - cash["purchases_eur"]) > TOLERANCE_EUR:
        raise ValueError("les achats du gel ne sont pas ceux du compte servi")
    closed = {}
    for pos in served["closed_positions"]:
        f = flows[pos["ticker"]]
        closed[pos["ticker"]] = {
            "served_at_reading_rate": pos["realized_pnl_eur"],
            "flows_at_operation_rate": f["BUY"] + f["SELL"],
            "dividends_at_operation_rate": f["DIVIDEND"],
        }

    total_a = (
        totals["total_pnl_eur"]
        + totals["realized_pnl_eur"]
        + sum(p["dividends_native"] for p in served["closed_positions"]) * spot
    )
    total_b = sum(sum(f.values()) for f in flows.values()) + value
    net_deposits = cash["deposits_eur"] - cash["withdrawals_eur"]
    account = cash["computed_eur"] + value - net_deposits
    closed_native = sum(p["realized_pnl_native"] for p in served["closed_positions"])

    never_sold = [t for t, f in flows.items() if f["SELL"] == 0]
    open_cost = -sum(flows[t]["BUY"] for t in never_sold)

    return {
        "served_open_lines_only": totals["total_pnl_eur"],
        "a_sum_of_served_fields": total_a,
        "b_flows": total_b,
        "b_closed_lines": sum(
            c["flows_at_operation_rate"] + c["dividends_at_operation_rate"]
            for c in closed.values()
        ),
        "closed_lines": closed,
        "c1_account_result": account,
        "c1_gap_a": total_a - account,
        "c1_gap_b": total_b - account,
        "c1_a_passes": abs(total_a - account) <= TOLERANCE_EUR,
        "c1_b_passes": abs(total_b - account) <= TOLERANCE_EUR,
        "account_at_spot_cash": totals["cash_eur"] + value - net_deposits,
        "cash_fx_drift": totals["cash_eur"] - cash["computed_eur"],
        "c2_a_sold_part_moves_if_dollar_gains_5pct": closed_native * spot * 0.05,
        "c2_b_sold_part_moves_if_dollar_gains_5pct": 0.0,
        "c3_never_sold_cost_from_flows": open_cost,
        "c3_never_sold_invested_served": totals["invested_eur"],
        "c3_passes": abs(open_cost - totals["invested_eur"]) <= TOLERANCE_EUR,
        "pct_on_purchases": total_b / purchases,
        "pct_on_net_deposits": total_b / net_deposits,
        "purchases_eur": purchases,
        "net_deposits_eur": net_deposits,
        "fees_pct_served": totals["fees_pct_of_total_pnl"],
        "fees_pct_same_scope": totals["fees_eur"] / total_b,
    }


def main() -> int:
    transactions = json.loads(TRANSACTIONS.read_text(encoding="utf-8"))["transactions"]
    served = json.loads(SERVED.read_text(encoding="utf-8"))
    try:
        result = measure(transactions, served)
    except (KeyError, ValueError) as exc:
        sys.stderr.write(f"gels incoherents : {exc!r}\n")
        return 2
    RESULTS.write_text(
        json.dumps({"read_at": served["read_at"], **result}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

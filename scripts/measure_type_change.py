"""D65-2a — que changerait un type « change » sur le livre réel ?

Rejouable : `python -m scripts.measure_type_change`. Lit le livre figé
`tests/fixtures/portfolio/transactions_2026_09_13.json` (les 46 lignes que le MCP
`portfolio_transactions` sert encore le 2026-11-28), n'écrit rien. Compte rendu :
`docs/phase0/type-change.md`.

Arithmétique nue, sans le code à venir : la règle mesurée est « une jambe de
change bouge sa poche comme avant, et sort des versements ». L'exemple requalifié
est celui du ticket `#654` (le 3 mars, 72,74 EUR sortis en deux lignes, 83,93 USD
entrés) — une ILLUSTRATION choisie dans le ticket, pas une paire devinée : Daoudi
requalifie lui-même.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

BOOK = Path("tests/fixtures/portfolio/transactions_2026_09_13.json")
EXAMPLE_OUT = {41, 42}
EXAMPLE_IN = {43}


def requalify(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        row = dict(row)
        if row["id"] in EXAMPLE_OUT:
            row["transaction_type"] = "FX_CONVERSION_OUT"
        elif row["id"] in EXAMPLE_IN:
            row["transaction_type"] = "FX_CONVERSION_IN"
        out.append(row)
    return out


def pockets(rows: list[dict]) -> dict[str, float]:
    sign = {"DEPOSIT": 1, "FX_CONVERSION_IN": 1, "WITHDRAWAL": -1, "FX_CONVERSION_OUT": -1}
    totals: dict[str, float] = defaultdict(float)
    for row in rows:
        ttype = row["transaction_type"]
        if ttype in sign:
            totals[row["currency"]] += sign[ttype] * row["net_cash_flow"]
        elif ttype == "BUY":
            totals[row["currency"]] -= row["quantity"] * row["unit_price"] + row["fees"]
        elif ttype == "SELL":
            totals[row["currency"]] += row["quantity"] * row["unit_price"] - row["fees"]
        elif ttype == "DIVIDEND":
            totals[row["currency"]] += row["dividend_amount"] or row["net_cash_flow"]
    return dict(sorted(totals.items()))


def by_month(rows: list[dict], ttype: str) -> dict[str, float]:
    totals: dict[str, float] = defaultdict(float)
    for row in rows:
        if row["transaction_type"] == ttype:
            totals[row["date"][:7]] += row["net_cash_flow"] * row["fx_rate_to_eur"]
    return totals


def main() -> int:
    rows = json.loads(BOOK.read_text(encoding="utf-8"))
    after = requalify(rows)
    w = sys.stdout.write
    w(f"lignes : {len(rows)}\n")
    w(f"poches avant  : {pockets(rows)}\n")
    w(f"poches apres  : {pockets(after)}\n")
    dep_before, dep_after = by_month(rows, "DEPOSIT"), by_month(after, "DEPOSIT")
    wd_before, wd_after = by_month(rows, "WITHDRAWAL"), by_month(after, "WITHDRAWAL")
    w("mois     verses_avant verses_apres retraits_avant retraits_apres apport_net_apres\n")
    for month in sorted(set(dep_before) | set(wd_before)):
        net = dep_after.get(month, 0.0) - wd_after.get(month, 0.0)
        w(
            f"{month}  {dep_before.get(month, 0.0):12.2f} {dep_after.get(month, 0.0):12.2f} "
            f"{wd_before.get(month, 0.0):14.2f} {wd_after.get(month, 0.0):14.2f} {net:16.2f}\n"
        )
    kinds = sorted({r["transaction_type"] for r in rows})
    w(f"types presents : {kinds}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

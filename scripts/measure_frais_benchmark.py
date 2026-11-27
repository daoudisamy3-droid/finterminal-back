"""D38 : les frais que la comparaison à l'ETF halal annonce, contre ceux du compte.

Relit les deux réponses du MCP figées dans `docs/phase0/frais-benchmark.json`.
Sortie standard en ASCII (console du poste en cp1252).
"""

import json
import re
import sys
from pathlib import Path

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "frais-benchmark.json"


def main() -> int:
    data = json.loads(FROZEN.read_text(encoding="utf-8"))
    totals = data["portfolio_summary.totals"]
    served = [
        float(x.replace(",", "."))
        for x in re.findall(r"\d+,\d+", data["portfolio_benchmark.caveats[0]"])
    ]
    real = [
        round(totals["fees_eur"], 2),
        round(totals["gross_invested_eur"], 2),
        round(totals["fees_pct_of_gross_invested"] * 100, 2),
    ]
    for name, a, b in zip(("frais EUR", "brut EUR", "part %"), served, real):
        sys.stdout.write(f"{name}: phrase servie {a} / totaux du compte {b}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

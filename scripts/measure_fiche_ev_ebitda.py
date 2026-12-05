"""D93 : sur combien de titres la fiche sert-elle un EV/EBITDA sur EBITDA negatif.

Relit le gel du MCP (`docs/phase0/fiche-ev-ebitda.json`). Aucun reseau.
"""

from __future__ import annotations

import json
from pathlib import Path

GEL = Path(__file__).resolve().parents[1] / "docs/phase0/fiche-ev-ebitda.json"


def main() -> None:
    rows = json.loads(GEL.read_text(encoding="utf-8"))["rows"]
    loss = [r["symbol"] for r in rows if r["ebitda"] <= 0]
    served = [r["symbol"] for r in rows if r["ebitda"] <= 0 and r["ev_ebitda"] is not None]
    negative_on_gain = [
        r["symbol"] for r in rows if r["ebitda"] > 0 and (r["ev_ebitda"] or 0) < 0
    ]
    print(f"titres : {len(rows)}")
    print(f"EBITDA nul ou negatif : {len(loss)} {loss}")
    print(f"dont multiple servi quand meme : {len(served)} {served}")
    print(f"multiple negatif sur EBITDA positif : {len(negative_on_gain)}")


if __name__ == "__main__":
    main()

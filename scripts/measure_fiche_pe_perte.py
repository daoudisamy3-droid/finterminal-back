"""D95 : un P/E absent sur la fiche est-il celui d'une societe en perte.

Relit le gel du MCP (`docs/phase0/fiche-pe-perte.json`). Aucun reseau.
Regle fixee avant lecture (ligne D95) : P/E absent ET marge nette <= 0.
"""

from __future__ import annotations

import json
from pathlib import Path

GEL = Path(__file__).resolve().parents[1] / "docs/phase0/fiche-pe-perte.json"


def main() -> None:
    rows = json.loads(GEL.read_text(encoding="utf-8"))["rows"]
    absent = [r for r in rows if r["pe"] is None]
    loss = [r["symbol"] for r in absent if r["margin"] is not None and r["margin"] <= 0]
    other = [r["symbol"] for r in absent if r["symbol"] not in loss]
    contrary = [
        r["symbol"] for r in rows
        if r["pe"] is not None and r["margin"] is not None and r["margin"] <= 0
    ]
    zero = [(r["symbol"], r["ebitda"]) for r in absent if r["margin"] == 0]
    print(f"titres : {len(rows)}")
    print(f"P/E absent : {len(absent)}")
    print(f"dont marge nette <= 0 : {len(loss)} {loss}")
    print(f"dont marge positive ou absente : {len(other)} {other}")
    print(f"P/E servi avec une marge <= 0 : {len(contrary)} {contrary}")
    print(f"marge exactement nulle (symbole, EBITDA) : {zero}")


if __name__ == "__main__":
    main()

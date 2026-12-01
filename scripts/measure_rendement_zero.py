"""D82-0 : le `0` servi comme rendement est-il contredit par l'historique ?

    python -m scripts.measure_rendement_zero

Relit le gel `docs/phase0/rendement-zero.json` (lectures MCP du 2026-12-01),
hors reseau. Classes et decision : `docs/phase0/rendement-zero.md` §1, ecrites
avant la lecture. Code 3 si un historique vide n'a pas de profil connu.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "rendement-zero.json"


def classe(row: dict) -> str:
    verse = any(montant > 0 for montant in row["in_window"].values())
    # Un `200` vide ne prouve rien sur un symbole que personne ne connait.
    if not verse and row.get("yield") in (0, None) and not row.get("profile_known"):
        return "H"
    if row.get("yield") is None:
        return "T" if verse else "A"
    if row["yield"] == 0:
        return "C" if verse else "Z"
    return "P" if verse else "autre"


def main() -> int:
    rows = json.loads(GEL.read_text(encoding="utf-8"))["rows"]
    classes = {row["symbol"]: classe(row) for row in rows}
    compte = Counter(classes.values())
    print(f"titres {len(rows)} : " + ", ".join(f"{k}={v}" for k, v in sorted(compte.items())))
    for lettre in ("Z", "C", "T", "A", "H", "autre"):
        noms = [s for s, c in classes.items() if c == lettre]
        if noms:
            print(f"  {lettre} : {', '.join(noms)}")
    if compte["H"]:
        return 3
    print("decision : " + ("servir null avec raison" if compte["C"] else "garder le 0, corriger le texte"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

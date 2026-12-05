"""D94 : combien de multiples de la CIBLE sortent vides sans un mot ?

Relit le gel `docs/phase0/raison-cible-vide.json` (payloads du MCP), sans
reseau. `python -m scripts.measure_raison_cible_vide`.
"""

from __future__ import annotations

import json
from pathlib import Path

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "raison-cible-vide.json"


def main() -> None:
    titles = json.loads(FROZEN.read_text(encoding="utf-8"))["titles"]
    cells = [(s, name, *cell) for s, block in titles.items() for name, cell in block.items()]
    empty = [c for c in cells if c[2] is None]
    silent = [c for c in empty if c[3] is None]
    print(f"titres : {len(titles)}  cases : {len(cells)}  cibles vides : {len(empty)}")
    print(f"vides sans aucune raison : {len(silent)}")
    for symbol, name, _, _, peers in silent:
        print(f"  {symbol} {name} ({peers} pairs)")
    print(f"vides avec la seule raison des pairs : {len(empty) - len(silent)}")


if __name__ == "__main__":
    main()

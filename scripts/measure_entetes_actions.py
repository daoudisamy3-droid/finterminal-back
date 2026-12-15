"""D195-2 : une colonne d'actions, d'options ou un second total non reconnus.

    python -m scripts.measure_entetes_actions --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_entetes_actions           # compare sans et avec la regle

Protocole et criteres : docs/phase0/entetes-actions.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_cases_voisines as cases
from scripts import measure_entetes_marques as marks
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "entetes-actions-brut.json"
OUT = ROOT / "entetes-actions.json"
RANKS = 3301, 3500
# Avant `read_glued_year`, qui se pose en dernier.
CHAIN = (*marks.CHAIN[:-1], "read_named_headers", marks.CHAIN[-1])


def read(table: str, grid: list, rule: bool) -> list[dict]:
    return marks.read(table, grid, rule, tested="read_named_headers", chain=CHAIN)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cases.RAW = RAW
    if args.fetch and not RAW.exists():  # un gel ne se relit pas
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        cases.FIRST_RANK, cases.LAST_RANK = RANKS
        raw = cases.fetch(cases._new_panel({symbol for symbol, _, _ in cases._seen()}))
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4 or (
            sum(any((v.get("grids") or {}).values()) for v in raw["symbols"].values()) < 20
        ):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    result = {"vu": marks.analyse(cases._seen(), read)}
    if RAW.exists():
        result["neuf"] = marks.analyse([(symbol, table, grid)
                                        for symbol, tables in cases._grids(RAW).items()
                                        for table, grid in tables.items()], read)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, part in result.items():
        sys.stdout.write(f"== {panel}\n")
        for key, value in part.items():
            text = json.dumps(value, ensure_ascii=False)
            sys.stdout.write(f"  {key} {text[:1500]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

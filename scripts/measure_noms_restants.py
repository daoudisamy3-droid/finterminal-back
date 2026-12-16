"""D211 : un poste a la place du nom (UG, REA), et les administrateurs de SSB.

    python -m scripts.measure_noms_restants --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_noms_restants           # compare sans et avec les regles

Protocole et criteres : docs/phase0/noms-restants.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from unittest import mock

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts import measure_entete_deux_lignes as chain
from scripts import measure_entetes_marques as marks
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "noms-restants-brut.json"
OUT = ROOT / "noms-restants.json"
RANKS = 5601, 5900
NEVER = re.compile(r"(?!)")
# L'etat d'avant la retouche : tout ce que D211 change passe par ces noms.
BEFORE = {"_LONE_MANAGER": NEVER, "_NAME_LEAD": NEVER, "_HALF_NAME": NEVER,
          "MIN_TYING_GAINS": float("inf")}


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """La chaine de l'application ; sans R1 a R4 quand `rule` est faux."""
    if rule:
        return chain.read(table, grid, True)
    with mock.patch.multiple(governance, **BEFORE):
        return chain.read(table, grid, True)


def _lost(before: list[dict], after: list[dict]) -> bool:
    """Une ligne disparait, ou un montant deja servi change."""
    return len(before) != len(after) or any(
        value is not None and now[key] != value
        for old, now in zip(before, after)
        for key, value in old.items() if key not in ("name", "title")
    )


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    lost, unprinted, doubled, changed, rows = [], [], [], [], 0
    for symbol, table, grid in grids:
        before, after = read(table, grid, False), read(table, grid, True)
        rows += len(after)
        if before == after:
            continue
        if _lost(before, after):
            lost.append([symbol, table])
        if marks._twice(after) > marks._twice(before):
            doubled.append([symbol, table])
        text = governance._INVISIBLE.sub(
            "", governance._flat_cell(" ".join(c for row in grid for c in row)))
        lines = []
        for old, now in zip(before, after):
            if old["name"] != now["name"] and any(w not in text for w in now["name"].split()):
                unprinted.append([symbol, now["name"]])
            fields = {k: [v, now[k]] for k, v in old.items() if now[k] != v}
            if fields:
                lines.append([now["name"], now.get("year"), fields])
        changed.append({"symbol": symbol, "table": table, "rows": lines})
    return {
        "tables": len(grids), "rows": rows, "C1_lost": lost, "C2_not_printed": unprinted,
        "C3_duplicates": doubled, "changed_tables": len(changed), "changed": changed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cases.RAW = RAW
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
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
        return 0
    result = {"vu": analyse(cases._seen())}
    if RAW.exists():
        result["neuf"] = analyse([(symbol, table, grid)
                                  for symbol, tables in cases._grids(RAW).items()
                                  for table, grid in tables.items()])
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, part in result.items():
        sys.stdout.write(f"== {panel}\n")
        for key, value in part.items():
            if key != "changed":
                sys.stdout.write(f"  {key} {json.dumps(value, ensure_ascii=False)}\n")
        for table in part["changed"]:
            for row in table["rows"]:
                sys.stdout.write(f"  {table['symbol']} {json.dumps(row, ensure_ascii=False)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

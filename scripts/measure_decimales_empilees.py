"""D205 : trois exercices par case, en milliers avec une decimale, sortaient sans montant.

    python -m scripts.measure_decimales_empilees --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_decimales_empilees           # compare sans et avec la regle

Protocole et criteres : docs/phase0/decimales-empilees.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts import measure_entete_deux_lignes as chain
from scripts import measure_entetes_marques as marks
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "decimales-empilees-brut.json"
OUT = ROOT / "decimales-empilees.json"
RANKS = 5001, 5300
CONTROL = "WU"
# L'etat d'avant la retouche : tout ce que D205 change passe par ces trois noms.
BEFORE = {
    "_STACKED_VALUE": re.compile(r"\d{1,3}(?:,\d{3})+|Nil|\d+|[—–-]"),
    "_ONE_DECIMAL": re.compile(r"(?!)"),
    "_header_reading": lambda *args: None,
}


def read_exact(table: str, grid: list, rule: bool) -> list[dict]:
    saved = {name: getattr(governance, name) for name in BEFORE}
    try:
        if not rule:
            for name, value in BEFORE.items():
                setattr(governance, name, value)
        return chain.read(table, grid, True)
    finally:
        for name, value in saved.items():
            setattr(governance, name, value)


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """Les lignes telles que servies hors milliers : a l'unite."""
    columns = (*TABLES[table], "total")
    return [
        {**row, **{c: round(row[c]) for c in columns if row.get(c) is not None}}
        for row in read_exact(table, grid, rule)
    ]


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    result = marks.analyse(grids, read)
    for key in ("C3_broken", "pension_is_total_before"):  # propres a D195-1
        del result[key]
    moved = []
    for symbol, table, grid in grids:
        before, after = read(table, grid, False), read(table, grid, True)
        found = {(r["name"], r.get("year")): r for r in after}
        for old in before if before != after else []:
            now = found.get((old["name"], old.get("year")), {})
            moved += [[symbol, table, old["name"], old.get("year"), c, old[c], now.get(c)]
                      for c in (*TABLES[table], "total")
                      if old[c] is not None and old[c] != now.get(c)]
    return {**result, "C3_value_changed": moved}


def control(grids: list[tuple[str, str, list]]) -> list:
    return [
        [r["name"], r["year"], r["total"],
         round(sum(r[c] or 0 for c in TABLES[table]) - r["total"], 3)]
        for symbol, table, grid in grids if symbol == CONTROL and table == "executives"
        for r in read_exact(table, grid, True)
    ]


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
    seen = cases._seen()
    result = {"C0_control": control(seen), "vu": analyse(seen)}
    if RAW.exists():
        result["neuf"] = analyse([(symbol, table, grid)
                                  for symbol, tables in cases._grids(RAW).items()
                                  for table, grid in tables.items()])
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

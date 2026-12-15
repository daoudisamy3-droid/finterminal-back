"""D199 : « Stock » et « Awards » sur deux lignes d'en-tete, la colonne n'etait pas lue.

    python -m scripts.measure_entete_deux_lignes --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_entete_deux_lignes           # compare sans et avec la regle

Protocole et criteres : docs/phase0/entete-deux-lignes.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_cases_voisines as cases
from scripts import measure_entetes_marques as marks
from scripts import measure_second_total as totals
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "entete-deux-lignes-brut.json"
OUT = ROOT / "entete-deux-lignes.json"
RANKS = 4701, 5000
TESTED = "read_header_lines"
CHAIN = (*totals.CHAIN, TESTED)
CONTROL = "ZBRA"


def read(table: str, grid: list, rule: bool) -> list[dict]:
    return marks.read(table, grid, rule, tested=TESTED, chain=CHAIN)


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    result = marks.analyse(grids, read)
    for key in ("C3_broken", "pension_is_total_before"):  # propres a D195-1
        del result[key]
    moved, gained, control = [], {}, []
    for symbol, table, grid in grids:
        before, after = read(table, grid, False), read(table, grid, True)
        if symbol == CONTROL and table == "directors":
            control.append([[r["name"], r["stock_awards"]] for r in after])
        if before == after:
            continue
        columns = (*TABLES[table], "total")
        fields: dict[str, int] = {}
        found = {(r["name"], r.get("year")): r for r in after}
        for old in before:
            now = found[(old["name"], old.get("year"))]
            for c in columns:
                if old[c] == now[c]:
                    continue
                if old[c] is not None:
                    moved.append([symbol, table, old["name"], old.get("year"), c, old[c], now[c]])
                else:
                    fields[c] = fields.get(c, 0) + 1
        gained[f"{symbol} {table}"] = fields
    return {**result, "C0_control": control, "C3_value_changed": moved, "gained": gained}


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
            sys.stdout.write(f"  {key} {json.dumps(value, ensure_ascii=False)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

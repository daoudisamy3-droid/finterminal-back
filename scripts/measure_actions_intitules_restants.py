"""D208 : « RSUs », « Stock Grants » ou « Fees Paid in Stock » n'etaient pas lus.

    python -m scripts.measure_actions_intitules_restants --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_actions_intitules_restants           # compare sans et avec la regle

Protocole et criteres : docs/phase0/actions-intitules-restants.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from unittest import mock

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts import measure_entete_deux_lignes as lines
from scripts import measure_entetes_marques as marks
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "actions-intitules-restants-brut.json"
OUT = ROOT / "actions-intitules-restants.json"
RANKS = 5901, 6300
TESTED = "read_stock_titles"
CHAIN = (*lines.CHAIN[:-1], "read_split_awards", lines.TESTED, TESTED)
CONTROL = "VTRS", "RXO", "FTAI"


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """La grille est posee AVANT la chaine : D195-3 reecrit ce que rend l'extraction."""
    from edgar.proxy import html_extractor as h

    with mock.patch.multiple(h, _find_section_table=lambda *a, **k: True,
                             _extract_table_grid=lambda _table: grid):
        return marks.read(table, grid, rule, tested=TESTED, chain=CHAIN, frozen_grid=False)


def stock_titles(table: str, grid: list) -> list[str]:
    """Les intitules que la regle prend pour des actions (C6)."""
    laid = governance._stacked_grid(grid, table == "directors") or []
    return sorted({
        governance._flat_cell(c) for row in (*grid[:4], *laid[:1]) for c in row
        if governance._STOCK_TITLE.fullmatch(
            governance._TITLE_NOTES.sub("", governance._flat_cell(c)).strip())})


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    result = marks.analyse(grids, read)
    for key in ("C3_broken", "pension_is_total_before"):  # propres a D195-1
        del result[key]
    moved, gained, control = [], {}, []
    for symbol, table, grid in grids:
        before, after = read(table, grid, False), read(table, grid, True)
        if symbol in CONTROL:
            control.append([symbol, table, after[0]["name"], after[0]["stock_awards"]] if after
                           else [symbol, table])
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
        gained[f"{symbol} {table}"] = {**fields, "titles": stock_titles(table, grid)}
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

"""D196 : plusieurs exercices dans la meme case donnaient des montants fabriques.

    python -m scripts.measure_cases_multiples --fetch   # lit la SEC (panel J), fige
    python -m scripts.measure_cases_multiples           # compare sans et avec la retouche

Protocole et criteres : docs/phase0/cases-multiples.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "cases-multiples-brut.json"
OUT = ROOT / "cases-multiples.json"
RANKS = 2901, 3100
GROUPED = re.compile(r"\d{1,3}(?:,\d{3})+")


def read(table: str, grid: list, rule: bool = True) -> list[dict]:
    """La chaine de lecture de l'application sur une grille gelee, puis remise a nu."""
    from edgar.proxy import html_extractor as h

    saved = dict(vars(h))
    patterns = {n: list(getattr(h, n)) for n in governance._EXTRACTOR_PATTERNS}
    try:
        for step in (
            "relax_proxy_headers", "read_people_names", "read_own_cells",
            "read_offset_amounts", "read_rowspan_headers", "read_shifted_years",
            "read_restricted_units", "read_option_headers", "read_stacked_cells",
        ):
            if rule or step != "read_stacked_cells":
                getattr(governance, step)(h)
        h._find_section_table = lambda *a, **k: True
        h._extract_table_grid = lambda _table: grid
        entries = (h.extract_director_compensation if table == "directors"
                   else h.extract_summary_compensation)(True)
        return [dict(vars(entry)) for entry in entries or []]
    finally:
        for name in set(vars(h)) - set(saved):
            delattr(h, name)
        for name, value in saved.items():
            setattr(h, name, value)
        for name, value in patterns.items():
            getattr(h, name)[:] = value


def grids() -> dict[str, tuple[str, list]]:
    """Chaque grille gelee une fois ; le panel J nomme a part."""
    found: dict[str, tuple[str, str, list]] = {}
    for path in sorted(ROOT.glob("*.json")):
        for symbol, tables in cases._grids(path).items():
            for table, grid in tables.items():
                panel = "J" if path == RAW else "vu"
                found.setdefault(json.dumps([symbol, table, grid]),
                                 (f"{panel} {path.stem} {symbol} {table}", table, grid))
    return {key: (table, grid) for key, table, grid in found.values()}


def multiple_cells(grid: list) -> int:
    """Cases de donnees qui portent deux montants ou plus."""
    return sum(len(GROUPED.findall(cell)) > 1 for row in grid for cell in row)


def not_printed(table: str, rows: list[dict], grid: list) -> list:
    """Les valeurs servies qu'aucune case de la grille n'ecrit."""
    printed = {m for row in grid for cell in row for m in GROUPED.findall(cell)}
    return [
        [row["name"], row.get("year"), column, row[column]]
        for row in rows for column in (*TABLES[table], "total")
        if row.get(column) is not None and abs(row[column]) >= 1000
        and f"{abs(row[column]):,}" not in printed
    ]


def lost_and_untied(table: str, old: list, new: list, grid: list) -> tuple[list, list]:
    """C2 : valeurs ecrites perdues. C3 : lignes ajoutees hors total."""
    printed = {m for row in grid for cell in row for m in GROUPED.findall(cell)}
    columns = (*TABLES[table], "total")
    after = {(r["name"], r.get("year")): r for r in new}
    lost = [
        [r["name"], r.get("year"), c, r[c]] for r in old for c in columns
        if r.get(c) is not None and after.get((r["name"], r.get("year")), {}).get(c) != r[c]
        and (abs(r[c]) < 1000 or f"{abs(r[c]):,}" in printed)
    ]
    before = {(r["name"], r.get("year")) for r in old}
    untied = [
        [r["name"], r.get("year")] for r in new
        if (r["name"], r.get("year")) not in before and not (
            r["total"] is not None
            and abs(sum(r[c] or 0 for c in TABLES[table]) - r["total"]) <= 2)
    ]
    return lost, untied


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        cases.FIRST_RANK, cases.LAST_RANK = RANKS
        raw = cases.fetch(cases._new_panel({symbol for symbol, _, _ in cases._seen()}))
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4 or (
            sum(bool(v.get("grids")) for v in raw["symbols"].values()) < 20
        ):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    result: dict = {}
    for key, (table, grid) in grids().items():
        panel = result.setdefault(key.split()[0], {
            "tables": 0, "tables_with_multiple_cells": [], "rows_before": 0,
            "rows_after": 0, "not_printed_before": {}, "not_printed_after": {},
            "changed_without_multiple_cell": [], "lost_printed": {}, "added_untied": {},
            "changed": {},
        })
        old, new = read(table, grid, False), read(table, grid)
        name = f"{key.split()[-2]} {table}"
        panel["tables"] += 1
        panel["rows_before"] += len(old)
        panel["rows_after"] += len(new)
        if multiple_cells(grid):
            panel["tables_with_multiple_cells"].append(name)
        for field, rows in (("not_printed_before", old), ("not_printed_after", new)):
            missing = not_printed(table, rows, grid)
            if missing:
                panel[field][name] = len(missing)
        lost, untied = lost_and_untied(table, old, new, grid) if old != new else ([], [])
        for field, rows in (("lost_printed", lost), ("added_untied", untied)):
            if rows:
                panel[field][name] = rows[:5]
        if old != new:
            if not multiple_cells(grid):
                panel["changed_without_multiple_cell"].append(name)
            total = sum(
                r["total"] is not None
                and abs(sum(r[c] or 0 for c in TABLES[table]) - r["total"]) <= 2
                for r in new
            )
            panel["changed"][name] = {"before": len(old), "after": len(new), "tying": total}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

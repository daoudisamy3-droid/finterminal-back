"""D194-2 : le nom d'un dirigeant ecrit sous la ligne de son dernier exercice.

    python -m scripts.measure_nom_sous_annee --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_nom_sous_annee           # compare sans et avec la regle

Protocole et criteres : docs/phase0/nom-sous-annee.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

from scripts import measure_cases_voisines as cases
from scripts import measure_entetes_actions as headers
from scripts import measure_entetes_marques as marks
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "nom-sous-annee-brut.json"
OUT = ROOT / "nom-sous-annee.json"
RANKS = 3501, 3700
AT = headers.CHAIN.index("read_shifted_years") + 1
CHAIN = (*headers.CHAIN[:AT], "read_names_below", *headers.CHAIN[AT:])


def read(table: str, grid: list, rule: bool) -> list[dict]:
    return marks.read(table, grid, rule, tested="read_names_below", chain=CHAIN)


def _amounts(row: dict) -> tuple:
    return tuple(v for k, v in row.items() if k not in ("name", "title"))


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    lost, older, doubled, changed = [], [], [], []
    executives = [(s, g) for s, t, g in grids if t == "executives"]
    rows_before = rows_after = 0
    for symbol, grid in executives:
        before, after = read("executives", grid, False), read("executives", grid, True)
        rows_before += len(before)
        rows_after += len(after)
        if before == after:
            continue
        old, new = Counter(map(_amounts, before)), Counter(map(_amounts, after))
        if old - new:
            lost.append([symbol, [list(a) for a in old - new]])
        latest = max(r["year"] for r in after)
        added = [list(a) for a in new - old]
        if any(a[0] != latest for a in added):
            older.append([symbol, added])
        if marks._twice(after):
            doubled.append([symbol, marks._twice(after)])
        previous = {_amounts(r): r["name"] for r in before}
        changed.append({
            "symbol": symbol, "before": len(before), "after": len(after),
            "moved": [[r["year"], r["total"], previous.get(_amounts(r)), r["name"]]
                      for r in after if previous.get(_amounts(r)) != r["name"]],
        })
    return {
        "executive_tables": len(executives), "rows_before": rows_before,
        "rows_after": rows_after, "C1_lost_or_changed": lost, "C2_older_added": older,
        "C3_duplicates": doubled, "changed": changed,
    }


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
    result = {"vu": analyse(cases._seen())}
    if RAW.exists():
        result["neuf"] = analyse([(symbol, table, grid)
                                  for symbol, tables in cases._grids(RAW).items()
                                  for table, grid in tables.items()])
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, part in result.items():
        sys.stdout.write(f"== {panel}\n")
        for key, value in part.items():
            sys.stdout.write(f"  {key} {json.dumps(value, ensure_ascii=False)[:4000]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

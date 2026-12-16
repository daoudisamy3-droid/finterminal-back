"""D208-2 : « Equity Awards » ne dit pas si ce sont des actions ou des options.

    python -m scripts.measure_attributions_non_precisees --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_attributions_non_precisees           # analyse tous les gels

Protocole et criteres : docs/phase0/attributions-non-precisees.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from app.services import governance
from scripts import measure_actions_intitules_restants as titles
from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "attributions-non-precisees-brut.json"
OUT = ROOT / "attributions-non-precisees.json"
RANKS = 6301, 6700
CONTROL = "ORI", "BRKR", "EPD"


def read(table: str, grid: list) -> tuple[list[dict], list[dict], list[str]]:
    """Les lignes servies avant le lot, apres, et les intitules retenus."""
    from edgar.proxy import html_extractor as h

    directors = table == "directors"
    saved = dict(vars(h))
    patterns = {n: list(getattr(h, n)) for n in governance._EXTRACTOR_PATTERNS}
    try:
        h._find_section_table = lambda *a, **k: True
        h._extract_table_grid = lambda _table: grid
        for step in (*titles.CHAIN, "read_unsettled_awards"):
            getattr(governance, step)(h)
        entries = (h.extract_director_compensation if directors
                   else h.extract_summary_compensation)(True)
        build = governance.build_director_rows if directors else governance.build_compensation_rows
        before, _ = build([dict(vars(e)) for e in entries or []])
        return before, *governance.add_unsettled_awards(before, h, True, directors)
    finally:
        for name in set(vars(h)) - set(saved):
            delattr(h, name)
        for name, value in saved.items():
            setattr(h, name, value)
        for name, value in patterns.items():
            getattr(h, name)[:] = value


def _published(row: dict, grid: list, several: bool) -> bool:
    """C2 : le montant est une case de la grille, ou la somme de deux cases d'une ligne."""
    for line in grid:
        amounts = [int(n.replace(",", "")) for c in line
                   for n in re.findall(r"\d[\d,]*", c) if n.strip(",")]
        if row["equity_awards"] in amounts or several and any(
                a + b == row["equity_awards"] for i, a in enumerate(amounts) for b in amounts[i + 1:]):
            return True
    return False


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    gained, moved, unpublished, partial, control = [], [], [], [], {}
    tying_before = tying_after = rows = 0
    for symbol, table, grid in grids:
        before, after, found = read(table, grid)
        columns = TABLES[table]
        rows += len(after)
        tying_before += sum(cases._ties(r, columns) for r in before)
        tying_after += sum(cases._ties(r, (*columns, "equity_awards")) for r in after)
        moved += [[symbol, table, old["name"]] for old, new in zip(before, after, strict=True)
                  if any(new[c] != v for c, v in old.items())]
        paid = [r for r in after if r["equity_awards"]]
        if symbol in CONTROL:
            control[f"{symbol} {table}"] = [len(paid), len(after)]
        if not paid:
            continue
        gained.append([symbol, table, len(paid), len(after), found,
                       paid[0]["name"], paid[0]["equity_awards"], paid[0]["total"]])
        unpublished += [[symbol, table, r["name"], r["equity_awards"]]
                        for r in paid if not _published(r, grid, len(found) > 1)]
        short = [[r["name"], r.get("year"), r["total"]] for r in after
                 if not r["equity_awards"] and not cases._ties(r, columns)]
        if short:
            partial.append([symbol, table, short])
    return {"tables": len(grids), "rows": rows, "tying_before": tying_before,
            "tying_after": tying_after, "C0_control": control, "C1_value_changed": moved,
            "C2_unpublished": unpublished, "C3_gained": gained, "C4_partial": partial}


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
            lines = value if key.startswith("C3") else [value]
            for line in lines:
                sys.stdout.write(f"  {key} {json.dumps(line, ensure_ascii=False)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

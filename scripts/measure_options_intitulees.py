"""D184 : la colonne « Stock Options ».

    python -m scripts.measure_options_intitulees --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_options_intitulees           # rejoue tous les gels

Protocole et criteres : docs/phase0/options-intitulees.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT, SUM_TOLERANCE, TABLES

RAW = ROOT / "options-intitulees-brut.json"
OUT = ROOT / "options-intitulees.json"
CONTROL = "UTHR"
FIRST_RANK, LAST_RANK = 761, 920


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """La chaine de lecture de l application, avec ou sans R."""
    saved = governance.read_option_headers
    if not rule:
        governance.read_option_headers = lambda extractor: None
    try:
        return cases.read(table, grid, True)
    finally:
        governance.read_option_headers = saved


def _seen() -> list[tuple[str, str, list]]:
    """Chaque grille gelee une seule fois, tous gels confondus sauf le neuf."""
    found: dict[str, tuple[str, str, list]] = {}
    for path in sorted(ROOT.glob("*.json")):
        if path == RAW:
            continue
        for symbol, tables in cases._grids(path).items():
            for table, grid in tables.items():
                found.setdefault(json.dumps([symbol, table, grid]), (symbol, table, grid))
    return list(found.values())


def lost_or_moved(before: list[dict], after: list[dict]) -> list:
    """C1 : par nom et exercice ; un montant peut seulement passer a `option_awards`."""
    left, out = list(after), []
    for previous in before:
        key = (previous["name"], previous.get("year"))

        def missing(row: dict) -> list:
            return [c for c, v in previous.items()
                    if v not in (None, "") and row.get(c) != v and row.get("option_awards") != v]

        same = [r for r in left if (r["name"], r.get("year")) == key]
        if not same:
            out.append([previous["name"], "ligne"])
            continue
        best = min(same, key=lambda r: len(missing(r)))
        left.remove(best)
        out += [[previous["name"], c, previous[c], best.get(c)] for c in missing(best)]
    return out


def analyse(grids: list) -> dict:
    gains, moved, broken = {}, [], []
    for symbol, table, grid in grids:
        columns = TABLES[table]
        before, after = read(table, grid, False), read(table, grid, True)
        if before == after:
            continue
        moved += [[symbol, table, *x] for x in lost_or_moved(before, after)]
        changed = [r for r in after if r not in before]
        gains.setdefault(f"{symbol} {table}", len(changed))
        for row in changed:
            total = row.get("total")
            parts = sum(row.get(c) or 0 for c in columns)
            if total is not None and abs(parts - total) > SUM_TOLERANCE:
                broken.append([symbol, table, row["name"], row.get("year"), total, parts])
    return {
        "grids": len(grids), "symbols": len({s for s, _, _ in grids}),
        "gains": gains, "lost_c1": moved, "sum_broken": broken,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    seen = _seen()
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        cases.FIRST_RANK, cases.LAST_RANK = FIRST_RANK, LAST_RANK
        raw = cases.fetch(cases._new_panel({s for s, _, _ in seen}))
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    new = [(s, t, g) for s, tables in cases._grids(RAW).items() for t, g in tables.items()]
    control = [g for s, t, g in seen if s == CONTROL and t == "directors"]
    result = {
        "C0_control": bool(control) and all(
            r["option_awards"] is None for g in control for r in read("directors", g, False)),
        "seen": analyse(seen),
        "new": analyse(new),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""D181 : les intitules restes meles aux noms.

    python -m scripts.measure_intitules_colles --fetch   # lit la SEC (panel E), fige
    python -m scripts.measure_intitules_colles --avant   # fige la lecture avant retouche
    python -m scripts.measure_intitules_colles           # compare apres a avant

Protocole et criteres : docs/phase0/intitules-colles.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import governance
from scripts.measure_noms_dirigeants import AMOUNTS, ROOT, _flat, _grid, fetch

PANEL = ROOT / "intitules-colles-panel-e.json"
RAW = ROOT / "intitules-colles-brut.json"
BEFORE = ROOT / "intitules-colles-avant.json"
OUT = ROOT / "intitules-colles.json"


def read(grid: list) -> list[dict]:
    """Les lignes que la chaine de production tire d'une grille gelee."""
    from edgar.proxy import html_extractor as h

    governance.relax_proxy_headers(h)
    governance.read_people_names(h)
    governance.read_offset_amounts(h)
    governance.read_shifted_years(h)
    governance.read_restricted_units(h)
    keep = h._find_section_table, h._extract_table_grid
    h._find_section_table = lambda *a, **k: True
    h._extract_table_grid = lambda _table: grid
    try:
        entries = h.extract_summary_compensation(True)
    finally:
        h._find_section_table, h._extract_table_grid = keep
    return [dict(vars(entry)) for entry in entries or []]


def frozen() -> dict[str, list]:
    """Une grille par (gel, titre) : tous les gels de gouvernance commites."""
    grids: dict[str, list] = {}
    for path in sorted(ROOT.glob("*brut*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        symbols = data.get("symbols") if isinstance(data, dict) else None
        if not isinstance(symbols, dict):
            continue
        for symbol, row in symbols.items():
            grid = _grid(row) if isinstance(row, dict) else None
            if grid and grid not in (v for k, v in grids.items() if k.endswith(f" {symbol}")):
                grids[f"{'E' if path == RAW else 'vu'} {path.stem} {symbol}"] = grid
    return grids


def compare(before: list[dict], grid: list) -> dict:
    after = read(grid)
    cells = [_flat(cell) for row in grid for cell in row if cell]

    def twice(rows: list[dict]) -> int:
        keys = [(r["name"], r["year"]) for r in rows]
        return len(keys) - len(set(keys))

    return {
        "rows": len(after),
        "amounts_changed": sum(
            any(b[c] != a[c] for c in AMOUNTS) for b, a in zip(before, after)
        ) + abs(len(before) - len(after)),
        "duplicates_created": twice(after) > twice(before),
        "names_not_printed": sorted(
            {r["name"] for r in after if not any(_flat(r["name"]) in c for c in cells)}
        ),
        "changed_rows": [
            [a["year"], b["name"], a["name"]]
            for b, a in zip(before, after) if b["name"] != a["name"]
        ],
        "names_before": list(dict.fromkeys(r["name"] for r in before)),
        "names_after": list(dict.fromkeys(r["name"] for r in after)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--avant", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch and not RAW.exists():  # un gel ne se relit pas
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(json.loads(PANEL.read_text(encoding="utf-8"))["symbols"])
        if sum(bool(_grid(v)) for v in raw["symbols"].values()) < 20:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    if args.avant:
        if BEFORE.exists():  # « avant » se prend une fois
            return 0
        BEFORE.write_text(json.dumps({k: read(g) for k, g in frozen().items()},
                                     ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
        return 0
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    tables = {k: compare(before[k], g) for k, g in frozen().items()}
    result = {}
    for panel in ("vu", "E"):
        part = {k: v for k, v in tables.items() if k.split()[0] == panel}
        result[panel] = {
            "tables": sum(1 for v in part.values() if v["rows"]),
            "rows": sum(v["rows"] for v in part.values()),
            "amounts_changed": sum(v["amounts_changed"] for v in part.values()),
            "duplicates_created": [k for k, v in part.items() if v["duplicates_created"]],
            "names_not_printed": {k: v["names_not_printed"] for k, v in part.items()
                                  if v["names_not_printed"]},
            "names_before": sum(len(v["names_before"]) for v in part.values()),
            "names_after": sum(len(v["names_after"]) for v in part.values()),
            "changed": {k: v["changed_rows"] for k, v in part.items() if v["changed_rows"]},
        }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    for key, value in tables.items():
        if key.startswith("E "):
            sys.stdout.write(f"{key.split()[-1]}: {' | '.join(value['names_after'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

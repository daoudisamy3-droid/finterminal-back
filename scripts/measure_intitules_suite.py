"""D187 : les intitules encore colles aux noms (SEVP, Corporate, CCO...).

    python -m scripts.measure_intitules_suite --fetch   # lit la SEC (panel G), fige
    python -m scripts.measure_intitules_suite --avant   # fige la lecture avant retouche
    python -m scripts.measure_intitules_suite           # compare apres a avant

Protocole et criteres : docs/phase0/intitules-suite.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_cases_voisines as cases
from scripts.measure_intitules_colles import frozen
from scripts.measure_noms_dirigeants import AMOUNTS, ROOT, _flat, _grid
from scripts.measure_salaire_decale import read

RAW = ROOT / "intitules-suite-brut.json"
BEFORE = ROOT / "intitules-suite-avant.json"
OUT = ROOT / "intitules-suite.json"
RANKS = 1601, 1800


def grids() -> dict[str, list]:
    """Les gels commites, celui du panel G nomme a part."""
    return {
        (f"G {stem} {symbol}" if stem == RAW.stem else f"vu {stem} {symbol}"): grid
        for (_, stem, symbol), grid in ((k.split(), g) for k, g in frozen().items())
    }


def compare(before: list[dict], grid: list) -> dict:
    after = read("executives", grid, True)
    cells = [_flat(cell) for row in grid for cell in row if cell]

    def twice(rows: list[dict]) -> int:
        keys = [(r["name"], r["year"]) for r in rows]
        return len(keys) - len(set(keys))

    return {
        "rows": len(after),
        "amounts_changed": sum(
            any(b[c] != a[c] for c in AMOUNTS) for b, a in zip(before, after)
        ) + abs(len(before) - len(after)),
        "duplicates": [twice(before), twice(after)],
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
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        cases.FIRST_RANK, cases.LAST_RANK = RANKS
        raw = cases.fetch(cases._new_panel({symbol for symbol, _, _ in cases._seen()}))
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4 or (
            sum(bool(_grid(v)) for v in raw["symbols"].values()) < 20
        ):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    if args.avant:
        if BEFORE.exists():  # « avant » se prend une fois
            return 0
        BEFORE.write_text(json.dumps({k: read("executives", g, True) for k, g in grids().items()},
                                     ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
        return 0
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    tables = {k: compare(before[k], g) for k, g in grids().items() if k in before}
    result = {}
    for panel in ("vu", "G"):
        part = {k: v for k, v in tables.items() if k.split()[0] == panel}
        result[panel] = {
            "tables": sum(1 for v in part.values() if v["rows"]),
            "rows": sum(v["rows"] for v in part.values()),
            "amounts_changed": sum(v["amounts_changed"] for v in part.values()),
            "duplicates_created": [k for k, v in part.items()
                                   if v["duplicates"][1] > v["duplicates"][0]],
            "names_not_printed": {k: v["names_not_printed"] for k, v in part.items()
                                  if v["names_not_printed"]},
            "names_before": sum(len(v["names_before"]) for v in part.values()),
            "names_after": sum(len(v["names_after"]) for v in part.values()),
            "changed": {k: v["changed_rows"] for k, v in part.items() if v["changed_rows"]},
        }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    for key, value in tables.items():
        if key.startswith("G "):
            sys.stdout.write(f"{key.split()[-1]}: {' | '.join(value['names_after'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

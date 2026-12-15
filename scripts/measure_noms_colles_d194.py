"""D194-1 : des noms de dirigeants encore meles a une fonction.

    python -m scripts.measure_noms_colles_d194 --fetch   # lit la SEC (panel J), fige
    python -m scripts.measure_noms_colles_d194 --avant   # fige la lecture avant retouche
    python -m scripts.measure_noms_colles_d194           # compare apres a avant

Protocole et criteres : docs/phase0/noms-colles-d194.md.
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

RAW = ROOT / "noms-colles-d194-brut.json"
BEFORE = ROOT / "noms-colles-d194-avant.json"
OUT = ROOT / "noms-colles-d194.json"
RANKS = 601, 1000


def grids() -> dict[str, list]:
    """Les gels commites, celui du panel J nomme a part."""
    return {
        (f"J {stem} {symbol}" if stem == RAW.stem else f"vu {stem} {symbol}"): grid
        for (_, stem, symbol), grid in ((k.split(), g) for k, g in frozen().items())
    }


def compare(before: list[dict], grid: list) -> dict | None:
    after = read("executives", grid, True)
    if after == before:
        return None
    cells = [_flat(cell) for row in grid for cell in row if cell]

    def money(rows: list[dict]) -> list:
        return [[r["year"], *(r[c] for c in AMOUNTS)] for r in rows]

    def twice(rows: list[dict]) -> int:
        keys = [(r["name"], r["year"]) for r in rows]
        return len(keys) - len(set(keys))

    return {
        "amounts_or_rows_changed": money(before) != money(after),
        "duplicates_created": twice(after) > twice(before),
        "names_not_printed": sorted(
            {r["name"] for r in after if not any(_flat(r["name"]) in c for c in cells)}
        ),
        "names": sorted({f"{b['name']} -> {a['name']}" for b, a in zip(before, after)
                         if b["name"] != a["name"]}),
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
    result = {}
    for panel in ("vu", "J"):
        part = {k: g for k, g in grids().items() if k.split()[0] == panel and k in before}
        changes = {k: c for k, g in part.items() if (c := compare(before[k], g))}
        result[panel] = {"tables": len(part), "changed": changes}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, part in result.items():
        sys.stdout.write(f"{panel} : {part['tables']} tableaux, {len(part['changed'])} changes\n")
        for key, change in part["changed"].items():
            sys.stdout.write(f"  {key} {json.dumps(change, ensure_ascii=False)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

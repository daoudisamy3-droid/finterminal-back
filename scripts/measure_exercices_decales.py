"""D189 : les exercices anterieurs perdus quand la case du nom n'est pas repetee.

    python -m scripts.measure_exercices_decales --fetch   # lit la SEC (panel H), fige
    python -m scripts.measure_exercices_decales --avant   # fige la lecture avant retouche
    python -m scripts.measure_exercices_decales           # compare apres a avant

Protocole et criteres : docs/phase0/exercices-decales.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_cases_voisines as cases
from scripts.measure_intitules_colles import frozen
from scripts.measure_noms_dirigeants import AMOUNTS, ROOT, TABLES, _grid
from scripts.measure_salaire_decale import read

RAW = ROOT / "exercices-decales-brut.json"
BEFORE = ROOT / "exercices-decales-avant.json"
OUT = ROOT / "exercices-decales.json"
RANKS = 1801, 2000
PARTS = TABLES["executives"]


def grids() -> dict[str, list]:
    """Les gels commites, celui du panel H nomme a part."""
    return {
        (f"H {stem} {symbol}" if stem == RAW.stem else f"vu {stem} {symbol}"): grid
        for (_, stem, symbol), grid in ((k.split(), g) for k, g in frozen().items())
    }


def compare(before: list[dict], grid: list) -> dict:
    after = read("executives", grid, True)
    old = {(r["name"], r["year"]): r for r in before}
    new = {(r["name"], r["year"]): r for r in after}
    latest = max((r["year"] for r in after), default=0)
    added = [r for k, r in new.items() if k not in old]
    filled, changed = [], []
    for key in old.keys() & new.keys():
        for column in AMOUNTS:
            was, now = old[key][column], new[key][column]
            if was == now:
                continue
            (filled if was is None else changed).append([*key, column, was, now])

    def twice(rows: list[dict]) -> int:
        keys = [(r["name"], r["year"]) for r in rows]
        return len(keys) - len(set(keys))

    return {
        "rows": len(after),
        "added": [[r["name"], r["year"], r["total"]] for r in added],
        "added_bad": [
            [r["name"], r["year"]] for r in added
            if not (cases._ties(r, PARTS) and latest - 3 <= r["year"] <= latest - 1)
        ],
        "lost": [list(k) for k in old.keys() - new.keys() if k[1] != 2000],
        "lost_2000": [list(k) for k in old.keys() - new.keys() if k[1] == 2000],
        "served_2000": [list(k) for k in new if k[1] == 2000],
        "changed": changed,
        "filled": filled,
        "filled_bad": [f for f in filled if not cases._ties(new[(f[0], f[1])], PARTS)],
        "duplicates": [twice(before), twice(after)],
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
    for panel in ("vu", "H"):
        part = {k: v for k, v in tables.items() if k.split()[0] == panel}
        result[panel] = {
            "tables": sum(1 for v in part.values() if v["rows"]),
            "rows": sum(v["rows"] for v in part.values()),
            "rows_added": sum(len(v["added"]) for v in part.values()),
            "amounts_filled": sum(len(v["filled"]) for v in part.values()),
            "duplicates_created": [k for k, v in part.items()
                                   if v["duplicates"][1] > v["duplicates"][0]],
            **{
                name: {k: v[name] for k, v in part.items() if v[name]}
                for name in ("added", "added_bad", "lost", "lost_2000", "served_2000",
                             "changed", "filled", "filled_bad")
            },
        }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, part in result.items():
        summary = {k: (v if not isinstance(v, dict) else
                       {t.split()[-1]: len(x) for t, x in v.items()})
                   for k, v in part.items()}
        sys.stdout.write(panel + " " + json.dumps(summary, ensure_ascii=False) + "\n")
        for name in ("added_bad", "lost", "served_2000", "changed", "filled_bad"):
            if part[name]:
                sys.stdout.write(f"{name}: {json.dumps(part[name], ensure_ascii=False)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

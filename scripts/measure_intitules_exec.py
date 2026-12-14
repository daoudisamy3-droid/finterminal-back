"""D185 : « Exec VP », parenthese et chiffre romain colles a un nom.

    python -m scripts.measure_intitules_exec --fetch   # lit la SEC (panel F), fige
    python -m scripts.measure_intitules_exec --avant   # fige la lecture avant retouche
    python -m scripts.measure_intitules_exec           # compare apres a avant

Protocole et criteres : docs/phase0/intitules-exec.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts.measure_intitules_colles import compare, frozen, read
from scripts.measure_noms_dirigeants import ROOT, _grid, fetch

PANEL = ROOT / "intitules-exec-panel-f.json"
RAW = ROOT / "intitules-exec-brut.json"
BEFORE = ROOT / "intitules-exec-avant.json"
OUT = ROOT / "intitules-exec.json"


def grids() -> dict[str, list]:
    """Les gels commites, celui du panel F nomme a part."""
    return {
        (f"F {stem} {symbol}" if stem == RAW.stem else f"vu {stem} {symbol}"): grid
        for (_, stem, symbol), grid in ((k.split(), g) for k, g in frozen().items())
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
        BEFORE.write_text(json.dumps({k: read(g) for k, g in grids().items()},
                                     ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
        return 0
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    tables = {k: compare(before[k], g) for k, g in grids().items() if k in before}
    result = {}
    for panel in ("vu", "F"):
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
        if key.startswith("F "):
            sys.stdout.write(f"{key.split()[-1]}: {' | '.join(value['names_after'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

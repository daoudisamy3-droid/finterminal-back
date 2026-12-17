"""D203-3 : l'exercice est ecrit dans la colonne du nom (HD, IBM, LMT, MAT).

    python -m scripts.measure_exercice_dans_le_nom --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_exercice_dans_le_nom           # analyse le gel et rejoue les grilles gelees

Lecture, analyse et rejeu de D203-4 (`measure_exercices_omis`), sur un panel jamais lu.
Protocole : docs/phase0/exercice-dans-le-nom.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_exercices_omis as omis
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "exercice-dans-le-nom-brut.json"
OUT = ROOT / "exercice-dans-le-nom.json"
BEFORE = "f7ba2b55"  # #1191 et #1190 reunies, les deux PR que ce lot suit
CONTROL = ("HD", "IBM", "LMT", "MAT", "COLM", "HVT", "NGS", "EVR")
WITNESSES = ("EOG", "CRWD", "TMDX", "TTAN", "ARDX", "BSX", "ADBE", "PODD", "NAVN", "RS", "MPWR",
             "EL", "SPGI", "PEP", "KEX", "CHDN", "SYF")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    omis.BEFORE = BEFORE
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        read = json.loads(omis.RAW.read_text(encoding="utf-8"))["panels"]
        raw = omis.fetch(omis.panels((*CONTROL, *WITNESSES), {s for rows in read.values() for s in rows}))
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    panels = json.loads(RAW.read_text(encoding="utf-8"))["panels"]
    result = {panel: omis.base.analyse(rows) | {"C1_changed_amounts": omis.shifted.changed_amounts(rows)}
              for panel, rows in panels.items()}
    result["C0_control"] = {
        s: [panels["vu"][s]["executives"][k] for k in ("before", "after")] for s in CONTROL}
    result["gel"] = omis.replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

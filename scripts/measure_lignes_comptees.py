"""D203-6 : des lignes de paie comptees mais toujours pas lues (ABT, EMN, PHM).

    python -m scripts.measure_lignes_comptees --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_lignes_comptees           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D203-5. Protocole : docs/phase0/lignes-comptees-non-lues.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import governance
from scripts import measure_exercices_non_lus as unread
from scripts import measure_exercices_omis as omis
from scripts import measure_lignes_glissees as shifted
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "lignes-comptees-brut.json"
RAWS = (RAW, ROOT / "lignes-comptees-brut-2.json", ROOT / "lignes-comptees-brut-3.json")
OUT = ROOT / "lignes-comptees.json"
BEFORE = "a721aad1"
CONTROL = {"ABT": 16, "EMN": 13, "MTN": 13, "PJT": 12, "PHM": 16, "PEBO": 15}
OPEN = (*CONTROL, "ROL", "MC", "CERT", "THRY", "BB", "EFX", "CSBB", "LFCR", "MDXG", "INSP", "WS",
        "STKS", "SIEB", "NEWT", "USNA", "REI", "CW", "FSLY", "APH", "JEF", "OIS", "NRXS", "FEMY",
        "CHCT", "AIRT", "HWM", "AZZ", "EOG", "CRWD", "TMDX")
COLUMNS = governance._COMPENSATION_COLUMNS


def panels() -> dict[str, list[str]]:
    """`neuf` : ni tableau gele, ni circulaire relue par un lot de paie passe, D203-5 compris.

    `neuf` a fait ajouter R5 (EPC), `neuf_2` durcir R2 (PWP) ; `neuf_3`, lu apres, juge la regle.
    """
    read = {s for path in (omis.RAW, unread.RAW, unread.named.RAW, unread.low.RAW, unread.low.RAW_2)
            for rows in json.loads(path.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    if not RAW.exists():
        return omis.panels(OPEN, read)
    read |= {s for path in RAWS if path.exists()
             for rows in json.loads(path.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    known = (*OPEN, "EPC", "PWP", "TGLS")
    return {"vu": list(known), f"neuf_{1 + sum(p.exists() for p in RAWS)}": omis.panels(known, read)["neuf"]}


def replay() -> dict:
    """Les grilles gelees : lignes gagnees, montants changes, et ce qui reste compte."""
    omis.base.BEFORE = BEFORE
    old_chain, new_chain = (omis.base._extractor(m)
                            for m in (omis.base._governance_before(), governance))
    gained, changed, added, counted = {}, [], {}, {"before": 0, "after": 0, "titles": set()}
    grids = [(s, g) for s, t, g in omis.base.cases._seen()
             if t == "executives" and omis.base._is_pay_table(g)]
    for symbol, grid in grids:
        tree = omis._page(grid)
        old, new = (omis.base._rows(c.extract_summary_compensation(tree)) for c in (old_chain, new_chain))
        left = governance.unread_pay_rows(old, old_chain, tree)
        if old and left:
            counted["titles"].add(symbol)
            counted["before"] += left
            counted["after"] += governance.unread_pay_rows(new, new_chain, tree) or 0
        if old == new:
            continue
        now = {(r["name"], r["year"]): r for r in new}
        served = {(r["name"], r["year"]) for r in old}
        changed += [[symbol, r["name"], r["year"], c] for r in old for c in COLUMNS
                    if r[c] is not None and now.get((r["name"], r["year"]), {}).get(c) != r[c]]
        gained[symbol] = [len(old), len(new)]
        added[symbol] = [[r["name"], r["year"], *[r[c] for c in COLUMNS]]
                         for k, r in now.items() if k not in served][:3]
    return {"grids": len(grids), "titles_gaining": len(gained),
            "rows_added": sum(b - a for a, b in gained.values()), "C1_changed": changed,
            "C3_partly_served": counted | {"titles": len(counted["titles"])},
            "gained": gained, "C2_to_read": added}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        target = next((p for p in RAWS if not p.exists()), None)
        if target is None:  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        unread.BEFORE = BEFORE
        raw = unread.fetch(panels())
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        target.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
        return 0
    result: dict = {}
    if RAWS[-1].exists():  # `vu` y est relu avec la regle finale
        panels_ = {panel: rows for path in RAWS
                   for panel, rows in json.loads(path.read_text(encoding="utf-8"))["panels"].items()}
        result = {panel: omis.base.analyse(rows) | {"C1_changed_amounts": shifted.changed_amounts(rows),
                                                    "unread": unread._counts(rows)}
                  for panel, rows in panels_.items()}
        result["C0_control"] = {s: [panels_["vu"][s]["executives"]["after"], n]
                                for s, n in CONTROL.items()}
    result["gel"] = replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

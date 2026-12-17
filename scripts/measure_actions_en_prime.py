"""D203-7 : des actions servies comme une prime (CERT, PWP).

    python -m scripts.measure_actions_en_prime --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_actions_en_prime           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D203-5. Protocole : docs/phase0/actions-en-prime.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import governance
from scripts import measure_exercices_non_lus as unread
from scripts import measure_exercices_omis as omis
from scripts import measure_lignes_comptees as counted
from scripts import measure_lignes_glissees as shifted
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "actions-en-prime-brut.json"
RAWS = (RAW, ROOT / "actions-en-prime-brut-2.json")
OUT = ROOT / "actions-en-prime.json"
BEFORE = "301afd5f"
CONTROL = {"CERT": 13, "PWP": 11, "THRY": 15}
OPEN = (*CONTROL, "CPHI", "SXTP", "BEAT", "NDSN", "BB", "ROL", "MC", "SMR", "WS", "CW", "CSBB", "APH",
        "JEF", "REI", "FEMY", "PTRN", "KRP", "NUAI", "PARK", "PRK", "RGR", "UEIC", "LFUS",
        "WING", "SMXT", "ABT", "HWM", "EOG", "CRWD", "TMDX")
COLUMNS = (*governance._COMPENSATION_COLUMNS, "equity_awards")


def panels() -> dict[str, list[str]]:
    """`neuf` : ni tableau gele, ni circulaire relue par un lot de paie passe, D203-6 compris."""
    read = {s for path in (omis.RAW, unread.RAW, unread.named.RAW, unread.low.RAW, unread.low.RAW_2,
                           *counted.RAWS, *(p for p in RAWS if p.exists()))
            for rows in json.loads(path.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    return {"vu": list(OPEN), f"neuf_{1 + sum(p.exists() for p in RAWS)}": omis.panels(OPEN, read)["neuf"]}


def replay() -> dict:
    """Les grilles gelees : montants changes, lignes gagnees, et les actions servies a part."""
    omis.base.BEFORE = BEFORE
    rules = omis.base._governance_before(), governance
    chains = [omis.base._extractor(r) for r in rules]
    grids = [(s, g) for s, t, g in omis.base.cases._seen()
             if t == "executives" and omis.base._is_pay_table(g)]
    changed, filled, gained, added, lost = {}, {}, {}, {}, []
    for symbol, grid in grids:
        tree = omis._page(grid)
        old, new = (r.add_unsettled_awards(omis.base._rows(c.extract_summary_compensation(tree)),
                                           c, tree, False)[0] for r, c in zip(rules, chains))
        if old == new:
            continue
        now = {(r["name"], r["year"]): r for r in new}
        for row in old:
            found = now.pop((row["name"], row["year"]), None)
            if found is None:
                lost.append([symbol, row["name"], row["year"]])
                continue
            moves = {c: [row[c], found[c]] for c in COLUMNS if row[c] != found[c]}
            if moves:
                target = changed if any(a is not None for a, _ in moves.values()) else filled
                target.setdefault(symbol, []).append([row["name"], row["year"], moves])
        if now:
            gained[symbol] = [len(old), len(new)]
            added[symbol] = [[r["name"], r["year"], *[r[c] for c in COLUMNS]]
                             for r in now.values()][:3]
    return {"grids": len(grids), "C1_changed": changed, "C1_lost": lost, "filled": filled,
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
    # `vu` y est relu avec la regle finale
    panels_ = {panel: rows for path in RAWS if path.exists()
               for panel, rows in json.loads(path.read_text(encoding="utf-8"))["panels"].items()}
    result: dict = {panel: omis.base.analyse(rows) | {"C1_changed_amounts": shifted.changed_amounts(rows),
                                                      "unread": unread._counts(rows)}
                    for panel, rows in panels_.items()}
    result["C0_control"] = {s: [panels_["vu"][s]["executives"]["after"], n] for s, n in CONTROL.items()}
    result["gel"] = replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

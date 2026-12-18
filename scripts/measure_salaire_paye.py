"""D203-16 : « Salary Paid », des jetons chez un dirigeant, un compte invente (VUZI, ESCA, CMTL).

    python -m scripts.measure_salaire_paye --fetch    # lit la SEC, fige le panel
    python -m scripts.measure_salaire_paye --panel    # analyse le panel gele (secondes)
    python -m scripts.measure_salaire_paye            # et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante ; le compte des
lignes non lues aussi. Meme repartition entre processus qu'en D203-15.
Protocole : docs/phase0/salaire-paye-et-jetons.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

from scripts import measure_actions_partielles as partial
from scripts import measure_exercices_non_lus as unread
from scripts import measure_exercices_omis as omis
from scripts import measure_lignes_glissees as shifted
from scripts import measure_total_au_dessus as above
from scripts.measure_actions_administrateurs import ROOT

RAWS = (ROOT / "salaire-paye-brut.json", ROOT / "salaire-paye-brut-2.json")
OUT = ROOT / "salaire-paye.json"
BEFORE = "31bb5bcf"
# titre : lignes servies, puis des totaux publies (exercice, total) qui doivent l'etre
CONTROL = {"VUZI": (7, ((2025, 1449855), (2024, 732732))), "ESCA": (7, ((2025, 550573), (2024, 1665978))),
           "CMTL": (8, ())}  # inchangees : le gel ne garde que les lignes qui changent
OPEN = (*CONTROL, "BB", "SMR", "HCAT", "PED", "TXMD", "NEE", "NUTX", "ALNT", "VAC", "OFIX", "KO", "EOG", "CRWD")
QUERIES = ("Salary Paid Bonus", "Director Fees Salary Bonus")
YEARS = ("2025-01-01", "2026-12-18")
AGAIN = ("Salary Paid Bonus", "Principal Position Year Salary Paid", "Salary Paid")


def panels() -> dict[str, list[str]]:
    """`cible` : ni tableau gele, ni circulaire relue par un lot de paie passe. `relu` : deja lus ou non."""
    if RAWS[0].exists():
        partial.QUERIES = AGAIN
        return {"relu": partial._targets({*OPEN}, YEARS)[:24]}
    read = {s for path in ROOT.glob("*brut*.json")
            for rows in json.loads(path.read_text(encoding="utf-8")).get("panels", {}).values() for s in rows}
    frozen = {s for path in ROOT.glob("*.json")
              for s, tables in omis.base.cases._grids(path).items() if "executives" in tables}
    partial.QUERIES = QUERIES
    return {"vu": list(OPEN), "cible": partial._targets(frozen | read | {*OPEN}, YEARS)}


def _fetch_part(titles: dict[str, list[str]]) -> dict:
    sys.stdout.reconfigure(encoding="utf-8")
    unread.BEFORE = BEFORE
    before = omis.base._governance_before  # le compte d'avant, sur la meme page
    count = unread._unread

    def both(rows, extractor, tree):
        result = count(rows, extractor, tree)
        omis.base.BEFORE = BEFORE
        return result | {"before": before().unread_pay_rows(rows, extractor, tree)}

    unread._unread = both
    return unread.fetch(titles)


def fetch(titles: dict[str, list[str]]) -> dict:
    with ProcessPoolExecutor(above.READERS) as pool:
        parts = list(pool.map(_fetch_part, [
            {panel: symbols[i::above.READERS] for panel, symbols in titles.items()}
            for i in range(above.READERS)]))
    read = {panel: {s: row for part in parts for s, row in part["panels"][panel].items()} for panel in titles}
    return {"read_at": max(part["read_at"] for part in parts),
            "panels": {panel: {s: read[panel][s] for s in symbols} for panel, symbols in titles.items()}}


def _replay_part(job: tuple[bool, list]) -> dict:
    above.BEFORE = BEFORE
    return above._replay_part(job)


def replay() -> tuple[dict, dict]:
    above_part, above._replay_part = above._replay_part, _replay_part
    try:
        return above.replay()
    finally:
        above._replay_part = above_part


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--panel", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        target = next((p for p in RAWS if not p.exists()), None)
        if target is None:  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(panels())
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        target.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    panels_ = {panel: rows for path in RAWS if path.exists()
               for panel, rows in json.loads(path.read_text(encoding="utf-8"))["panels"].items()}
    above.CONTROL = CONTROL
    result: dict = {
        panel: omis.base.analyse(rows) | {
            "C4_changed_amounts": shifted.changed_amounts(rows), "unread": unread._counts(rows),
            "C5_slowest": max(([r[t]["seconds"], s, t] for s, r in rows.items() if "_error" not in r
                               and "no_proxy" not in r for t in ("executives", "directors")), default=None),
            "C6_counts": {s: [u["before"], u["count"]] for s, r in rows.items()
                          if (u := r.get("unread")) and u["before"] != u["count"]}}
        if rows else {"titles": 0}
        for panel, rows in panels_.items()}
    result["C0_control"] = above._checked(panels_["vu"])
    if not args.panel:
        result["C1_gel"], result["C2_gel_directors"] = replay()
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":"))[:6000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""D203-15 : un total publie trop haut, des « RSUs » non reconnues (HCAT, SMR).

    python -m scripts.measure_total_au_dessus --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_total_au_dessus           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D203-5 et D203-9. Panels et grilles gelees sont repartis entre processus : la
chaine garde son etat dans le module d'edgartools, deux fils s'y melangeraient.
Protocole : docs/phase0/total-au-dessus-des-cases.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

from scripts import measure_actions_en_prime as bonus
from scripts import measure_actions_partielles as partial
from scripts import measure_cibles_avant_paie as targets
from scripts import measure_entete_au_dessus_du_nom as above
from scripts import measure_entete_onze_lignes as tall
from scripts import measure_exercices_non_lus as unread
from scripts import measure_exercices_omis as omis
from scripts import measure_intitules_explicites as explicit
from scripts import measure_lignes_comptees as counted
from scripts import measure_lignes_glissees as shifted
from scripts import measure_prenom_colle as glued
from scripts import measure_sous_titres_communs as subtitles
from scripts import measure_tableau_sans_nom as unnamed
from scripts.measure_actions_administrateurs import ROOT

RAWS = (ROOT / "total-au-dessus-brut.json", ROOT / "total-au-dessus-brut-2.json")
OUT = ROOT / "total-au-dessus.json"
BEFORE = "e1a033bb"
# titre : lignes servies, puis des totaux publies (exercice, total) qui doivent l'etre
CONTROL = {"SMR": (24, ((2025, 4084073), (2022, 1599417))), "HCAT": (14, ((2025, 3991159), (2023, 823615)))}
OPEN = (*CONTROL, "BB", "VUZI", "PED", "ESCA", "TXMD", "CMTL", "THRY", "NUTX", "ALNT",
        "FTK", "TRON", "VAC", "OFIX", "LHX", "KO", "EOG", "CRWD", "TMDX", "PODD")
QUERIES = (("Salary RSUs Option Awards", "RSUs Non-Equity Incentive"), ("Bonus RSUs", "Principal Position Year Salary"))
YEARS = (("2026-01-01", "2026-12-18"), ("2025-01-01", "2026-12-18"))
MAX_NEW = 60
READERS, REPLAYERS = 3, 6  # trois lecteurs : sous la limite de la SEC, chacun ayant la sienne


def panels() -> dict[str, list[str]]:
    """`neuf` et `cible` : ni tableau gele, ni circulaire relue par un lot de paie passe."""
    raws = (omis.RAW, unread.RAW, unread.named.RAW, unread.low.RAW, unread.low.RAW_2, *counted.RAWS,
            *bonus.RAWS, *partial.RAWS, *subtitles.RAWS, *tall.RAWS, *unnamed.RAWS, *targets.RAWS,
            *above.RAWS, *glued.RAWS, *RAWS)
    read = {s for p in raws if p.exists()
            for rows in json.loads(p.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    frozen = {s for path in ROOT.glob("*.json")
              for s, tables in omis.base.cases._grids(path).items() if "executives" in tables}
    neuf = omis.panels(OPEN, read)["neuf"][:MAX_NEW]
    done = sum(p.exists() for p in RAWS)
    partial.QUERIES = QUERIES[done]
    suffix = f"_{done + 1}" if done else ""
    return {f"vu{suffix}": list(OPEN), f"neuf{suffix}": neuf,
            f"cible{suffix}": partial._targets(frozen | read | {*OPEN, *neuf}, YEARS[done])}


def _fetch_part(titles: dict[str, list[str]]) -> dict:
    sys.stdout.reconfigure(encoding="utf-8")
    unread.BEFORE = BEFORE
    return unread.fetch(titles)


def fetch(titles: dict[str, list[str]]) -> dict:
    with ProcessPoolExecutor(READERS) as pool:
        parts = list(pool.map(_fetch_part, [
            {panel: symbols[i::READERS] for panel, symbols in titles.items()} for i in range(READERS)]))
    read = {panel: {s: row for part in parts for s, row in part["panels"][panel].items()} for panel in titles}
    return {"read_at": max(part["read_at"] for part in parts),
            "panels": {panel: {s: read[panel][s] for s in symbols} for panel, symbols in titles.items()}}


def _replay_part(job: tuple[bool, list]) -> dict:
    directors, grids = job
    bonus.BEFORE = explicit.BEFORE = BEFORE
    omis.base.cases._seen = lambda: grids
    return explicit.replay_directors() if directors else bonus.replay()


def replay() -> tuple[dict, dict]:
    """Les grilles gelees, rejouees comme en D203-7 et D208-3, une part par processus."""
    seen = omis.base.cases._seen()
    jobs = [(d, [g for g in seen if (g[1] == "directors") is d][i::REPLAYERS * 2])
            for d in (False, True) for i in range(REPLAYERS * 2)]
    with ProcessPoolExecutor(REPLAYERS) as pool:
        parts = list(pool.map(_replay_part, jobs))

    def merged(found: list[dict]) -> dict:
        total = found[0]
        for part in found[1:]:
            for key, value in part.items():
                total[key] = total[key] | value if isinstance(value, dict) else total[key] + value
        return total

    half = len(jobs) // 2
    return merged(parts[:half]), merged(parts[half:])


def _checked(rows: dict[str, dict]) -> dict:
    """C0 : le compte des lignes, les totaux publies, et aucune ligne non lue."""
    return {s: [r["executives"]["after"] == count and all(
                    any(row["year"] == year and row["total"] == total
                        for row in r["executives"].get("rows", ())) for year, total in totals),
                r["executives"]["after"], r.get("unread", {}).get("count")]
            for s, (count, totals) in CONTROL.items() for r in [rows[s]]}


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
        raw = fetch(panels())
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        target.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
        return 0
    # Le second gel nomme aussi `vu` ses temoins : `vu_2` ici, il n'ecrase pas le premier.
    panels_ = {"vu_2" if path == RAWS[1] and panel == "vu" else panel: rows for path in RAWS if path.exists()
               for panel, rows in json.loads(path.read_text(encoding="utf-8"))["panels"].items()}
    result: dict = {
        panel: omis.base.analyse(rows) | {
            "C4_changed_amounts": shifted.changed_amounts(rows), "unread": unread._counts(rows),
            # C5 : la lecture la plus lente du panel, dirigeants et administrateurs
            "C5_slowest": max(([r[t]["seconds"], s, t] for s, r in rows.items() if "_error" not in r
                               and "no_proxy" not in r for t in ("executives", "directors")),
                              default=None)}
        if rows else {"titles": 0}
        for panel, rows in panels_.items()}
    if panels_:
        result["C0_control"] = _checked(panels_["vu"])
    result["C1_gel"], result["C2_gel_directors"] = replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":"))[:6000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

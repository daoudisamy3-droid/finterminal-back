"""D203-17 : une colonne « Severance » vide le tableau de paie (IP).

    python -m scripts.measure_indemnite_depart --fetch    # lit la SEC, fige le panel
    python -m scripts.measure_indemnite_depart            # analyse le gel et rejoue les grilles concernees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante.
Protocole : docs/phase0/indemnite-de-depart.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

from scripts import measure_actions_en_prime as bonus
from scripts import measure_actions_partielles as partial
from scripts import measure_exercices_non_lus as unread
from scripts import measure_exercices_omis as omis
from scripts import measure_intitules_explicites as explicit
from scripts import measure_lignes_glissees as shifted
from scripts import measure_salaire_paye as paid
from scripts import measure_total_au_dessus as above
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "indemnite-depart-brut.json"
OUT = ROOT / "indemnite-depart.json"
BEFORE = "460a0925"
OPEN = ("IP", "ESCA", "VUZI", "EOG")
QUERIES = ("Severance All Other Compensation", "Severance Payments All Other Compensation",
           "All Other Compensation Severance")
YEARS = ("2025-01-01", "2026-12-18")


def panels() -> dict[str, list[str]]:
    partial.QUERIES = QUERIES
    return {"vu": list(OPEN), "cible": partial._targets({*OPEN}, YEARS)[:20]}


def _fetch_part(titles: dict[str, list[str]]) -> dict:
    paid.BEFORE = BEFORE
    return paid._fetch_part(titles)


def fetch(titles: dict[str, list[str]]) -> dict:
    with ProcessPoolExecutor(above.READERS) as pool:
        parts = list(pool.map(_fetch_part, [
            {panel: symbols[i::above.READERS] for panel, symbols in titles.items()}
            for i in range(above.READERS)]))
    read = {panel: {s: row for part in parts for s, row in part["panels"][panel].items()} for panel in titles}
    return {"read_at": max(part["read_at"] for part in parts),
            "panels": {panel: {s: read[panel][s] for s in symbols} for panel, symbols in titles.items()}}


def replay() -> dict:
    """C1 : les seules grilles gelees que la regle peut toucher, celles ou paraît « severance »."""
    grids = [g for g in omis.base.cases._seen()
             if g[1] == "executives" and any("severance" in c.lower() for row in g[2] for c in row)]
    omis.base.cases._seen = lambda: grids
    bonus.BEFORE = explicit.BEFORE = BEFORE
    return {"titles": sorted({g[0] for g in grids})} | bonus.replay()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(panels())
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4 for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    frozen = json.loads(RAW.read_text(encoding="utf-8"))["panels"]
    result: dict = {
        panel: omis.base.analyse(rows) | {
            "C4_changed_amounts": shifted.changed_amounts(rows), "unread": unread._counts(rows)}
        for panel, rows in frozen.items()}
    result["C1_gel"] = replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":"))[:6000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Lot 3-3a — le vocabulaire d'industrie que `/screener` sert VRAIMENT, et ce que la clause en retirerait.

    python -m scripts.measure_vocabulaire_screener

Relit deux gels pris par le MCP (la production n'est pas joignable depuis un
script) : les 69 industries relevees le 2026-10-25
(`docs/phase0/equipe-fonds-mesures.json`) et les 99 que `screener_options`
servait le 2026-12-28 (`docs/phase0/filtre-sectoriel-screener.json`), avec
les effectifs du perimetre US par defaut. Rend les libelles apparus et
disparus, et, par methodologie, combien de lignes une clause de portee
`whole` retirerait avec la table d'avant (les 69 seuls) et avec la table
d'aujourd'hui. Sortie 1 si un libelle servi n'est pas dans le vocabulaire du
module, ou si un libelle compte dans le gel n'y est pas. Aucun verdict.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.services import shariah_activities as sa

GEL_2026_10 = Path("docs/phase0/equipe-fonds-mesures.json")
GEL_2026_12 = Path("docs/phase0/filtre-sectoriel-screener.json")


def whole_rows(labels: set[str], methodology: str, counts: dict[str, int]) -> int:
    named = set(sa.labels_naming("financedatabase", methodology, "whole"))
    return sum(n for label, n in counts.items() if label in named and label in labels)


def main() -> int:
    old = set(json.loads(GEL_2026_10.read_text(encoding="utf-8"))["industry"]["universe_industries"])
    gel = json.loads(GEL_2026_12.read_text(encoding="utf-8"))
    served = set(gel["served_industries"])
    counts = gel["us_default_rows_by_industry"]
    sys.stdout.write(f"releve 2026-10-25 : {len(old)} ; servi 2026-12-28 : {len(served)}\n")
    sys.stdout.write(f"apparus : {len(served - old)} ; disparus : {len(old - served)} ; "
                     f"union : {len(old | served)}\n")
    sys.stdout.write(f"perimetre US par defaut : {gel['us_default_total']} lignes\n")
    for methodology in ("msci", "sp"):
        before = whole_rows(old, methodology, counts)
        now = whole_rows(old | served, methodology, counts)
        sys.stdout.write(f"  {methodology}: portee whole, lignes retirees avec les 69 seuls {before}, "
                         f"avec le vocabulaire servi {now}, manquees {now - before}\n")
    for label in sorted(counts):
        matches = sa.FINANCEDATABASE.get(label, ())
        scopes = sorted({f"{m}:{s}" for m, _k, s, _w in matches})
        sys.stdout.write(f"  {label:48s} {counts[label]:5d}  {' '.join(scopes) or '-'}\n")
    bad = sorted((served | set(counts)) - sa.FINANCEDATABASE_LABELS)
    if bad:
        sys.stdout.write(f"libelles servis hors du vocabulaire du module : {bad}\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

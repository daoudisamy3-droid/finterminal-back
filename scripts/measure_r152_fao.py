"""R152 : ce que porte le CSV de l'indice FAO des prix alimentaires, compté.

    python -m scripts.measure_r152_fao

Relit le fichier RÉEL figé dans `tests/fixtures/fao_food_prices/` (téléchargé
le 2027-01-01 depuis le lien de la page de l'indice) et compte, au lieu de
conclure sur le statut ou la taille (clause de R113) :

- C1 : six séries nommées, au moins 430 mois chacune, mêmes bornes ;
- C2 : aucune valeur hors des sept colonnes nommées n'est lue par le lecteur
  (les cellules sans en-tête sont comptées ici, à part) ;
- C3 : la réponse complète (six séries, tous les mois) tient sous le plafond
  MCP de 200 Ko au format SERVI (JSON compact, `separators=(",", ":")`).

Critères fixés avant la mesure. Sortie 0 si les trois tiennent, 1 sinon,
3 si le fichier figé est absent.
"""

from __future__ import annotations

import csv
import io
import json
import sys
from collections import Counter
from pathlib import Path

from app.services import fao_food_prices as fao

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "tests" / "fixtures" / "fao_food_prices" / "food_price_indices_data.csv"
PLAFOND_MCP = 200 * 1024


def measure() -> int:
    if not CSV.exists():
        sys.stdout.write("fichier fige absent\n")
        return 3
    raw = CSV.read_bytes()
    text = raw.decode("utf-8")
    rows = list(csv.reader(io.StringIO(text)))
    unnamed = Counter()
    for row in rows[4:]:
        for j, cell in enumerate(row[len(fao.HEADER):], start=len(fao.HEADER) + 1):
            if cell.strip():
                unnamed[j] += 1
    obs = fao.parse_csv(text)
    by: dict[str, list[fao.Observation]] = {}
    for o in obs:
        by.setdefault(o.series, []).append(o)
    bounds = {k: (v[0].month, v[-1].month, len(v)) for k, v in by.items()}
    named = sum(1 for row in rows[4:] for c in row[1:len(fao.HEADER)] if c.strip())
    served = {
        k: {"points": [[o.month, o.value] for o in v], "first_month": v[0].month,
            "last_month": v[-1].month, "observations": len(v)}
        for k, v in by.items()
    }
    size = len(json.dumps({"series": served}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    out = {
        "octets": len(raw),
        "lignes_csv": len(rows),
        "largeur": sorted(Counter(len(r) for r in rows).items()),
        "series": bounds,
        "observations": len(obs),
        "cellules_sans_entete": {f"colonne {j}": n for j, n in sorted(unnamed.items())},
        "C1_six_series_430_mois_memes_bornes": (
            list(by) == list(fao.SERIES)
            and all(n >= 430 for _, _, n in bounds.values())
            and len({(a, b) for a, b, _ in bounds.values()}) == 1
        ),
        "cellules_nommees_non_vides": named,
        # Lu = exactement les cellules nommées : aucune cellule sans en-tête n'entre.
        "C2_aucune_cellule_sans_entete_lue": len(obs) == named,
        "C3_reponse_complete_octets": size,
        "C3_sous_le_plafond": size < PLAFOND_MCP,
    }
    sys.stdout.write(json.dumps(out, ensure_ascii=True, indent=1) + "\n")
    ok = out["C1_six_series_430_mois_memes_bornes"] and out["C2_aucune_cellule_sans_entete_lue"] \
        and out["C3_sous_le_plafond"]
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(measure())

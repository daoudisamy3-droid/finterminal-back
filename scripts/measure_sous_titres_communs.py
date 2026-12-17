"""D203-9 : des sous-colonnes sous un intitule commun vident le tableau de paie (FANG, MC, ROL).

    python -m scripts.measure_sous_titres_communs --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_sous_titres_communs           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D203-5 et D203-8. `cible` vient de la recherche plein texte de la SEC.
Protocole : docs/phase0/sous-titres-communs.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import governance
from scripts import measure_actions_en_prime as bonus
from scripts import measure_actions_partielles as partial
from scripts import measure_exercices_non_lus as unread
from scripts import measure_exercices_omis as omis
from scripts import measure_lignes_comptees as counted
from scripts import measure_lignes_glissees as shifted
from scripts.measure_actions_administrateurs import ROOT

RAWS = (ROOT / "sous-titres-communs-brut.json", ROOT / "sous-titres-communs-brut-2.json")
OUT = ROOT / "sous-titres-communs.json"
BEFORE = "b410c163"
# titre : lignes servies, puis un montant publie (exercice, colonne, montant)
CONTROL = {
    "FANG": (16, 2025, "stock_awards", 16600783), "MC": (16, 2025, "stock_awards", 34505821),
    "ROL": (15, 2025, "stock_awards", 6128643), "WS": (14, 2026, "non_equity_incentive", 3005347),
    "CW": (13, 2025, "non_equity_incentive", 5139700), "VNOM": (15, 2025, "stock_awards", 1825600),
    "FOXF": (12, 2025, "stock_awards", 6687528),
}
OPEN = (*CONTROL, "ALNT", "OFIX", "VUZI", "PED", "SMR", "NUTX", "BB", "GS", "GEN", "FELE", "UEIC", "RGR",
        "LFUS", "PTRN", "UNF", "FCNCA", "CHCT", "EPD", "EOG", "CRWD", "TMDX")
QUERIES = ("Time Vested", "Annual Incentive Bonus", "Performance Share Units", "Restricted Stock Units")
MAX_NEW = 60


def panels() -> dict[str, list[str]]:
    """`neuf` et `cible` : ni tableau gele, ni circulaire relue par un lot de paie passe."""
    raws = (omis.RAW, unread.RAW, unread.named.RAW, unread.low.RAW, unread.low.RAW_2, *counted.RAWS,
            *bonus.RAWS, *partial.RAWS, *RAWS)
    read = {s for p in raws if p.exists()
            for rows in json.loads(p.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    frozen = {s for path in ROOT.glob("*.json")
              for s, tables in omis.base.cases._grids(path).items() if "executives" in tables}
    done = sum(p.exists() for p in RAWS)
    neuf = omis.panels(OPEN, read)["neuf"][:MAX_NEW]
    partial.QUERIES = QUERIES
    return {"vu": list(OPEN), f"neuf_{done + 1}": neuf,
            f"cible_{done + 1}": partial._targets(frozen | read | {*OPEN, *neuf}, partial.YEARS[done])}


def fetch(titles: dict[str, list[str]]) -> dict:
    """Comme D203-5, avec les tableaux dont des sous-colonnes ont ete reunies."""
    count = unread._unread

    def with_groups(rows: list[dict], extractor, tree) -> dict:
        grouped = any(governance._with_grouped_columns(
            grid, extractor._classify_sct_column, extractor._parse_comp_dollar)
            for grid in governance._titled_grids(extractor, tree, False, loose=True))
        return count(rows, extractor, tree) | {"grouped": grouped}

    unread.BEFORE, unread._unread = BEFORE, with_groups
    try:
        return unread.fetch(titles)
    finally:
        unread._unread = count


def _checked(rows: dict[str, dict]) -> dict:
    """C0 : le compte des lignes, et le montant publie parmi ceux de son exercice."""
    return {s: [r["executives"]["after"] == count and any(
                    row["year"] == year and row[column] == amount
                    for row in r["executives"].get("rows", ())), r["executives"]["after"]]
            for s, (count, year, column, amount) in CONTROL.items() for r in [rows[s]]}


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
    # `vu` y est relu avec la regle finale
    panels_ = {panel: rows for path in RAWS if path.exists()
               for panel, rows in json.loads(path.read_text(encoding="utf-8"))["panels"].items()}
    result: dict = {
        panel: omis.base.analyse(rows) | {
            "C1_changed_amounts": shifted.changed_amounts(rows), "unread": unread._counts(rows),
            # C4 : [lignes avant, lignes apres, non lues]
            "C4_grouped": {s: [r["executives"]["before"], r["executives"]["after"], r["unread"]["count"]]
                           for s, r in rows.items() if r.get("unread", {}).get("grouped")}}
        for panel, rows in panels_.items()}
    result["C0_control"] = _checked(panels_["vu"])
    bonus.BEFORE = BEFORE
    result["gel"] = bonus.replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

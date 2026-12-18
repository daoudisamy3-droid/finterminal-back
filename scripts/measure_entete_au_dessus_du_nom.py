"""D203-13 : l'en-tete au-dessus de « Name / Year », et la colonne « Stock » (NUTX).

    python -m scripts.measure_entete_au_dessus_du_nom --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_entete_au_dessus_du_nom           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D203-5 et D203-9. `cible` vient de la recherche plein texte de la SEC.
Protocole : docs/phase0/entete-au-dessus-du-nom.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_actions_en_prime as bonus
from scripts import measure_actions_partielles as partial
from scripts import measure_cibles_avant_paie as targets
from scripts import measure_entete_onze_lignes as tall
from scripts import measure_exercices_non_lus as unread
from scripts import measure_exercices_omis as omis
from scripts import measure_intitules_explicites as explicit
from scripts import measure_lignes_comptees as counted
from scripts import measure_lignes_glissees as shifted
from scripts import measure_sous_titres_communs as subtitles
from scripts import measure_tableau_sans_nom as unnamed
from scripts.measure_actions_administrateurs import ROOT

RAWS = (ROOT / "entete-au-dessus-du-nom-brut.json", ROOT / "entete-au-dessus-du-nom-brut-2.json")
OUT = ROOT / "entete-au-dessus-du-nom.json"
BEFORE = "7d09a78c"
# titre : lignes servies, puis des totaux publies (exercice, total) qui doivent l'etre
CONTROL = {"NUTX": (16, ((2025, 2197420), (2023, 1020395)))}
OPEN = (*CONTROL, "BB", "ALNT", "VUZI", "PED", "SMR", "HCAT", "FTK", "CMTL", "ESCA", "TRON",
        "TXMD", "VAC", "OFIX", "LHX", "ANDE", "KO", "EOG", "CRWD", "TMDX", "PODD")
# Une colonne d'actions a l'intitule nu, juste apres le salaire. Le second panel, s'il faut le
# lire, elargit aux circulaires de 2025 sans retoucher la regle.
QUERIES = (("Salary Stock",), ("Salary Stock", "Stock Bonus"))
MAX_NEW = 60


def panels() -> dict[str, list[str]]:
    """`neuf` et `cible` : ni tableau gele, ni circulaire relue par un lot de paie passe."""
    raws = (omis.RAW, unread.RAW, unread.named.RAW, unread.low.RAW, unread.low.RAW_2, *counted.RAWS,
            *bonus.RAWS, *partial.RAWS, *subtitles.RAWS, *tall.RAWS, *unnamed.RAWS, *targets.RAWS,
            *RAWS)
    read = {s for p in raws if p.exists()
            for rows in json.loads(p.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    frozen = {s for path in ROOT.glob("*.json")
              for s, tables in omis.base.cases._grids(path).items() if "executives" in tables}
    neuf = omis.panels(OPEN, read)["neuf"][:MAX_NEW]
    done = sum(p.exists() for p in RAWS)
    partial.QUERIES = QUERIES[done]
    suffix = f"_{done + 1}" if done else ""
    return {"vu": list(OPEN), f"neuf{suffix}": neuf,
            f"cible{suffix}": partial._targets(frozen | read | {*OPEN, *neuf}, partial.YEARS[done])}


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
        unread.BEFORE = BEFORE
        raw = unread.fetch(panels())
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        target.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
        return 0
    panels_ = {panel: rows for path in RAWS if path.exists()
               for panel, rows in json.loads(path.read_text(encoding="utf-8"))["panels"].items()}
    result: dict = {
        panel: omis.base.analyse(rows) | {
            "C4_changed_amounts": shifted.changed_amounts(rows), "unread": unread._counts(rows),
            # C5 : la lecture la plus lente du panel, dirigeants et administrateurs
            "C5_slowest": max(([r[t]["seconds"], s, t] for s, r in rows.items() if "_error" not in r
                               and "no_proxy" not in r for t in ("executives", "directors")),
                              default=None)}
        for panel, rows in panels_.items()}
    result["C0_control"] = _checked(panels_["vu"])
    bonus.BEFORE = explicit.BEFORE = BEFORE
    result["C1_gel"] = bonus.replay()
    result["C2_gel_directors"] = explicit.replay_directors()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":"))[:4000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

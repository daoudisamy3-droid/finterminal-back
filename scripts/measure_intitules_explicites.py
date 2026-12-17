"""D208-3 : une colonne de paie laissee vide alors que son intitule est explicite (EPD, LMND).

    python -m scripts.measure_intitules_explicites --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_intitules_explicites           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D203-5, D203-7 et D203-8. `cible` vient de la recherche plein texte de la SEC.
Protocole : docs/phase0/intitules-explicites.md.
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
from scripts import measure_sous_titres_communs as groups
from scripts.measure_actions_administrateurs import ROOT

RAWS = (ROOT / "intitules-explicites-brut.json", ROOT / "intitules-explicites-brut-2.json")
OUT = ROOT / "intitules-explicites.json"
BEFORE = "a0c62d5f"
# titre : lignes servies, puis un montant publie (exercice, colonne, montant)
CONTROL = {
    "EPD": (14, 2021, "salary", 987500), "LMND": (18, 2025, "option_awards", 5398705),
    "KRP": (9, 2021, "stock_awards", 2186663), "ORMP": (6, 2025, "stock_awards", 3709269),
    "CSR": (6, 2025, "non_equity_incentive", 1096319), "LCNB": (13, 2025, "pension_change", 190241),
    "NRXS": (8, 2025, "other_compensation", 21536), "ORN": (10, 2025, "bonus", 50000),
    "ALG": (14, 2025, "bonus", 200000),
}
OPEN = (*CONTROL, "ASTC", "TOMZ", "POCI", "EPSN", "PRK", "KLC", "IMUX", "OIS", "QURE", "CPTP", "GRML", "FEMY",
        "ALLO", "WOR", "AIRT", "ORI", "UNF", "FANG", "ROL", "EOG", "CRWD", "TMDX")
QUERIES = ("Cash Salary", "RSUs and PSUs", "Option/Warrant Awards",
           "Non-Qualified Deferred Compensation Earnings")
MAX_NEW = 60


def panels() -> dict[str, list[str]]:
    """`neuf` et `cible` : ni tableau gele, ni circulaire relue par un lot de paie passe."""
    raws = (omis.RAW, unread.RAW, unread.named.RAW, unread.low.RAW, unread.low.RAW_2, *counted.RAWS,
            *bonus.RAWS, *partial.RAWS, *groups.RAWS, *RAWS)
    read = {s for p in raws if p.exists()
            for rows in json.loads(p.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    frozen = {s for path in ROOT.glob("*.json")
              for s, tables in omis.base.cases._grids(path).items() if "executives" in tables}
    done = sum(p.exists() for p in RAWS)
    neuf = omis.panels(OPEN, read)["neuf"][:MAX_NEW]
    partial.QUERIES = QUERIES
    return {"vu": list(OPEN), f"neuf_{done + 1}": neuf,
            f"cible_{done + 1}": partial._targets(frozen | read | {*OPEN, *neuf}, partial.YEARS[done])}


def _checked(rows: dict[str, dict]) -> dict:
    """C0 : le compte des lignes, et le montant publie parmi ceux de son exercice."""
    return {s: [r["executives"]["after"] == count and any(
                    row["year"] == year and row[column] == amount
                    for row in r["executives"].get("rows", ())), r["executives"]["after"]]
            for s, (count, year, column, amount) in CONTROL.items() for r in [rows[s]]}


def replay_directors() -> dict:
    """R4 : les administrateurs des grilles gelees, seules leurs attributions peuvent changer."""
    omis.base.BEFORE = BEFORE
    rules = omis.base._governance_before(), governance
    chains = [omis.base._extractor(r) for r in rules]
    changed: dict = {}
    grids = [(s, g) for s, t, g in omis.base.cases._seen() if t == "directors"]
    for symbol, grid in grids:
        tree = omis._page(grid)
        tree.find(".//p").text = "Director Compensation"
        old, new = (r.add_unsettled_awards(
            r.build_director_rows(omis.base._rows(c.extract_director_compensation(tree)))[0],
            c, tree, True)[0] for r, c in zip(rules, chains))
        if old != new:
            changed[symbol] = {"rows": [len(old), len(new)], "others_kept": [
                {k: v for k, v in r.items() if k != "equity_awards"} for r in old] == [
                {k: v for k, v in r.items() if k != "equity_awards"} for r in new],
                "equity_awards": [[r["name"], r["equity_awards"], r["total"]] for r in new]}
    return {"grids": len(grids), "changed": changed}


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
    result["C0_control"] = _checked(panels_["vu"])
    bonus.BEFORE = BEFORE
    result["gel"] = bonus.replay()
    result["gel_directors"] = replay_directors()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""R163 (P22-13) : FAOSTAT elargi — orge, coton, huiles de soja et de colza, elevage.

    python -m scripts.measure_r163_faostat_elargi            # mesure, sans reseau
    python -m scripts.measure_r163_faostat_elargi --freeze   # ecrit docs/phase0/r163-faostat-elargi{,-panel}.json

Meme archive que R153/R154 (`mesures/faostat/…Normalized.zip`, telechargee par
`python -m scripts.measure_p22_faostat --fetch`) : aucune source neuve.

LES SEPT BADGES (R157, graphique 5 « production par pays », cases « non
mesure ») : orge, coton, huile de soja, huile de colza, boeuf, porc, volaille.

LA REGLE DE RESOLUTION (fixee avant la lecture, jamais ajustee apres) : pour
chaque badge, une liste ORDONNEE de noms FAOSTAT ; le premier present dans
l'archive sous l'element `Production`, en tonnes, est retenu. Le produit
ECHANGE passe avant la culture brute (le badge « huile de soja » suit le prix de
l'huile, pas de la graine ; le coton cote a New York est la fibre egrenee), et
une culture brute deja servie n'est JAMAIS un repli (l'huile de soja ne se
replie pas sur `Soya beans`, deja servie par `soja` : ce serait deux badges
pour une serie). Un badge sans nom present est une ligne nommee, jamais un
substitut. Volaille : le poulet seul, un produit et non un agregat d'elements
(`Meat, Poultry` est releve a titre d'information, sa part aussi).

LE PANEL de chaque produit retenu : exactement celui de R154 (dix premiers pays
de la DERNIERE annee du fichier, valeur non vide, code < 5000, composite 351
ecarte, plus `World`, toutes les annees), pour que la route serve les quinze
produits sous une seule regle.

CRITERES (fixes avant la mesure) :

- C1 : chaque badge se resout sur un nom de sa liste, element Production, en
  tonnes (compte x/7, les absents nommes) ;
- C2 : chaque produit retenu a dix pays dans sa derniere annee et `World`
  present ; la premiere annee de `World` est relevee (la profondeur) ;
- C3 : chaque produit seul, au format SERVI par la route (`_crop_block` de
  `app/routes/faostat_production.py`, enveloppe comprise, JSON compact), tient
  sous 200 Ko ;
- C4 : la reponse par defaut de la route (les quinze produits, enveloppe
  comprise) tient sous 200 Ko. SI C4 ECHOUE, la consequence est fixee d'avance :
  la route n'a jamais servi une ligne en production (table vide, D312) et aucun
  ecran ne la lit (F203 bloquee), donc sans `crop` elle rend un refus nomme
  (422, les cles connues et le poids mesure) plutot qu'une reponse que le
  relais MCP ne porterait pas ; jamais une troncature silencieuse ;
- C5 : aucune zone d'un panel n'est un composite (351) et les dix pays sont
  dix codes distincts.

Sortie 0 si C1, C2, C3 et C5 tiennent (C4 decide du defaut, il ne fait pas
echouer), 1 sinon, 3 si l'archive est absente.

CORRECTION DE LA REGLE, faite APRES la premiere mesure et ecrite ici : la
regle de R154 classe sur la derniere annee DU FICHIER (2025). Les trois
produits transformes (fibre de coton egrenee, huile de soja, huile de colza)
s'arretent en 2024 : aucun pays n'a de valeur 2025, donc zero pays classe (C2
faux), et `parse_archive` aurait leve `FaostatFormatError` sur tout le panel, le
job entier en echec. Le classement se fait desormais sur la derniere annee DU
PRODUIT (la plus recente ou il a une valeur non vide, toutes zones), ce que la
route faisait deja (`_crop_block` : `max(r.year for r in rows)`). Pour les huit
cultures de R154, cette annee est 2025 : leur panel ne change pas (compare au
gel de R153 par `tests/test_faostat_production.py`). La premiere sortie, avec
la regle litterale, est gardee hors depot.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import time
import zipfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
ZIP = ROOT / "mesures" / "faostat" / "Production_Crops_Livestock_E_All_Data_Normalized.zip"
FREEZE = ROOT / "docs" / "phase0" / "r163-faostat-elargi.json"
PANEL_FREEZE = ROOT / "docs" / "phase0" / "r163-faostat-elargi-panel.json"
PLAFOND_MCP = 200 * 1024
TOP = 10
WORLD_CODE = 5000
AGREGATS_A_PARTIR_DE = 5000
COMPOSITES = {351}

#: Les huit de R154, tels que servis (noms acceptes), pour mesurer le defaut.
ANCIENS = {
    "riz": ("Rice", "Rice, paddy"),
    "ble": ("Wheat",),
    "mais": ("Maize (corn)",),
    "soja": ("Soya beans",),
    "cafe": ("Coffee, green",),
    "cacao": ("Cocoa beans",),
    "sucre": ("Sugar cane",),
    "huile_de_palme": ("Oil palm fruit",),
}

#: Les sept badges, liste ORDONNEE de noms candidats (ecrite avant la lecture).
NOUVEAUX = {
    "orge": ("Barley",),
    "coton": ("Cotton lint, ginned", "Cotton lint", "Seed cotton, unginned", "Seed cotton"),
    "huile_de_soja": ("Soya bean oil", "Soybean oil", "Oil, soybean"),
    "huile_de_colza": ("Rapeseed or canola oil, crude", "Rapeseed oil", "Oil, rapeseed",
                       "Rape or colza seed", "Rapeseed"),
    "boeuf": ("Meat of cattle with the bone, fresh or chilled", "Meat, cattle"),
    "porc": ("Meat of pig with the bone, fresh or chilled", "Meat, pig"),
    "volaille": ("Meat of chickens, fresh or chilled", "Meat, chicken"),
}
INFORMATION = ("Meat, Poultry",)

#: Mots pour relever les noms voisins presents dans l'archive (information seulement).
MOTS = ("barley", "cotton", "soy", "rape", "colza", "canola", "cattle", "bovine",
        "pig", "pork", "chicken", "poultry")


def _candidats() -> dict[str, tuple[str, ...]]:
    return {**ANCIENS, **NOUVEAUX}


def read(path: Path = ZIP) -> dict:
    """Une lecture en flux : les noms voisins et leurs elements, et les series des candidats."""
    t0 = time.perf_counter()
    tous = {n for noms in _candidats().values() for n in noms} | set(INFORMATION)
    elements_par_nom: dict[str, dict[str, set[str]]] = {}
    series: dict[str, dict[int, dict[int, tuple[float, str]]]] = {}
    zones: dict[int, str] = {}
    vides: dict[str, int] = {}
    annees: set[int] = set()
    lignes = 0
    with zipfile.ZipFile(path) as z:
        membre = next(n for n in z.namelist() if n.endswith("(Normalized).csv"))
        with z.open(membre) as brut:
            for ligne in csv.DictReader(io.TextIOWrapper(brut, encoding="utf-8-sig", newline="")):
                lignes += 1
                an = int(ligne["Year"])
                annees.add(an)
                nom = ligne["Item"]
                if any(m in nom.lower() for m in MOTS) or nom in tous:
                    elements_par_nom.setdefault(nom, {}).setdefault(ligne["Element"], set()).add(ligne["Unit"])
                if nom not in tous or ligne["Element"] != "Production":
                    continue
                code = int(ligne["Area Code"])
                zones[code] = ligne["Area"]
                v = ligne["Value"].strip()
                if not v:
                    vides[nom] = vides.get(nom, 0) + 1
                    continue
                series.setdefault(nom, {}).setdefault(code, {})[an] = (float(v), ligne["Flag"].strip())
    return {"lignes": lignes, "secondes": round(time.perf_counter() - t0, 1), "annees": sorted(annees),
            "elements_par_nom": elements_par_nom, "series": series, "zones": zones, "vides": vides}


def resoudre(lu: dict) -> dict[str, str | None]:
    """Badge -> premier nom de sa liste present sous Production en tonnes, ou None."""
    sortie: dict[str, str | None] = {}
    for cle, noms in _candidats().items():
        sortie[cle] = next(
            (n for n in noms if lu["elements_par_nom"].get(n, {}).get("Production") == {"t"}
             and n in lu["series"]), None)
    return sortie


def derniere_annee(lu: dict, nom: str) -> int:
    """La derniere annee du PRODUIT : la plus recente ou il a une valeur, toutes zones."""
    return max(an for pts in lu["series"][nom].values() for an in pts)


def lignes_panel(lu: dict, cle: str, nom: str) -> list[SimpleNamespace]:
    """La regle de R154, sur la derniere annee du produit : dix pays, plus le monde."""
    derniere = derniere_annee(lu, nom)
    s = lu["series"][nom]
    pays = sorted((c for c, pts in s.items()
                   if c < AGREGATS_A_PARTIR_DE and c not in COMPOSITES and derniere in pts),
                  key=lambda c: -s[c][derniere][0])[:TOP]
    codes = [*pays, *([WORLD_CODE] if WORLD_CODE in s else [])]
    return [SimpleNamespace(crop=cle, area_code=c, area=lu["zones"][c], year=an, tonnes=v, flag=f)
            for c in codes for an, (v, f) in sorted(s[c].items())]


def servi(blocs: dict[str, dict]) -> dict:
    """L'enveloppe de la route, champs d'en-tete compris, aux valeurs de l'archive du 2026-12-31."""
    from app.routes import faostat_production as route
    from app.services import faostat_production as fs
    return {
        "source": fs.SOURCE,
        "data": {
            "served_from": "database", "attribution": fs.ATTRIBUTION, "source_url": fs.URL,
            "dataset": fs.DATASET, "element": fs.ELEMENT, "unit": "tonnes", "frequency": "annual",
            "source_last_modified": "Thu, 31 Dec 2026 10:26:17 GMT", "loaded_on": "2027-01-02",
            "archive_rows": 4288090, "first_year": 1961, "last_year": 2025,
            "checked_on": "2027-01-02", "checked_age_days": 0, "stale_after_days": 3, "stale": False,
            "panel_rule": route.PANEL_RULE,
            "flags": {"A": "Official figure", "E": "Estimated value", "I": "Imputed value",
                      "M": "Missing value (data cannot exist, not applicable)", "X": "Figure from external organization"},
            "points_format": ["year", "tonnes", "flag"],
            "crops": blocs,
        },
    }


def compact(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def measure() -> int:
    if not ZIP.exists():
        sys.stdout.write("archive absente : lancer python -m scripts.measure_p22_faostat --fetch\n")
        return 3
    from app.routes import faostat_production as route

    lu = read()
    noms = resoudre(lu)
    blocs: dict[str, dict] = {}
    par_produit: dict[str, dict] = {}
    panel_nouveaux: dict[str, dict[str, list]] = {}
    for cle, nom in noms.items():
        if nom is None:
            continue
        rows = lignes_panel(lu, cle, nom)
        monde = lu["series"][nom].get(WORLD_CODE, {})
        codes = list(dict.fromkeys(r.area_code for r in rows))
        pays = [c for c in codes if c != WORLD_CODE]
        # `_crop_block` lit le libelle dans `fs.PANEL[cle][1]` : une cle neuve n'y est
        # pas encore, on l'y pose le temps du calcul (le nom FAOSTAT, plus long qu'un
        # libelle francais : le poids mesure est un majorant).
        neuve = cle not in route.fs.PANEL
        if neuve:
            route.fs.PANEL[cle] = ((nom,), nom)
        try:
            bloc = route._crop_block(cle, rows, None)
        finally:
            if neuve:
                del route.fs.PANEL[cle]
        blocs[cle] = bloc
        derniere = derniere_annee(lu, nom)
        drapeaux_derniere: dict[str, int] = {}
        for c in pays:
            f = lu["series"][nom][c][derniere][1]
            drapeaux_derniere[f] = drapeaux_derniere.get(f, 0) + 1
        par_produit[cle] = {
            "nom_faostat": nom,
            "nouveau": cle in NOUVEAUX,
            "derniere_annee_du_produit": derniere,
            "pays": len(pays), "pays_distincts": len(set(pays)),
            "composite_present": any(c in COMPOSITES for c in codes),
            "monde_present": WORLD_CODE in codes,
            "monde_premiere_annee": min(monde) if monde else None,
            "monde_derniere_annee": max(monde) if monde else None,
            "points": len(rows), "valeurs_vides_dans_l_archive": lu["vides"].get(nom, 0),
            "drapeaux_du_classement_derniere_annee": drapeaux_derniere,
            "classement": [[lu["zones"][c], round(lu["series"][nom][c][derniere][0]),
                            lu["series"][nom][c][derniere][1]] for c in pays],
            "monde_derniere_valeur": round(monde[derniere][0]) if derniere in monde else None,
            "octets_servis_seul": compact(servi({cle: bloc})),
        }
        if cle in NOUVEAUX:
            panel_nouveaux[cle] = {}
            for r in rows:
                panel_nouveaux[cle].setdefault(r.area, []).append([r.year, round(r.tonnes, 1), r.flag])
    octets_defaut = compact(servi(blocs))
    octets_anciens = compact(servi({k: v for k, v in blocs.items() if k in ANCIENS}))
    nouveaux = {k: v for k, v in par_produit.items() if v["nouveau"]}
    c1 = all(noms[k] is not None for k in NOUVEAUX)
    c2 = all(v["pays"] == TOP and v["monde_present"] for v in nouveaux.values())
    c3 = all(v["octets_servis_seul"] <= PLAFOND_MCP for v in par_produit.values())
    c4 = octets_defaut <= PLAFOND_MCP
    c5 = all(not v["composite_present"] and v["pays_distincts"] == v["pays"] for v in nouveaux.values())
    poultry = lu["series"].get("Meat, Poultry", {}).get(WORLD_CODE, {})
    poulet = lu["series"].get(noms["volaille"] or "", {}).get(WORLD_CODE, {})
    derniere = lu["annees"][-1]
    sortie = {
        "mesure_le": date.today().isoformat(),
        "lignes_lues": lu["lignes"], "secondes_lecture_flux": lu["secondes"],
        "annees": [lu["annees"][0], derniere, len(lu["annees"])],
        "points_du_panel_quinze": sum(v["points"] for v in par_produit.values()),
        "badges_resolus": {k: noms[k] for k in NOUVEAUX},
        "badges_absents": [k for k in NOUVEAUX if noms[k] is None],
        "noms_voisins_releves": {n: {e: sorted(u) for e, u in els.items()}
                                 for n, els in sorted(lu["elements_par_nom"].items())},
        "volaille_part_du_poulet_monde_derniere_annee": (
            round(poulet[derniere][0] / poultry[derniere][0], 4)
            if derniere in poulet and derniere in poultry else None),
        "produits": par_produit,
        "octets_servis_defaut_quinze": octets_defaut,
        "octets_servis_defaut_huit_d_avant": octets_anciens,
        "plafond_mcp": PLAFOND_MCP,
        "C1_sept_badges_resolus": c1, "C2_dix_pays_et_monde": c2,
        "C3_chaque_produit_sous_200_ko": c3, "C4_defaut_quinze_sous_200_ko": c4,
        "C5_sans_composite_dix_pays_distincts": c5,
        "consequence_C4": ("defaut inchange : toutes" if c4
                           else "sans crop : refus 422 nomme (cles et poids), fixe d'avance"),
    }
    sys.stdout.write(json.dumps(sortie, ensure_ascii=True, indent=1) + "\n")
    if "--freeze" in sys.argv:
        # La mesure lisible, puis le panel des sept (compact) que les tests de R154 rejouent.
        FREEZE.write_text(json.dumps(sortie, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        PANEL_FREEZE.write_text(json.dumps(panel_nouveaux, ensure_ascii=False, separators=(",", ":")) + "\n",
                                encoding="utf-8")
    return 0 if (c1 and c2 and c3 and c5) else 1


if __name__ == "__main__":
    raise SystemExit(measure())

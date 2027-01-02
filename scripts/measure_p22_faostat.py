"""R153 (P22-4) : ce que pèse FAOSTAT, l'offre physique, pour un panel de cultures.

    python -m scripts.measure_p22_faostat --fetch     # telecharge l'archive (une fois)
    python -m scripts.measure_p22_faostat             # mesure, sans reseau
    python -m scripts.measure_p22_faostat --freeze    # ecrit docs/phase0/p22-faostat-panel.json

Phase 0 du stockage : on ne stocke PAS les 4,2 millions de lignes (le volume
Railway de R119-3 est reserve a l'entrepot de prix). On mesure ce qu'un PANEL
choisi par une regle ecrite d'avance coute, au format servi.

LA REGLE DU PANEL (fixee avant la mesure, jamais ajustee apres) :

- cultures : celles qui ont un badge dans Marches > Matieres premieres (riz,
  ble, mais, soja, cafe, cacao, sucre, huile de palme), sous le nom FAOSTAT de
  la culture brute : `Rice`, `Wheat`, `Maize (corn)`, `Soya beans`,
  `Coffee, green`, `Cocoa beans`, `Sugar cane` (la betterave n'a pas de badge),
  `Oil palm fruit` (l'huile de palme est dans un autre jeu, transforme) ;
- grandeur : element `Production`, en tonnes ;
- zones : les dix premiers pays producteurs de chaque culture, classes sur la
  DERNIERE annee du fichier, valeur non vide ; un pays = un code de zone
  inferieur a 5000 (FAOSTAT range les agregats a partir de 5000) ; plus la zone
  `World` (5000) ;
- annees : toutes celles du fichier (1961 a la derniere).

CORRECTION DE LA REGLE, faite APRES la premiere mesure et ecrite ici : la
regle litterale ci-dessus a rendu « China » (code 351) ET « China, mainland »
(41) dans le meme top dix, donc neuf pays distincts. Le code 351 est la SOMME de
la Chine continentale, de Hong Kong (96), de Macao (128) et de Taiwan (214),
verifiee a la tonne pres (ble 2025 : 140 072 000 = 140 070 000 + 2 000).
`COMPOSITES` l'ecarte ; on garde la Chine continentale. C5 verifie, sur le
fichier, qu'aucune zone du panel n'est la somme d'autres zones du panel.
Les octets comptent le drapeau de fiabilite de chaque valeur (`A` officiel,
`E` estime, `I` impute, `X` organisation internationale, `M` manquant), que la
source pose sur chaque ligne : servir la valeur sans lui serait la presenter
plus sure qu'elle ne l'est.

CRITERES (fixes avant la mesure) :

- C1 : les huit cultures existent sous le nom voulu, en tonnes ;
- C2 : chaque culture a ses onze zones et `World` couvre toutes les annees du
  fichier pour chaque culture ;
- C3 : la reponse d'une culture (onze zones, toutes les annees) tient sous le
  plafond MCP de 200 Ko au format SERVI (JSON compact) ;
- C5 : aucune zone du panel n'est la somme d'autres zones du panel (le
  composite « China » ecarte, les dix pays sont dix pays distincts) ;
- C4 : la lecture en flux de l'archive entiere ne charge jamais le fichier en
  memoire (on lit ligne a ligne, on compte les lignes lues).

VERDICTS :

- « servable en table » : le panel entier <= 200 Ko compact ET lecture <= 300 s ;
- « servable en fichier fige date » : chaque culture <= 200 Ko seule, mais le
  panel entier > 200 Ko OU lecture > 300 s ;
- « trop lourd » : une culture seule > 200 Ko.

Sortie 0 si C1 a C4 tiennent, 1 sinon, 3 si l'archive est absente.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data_(Normalized).zip"
ZIP = ROOT / "mesures" / "faostat" / "Production_Crops_Livestock_E_All_Data_Normalized.zip"
FREEZE = ROOT / "docs" / "phase0" / "p22-faostat-panel.json"
PLAFOND_MCP = 200 * 1024
SEUIL_LECTURE_S = 300
TOP = 10
WORLD_CODE = "5000"
AGREGATS_A_PARTIR_DE = 5000
COMPOSITES = {"351": ("41", "96", "128", "214")}  # Chine = continent + Hong Kong + Macao + Taiwan

PANEL = {
    "riz": ("Rice", "Rice, paddy"),
    "ble": ("Wheat",),
    "mais": ("Maize (corn)",),
    "soja": ("Soya beans",),
    "cafe": ("Coffee, green",),
    "cacao": ("Cocoa beans",),
    "sucre": ("Sugar cane",),
    "huile_de_palme": ("Oil palm fruit",),
}
NOMS = {nom: culture for culture, noms in PANEL.items() for nom in noms}


def fetch() -> int:
    ZIP.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with urllib.request.urlopen(URL, timeout=120) as r, ZIP.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
    sys.stdout.write(f"{ZIP.stat().st_size} octets, sha256 {h.hexdigest()}\n")
    return 0


def _int(v: str) -> int | None:
    try:
        return int(v)
    except ValueError:
        return None


def read(path: Path = ZIP) -> dict:
    """Lit l'archive en flux : une ligne a la fois, seules celles du panel sont gardees."""
    t0 = time.perf_counter()
    lignes = 0
    gardees: dict[str, dict[tuple[str, str], dict[int, tuple[float, str]]]] = {}
    noms_zone: dict[str, str] = {}
    noms_retenus: dict[str, str] = {}
    unites: dict[str, set[str]] = {c: set() for c in PANEL}
    vides = 0
    drapeaux: dict[str, int] = {}
    annees: set[int] = set()
    with zipfile.ZipFile(path) as z:
        membres = [m for m in z.namelist() if m.lower().endswith(".csv") and "flag" not in m.lower()
                   and "area" not in m.lower() and "item" not in m.lower() and "element" not in m.lower()]
        membre = max(membres, key=lambda m: z.getinfo(m).file_size)
        taille = z.getinfo(membre).file_size
        with z.open(membre) as brut:
            texte = io.TextIOWrapper(brut, encoding="utf-8-sig", newline="")
            lecteur = csv.DictReader(texte)
            colonnes = list(lecteur.fieldnames or [])
            for ligne in lecteur:
                lignes += 1
                an = _int(ligne["Year"])
                if an is not None:
                    annees.add(an)
                culture = NOMS.get(ligne["Item"])
                if culture is None or ligne["Element"] != "Production":
                    continue
                noms_retenus[culture] = ligne["Item"]
                unites[culture].add(ligne["Unit"])
                code = ligne["Area Code"]
                noms_zone[code] = ligne["Area"]
                if ligne["Value"].strip() == "":
                    vides += 1
                    continue
                drapeaux[ligne["Flag"]] = drapeaux.get(ligne["Flag"], 0) + 1
                gardees.setdefault(culture, {}).setdefault((code, ligne["Area"]), {})[an] = (float(ligne["Value"]), ligne["Flag"])
    return {
        "membre": membre, "octets_decompresses": taille, "colonnes": colonnes, "lignes": lignes,
        "secondes": time.perf_counter() - t0, "annees": sorted(annees), "gardees": gardees,
        "noms_zone": noms_zone, "noms_retenus": noms_retenus,
        "unites": {c: sorted(u) for c, u in unites.items()}, "vides": vides, "drapeaux": drapeaux,
    }


def panel(lu: dict) -> dict:
    """Dix premiers pays de chaque culture sur la derniere annee, plus le monde."""
    derniere = lu["annees"][-1]
    sortie: dict[str, dict] = {}
    for culture, zones in lu["gardees"].items():
        pays = [(code, nom, s) for (code, nom), s in zones.items()
                if int(code) < AGREGATS_A_PARTIR_DE and code not in COMPOSITES
                and s.get(derniere) is not None]
        pays.sort(key=lambda t: -t[2][derniere][0])
        choisis = pays[:TOP]
        monde = [(c, n, s) for (c, n), s in zones.items() if c == WORLD_CODE]
        sortie[culture] = {
            "item": lu["noms_retenus"][culture],
            "zones": {
                nom: [[an, round(v, 1), f] for an, (v, f) in sorted(s.items())]
                for _, nom, s in [*choisis, *monde]
            },
            "classement_annee": derniere,
        }
    return sortie


def compact(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def measure() -> int:
    if not ZIP.exists():
        sys.stdout.write("archive absente : lancer --fetch\n")
        return 3
    lu = read()
    p = panel(lu)
    annees = lu["annees"]
    par_culture = {c: compact(v) for c, v in p.items()}
    total = compact(p)
    c1 = set(p) == set(PANEL) and all(u == ["t"] for u in lu["unites"].values())
    c2 = all(
        len(v["zones"]) == TOP + 1
        and "World" in v["zones"]
        and [pt[0] for pt in v["zones"]["World"]] == annees
        for v in p.values()
    )
    c3 = all(n <= PLAFOND_MCP for n in par_culture.values())
    c4 = lu["lignes"] > 4_000_000
    composites = {lu["noms_zone"][c] for c in COMPOSITES if c in lu["noms_zone"]}
    c5 = bool(composites) and all(
        not composites & set(v["zones"]) and len(set(v["zones"])) == TOP + 1 for v in p.values())
    sans_drapeau = {c: compact({n: [pt[:2] for pt in pts] for n, pts in v["zones"].items()})
                    for c, v in p.items()}
    if not c3:
        verdict = "trop lourd"
    elif total <= PLAFOND_MCP and lu["secondes"] <= SEUIL_LECTURE_S:
        verdict = "servable en table"
    else:
        verdict = "servable en fichier fige date"
    sortie = {
        "membre": lu["membre"], "octets_decompresses": lu["octets_decompresses"],
        "colonnes": lu["colonnes"], "lignes_lues": lu["lignes"],
        "secondes_lecture_flux": round(lu["secondes"], 1),
        "annees": [annees[0], annees[-1], len(annees)],
        "noms_retenus": lu["noms_retenus"], "unites": lu["unites"],
        "valeurs_vides_du_panel": lu["vides"], "drapeaux_du_panel": lu["drapeaux"],
        "points_par_culture": {c: sum(len(s) for s in v["zones"].values()) for c, v in p.items()},
        "octets_compacts_par_culture": par_culture,
        "octets_compacts_par_culture_sans_drapeau": sans_drapeau,
        "octets_compacts_panel_sans_drapeau": sum(sans_drapeau.values()),
        "composites_ecartes": sorted(composites), "octets_compacts_panel": total,
        "zones_par_culture": {c: list(v["zones"]) for c, v in p.items()},
        "C1_huit_cultures_en_tonnes": c1, "C2_onze_zones_et_monde_complet": c2,
        "C3_chaque_culture_sous_200_ko": c3, "C4_lecture_en_flux_4_millions_de_lignes": c4,
        "C5_dix_pays_distincts_sans_composite": c5,
        "verdict": verdict,
    }
    sys.stdout.write(json.dumps(sortie, ensure_ascii=True, indent=1) + "\n")
    if "--freeze" in sys.argv:
        FREEZE.write_text(json.dumps({"mesure": sortie, "panel": p}, ensure_ascii=False,
                                     separators=(",", ":")) + "\n", encoding="utf-8")
    return 0 if (c1 and c2 and c3 and c4 and c5) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args()
    return fetch() if a.fetch else measure()


if __name__ == "__main__":
    raise SystemExit(main())

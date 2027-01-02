"""R158 (P22-8) : la table matiere -> industrie du screener, verifiee sur le servi.

    python -m scripts.measure_r158_matieres_industries            # mesure, sans reseau
    python -m scripts.measure_r158_matieres_industries --freeze   # ecrit docs/phase0/r158-matieres-industries.json
    python -m scripts.measure_r158_matieres_industries --gics <classeur.xlsx>
        # fige les definitions GICS citees dans docs/phase0/r158-gics-gel.json

Le script ne lit AUCUNE source en mode mesure : il relit
(1) le gel des plages SIC de Fama-French 48 deja commite
    (`docs/phase0/sic-fama-french-gel.json`, fichier `Siccodes48`),
(2) le gel des definitions GICS (`docs/phase0/r158-gics-gel.json`, classeur
    MSCI « GICS structure and definitions », version du 17 mars 2023),
(3) les observations faites au MCP FinTerminal et FIGEES dans
    `docs/phase0/r158-screener-mcp.json` (`screener_options`, `screener`).

La table elle-meme (`CORRESPONDANCES`) est une DECISION ecrite, pas une mesure :
une ligne relie un badge a un filtre du screener (une plage de codes SIC, ou une
industrie GICS servie), et porte la phrase PUBLIEE qui la justifie.

CRITERES (fixes AVANT la premiere lecture au MCP, jamais ajustes apres) :

- C1 vocabulaire : chaque industrie GICS de la table est un libelle de la liste
  `industry` servie par `screener_options`, a la lettre ; chaque plage SIC tombe
  dans une industrie FF48 servie (`ff48_industries`). Un libelle absent est une
  ERREUR de la table.
- C2 citation : chaque ligne porte une phrase recopiee A LA LETTRE de sa source
  figee (le libelle de la plage dans `Siccodes48`, ou la definition de la
  sous-industrie GICS), et cette phrase contient (casse ignoree) un des mots de
  `MOTS[badge]`, fixes ici avant lecture. Une phrase qui ne nomme pas la
  matiere ne justifie rien : pas de ligne, meme si le lien parait evident.
- C3 effectif : le nombre de societes que le screener rend pour le filtre de la
  ligne, pays `all`. Une plage SIC compte la somme de ses codes presents ; une
  industrie GICS compte le `total` de `screener(industry=..., country="all")`.
  **Zero societe = une erreur de libelle ou de plage, pas une absence** : la
  ligne ne sert rien et sort de la table livree.
- C4 fidelite du libelle GICS servi : le vocabulaire `industry` vient de
  FinanceDatabase, pas de MSCI. Pour chaque industrie GICS de la table, la part
  des societes des plages SIC du MEME badge qui portent ce libelle, relevee sur
  les lignes servies (`screener(ff48=...)`). Mesure, pas un seuil : elle se dit
  a cote de la ligne.
- C5 cases : un badge passe a « servi » pour le graphique 12 (entreprises) s'il
  garde au moins une ligne apres C1 a C3. Le compte se compare aux 30 cases
  annoncees par le rang 1 de R157 ; l'ecart se dit.
- C6 rien d'invente : un badge sans phrase publiee qui le nomme reste sans
  ligne, et son absence est listee avec les mots cherches.

DECISION PRISE APRES LA LECTURE (D1), dite comme telle :

- D1 un libelle GICS ne sert de filtre que s'il est AUSSI une industrie de la
  liste publiee de FinanceDatabase (`scripts/categories.json`, figee dans
  `docs/phase0/r158-financedatabase-categories.json`). Mesure qui l'impose :
  la colonne `industry` vient de FinanceDatabase, qui declare son classement
  « independently developed » ; 99 libelles servis, 75 dans sa liste publiee,
  et les trois libelles GICS exacts hors de cette liste portent 49
  (« Metals & Mining »), 22 (« Oil, Gas & Consumable Fuels ») et 3
  (« Textiles, Apparel & Luxury Goods ») lignes dans le monde, contre 8 451 et
  3 117 pour leurs jumeaux « Mining & Metals » et « Oil, Gas & Fuels ». C4 le
  confirme : 0 a 2,9 % des societes des plages SIC du meme badge y sont. Un
  libelle qui survit a un ancien classement n'est pas un filtre.
  La regle tient a une liste PUBLIEE, pas a un seuil choisi sur le resultat.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
GEL_SIC = RACINE / "docs/phase0/sic-fama-french-gel.json"
GEL_GICS = RACINE / "docs/phase0/r158-gics-gel.json"
GEL_MCP = RACINE / "docs/phase0/r158-screener-mcp.json"
GEL_FD = RACINE / "docs/phase0/r158-financedatabase-categories.json"
RESULTATS = RACINE / "docs/phase0/r158-matieres-industries.json"

GICS_URL = (
    "https://www.msci.com/documents/1296102/29559863/"
    "GICS_structure_and_definitions_effective_close_of_March_17_2023.xlsx"
)

# Les 33 badges de R157 qui ont un graphique 12 (les six indices et climat
# l'ont « sans objet », fixe par R157).
BADGES = [
    "petrole_wti", "brent", "gaz_us", "gaz_europe", "charbon", "or", "argent",
    "platine", "palladium", "cuivre", "aluminium", "nickel", "zinc",
    "minerai_de_fer", "lithium", "ble", "mais", "riz", "soja", "orge", "cafe",
    "cacao", "sucre", "coton", "huile_de_palme", "huile_de_soja",
    "huile_de_colza", "boeuf", "porc", "volaille", "uree", "phosphates",
    "potasse",
]

# C2 : les mots qui NOMMENT la matiere dans une phrase publiee (anglais, langue
# des deux sources). Fixes avant lecture. « crop » et « grain » sont les mots de
# famille des cultures : la source range la matiere sous ce mot, elle ne la
# nomme pas une par une.
MOTS: dict[str, list[str]] = {
    "petrole_wti": ["petroleum", "crude", "oil"],
    "brent": ["petroleum", "crude", "oil"],
    "gaz_us": ["natural gas", "gas"],
    "gaz_europe": ["natural gas", "gas"],
    "charbon": ["coal"],
    "or": ["gold"],
    "argent": ["silver"],
    "platine": ["platinum"],
    "palladium": ["palladium"],
    "cuivre": ["copper"],
    "aluminium": ["aluminum", "bauxite"],
    "nickel": ["nickel"],
    "zinc": ["zinc"],
    "minerai_de_fer": ["iron ore"],
    "lithium": ["lithium"],
    "ble": ["wheat", "grain", "crop"],
    "mais": ["corn", "grain", "crop"],
    "riz": ["rice", "grain", "crop"],
    "orge": ["barley", "grain", "crop"],
    "soja": ["soybean", "crop"],
    "cafe": ["coffee", "crop"],
    "cacao": ["cocoa", "crop"],
    "sucre": ["sugar", "crop"],
    "coton": ["cotton", "textile", "crop"],
    "huile_de_palme": ["palm", "fats and oils", "plantation", "crop"],
    "huile_de_soja": ["soybean oil", "fats and oils"],
    "huile_de_colza": ["rapeseed", "canola", "fats and oils"],
    "boeuf": ["beef", "cattle", "livestock", "meat"],
    "porc": ["pork", "hog", "livestock", "meat"],
    "volaille": ["poultry", "livestock", "meat"],
    "uree": ["urea", "nitrogen", "fertilizer", "agriculture chemicals"],
    "phosphates": ["phosphate", "fertilizer", "agriculture chemicals"],
    "potasse": ["potash", "fertilizer", "agriculture chemicals"],
}

# Les filtres, une fois : plage SIC (Siccodes48) ou sous-industrie GICS (code a
# huit chiffres) rangee sous son industrie servie. `role` : ce que la phrase dit
# de l'activite — production (extraction, culture, elevage), transformation
# (premiere transformation nommee), distribution (transport du produit).
SIC: dict[str, dict] = {
    "crude": {"plage": (1310, 1319), "citation": "Crude petroleum & natural gas", "role": "production"},
    "ngl": {"plage": (1320, 1329), "citation": "Natural gas liquids", "role": "production"},
    "raffinage": {"plage": (2900, 2912), "citation": "Petroleum refining", "role": "transformation"},
    "gaz_transport": {"plage": (4920, 4922), "citation": "Natural gas transmission", "role": "distribution"},
    "gaz_transport_distrib": {"plage": (4923, 4923), "citation": "Natural gas transmission & distribution", "role": "distribution"},
    "gaz_distrib": {"plage": (4924, 4925), "citation": "Natural gas distribution", "role": "distribution"},
    "charbon": {"plage": (1200, 1299), "citation": "Bituminous coal and lignite mining", "role": "production"},
    "or_argent": {"plage": (1040, 1049), "citation": "Gold & silver ores", "role": "production"},
    "fer": {"plage": (1010, 1019), "citation": "Iron ores", "role": "production"},
    "cuivre": {"plage": (1020, 1029), "citation": "Copper ores", "role": "production"},
    "plomb_zinc": {"plage": (1030, 1039), "citation": "Lead and zinc ores", "role": "production"},
    "bauxite": {"plage": (1050, 1059), "citation": "Bauxite and other aluminum ores", "role": "production"},
    "cultures": {"plage": (100, 199), "citation": "Agricultural production - crops", "role": "production"},
    "elevage": {"plage": (200, 299), "citation": "Agricultural production - livestock", "role": "production"},
    "viande": {"plage": (2010, 2019), "citation": "Meat products", "role": "transformation"},
    "meunerie": {"plage": (2040, 2046), "citation": "Flour and other grain mill products", "role": "transformation"},
    "sucre": {"plage": (2060, 2063), "citation": "Sugar and confectionery products", "role": "transformation"},
    "huiles": {"plage": (2070, 2079), "citation": "Fats and oils", "role": "transformation"},
    "cafe": {"plage": (2095, 2095), "citation": "Roasted coffee", "role": "transformation"},
    "textile": {"plage": (2200, 2269), "citation": "Textile mill products", "role": "transformation"},
    "engrais": {"plage": (2870, 2879), "citation": "Agriculture chemicals", "role": "transformation"},
}

GICS: dict[str, dict] = {
    "integre": {"code": "10102010", "industrie": "Oil, Gas & Consumable Fuels", "role": "production",
                "citation": "Integrated oil companies engaged in the exploration & production of oil and gas"},
    "e_p": {"code": "10102020", "industrie": "Oil, Gas & Consumable Fuels", "role": "production",
            "citation": "Companies engaged in the exploration and production of oil and gas"},
    "raffinage": {"code": "10102030", "industrie": "Oil, Gas & Consumable Fuels", "role": "transformation",
                  "citation": "Companies engaged in the refining and marketing of oil, gas and/or refined products"},
    "charbon": {"code": "10102050", "industrie": "Oil, Gas & Consumable Fuels", "role": "production",
                "citation": "Companies primarily involved in the production and mining of coal"},
    "charbon_coke": {"code": "15104050", "industrie": "Metals & Mining", "role": "production",
                     "citation": "including metallurgical (coking) coal mining used for steel production"},
    "gaz_distrib": {"code": "55102010", "industrie": "Gas Utilities", "role": "distribution",
                    "citation": "Companies whose main charter is to distribute and transmit natural and manufactured gas"},
    "or": {"code": "15104030", "industrie": "Metals & Mining", "role": "production",
           "citation": "Producers of gold and related products"},
    "argent": {"code": "15104045", "industrie": "Metals & Mining", "role": "production",
               "citation": "Companies primarily mining silver"},
    "platine": {"code": "15104040", "industrie": "Metals & Mining", "role": "production",
                "citation": "Includes companies primarily mining platinum"},
    "cuivre": {"code": "15104025", "industrie": "Metals & Mining", "role": "production",
               "citation": "Companies involved primarily in copper ore mining"},
    "aluminium": {"code": "15104010", "industrie": "Metals & Mining", "role": "production",
                  "citation": "Producers of aluminum and related products, including companies that mine or process bauxite"},
    "fer": {"code": "15104020", "industrie": "Metals & Mining", "role": "production",
            "citation": "Excludes iron ore mining, classified in the Steel Sub-Industry"},
    "phosphate_roche": {"code": "15104020", "industrie": "Metals & Mining", "role": "production",
                        "citation": "phosphate rock mining"},
    "engrais": {"code": "15101030", "industrie": "Chemicals", "role": "transformation",
                "citation": "Producers of fertilizers, pesticides, potash or other agriculture-related chemicals"},
    "cultures": {"code": "30202010", "industrie": "Food Products", "role": "production",
                 "citation": "Includes crop growers, owners of plantations"},
    "viandes": {"code": "30202030", "industrie": "Food Products", "role": "transformation",
                "citation": "Producers of packaged foods including dairy products, fruit juices, meats, poultry"},
    "textile": {"code": "25203030", "industrie": "Textiles, Apparel & Luxury Goods", "role": "transformation",
                "citation": "Manufacturers of textile and related products"},
}

CULTURES = ["ble", "mais", "riz", "soja", "orge", "cafe", "cacao", "sucre", "coton", "huile_de_palme"]

# La table : badge -> cles de `SIC` et de `GICS`. Ecrite avant lecture du servi.
CORRESPONDANCES: dict[str, dict[str, list[str]]] = {
    "petrole_wti": {"sic": ["crude", "raffinage"], "gics": ["integre", "e_p", "raffinage"]},
    "brent": {"sic": ["crude", "raffinage"], "gics": ["integre", "e_p", "raffinage"]},
    "gaz_us": {"sic": ["crude", "ngl", "gaz_transport", "gaz_transport_distrib", "gaz_distrib"],
               "gics": ["e_p", "gaz_distrib"]},
    "gaz_europe": {"sic": ["crude", "ngl", "gaz_transport", "gaz_transport_distrib", "gaz_distrib"],
                   "gics": ["e_p", "gaz_distrib"]},
    "charbon": {"sic": ["charbon"], "gics": ["charbon", "charbon_coke"]},
    "or": {"sic": ["or_argent"], "gics": ["or"]},
    "argent": {"sic": ["or_argent"], "gics": ["argent"]},
    "platine": {"sic": [], "gics": ["platine"]},
    "palladium": {"sic": [], "gics": []},
    "cuivre": {"sic": ["cuivre"], "gics": ["cuivre"]},
    "aluminium": {"sic": ["bauxite"], "gics": ["aluminium"]},
    "nickel": {"sic": [], "gics": []},
    "zinc": {"sic": ["plomb_zinc"], "gics": []},
    "minerai_de_fer": {"sic": ["fer"], "gics": ["fer"]},
    "lithium": {"sic": [], "gics": []},
    **{b: {"sic": ["cultures"], "gics": ["cultures"]} for b in CULTURES},
    "huile_de_soja": {"sic": ["huiles"], "gics": []},
    "huile_de_colza": {"sic": ["huiles"], "gics": []},
    "boeuf": {"sic": ["elevage", "viande"], "gics": ["viandes"]},
    "porc": {"sic": ["elevage", "viande"], "gics": ["viandes"]},
    "volaille": {"sic": ["elevage", "viande"], "gics": ["viandes"]},
    "uree": {"sic": ["engrais"], "gics": ["engrais"]},
    "phosphates": {"sic": ["engrais"], "gics": ["engrais", "phosphate_roche"]},
    "potasse": {"sic": ["engrais"], "gics": ["engrais"]},
}
# Premieres transformations nommees, ajoutees aux cultures qui les portent.
for _b in ("ble", "mais", "riz", "orge"):
    CORRESPONDANCES[_b]["sic"].append("meunerie")
CORRESPONDANCES["sucre"]["sic"].append("sucre")
CORRESPONDANCES["cafe"]["sic"].append("cafe")
CORRESPONDANCES["coton"]["sic"].append("textile")
CORRESPONDANCES["coton"]["gics"].append("textile")
CORRESPONDANCES["huile_de_palme"]["sic"].append("huiles")


def _charger(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def lignes_siccodes48(gel: dict) -> list[tuple[int, int, str, str]]:
    """(debut, fin, libelle, code FF48) de chaque plage du fichier Siccodes48 fige."""
    f = gel["fichiers"]["ff48"]
    out, code = [], None
    for ligne in f["lignes"]:
        s = ligne.strip()
        if not s:
            continue
        tete = s.split(None, 2)
        if ligne[:3].strip().isdigit() and not ligne.startswith("          "):
            code = tete[1]
            continue
        plage, _, libelle = s.partition(" ")
        a, _, b = plage.partition("-")
        out.append((int(a), int(b), libelle.strip(), code))
    return out


def _nomme(citation: str, badge: str) -> bool:
    c = citation.lower()
    return any(m in c for m in MOTS[badge])


def precision(citation: str, badge: str) -> str:
    """« nommee » si la phrase porte le PREMIER mot du badge (le nom de la
    matiere), « famille » si elle ne porte qu'un mot de famille (crop, grain,
    livestock...) : le front ne doit pas les presenter de la meme facon."""
    return "nommee" if MOTS[badge][0] in citation.lower() else "famille"


def gardee(x: dict) -> bool:
    """C1 a C3, et D1 pour une ligne GICS."""
    return x["C1"] and x["C2"] and x["C3"] and (x["type"] == "sic" or x["D1"])


def mesurer(gel_sic: dict, gel_gics: dict, mcp: dict, gel_fd: dict) -> dict:
    plages = lignes_siccodes48(gel_sic)
    industries_fd = set(gel_fd["industries"])
    defs = {d["code"]: d for d in gel_gics["sous_industries"]}
    servies = set(mcp["options"]["industry"])
    ff48_servies = {x["code"] for x in mcp["options"]["ff48_industries"]}
    sic_counts = {int(k): v for k, v in mcp["sic_counts"].items()}
    sic_principaux = {int(k): v for k, v in mcp["sic_counts_hors_titres_secondaires"].items()}
    gics_totaux = mcp["gics_totaux"]
    ind_par_sic = {int(k): v for k, v in mcp["industrie_par_sic"].items()}

    def industries_des_plages(cles: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        for cle in cles:
            a, b = SIC[cle]["plage"]
            for code, par in ind_par_sic.items():
                if a <= code <= b:
                    for ind, n in par.items():
                        out[ind] = out.get(ind, 0) + n
        return out

    def ligne_sic(cle: str, badge: str) -> dict:
        s = SIC[cle]
        a, b = s["plage"]
        source = next((p for p in plages if p[0] == a and p[1] == b), None)
        c1 = source is not None and source[3] in ff48_servies
        c2 = source is not None and source[2] == s["citation"] and _nomme(s["citation"], badge)
        codes = {k: v for k, v in sic_counts.items() if a <= k <= b}
        n = sum(codes.values())
        n_principaux = sum(v for k, v in sic_principaux.items() if a <= k <= b)
        return {"type": "sic", "cle": cle, "sic_min": a, "sic_max": b,
                "ff48": source[3] if source else None, "citation": s["citation"],
                "role": s["role"], "precision": precision(s["citation"], badge),
                "portee": "plage",
                "codes_presents": {str(k): v for k, v in sorted(codes.items())},
                "societes": n, "societes_hors_titres_secondaires": n_principaux,
                "industries_servies": industries_des_plages([cle]),
                "C1": c1, "C2": c2, "C3": n > 0}

    def ligne_gics(cle: str, badge: str) -> dict:
        g = GICS[cle]
        d = defs.get(g["code"])
        c1 = g["industrie"] in servies and d is not None and d["industrie"] == g["industrie"]
        c2 = d is not None and g["citation"] in d["definition"] and _nomme(g["citation"], badge)
        n = gics_totaux.get(g["industrie"])
        par = industries_des_plages(CORRESPONDANCES[badge]["sic"])
        tot = sum(par.values())
        part = round(100 * par.get(g["industrie"], 0) / tot, 1) if tot else None
        return {"type": "gics", "cle": cle, "sous_industrie": g["code"],
                "sous_industrie_nom": d["nom"] if d else None, "industrie": g["industrie"],
                "citation": g["citation"], "role": g["role"],
                "precision": precision(g["citation"], badge),
                # le screener filtre l'INDUSTRIE : la sous-industrie citee n'y
                # est pas filtrable, la ligne rend donc l'industrie entiere.
                "portee": "industrie_entiere", "societes": n,
                "C1": c1, "C2": c2, "C3": bool(n), "C4_part_sic_du_badge_pct": part,
                "D1": g["industrie"] in industries_fd}

    badges = {}
    for badge in BADGES:
        c = CORRESPONDANCES[badge]
        lignes = [ligne_sic(k, badge) for k in c["sic"]] + [ligne_gics(k, badge) for k in c["gics"]]
        gardees = [x for x in lignes if gardee(x)]
        badges[badge] = {"lignes": lignes, "gardees": len(gardees),
                         "servi": bool(gardees),
                         "mots_cherches": MOTS[badge] if not gardees else None}
    avant = set(mcp.get("servis_par_r157", []))
    neufs = sorted(b for b, v in badges.items() if v["servi"] and b not in avant)
    return {
        "badges": badges,
        "resume": {
            "badges": len(BADGES),
            "servis": sum(v["servi"] for v in badges.values()),
            "servis_deja_par_r157": sorted(avant),
            "cases_neuves": len(neufs),
            "cases_neuves_badges": neufs,
            "annonce_r157": 30,
            "sans_ligne": sorted(b for b, v in badges.items() if not v["servi"]),
            "lignes_ecartees": sorted(
                f"{b}:{x['type']}:{x['cle']}" for b, v in badges.items()
                for x in v["lignes"] if not gardee(x)
            ),
            "servis_r157_perdus": sorted(b for b in avant if not badges[b]["servi"]),
            "libelles_servis": len(mcp["options"]["industry"]),
            "libelles_hors_liste_financedatabase": sorted(
                set(mcp["options"]["industry"]) - industries_fd),
        },
    }


def figer_gics(xlsx: Path) -> int:
    """Recopie du classeur MSCI les seules sous-industries que la table cite."""
    import openpyxl

    brut = xlsx.read_bytes()
    wb = openpyxl.load_workbook(xlsx, read_only=True)
    ws = wb.worksheets[0]
    titre = None
    industrie = None
    vues: dict[str, dict] = {}
    en_cours = None
    for row in ws.iter_rows(values_only=True):
        cellules = [v for v in row if v not in (None, "")]
        if titre is None and cellules:
            titre = str(cellules[0])
        for i, v in enumerate(row):
            if isinstance(v, (int, float)) and len(str(int(v))) == 6 and i + 1 < len(row):
                industrie = str(row[i + 1]).strip()
            if isinstance(v, (int, float)) and len(str(int(v))) == 8 and i + 1 < len(row):
                code = str(int(v))
                if code in vues:  # la deuxieme feuille recopie la premiere
                    en_cours = None
                    continue
                en_cours = {"code": code, "nom": str(row[i + 1]).strip(),
                            "industrie": industrie, "definition": ""}
                vues[code] = en_cours
                break
        else:
            if en_cours is not None and cellules and not en_cours["definition"]:
                en_cours["definition"] = " ".join(str(c) for c in cellules).strip()
    voulues = {g["code"] for g in GICS.values()}
    gel = {
        "url": GICS_URL,
        "sha256": hashlib.sha256(brut).hexdigest(),
        "octets": len(brut),
        "titre_du_document": titre,
        "feuille": ws.title,
        "note": "seules les sous-industries citees par la table R158 sont recopiees",
        "sous_industries": [vues[c] for c in sorted(voulues) if c in vues],
        "absentes": sorted(voulues - set(vues)),
    }
    GEL_GICS.write_text(json.dumps(gel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(f"{len(gel['sous_industries'])} sous-industries figees, absentes {gel['absentes']}\n")
    return 0 if not gel["absentes"] else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--gics", type=Path)
    a = ap.parse_args(argv)
    if a.gics:
        return figer_gics(a.gics)
    r = mesurer(_charger(GEL_SIC), _charger(GEL_GICS), _charger(GEL_MCP), _charger(GEL_FD))
    sys.stdout.write(json.dumps(r["resume"], ensure_ascii=True, indent=2) + "\n")
    if a.freeze:
        RESULTATS.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

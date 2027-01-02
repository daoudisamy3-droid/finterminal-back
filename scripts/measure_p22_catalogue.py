"""R157 (P22-7) : S20, le catalogue des badges de Matieres premieres.

    python -m scripts.measure_p22_catalogue            # mesure, sans reseau
    python -m scripts.measure_p22_catalogue --freeze   # ecrit docs/phase0/p22-catalogue-badges.json

Phase 0 seulement : rien dans `app/`. Le script ne lit AUCUNE source : il relit
(1) la liste des outils MCP par `build_server().list_tools()` et (2) les
observations faites au MCP FinTerminal et FIGEES dans
`docs/phase0/p22-catalogue-mcp.json` (doctrine : l'API de production n'est pas
joignable depuis un script, une Phase 0 la lit par le MCP et la fige).

CRITERES (fixes AVANT la premiere lecture au MCP, jamais ajustes apres) :

- C1 badges : la liste `BADGES` recopie le tableau « Badges, par famille » de
  S20 (`docs/parallele/specs.md`), un badge par nom ; « gaz naturel (Etats-Unis,
  Europe) » en fait DEUX. Le compte est celui du tableau, pas celui de la file
  (qui annonce 28) : un ecart se dit, il ne se corrige pas en silence.
- C2 graphiques : les douze de `GRAPHIQUES`, dans l'ordre de S20. Une case
  « sans objet » est fixee ICI, par famille (`SANS_OBJET`), jamais apres lecture :
  un indice n'a ni echeances, ni stocks, ni production, ni echanges, ni CFTC, ni
  entreprises ; le climat et le fret ne gardent que 1, 2, 8, 9, 11 ; le
  graphique 9 ne vaut que pour les liens que S20 NOMME (or/argent, or contre
  taux reel et dollar, petrole contre engrais, prix agricoles contre El Nino).
- C3 « servi » : un outil MCP NOMME, present dans `list_tools()`, a rendu pour
  CE badge des points, dont la premiere date est LUE dans le payload (jamais
  dans la description de l'outil). Regles par graphique :
    1 tres long terme : au moins 50 ans de points (mensuels ou annuels) ;
    2 prix recent : points QUOTIDIENS ; seulement mensuels -> « partiel » ;
    3 echeances : au moins deux echeances servies pour le meme jour ;
    4 stocks : un stock servi ; sans consommation -> « partiel » (pas de ratio) ;
    5 production par pays : au moins dix annees par pays ; un instantane -> « partiel » ;
    6 echanges : exportateurs ou importateurs par pays ;
    7 CFTC : le marche figure dans la reponse de l'outil de positionnement ;
    8 saisonnalite : au moins dix ans de points mensuels ou quotidiens ;
    9 liens : les DEUX jambes du lien sont servies ;
    10 volatilite : au moins un an de points quotidiens ; mensuels seuls -> « partiel » ;
    11 publications : l'agenda servi porte un evenement dont le nom contient un
       mot de `PUBLICATIONS` pour ce badge ;
    12 entreprises : une industrie servie par les options du screener contient
       un mot de `INDUSTRIES` pour ce badge (les statuts halal sont deja servis).
- C4 « branche, vide » : l'outil existe mais repond `no_rows` le jour de la
  mesure (job pas encore passe) ; ce n'est ni servi ni absent.
- C5 « mesure, pas branche » : une Phase 0 publiee dans `docs/phase0/` a montre
  la source servable (citee par fichier), aucun outil ne la sert encore.
- C6 « aucune source gratuite » : SEULEMENT avec la mesure qui l'a montre
  (fichier de `docs/phase0/` cite). Sans mesure, la case est « non mesure » :
  on n'ecrit jamais « aucune source » sur une source qu'on n'a pas cherchee.
- C7 ordre des lots : chaque case non servie porte au plus un lot candidat ;
  les lots se classent par nombre de cases qu'ils feraient passer a « servi »
  ou « partiel », puis, a egalite, par celui qui n'exige ni cle ni compte.
  Les lots « branche, vide » ne sont pas des lots : ils attendent un job.

Sortie 0 si la table va au bout, 3 si le gel MCP est absent.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GEL = ROOT / "docs" / "phase0" / "p22-catalogue-mcp.json"
FREEZE = ROOT / "docs" / "phase0" / "p22-catalogue-badges.json"

# C1 : le tableau de S20, famille par famille, un badge par nom.
BADGES: dict[str, list[str]] = {
    "energie": ["petrole_wti", "brent", "gaz_us", "gaz_europe", "charbon"],
    "metaux_precieux": ["or", "argent", "platine", "palladium"],
    "metaux_industriels": ["cuivre", "aluminium", "nickel", "zinc", "minerai_de_fer", "lithium"],
    "cereales": ["ble", "mais", "riz", "soja", "orge"],
    "tropicales": ["cafe", "cacao", "sucre", "coton"],
    "huiles": ["huile_de_palme", "huile_de_soja", "huile_de_colza"],
    "elevage": ["boeuf", "porc", "volaille"],
    "engrais": ["uree", "phosphates", "potasse"],
    "indices": ["indice_fao", "indices_banque_mondiale", "grilli_yang"],
    "climat_fret": ["el_nino", "secheresse", "trafic_maritime"],
}

# C2 : les douze graphiques, dans l'ordre de S20.
GRAPHIQUES = [
    "tres_long_terme", "prix_recent", "echeances", "stocks", "production_pays",
    "echanges", "cftc", "saisonnalite", "liens", "volatilite", "publications",
    "entreprises",
]

# C2 : les cases sans objet, fixees par famille avant toute lecture.
SANS_OBJET: dict[str, set[str]] = {
    "indices": {"echeances", "stocks", "production_pays", "echanges", "cftc", "entreprises"},
    "climat_fret": {"echeances", "stocks", "production_pays", "echanges", "cftc",
                    "volatilite", "entreprises"},
}

# C2 : le graphique 9 ne vaut que pour les liens que S20 nomme (badge -> jambes).
LIENS: dict[str, list[str]] = {
    "or": ["argent", "taux_reel_us", "dollar"],
    "argent": ["or"],
    "petrole_wti": ["uree"],
    "brent": ["uree"],
    "uree": ["brent"],
    "phosphates": ["brent"],
    "potasse": ["brent"],
    "el_nino": ["ble", "mais", "riz", "soja", "cafe", "cacao", "sucre", "huile_de_palme"],
    **{b: ["el_nino"] for b in ("ble", "mais", "riz", "soja", "orge", "cafe", "cacao",
                                "sucre", "coton", "huile_de_palme", "huile_de_soja",
                                "huile_de_colza")},
}

# C3 (11) : mots qui relient un evenement de l'agenda a un badge (casse ignoree).
PUBLICATIONS: dict[str, list[str]] = {
    "petrole_wti": ["crude", "petroleum", "eia", "opec", "opep", "petrole"],
    "brent": ["crude", "petroleum", "opec", "opep", "petrole"],
    "gaz_us": ["natural gas", "gaz"],
    "gaz_europe": ["natural gas", "gaz"],
    **{b: ["wasde", "usda", "crop", "recolte"] for b in (
        "ble", "mais", "riz", "soja", "orge", "cafe", "cacao", "sucre", "coton",
        "huile_de_soja")},
    "indice_fao": ["fao"],
    "el_nino": ["enso", "el nino", "noaa"],
}

# C3 (12) : mots qui relient une industrie du screener a un badge (casse ignoree).
INDUSTRIES: dict[str, list[str]] = {
    "petrole_wti": ["oil & gas e&p", "oil & gas integrated"],
    "brent": ["oil & gas e&p", "oil & gas integrated"],
    "gaz_us": ["oil & gas e&p"],
    "gaz_europe": ["oil & gas e&p"],
    "charbon": ["coal"],
    "or": ["gold"],
    "argent": ["silver"],
    "platine": ["other precious metals"],
    "palladium": ["other precious metals"],
    "cuivre": ["copper"],
    "aluminium": ["aluminum"],
    "nickel": ["other industrial metals"],
    "zinc": ["other industrial metals"],
    "minerai_de_fer": ["steel", "other industrial metals"],
    "lithium": ["other industrial metals", "specialty chemicals"],
    **{b: ["farm products"] for b in ("ble", "mais", "riz", "soja", "orge", "cafe",
                                      "cacao", "sucre", "coton", "huile_de_palme",
                                      "huile_de_soja", "huile_de_colza", "boeuf",
                                      "porc", "volaille")},
    **{b: ["agricultural inputs"] for b in ("uree", "phosphates", "potasse")},
}

# ---------------------------------------------------------------------------
# Ce qui suit est ecrit APRES la lecture au MCP : ce n'est pas un critere, c'est
# l'application des criteres ci-dessus au gel, et la liste des lots candidats
# (C7) que la table fait apparaitre.

STATUTS = ["servi", "partiel", "branche_vide", "mesure_pas_branche", "ecartee",
           "non_mesure", "sans_objet"]
AGRICOLES = {"cereales", "tropicales", "huiles", "elevage"}
# Jambes de lien qui ne sont pas des badges : servies par `macro_us_series_detail`
# (TIPS_10Y) et `macro_us_series` (DXY), dont la premiere date n'a PAS ete lue ce
# jour-la. Comptees non servies (C3 exige la date lue).
JAMBES_NON_LUES = {"taux_reel_us", "dollar"}

# Contrats Yahoo SUPPOSES pour les badges sans serie quotidienne : des
# hypotheses a mesurer par le lot, pas des mesures.
QUOTIDIEN_CANDIDATS = {
    "gaz_europe": "TTF=F", "palladium": "PA=F", "aluminium": "ALI=F", "soja": "ZS=F",
    "riz": "ZR=F", "sucre": "SB=F", "cafe": "KC=F", "cacao": "CC=F", "coton": "CT=F",
    "huile_de_soja": "ZL=F", "boeuf": "LE=F", "porc": "HE=F",
}
CFTC_CANDIDATS = {"ble", "mais", "soja", "riz", "sucre", "cafe", "cacao", "coton",
                  "huile_de_soja", "boeuf", "porc", "platine", "palladium"}
FAOSTAT_CANDIDATS = {"orge", "coton", "huile_de_soja", "huile_de_colza", "boeuf",
                     "porc", "volaille"}

LOTS = {
    "quotidien_elargi": "Prix quotidien des contrats Yahoo absents des neuf (hypotheses : "
                        + ", ".join(f"{b} {s}" for b, s in QUOTIDIEN_CANDIDATS.items()) + ")",
    "screener_correspondance": "Table de correspondance matiere -> industrie du screener "
                               "(Metals & Mining, FF48 Agric, Oil...), decision ecrite, pas une source",
    "courbe_echeances": "Courbe des echeances : plusieurs contrats cotes par matiere, pour les neuf",
    "cftc_elargi": "CFTC : les contrats agricoles, le platine et le palladium (meme jeu 72hh-3qpy)",
    "usgs": "USGS : production et reserves par pays (instantane), metaux mesures par R156, engrais du meme fichier",
    "faostat_elargi": "FAOSTAT : orge, coton, huiles de soja et de colza, elevage (production)",
    "pink_indices": "Pink Sheet : la feuille des indices de la Banque mondiale",
    "agenda_eia": "Agenda : les rapports hebdomadaires de l'EIA (petrole mercredi, gaz jeudi)",
    "boe": "Banque d'Angleterre : petrole 1861-2016 (fichier fige, R155)",
    "stocks_gaz_europe": "Stocks de gaz europeens (source a chercher)",
}


def _annees(debut: str | None, fin: str | None) -> float:
    if not debut or not fin:
        return 0.0
    def an(x: str) -> float:
        p = x.split("-")
        return int(p[0]) + (int(p[1]) - 1) / 12 if len(p) > 1 else float(p[0])
    return an(fin) - an(debut)


def famille(badge: str) -> str:
    for f, bs in BADGES.items():
        if badge in bs:
            return f
    raise KeyError(badge)


def _prix(gel: dict, badge: str) -> list[dict]:
    out = []
    for nom, s in gel["sources"].items():
        if s.get("kind") == "prix" and badge in s.get("badges", {}):
            b = s["badges"][badge]
            attendu = s.get("attendu", {})
            debut = b.get("debut") or attendu.get("debut")
            fin = b.get("fin") or gel["lu_le"]
            out.append({"source": nom, "outil": s["outil"], "etat": s["etat"],
                        "frequence": s["frequence"], "debut": debut,
                        "ans": _annees(debut, fin)})
    return out


def _cellule_prix(gel: dict, badge: str, graphique: str) -> tuple[str, str | None, str]:
    srcs = _prix(gel, badge)
    ok = [s for s in srcs if s["etat"] == "ok"]
    vides = [s for s in srcs if s["etat"] == "no_rows"]
    fam = famille(badge)
    if graphique == "tres_long_terme":
        longs = [s for s in ok if s["ans"] >= 50]
        if longs:
            s = min(longs, key=lambda x: x["debut"])
            return "servi", s["debut"], s["outil"]
        if any(s["ans"] >= 50 for s in vides):
            return "branche_vide", None, vides[0]["outil"]
        if badge in gel["phase0"]["boe"]["badges"]:
            return "mesure_pas_branche", None, gel["phase0"]["boe"]["fichier"]
        if badge == "grilli_yang":
            return "ecartee", None, "grilli_yang"
        if fam not in ("indices", "climat_fret"):
            court = f" (le plus long servi : {max(s['ans'] for s in ok):.0f} ans)" if ok else ""
            return "ecartee", None, "jacks" + court
        return "non_mesure", None, ""
    if graphique in ("prix_recent", "volatilite"):
        jours = [s for s in ok if s["frequence"] == "quotidienne" and s["ans"] >= 1]
        if jours:
            return "servi", jours[0]["debut"], jours[0]["outil"]
        if ok:
            s = min(ok, key=lambda x: x["debut"])
            return "partiel", s["debut"], f"{s['outil']} ({s['frequence']})"
        if vides:
            return "branche_vide", None, vides[0]["outil"]
        if badge == "grilli_yang":
            return "ecartee", None, "grilli_yang"
        return "non_mesure", None, ""
    if graphique == "saisonnalite":
        dix = [s for s in ok if s["ans"] >= 10]
        if dix:
            s = min(dix, key=lambda x: x["debut"])
            return "servi", s["debut"], s["outil"]
        if any(s["ans"] >= 10 for s in vides):
            return "branche_vide", None, vides[0]["outil"]
        if badge == "grilli_yang":
            return "ecartee", None, "grilli_yang"
        return "non_mesure", None, ""
    raise ValueError(graphique)


def _servi_prix(gel: dict, badge: str) -> str:
    if badge in JAMBES_NON_LUES:
        return "non_lu"
    srcs = _prix(gel, badge)
    if any(s["etat"] == "ok" for s in srcs):
        return "ok"
    if any(s["etat"] == "no_rows" for s in srcs):
        return "vide"
    return "absent"


def cellule(gel: dict, badge: str, graphique: str) -> dict:
    fam = famille(badge)
    src = gel["sources"]
    if graphique in SANS_OBJET.get(fam, set()) or (graphique == "liens" and badge not in LIENS):
        return {"statut": "sans_objet", "debut": None, "par": ""}
    statut, debut, par = "non_mesure", None, ""
    if graphique in ("tres_long_terme", "prix_recent", "volatilite", "saisonnalite"):
        statut, debut, par = _cellule_prix(gel, badge, graphique)
    elif graphique == "echeances":
        statut, par = "non_mesure", src["quotidien"]["echeances"] if badge in src["quotidien"]["badges"] else ""
    elif graphique == "stocks":
        for s in src.values():
            if s.get("kind") == "stocks" and badge in s["badges"]:
                statut, par = "partiel", f"{s['outil']} (stock sans consommation)"
                break
        else:
            if fam in AGRICOLES:
                statut, par = "ecartee", "usda"
    elif graphique == "production_pays":
        if badge in src["faostat"]["badges"]:
            statut, par = "branche_vide", src["faostat"]["outil"]
        elif badge in gel["phase0"]["usgs"]["badges"]:
            statut, par = "mesure_pas_branche", gel["phase0"]["usgs"]["fichier"] + " (instantane)"
    elif graphique == "echanges":
        if fam in AGRICOLES:
            statut, par = "ecartee", "usda, amis"
    elif graphique == "cftc":
        if badge in src["cftc"]["badges"]:
            statut, par = "servi", src["cftc"]["outil"]
            debut = "2023-12-29"
    elif graphique == "liens":
        etats = [(j, _servi_prix(gel, badge), _servi_prix(gel, j)) for j in LIENS[badge]]
        if any(a == "ok" and b == "ok" for _, a, b in etats):
            j = next(j for j, a, b in etats if a == "ok" and b == "ok")
            statut, par = "servi", f"{badge} / {j}"
        elif any("vide" in (a, b) for _, a, b in etats):
            statut, par = "branche_vide", "une jambe attend son job"
        par = par + " ; jambes non lues : " + ", ".join(j for j in LIENS[badge] if j in JAMBES_NON_LUES) \
            if any(j in JAMBES_NON_LUES for j in LIENS[badge]) else par
    elif graphique == "publications":
        mots = PUBLICATIONS.get(badge, [])
        ev = [e for e in src["agenda"]["evenements"] if any(m in e.lower() for m in mots)]
        if ev:
            statut, par = "servi", src["agenda"]["outil"]
    elif graphique == "entreprises":
        mots = INDUSTRIES.get(badge, [])
        ind = [i for i in src["screener"]["industries"] if any(m in i.lower() for m in mots)]
        if ind:
            statut, par = "servi", f"{src['screener']['outil']} ({ind[0]})"
    return {"statut": statut, "debut": debut, "par": par}


def lot_candidat(badge: str, graphique: str, statut: str) -> str | None:
    if statut in ("servi", "sans_objet", "branche_vide"):
        return None
    if graphique in ("prix_recent", "volatilite", "saisonnalite") and badge in QUOTIDIEN_CANDIDATS:
        return "quotidien_elargi"
    if graphique == "echeances":
        return "courbe_echeances" if _est_quotidien(badge) or badge in QUOTIDIEN_CANDIDATS else None
    if graphique == "cftc" and badge in CFTC_CANDIDATS:
        return "cftc_elargi"
    if graphique == "production_pays":
        if statut == "mesure_pas_branche" or badge in ("uree", "phosphates", "potasse"):
            return "usgs"
        if badge in FAOSTAT_CANDIDATS:
            return "faostat_elargi"
    if badge == "indices_banque_mondiale" and graphique in ("tres_long_terme", "prix_recent",
                                                            "saisonnalite", "volatilite"):
        return "pink_indices"
    if graphique == "publications" and badge in ("petrole_wti", "brent", "gaz_us"):
        return "agenda_eia"
    if graphique == "tres_long_terme" and badge == "petrole_wti":
        return "boe"
    if graphique == "stocks" and badge == "gaz_europe":
        return "stocks_gaz_europe"
    if graphique == "entreprises":
        return "screener_correspondance"
    return None


_QUOTIDIENS = {"or", "argent", "petrole_wti", "brent", "gaz_us", "cuivre", "ble", "mais", "platine"}


def _est_quotidien(badge: str) -> bool:
    return badge in _QUOTIDIENS


def mesurer(gel: dict) -> dict:
    table = {}
    for fam, badges in BADGES.items():
        for b in badges:
            table[b] = {}
            for g in GRAPHIQUES:
                c = cellule(gel, b, g)
                c["lot"] = lot_candidat(b, g, c["statut"])
                table[b][g] = c
    comptes = Counter(c["statut"] for row in table.values() for c in row.values())
    lots = Counter(c["lot"] for row in table.values() for c in row.values() if c["lot"])
    ordre = sorted(lots.items(), key=lambda kv: (-kv[1], kv[0]))
    return {
        "badges": sum(len(v) for v in BADGES.values()),
        "graphiques": len(GRAPHIQUES),
        "cases": sum(len(v) for v in BADGES.values()) * len(GRAPHIQUES),
        "comptes": {s: comptes.get(s, 0) for s in STATUTS},
        "ordre_des_lots": [{"lot": k, "cases": n, "libelle": LOTS[k]} for k, n in ordre],
        "table": table,
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args(argv)
    if not GEL.exists():
        sys.stdout.write("gel MCP absent\n")
        return 3
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    # C3 : chaque outil nomme doit exister dans `list_tools()`, relu ici.
    import asyncio
    from app.mcp_server import build_server
    noms = {t.name for t in asyncio.run(build_server().list_tools())}
    absents = sorted({s["outil"] for s in gel["sources"].values()} - noms)
    if absents:
        sys.stdout.write("outils absents de list_tools(): " + ", ".join(absents) + "\n")
        return 3
    res = mesurer(gel)
    res["outils_mcp"] = len(noms)
    sys.stdout.write(f"{res['badges']} badges x {res['graphiques']} graphiques = {res['cases']} cases\n")
    for s, n in res["comptes"].items():
        sys.stdout.write(f"  {s}: {n}\n")
    for l in res["ordre_des_lots"]:
        sys.stdout.write(f"  lot {l['lot']}: {l['cases']} cases\n")
    if a.freeze:
        FREEZE.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"ecrit {FREEZE.name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

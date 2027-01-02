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

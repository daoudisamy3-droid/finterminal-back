"""R172 (P22-19) : les societes par metal, quelle classification publiee les range : Phase 0.

    python -m scripts.measure_p22_societes_metaux --fetch    # lit Wikidata et l'USGS (une fois), fige
    python -m scripts.measure_p22_societes_metaux            # mesure, sans reseau
    python -m scripts.measure_p22_societes_metaux --freeze   # ecrit docs/phase0/p22-societes-metaux.json

Phase 0 seulement : rien dans `app/`. Suite de R158, qui a laisse HUIT metaux sans
ligne pour le graphique « entreprises » des badges (cuivre, aluminium, zinc, minerai
de fer, nickel, lithium, platine, palladium) : ni FinanceDatabase (« Mining &
Metals » d'un bloc) ni les plages SIC de la SEC (cuivre, fer, zinc, bauxite vides)
ne rangent un mineur par metal.

Entrees figees :
(1) `docs/phase0/p22-societes-metaux-mcp.json` : ce que le MCP FinTerminal sert
    (`screener` sur l'industrie « Mining & Metals », `ticker_revenue_segments`
    des titres du panel), recopie champ par champ ;
(2) `docs/phase0/p22-societes-metaux-wikidata.json` : la reponse SPARQL de
    Wikidata pour les CIK du panel, ecrite par `--fetch` ;
(3) `docs/phase0/p22-societes-metaux-usgs.json` : le texte des chapitres des
    huit metaux des « Mineral Commodity Summaries 2026 » (USGS), avec l'empreinte
    du PDF, ecrit par `--fetch`.

CRITERES (fixes AVANT toute lecture, jamais ajustes apres) :

- C1 acces et licence, par source : l'hote repond depuis le pilote sans cle ni
  compte, et la source DIT elle-meme son droit d'usage (phrase recopiee). Une
  source qui exige une cle ou un compte : ticket `arbitrage`, jamais une cle
  creee. Une licence que la source ne dit pas = « licence non etablie ».
- C2 panel, choisi par une regle : les DIX premieres lignes de
  `screener(industry="Mining & Metals", country="all", mic="all")` triees par
  capitalisation en dollars decroissante. La capitalisation n'est calculee que
  pour les deposants SEC : le panel est donc un panel SEC, et c'est dit.
- C3 rangement : une societe est RANGEE sous un metal M par une source S si un
  libelle ecrit PAR S contient (casse ignoree) un mot de `MOTS[M]` :
    * segments XBRL : le `member_label` d'un fait dont l'axe est classe
      `segment` ou `produit` par `ticker_revenue_segments` (c'est la societe
      qui declare) ;
    * Wikidata : le libelle anglais d'une valeur de P452 (« industry ») de
      l'element dont P5531 (CIK) est celui de la societe ;
    * USGS : le nom de la societe (regle `nom_court`) figure dans le texte du
      chapitre du metal M.
  Plusieurs metaux pour une societe : tous listes, AUCUN « metal principal »
  (ni somme ni part : `ticker_revenue_segments` l'interdit). Sinon « non
  rangee ».
- C4 appariement : Wikidata s'apparie par le CIK, jamais par le nom ; un titre
  sans CIK lu au MCP n'est pas apparie. L'USGS s'apparie par le nom court :
  le nom servi par le screener, minuscule, sans les suffixes juridiques de
  `SUFFIXES`, doit figurer tel quel dans le texte.
- C5 couverture de l'industrie : combien des lignes « Mining & Metals » du
  screener (monde) chaque source PEUT atteindre (deposant SEC pour les segments
  et Wikidata-par-CIK ; toutes pour l'USGS, qui ne depend pas d'un code).
- C6 concordance : pour chaque societe rangee par deux sources ou plus, les
  metaux ont-ils une intersection. Mesure, pas un seuil.
- C7 rien d'invente : aucun classement maison, ni par le nom de la societe, ni
  par sa description. Une societe sans source reste « non rangee ».

VERDICT PAR SOURCE (un seul mot) :

- « utilisable » : C1 passe ET au moins 5 societes du panel rangees sous un
  des huit metaux ;
- « partielle » : C1 passe ET 1 a 4 ;
- « ecartee » : C1 echoue, ou 0.

Sortie 0 si la mesure va au bout, 3 si un gel manque (rien n'est ecrit).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
GEL_MCP = RACINE / "docs/phase0/p22-societes-metaux-mcp.json"
GEL_WD = RACINE / "docs/phase0/p22-societes-metaux-wikidata.json"
GEL_USGS = RACINE / "docs/phase0/p22-societes-metaux-usgs.json"
RESULTATS = RACINE / "docs/phase0/p22-societes-metaux.json"

METAUX = ["cuivre", "aluminium", "zinc", "minerai_de_fer", "nickel", "lithium", "platine", "palladium"]

# C3 : les mots qui NOMMENT le metal (anglais, langue des trois sources), repris
# de R158 et fixes avant lecture. « platinum-group » nomme les deux metaux du
# groupe, la source ne les separant pas.
MOTS: dict[str, list[str]] = {
    "cuivre": ["copper"],
    "aluminium": ["aluminum", "aluminium", "bauxite", "alumina"],
    "zinc": ["zinc"],
    "minerai_de_fer": ["iron ore"],
    "nickel": ["nickel"],
    "lithium": ["lithium"],
    "platine": ["platinum"],
    "palladium": ["palladium", "platinum-group", "platinum group"],
}

# C4 : suffixes juridiques retires du nom servi avant la recherche dans le texte.
SUFFIXES = [
    "inc", "inc.", "corp", "corp.", "corporation", "co", "co.", "company", "plc",
    "ltd", "ltd.", "limited", "s.a.", "sa", "s.a.b. de c.v.", "n.v.", "ag",
    "group", "holdings", "& co", "de c.v.", "s.a.b.", "llc",
]

# Les chapitres des MCS 2026 qui portent les huit metaux (titre de chapitre).
CHAPITRES = {
    "cuivre": "COPPER",
    "aluminium": "ALUMINUM",
    "zinc": "ZINC",
    "minerai_de_fer": "IRON ORE",
    "nickel": "NICKEL",
    "lithium": "LITHIUM",
    "platine": "PLATINUM-GROUP METALS",
    "palladium": "PLATINUM-GROUP METALS",
}
USGS_PDF = "https://pubs.usgs.gov/periodicals/mcs2026/mcs2026.pdf"
WD_SPARQL = "https://query.wikidata.org/sparql"
WD_LICENCE_URL = "https://www.wikidata.org/wiki/Wikidata:Licensing"
UA = "FinTerminal-phase0/1.0 (research; no contact)"


def nom_court(nom: str) -> str:
    n = re.sub(r"[,()]", " ", nom.lower())
    mots = n.split()
    while mots and mots[-1] in SUFFIXES:
        mots.pop()
    return " ".join(mots).strip()


def _nomme(libelle: str | None) -> list[str]:
    if not libelle:
        return []
    c = libelle.lower()
    return [m for m in METAUX if any(w in c for w in MOTS[m])]

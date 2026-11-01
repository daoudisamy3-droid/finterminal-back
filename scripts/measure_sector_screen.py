"""Combien de vocabulaires d'activité l'API sert-elle, et lequel mord où ?

Phase 0 du lot 3 (« filtre sectoriel »). Elle ne décide rien : elle chiffre ce
que le lot suppose, et nomme ce qu'il suppose à tort.

**Le lot annonce couvrir « les DEUX taxonomies servies : FMP et Yahoo ».** La
Phase 0 commune (`docs/phase0/equipe-fonds.md` §5) en avait déjà compté
**trois**. Cette mesure-ci en trouve **quatre**, et la quatrième est la seule
qui vienne d'un régulateur : le **SIC** que la SEC applique elle-même au
déposant, déjà ingéré dans `discovery_metrics.sic` par l'étape
`classification` de `refresh_discovery_metrics`.

    python -m scripts.measure_sector_screen                 # tout
    python -m scripts.measure_sector_screen taxonomies      # une sous-mesure

Sous-mesures : `taxonomies` (les quatre vocabulaires et leur couverture),
`derive` (**le vocabulaire a-t-il bougé depuis l'instantané servi ?** — la
mesure qui décide de la conception), `ecran` (ce que la table d'activités
candidate attrape, libellé par libellé), `pieges` (les faux positifs et les
trous, mesurés), `portefeuille` (ce que le filtre dirait des lignes réellement
détenues).

Deux sources, aucune lecture de la base de production :

- les **88 CSV de FinanceDatabase** déjà en cache (`PHASE0_DL_DIR`, défaut
  `~/.cache/finterminal-phase0/fdb`), qui sont exactement ce que
  `scripts/refresh_universe.py` ingère dans `universe` ;
- l'**API publique** (`FINTERMINAL_API_BASE`, `FINTERMINAL_API_KEY`), pour les
  listes de filtres réellement servies par les deux screeners. Les clés sont
  lues, jamais écrites ni journalisées.

Résultats bruts : `docs/phase0/filtre-sectoriel-mesures.json`.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

# Comme `app/config.py` : les adresses et clés de mesure vivent dans `.env`,
# jamais dans le code.
load_dotenv()

TIMEOUT = httpx.Timeout(120.0, connect=20.0)
BASE = "https://raw.githubusercontent.com/JerBouma/FinanceDatabase/main/database/equities"
API_LIST = "https://api.github.com/repos/JerBouma/FinanceDatabase/contents/database/equities"

# ---------------------------------------------------------------------------
# La table d'activités CANDIDATE — à valider, pas à appliquer
# ---------------------------------------------------------------------------
#
# **Ce n'est PAS un verdict charia et ce fichier n'en rendra jamais un.** Le
# statut de conformité d'un titre se vérifie à la main sur Musaffa et vit dans
# `halal_status` ; il n'est pas calculé ici, et l'écran financier d'AAOIFI
# (dette et revenus illicites rapportés à la capitalisation) n'est pas non plus
# dans ce périmètre — il demande des montants, pas une étiquette d'activité.
#
# Ce que cette table essaie de faire, et rien de plus : **nommer les libellés
# d'activité publiés dont l'activité principale est, selon l'écran d'activités
# d'AAOIFI, interdite ou douteuse.** Trois niveaux, et le niveau du milieu est
# le plus important :
#
# - `interdite` : le libellé ne désigne que l'activité en cause ;
# - `a_verifier` : le libellé MÉLANGE des activités dont une seule est en
#   cause. Il ne doit JAMAIS trancher tout seul — « Hotels, Restaurants &
#   Leisure » range un casino et une chaîne de restauration sous le même mot ;
# - absent de la table : rien à dire.
#
# Les catégories sont celles de l'écran d'activités, pas une invention locale.
INTERDITE = "interdite"
A_VERIFIER = "a_verifier"

# Vocabulaire FinanceDatabase (`universe.industry`), celui où le sourcing
# commence : 11 secteurs GICS approximés par la communauté, 68 industries.
GICS_INDUSTRIES: dict[str, tuple[str, str]] = {
    "Banks": (INTERDITE, "finance_a_interet"),
    "Thrifts & Mortgage Finance": (INTERDITE, "finance_a_interet"),
    "Consumer Finance": (INTERDITE, "finance_a_interet"),
    "Mortgage Real Estate Investment Trusts (REITs)": (INTERDITE, "finance_a_interet"),
    "Insurance": (INTERDITE, "assurance_conventionnelle"),
    "Tobacco": (INTERDITE, "tabac"),
    "Capital Markets": (A_VERIFIER, "finance_a_interet"),
    "Diversified Financial Services": (A_VERIFIER, "finance_a_interet"),
    "Beverages": (A_VERIFIER, "alcool"),
    "Hotels, Restaurants & Leisure": (A_VERIFIER, "jeux_argent_et_hotellerie"),
    "Leisure Products": (A_VERIFIER, "jeux_argent_et_hotellerie"),
    "Entertainment": (A_VERIFIER, "divertissement"),
    "Media": (A_VERIFIER, "divertissement"),
    "Interactive Media & Services": (A_VERIFIER, "divertissement"),
    "Aerospace & Defense": (A_VERIFIER, "armement"),
    "Food Products": (A_VERIFIER, "viande_non_licite"),
    "Food & Staples Retailing": (A_VERIFIER, "viande_non_licite"),
    "Pharmaceuticals": (A_VERIFIER, "substances"),
    "Industrial Conglomerates": (A_VERIFIER, "conglomerat"),
}

# Vocabulaire du screener mondial (Yahoo). Il ne recouvre presque pas le
# précédent : 7 libellés communs sur 89 (Phase 0 commune §5).
YAHOO_INDUSTRIES: dict[str, tuple[str, str]] = {
    "Credit Services": (INTERDITE, "finance_a_interet"),
    "Mortgage Finance": (INTERDITE, "finance_a_interet"),
    "Insurance Brokers": (INTERDITE, "assurance_conventionnelle"),
    "Tobacco": (INTERDITE, "tabac"),
    "Gambling": (INTERDITE, "jeux_argent"),
    "Resorts & Casinos": (INTERDITE, "jeux_argent"),
    "Asset Management": (A_VERIFIER, "finance_a_interet"),
    "Capital Markets": (A_VERIFIER, "finance_a_interet"),
    "Financial Conglomerates": (A_VERIFIER, "finance_a_interet"),
    "Lodging": (A_VERIFIER, "jeux_argent_et_hotellerie"),
    "Leisure": (A_VERIFIER, "jeux_argent_et_hotellerie"),
    "Restaurants": (A_VERIFIER, "alcool"),
    "Entertainment": (A_VERIFIER, "divertissement"),
    "Electronic Gaming & Multimedia": (A_VERIFIER, "divertissement"),
    "Broadcasting": (A_VERIFIER, "divertissement"),
    "Publishing": (A_VERIFIER, "divertissement"),
    "Confectioners": (A_VERIFIER, "viande_non_licite"),
    "Packaged Foods": (A_VERIFIER, "viande_non_licite"),
    "Farm Products": (A_VERIFIER, "viande_non_licite"),
    "Grocery Stores": (A_VERIFIER, "viande_non_licite"),
    "Food Distribution": (A_VERIFIER, "viande_non_licite"),
    "Conglomerates": (A_VERIFIER, "conglomerat"),
}

# Vocabulaire SIC (SEC), le QUATRIÈME, et le seul d'un régulateur. Bornes de
# divisions dans `app/services/discovery_metrics.SIC_DIVISIONS` ; le code à
# quatre chiffres est déjà stocké dans `discovery_metrics.sic`.
#
# L'intérêt mesurable est la PRÉCISION : là où le GICS dit « Beverages » pour
# un brasseur ET pour un embouteilleur de soda, le SIC distingue 2082 (malt
# beverages) de 2086 (bottled soft drinks). Les codes ci-dessous sont ceux du
# manuel SIC de la SEC, division par division.
SIC_CODES: dict[int, tuple[str, str, str]] = {
    2080: (A_VERIFIER, "alcool", "Beverages"),
    2082: (INTERDITE, "alcool", "Malt Beverages"),
    2084: (INTERDITE, "alcool", "Wines, Brandy & Brandy Spirits"),
    2085: (INTERDITE, "alcool", "Distilled & Blended Liquors"),
    2086: ("", "alcool", "Bottled & Canned Soft Drinks (NON concerné)"),
    2100: (INTERDITE, "tabac", "Tobacco Products"),
    2111: (INTERDITE, "tabac", "Cigarettes"),
    2011: (A_VERIFIER, "viande_non_licite", "Meat Packing Plants"),
    2013: (A_VERIFIER, "viande_non_licite", "Sausages & Other Prepared Meats"),
    3480: (A_VERIFIER, "armement", "Ordnance & Accessories"),
    3484: (A_VERIFIER, "armement", "Small Arms"),
    3489: (A_VERIFIER, "armement", "Ordnance & Accessories, NEC"),
    3760: (A_VERIFIER, "armement", "Guided Missiles & Space Vehicles"),
    3795: (A_VERIFIER, "armement", "Tanks & Tank Components"),
    6020: (INTERDITE, "finance_a_interet", "National Commercial Banks"),
    6021: (INTERDITE, "finance_a_interet", "National Commercial Banks"),
    6022: (INTERDITE, "finance_a_interet", "State Commercial Banks"),
    6035: (INTERDITE, "finance_a_interet", "Savings Institutions, Federally Chartered"),
    6036: (INTERDITE, "finance_a_interet", "Savings Institutions, State Chartered"),
    6099: (A_VERIFIER, "finance_a_interet", "Functions Related To Depository Banking"),
    6141: (INTERDITE, "finance_a_interet", "Personal Credit Institutions"),
    6153: (INTERDITE, "finance_a_interet", "Short-Term Business Credit Institutions"),
    6159: (INTERDITE, "finance_a_interet", "Federal & Federally-Sponsored Credit Agencies"),
    6162: (INTERDITE, "finance_a_interet", "Mortgage Bankers & Loan Correspondents"),
    6189: (A_VERIFIER, "finance_a_interet", "Asset-Backed Securities"),
    6199: (A_VERIFIER, "finance_a_interet", "Finance Services"),
    6311: (INTERDITE, "assurance_conventionnelle", "Life Insurance"),
    6321: (INTERDITE, "assurance_conventionnelle", "Accident & Health Insurance"),
    6324: (INTERDITE, "assurance_conventionnelle", "Hospital & Medical Service Plans"),
    6331: (INTERDITE, "assurance_conventionnelle", "Fire, Marine & Casualty Insurance"),
    6351: (INTERDITE, "assurance_conventionnelle", "Surety Insurance"),
    6361: (INTERDITE, "assurance_conventionnelle", "Title Insurance"),
    6399: (INTERDITE, "assurance_conventionnelle", "Insurance Carriers, NEC"),
    6411: (INTERDITE, "assurance_conventionnelle", "Insurance Agents, Brokers & Service"),
    7011: (A_VERIFIER, "jeux_argent_et_hotellerie", "Hotels & Motels"),
    7948: (A_VERIFIER, "jeux_argent", "Racing, Including Track Operation"),
    7990: (A_VERIFIER, "jeux_argent", "Services-Amusement & Recreation"),
    7993: (INTERDITE, "jeux_argent", "Coin-Operated Amusement Devices"),
    7999: (A_VERIFIER, "jeux_argent", "Services-Amusement & Recreation, NEC"),
    5810: (A_VERIFIER, "alcool", "Retail-Eating & Drinking Places"),
    5812: (A_VERIFIER, "alcool", "Retail-Eating Places"),
    5813: (INTERDITE, "alcool", "Retail-Drinking Places (Alcoholic Beverages)"),
    5182: (INTERDITE, "alcool", "Wholesale-Wine & Distilled Alcoholic Beverages"),
}

# LES 68 INDUSTRIES RÉELLEMENT SERVIES PAR `/api/v1/screener/options` en
# production, relevées le **2026-11-01** par l'outil MCP `screener_options`
# (instantané d'univers du 2026-08-02).
#
# Elles sont écrites ici parce que c'est la SEULE façon de mesurer la DÉRIVE du
# vocabulaire amont sans accès à la base : l'API exige une clé, et la clé n'est
# pas dans l'environnement de mesure. Avec `FINTERMINAL_API_BASE` et
# `FINTERMINAL_API_KEY` posées, la sous-mesure `derive` relit la liste en ligne
# et cette constante ne sert que de témoin daté.
SCREENER_INDUSTRIES_SERVIES_2026_11_01: tuple[str, ...] = (
    "Aerospace & Defense",
    "Air Freight & Logistics",
    "Airlines",
    "Auto Components",
    "Automobiles",
    "Banks",
    "Beverages",
    "Biotechnology",
    "Building Products",
    "Capital Markets",
    "Chemicals",
    "Commercial Services & Supplies",
    "Communications Equipment",
    "Construction & Engineering",
    "Construction Materials",
    "Consumer Finance",
    "Containers & Packaging",
    "Distributors",
    "Diversified Consumer Services",
    "Diversified Financial Services",
    "Diversified Telecommunication Services",
    "Electric Utilities",
    "Electrical Equipment",
    "Electronic Equipment, Instruments & Components",
    "Energy Equipment & Services",
    "Entertainment",
    "Equity Real Estate Investment Trusts (REITs)",
    "Food & Staples Retailing",
    "Food Products",
    "Gas Utilities",
    "Health Care Equipment & Supplies",
    "Health Care Providers & Services",
    "Health Care Technology",
    "Hotels, Restaurants & Leisure",
    "Household Durables",
    "Household Products",
    "IT Services",
    "Independent Power and Renewable Electricity Producers",
    "Industrial Conglomerates",
    "Insurance",
    "Interactive Media & Services",
    "Internet & Direct Marketing Retail",
    "Leisure Products",
    "Life Sciences Tools & Services",
    "Machinery",
    "Marine",
    "Media",
    "Metals & Mining",
    "Mortgage Real Estate Investment Trusts (REITs)",
    "Multi-Utilities",
    "Multiline Retail",
    "Oil, Gas & Consumable Fuels",
    "Paper & Forest Products",
    "Personal Products",
    "Pharmaceuticals",
    "Professional Services",
    "Real Estate Management & Development",
    "Road & Rail",
    "Semiconductors & Semiconductor Equipment",
    "Software",
    "Specialty Retail",
    "Technology Hardware, Storage & Peripherals",
    "Textiles, Apparel & Luxury Goods",
    "Thrifts & Mortgage Finance",
    "Tobacco",
    "Trading Companies & Distributors",
    "Transportation Infrastructure",
    "Water Utilities",
    "Wireless Telecommunication Services",
)

# Les 11 secteurs GICS servis, relevés le même jour par le même outil. Ils sont
# là pour le contraste : c'est l'axe qui N'A PAS bougé.
SCREENER_SECTEURS_SERVIS_2026_11_01: tuple[str, ...] = (
    "Communication Services",
    "Consumer Discretionary",
    "Consumer Staples",
    "Energy",
    "Financials",
    "Health Care",
    "Industrials",
    "Information Technology",
    "Materials",
    "Real Estate",
    "Utilities",
)

# Les lignes réellement détenues, pour que le filtre soit jugé sur elles aussi.
PORTEFEUILLE = ("RIO", "AIXA", "EOG", "VOXR", "CRWD", "NVO")

results: dict[str, Any] = {}


def _write(text: str) -> None:
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _cache() -> Path:
    """Le dossier de téléchargement, jamais le répertoire courant.

    `Path("")` vaut `Path(".")`, qui est VRAI : `Path(os.environ.get(..., ""))
    or defaut` ne rend jamais le défaut, et la première version de
    `measure_universe_isin` a ainsi déversé 109 Mo à la racine du dépôt.
    """
    override = os.environ.get("PHASE0_DL_DIR", "").strip()
    base = Path(override) if override else Path.home() / ".cache" / "finterminal-phase0" / "fdb"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _lignes_amont() -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Les lignes des 88 CSV, avec leur secteur et leur industrie.

    C'est la source EXACTE d'`universe.sector` et `universe.industry` : la
    mesure porte donc sur ce que l'ingestion écrit, pas sur une autre lecture
    du même monde. Écart connu et nommé : `universe` garde les lignes que
    l'amont a retirées depuis (127 143 contre 121 559 aujourd'hui).
    """
    cache = _cache()
    lignes: list[dict[str, str]] = []
    stats: dict[str, Any] = {"fichiers": 0, "octets": 0}
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        reponse = client.get(API_LIST, headers={"Accept": "application/vnd.github+json"})
        reponse.raise_for_status()
        noms = sorted(f["name"] for f in reponse.json() if f["name"].endswith(".csv"))
        for nom in noms:
            dest = cache / nom
            if not dest.exists() or dest.stat().st_size < 10:
                téléchargé = client.get(f"{BASE}/{nom}")
                téléchargé.raise_for_status()
                dest.write_bytes(téléchargé.content)
            stats["fichiers"] += 1
            stats["octets"] += dest.stat().st_size
            data = dest.read_text(encoding="utf-8", errors="replace")
            for row in csv.DictReader(io.StringIO(data)):
                lignes.append(
                    {
                        "symbol": (row.get("symbol") or "").strip(),
                        "name": (row.get("name") or "").strip(),
                        "sector": (row.get("sector") or "").strip(),
                        "industry": (row.get("industry") or "").strip(),
                        "country": (row.get("country") or "").strip(),
                    }
                )
    stats["lignes"] = len(lignes)
    return lignes, stats


def _api(chemin: str) -> dict[str, Any] | None:
    """Un GET sur notre propre API. `None` si l'adresse n'est pas configurée.

    La clé est lue et envoyée, jamais journalisée : `FINTERMINAL_API_KEY` part
    déjà dans le bundle du front, mais une mesure n'a aucune raison de
    l'imprimer.
    """
    base = os.environ.get("FINTERMINAL_API_BASE", "").strip().rstrip("/")
    if not base:
        return None
    clé = os.environ.get("FINTERMINAL_API_KEY", "").strip()
    en_tetes = {"X-FinTerminal-Key": clé} if clé else {}
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        reponse = client.get(f"{base}{chemin}", headers=en_tetes)
        reponse.raise_for_status()
        return reponse.json()


def measure_taxonomies() -> list[dict[str, str]]:
    """Combien de vocabulaires d'activité, et quelle couverture chacun ?"""
    lignes, stats = _lignes_amont()
    industries = Counter(l["industry"] for l in lignes if l["industry"])
    secteurs = Counter(l["sector"] for l in lignes if l["sector"])
    sans_industrie = sum(1 for l in lignes if not l["industry"])

    screener = _api("/api/v1/screener/options") or {}
    mondial = _api("/api/v1/screener/global/options") or {}
    divisions = screener.get("sic_divisions") or []

    out = {
        "amont": stats,
        "financedatabase": {
            "secteurs_distincts": len(secteurs),
            "industries_distinctes": len(industries),
            "lignes_sans_industrie": sans_industrie,
            "couverture_pct": (
                round(100 * (len(lignes) - sans_industrie) / len(lignes), 2) if lignes else None
            ),
            "industries_servies_par_le_screener": len(screener.get("industry") or []),
            "secteurs_servis_par_le_screener": len(screener.get("sector") or []),
        },
        "yahoo_mondial": {
            "industries_utilisables": len(mondial.get("industries") or []),
            "industries_declarees_mais_vides": len(
                mondial.get("industries_declared_but_empty") or []
            ),
            "secteurs": len(mondial.get("sectors") or []),
        },
        "sic_sec": {
            "divisions_presentes": len(divisions),
            "emetteurs_avec_une_division": sum(int(d.get("count") or 0) for d in divisions),
            "detail": {d.get("letter"): d.get("count") for d in divisions},
        },
        "recouvrement_des_vocabulaires": {},
    }
    fdb = set(screener.get("industry") or industries)
    yah = set(mondial.get("industries") or [])
    vides = set(mondial.get("industries_declared_but_empty") or [])
    out["recouvrement_des_vocabulaires"] = {
        "communs_fdb_et_yahoo_utilisables": sorted(fdb & yah),
        "communs_fdb_et_yahoo_vides": sorted(fdb & vides),
        "intersection_utilisables_et_vides": sorted(yah & vides),
    }
    results["taxonomies"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))
    return lignes


def measure_ecran(lignes: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    """Ce que la table candidate attrape, libellé par libellé."""
    if lignes is None:
        lignes, _ = _lignes_amont()
    par_industrie = Counter(l["industry"] for l in lignes if l["industry"])

    détail = []
    totaux = Counter()
    for libellé, (niveau, catégorie) in sorted(GICS_INDUSTRIES.items()):
        n = par_industrie.get(libellé, 0)
        détail.append(
            {"industrie": libellé, "niveau": niveau, "categorie": catégorie, "lignes": n}
        )
        totaux[niveau] += n
    inconnues = [k for k in GICS_INDUSTRIES if k not in par_industrie]

    mondial = _api("/api/v1/screener/global/options") or {}
    utilisables = set(mondial.get("industries") or [])
    vides = set(mondial.get("industries_declared_but_empty") or [])
    yahoo_état = {
        libellé: (
            "utilisable"
            if libellé in utilisables
            else "declaree_mais_vide"
            if libellé in vides
            else "absente"
        )
        for libellé in YAHOO_INDUSTRIES
    }

    out = {
        "financedatabase": {
            "libelles_dans_la_table": len(GICS_INDUSTRIES),
            "libelles_absents_de_l_amont": inconnues,
            "lignes_interdite": totaux[INTERDITE],
            "lignes_a_verifier": totaux[A_VERIFIER],
            "lignes_totales": sum(par_industrie.values()),
            "part_interdite_pct": (
                round(100 * totaux[INTERDITE] / sum(par_industrie.values()), 2)
                if par_industrie
                else None
            ),
            "detail": détail,
        },
        "yahoo_mondial": {
            "libelles_dans_la_table": len(YAHOO_INDUSTRIES),
            "etat_de_chaque_libelle": yahoo_état,
            "filtrables": sorted(k for k, v in yahoo_état.items() if v == "utilisable"),
            "non_filtrables": sorted(k for k, v in yahoo_état.items() if v != "utilisable"),
        },
        "sic_sec": {
            "codes_dans_la_table": len(SIC_CODES),
            "interdite": sorted(k for k, v in SIC_CODES.items() if v[0] == INTERDITE),
            "a_verifier": sorted(k for k, v in SIC_CODES.items() if v[0] == A_VERIFIER),
            "temoin_non_concerne": sorted(k for k, v in SIC_CODES.items() if not v[0]),
        },
    }
    results["ecran"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))
    return lignes


def measure_pieges(lignes: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    """Les faux positifs et les trous, mesurés plutôt que supposés."""
    if lignes is None:
        lignes, _ = _lignes_amont()

    # 1. La finance islamique est classée « Banks » comme n'importe quelle
    #    banque : un filtre sectoriel l'écarte, et c'est un FAUX POSITIF.
    mots = ("islamic", "takaful", "shariah", "sharia", "syariah", "islami")
    islamiques = [
        l for l in lignes if any(m in l["name"].casefold() for m in mots)
    ]
    par_industrie_islamique = Counter(l["industry"] or "(vide)" for l in islamiques)
    écartées = [
        l
        for l in islamiques
        if GICS_INDUSTRIES.get(l["industry"], ("", ""))[0] == INTERDITE
    ]

    # 2. Les libellés qui MÉLANGENT : combien de lignes un `a_verifier` porte.
    mélanges = {
        libellé: sum(1 for l in lignes if l["industry"] == libellé)
        for libellé, (niveau, _) in GICS_INDUSTRIES.items()
        if niveau == A_VERIFIER
    }

    # 3. Le trou : aucune industrie publiée. Un filtre ne peut rien en dire.
    sans = [l for l in lignes if not l["industry"]]
    sans_pays = Counter(l["country"] or "(vide)" for l in sans).most_common(8)

    out = {
        "finance_islamique": {
            "lignes_dont_le_nom_la_nomme": len(islamiques),
            "ecartees_par_un_libelle_interdite": len(écartées),
            "par_industrie": dict(par_industrie_islamique.most_common(10)),
            "exemples_ecartes": [
                {"symbol": l["symbol"], "name": l["name"], "industry": l["industry"]}
                for l in écartées[:10]
            ],
        },
        "libelles_qui_melangent": dict(sorted(mélanges.items(), key=lambda kv: -kv[1])),
        "sans_industrie": {
            "lignes": len(sans),
            "part_pct": round(100 * len(sans) / len(lignes), 2) if lignes else None,
            "par_pays": dict(sans_pays),
        },
    }
    results["pieges"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))
    return lignes


def measure_portefeuille(lignes: list[dict[str, str]] | None = None) -> None:
    """Ce que le filtre dirait des lignes réellement détenues."""
    if lignes is None:
        lignes, _ = _lignes_amont()
    par_symbole = {l["symbol"]: l for l in lignes}
    détail = []
    for symbole in PORTEFEUILLE:
        ligne = par_symbole.get(symbole)
        industrie = (ligne or {}).get("industry") or None
        niveau = GICS_INDUSTRIES.get(industrie or "", ("", ""))[0] or None
        détail.append(
            {
                "symbole": symbole,
                "present_en_amont": ligne is not None,
                "industrie": industrie,
                "niveau": niveau,
            }
        )
    profils = {}
    for symbole in PORTEFEUILLE:
        payload = _api(f"/api/v1/ticker/{symbole}/profile")
        if payload is None:
            break
        data = payload.get("data") or {}
        if isinstance(data, list):
            data = data[0] if data else {}
        profils[symbole] = {
            "source": payload.get("source"),
            "industry": data.get("industry"),
            "sector": data.get("sector"),
        }
    out = {"univers": détail, "fiches": profils}
    results["portefeuille"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))


def measure_derive(lignes: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    """Le vocabulaire d'industrie a-t-il BOUGÉ entre l'instantané servi et l'amont ?

    C'est la mesure qui décide de la conception du lot. Une table d'écran écrite
    contre les libellés servis aujourd'hui échouerait **en silence** le jour où
    l'amont les renomme : un libellé qui n'existe plus ne rapproche aucune ligne,
    donc le filtre cesse d'écarter les banques sans qu'aucune erreur ne soit
    levée. Exactement la famille du défaut qu'`EXPECTED_COLUMNS` attrape pour
    l'ISIN et que l'extracteur OHCHR attrape en se vérifiant contre 214.
    """
    if lignes is None:
        lignes, _ = _lignes_amont()
    amont_ind = {l["industry"] for l in lignes if l["industry"]}
    amont_sec = {l["sector"] for l in lignes if l["sector"]}

    servi = _api("/api/v1/screener/options") or {}
    servies = tuple(servi.get("industry") or SCREENER_INDUSTRIES_SERVIES_2026_11_01)
    secteurs_servis = tuple(servi.get("sector") or SCREENER_SECTEURS_SERVIS_2026_11_01)
    origine = "api" if servi.get("industry") else "temoin_date_2026_11_01"

    disparus = sorted(set(servies) - amont_ind)
    apparus = sorted(amont_ind - set(servies))
    par_industrie = Counter(l["industry"] for l in lignes if l["industry"])

    # Ce que la dérive coûte à la table d'écran : les libellés de la table qui
    # n'existent PLUS en amont n'attraperont plus rien au prochain refresh.
    table_morte = {
        libellé: GICS_INDUSTRIES[libellé][1]
        for libellé in GICS_INDUSTRIES
        if libellé not in amont_ind
    }
    out = {
        "origine_de_la_liste_servie": origine,
        "industries_servies": len(servies),
        "industries_en_amont": len(amont_ind),
        "industries_disparues_de_l_amont": disparus,
        "industries_apparues_en_amont": apparus,
        "lignes_portees_par_les_apparues": {k: par_industrie[k] for k in apparus},
        "secteurs_servis": len(secteurs_servis),
        "secteurs_en_amont": len(amont_sec),
        "secteurs_identiques": sorted(set(secteurs_servis)) == sorted(amont_sec),
        "libelles_de_la_table_d_ecran_devenus_MORTS": table_morte,
        "part_de_la_table_devenue_morte_pct": (
            round(100 * len(table_morte) / len(GICS_INDUSTRIES), 2) if GICS_INDUSTRIES else None
        ),
    }
    results["derive"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))
    return lignes


def main(argv: list[str]) -> int:
    demandées = [a for a in argv if not a.startswith("-")] or [
        "taxonomies",
        "derive",
        "ecran",
        "pieges",
        "portefeuille",
    ]
    lignes: list[dict[str, str]] | None = None
    for nom in demandées:
        _write(f"\n===== {nom} =====")
        if nom == "taxonomies":
            lignes = measure_taxonomies()
        elif nom == "derive":
            lignes = measure_derive(lignes)
        elif nom == "ecran":
            lignes = measure_ecran(lignes)
        elif nom == "pieges":
            lignes = measure_pieges(lignes)
        elif nom == "portefeuille":
            measure_portefeuille(lignes)
        else:
            _write(f"sous-mesure inconnue : {nom}")
            return 2
    dest = Path("docs/phase0/filtre-sectoriel-mesures.json")
    if dest.parent.is_dir():
        ancien: dict[str, Any] = {}
        if dest.exists():
            try:
                ancien = json.loads(dest.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                ancien = {}
        ancien.update(results)
        dest.write_text(json.dumps(ancien, ensure_ascii=False, indent=2), encoding="utf-8")
        _write(f"\nmesures écrites dans {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

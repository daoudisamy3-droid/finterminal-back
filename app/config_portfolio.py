"""Mapping entre les tickers du portfolio et leurs indices / commodities de référence.

Permet d'afficher les corrélations marchés sur les pages /portfolio côté front.
À enrichir manuellement quand de nouvelles positions sont ajoutées.
"""

from __future__ import annotations

# Ticker portfolio (stocké en DB, ex: "AIXA") -> ticker yfinance de l'indice de référence.
PORTFOLIO_INDEX_MAPPING: dict[str, str] = {
    "RIO": "^FTSE",      # Rio Tinto cotée Londres → FTSE 100
    "EOG": "^GSPC",      # EOG Resources cotée NY → S&P 500
    "AIXA": "^GDAXI",    # Aixtron cotée XETRA → DAX
    "VOXR": "^GSPC",     # Vox Royalty → S&P 500 (large cap US)
    "NVDA": "^IXIC",     # NVIDIA → NASDAQ Composite
    "SAP.DE": "^GDAXI",  # SAP → DAX
}

# Ticker portfolio -> liste de tickers commodities corrélés (max 3).
PORTFOLIO_COMMODITY_MAPPING: dict[str, list[str]] = {
    "RIO": ["HG=F", "GC=F"],          # Minier diversifié → cuivre, or
    "EOG": ["CL=F", "BZ=F", "NG=F"],  # Pétrolier US → WTI, Brent, gaz
    "VOXR": ["GC=F", "SI=F"],         # Royalty mining → or, argent
    "AIXA": [],
    "NVDA": [],
    "SAP.DE": [],
}

# Noms d'affichage humains pour le front.
INDEX_DISPLAY_NAMES: dict[str, str] = {
    "^GSPC": "S&P 500",
    "^IXIC": "NASDAQ",
    "^DJI": "Dow Jones",
    "^RUT": "Russell 2000",
    "^VIX": "VIX",
    "^FCHI": "CAC 40",
    "^GDAXI": "DAX",
    "^FTSE": "FTSE 100",
    "^STOXX50E": "Euro Stoxx 50",
    "^N225": "Nikkei 225",
    "^HSI": "Hang Seng",
    "^KS11": "KOSPI",
    "^AXJO": "ASX 200",
    "^AEX": "AEX",
    "FTSEMIB.MI": "FTSE MIB",
    "^IBEX": "IBEX 35",
    "^SSMI": "SMI",
    "^GSPTSE": "S&P/TSX Composite",
    "^OMX": "OMX Stockholm 30",
}

# --- Indice de référence d'un TITRE (`risk-metrics` et `macro-context`) -------
#
# Règle EXPLICITE, servie dans le payload, jamais une heuristique silencieuse.
# Trois étages, dans cet ordre, et le payload dit lequel a tranché
# (`benchmark.selection`) :
#
# 1. l'appelant (`?benchmark=`) ;
# 2. `PORTFOLIO_INDEX_MAPPING` ci-dessus, pour les lignes du portefeuille — y
#    compris via le symbole de cotation (`AIXA.DE` retrouve `AIXA`) ;
# 3. cette table, indexée par le champ `market` que yfinance sert pour le
#    titre. `market` et non le suffixe du symbole : c'est une donnée servie,
#    lisible dans `get_info`, là où un suffixe se devine (`BRK-B`, `BTC-USD`
#    n'ont pas de point et ne sont pas pour autant du même marché).
#
# Chaque symbole a été sondé chez yfinance le 2026-09-17 (5 séances rendues,
# devise et fuseau relevés, cf. `docs/phase0/risk-performance.md`). Un marché
# absent de la table n'a PAS d'indice : le bloc de régression sort `null` avec
# `no_benchmark_rule`, et le reste du payload vit.
MARKET_INDEX_RULE: dict[str, str] = {
    "us_market": "^GSPC",
    "gb_market": "^FTSE",
    "de_market": "^GDAXI",
    "fr_market": "^FCHI",
    "nl_market": "^AEX",
    "it_market": "FTSEMIB.MI",
    "es_market": "^IBEX",
    "ch_market": "^SSMI",
    "jp_market": "^N225",
    "hk_market": "^HSI",
    "ca_market": "^GSPTSE",
    "au_market": "^AXJO",
    "kr_market": "^KS11",
    "se_market": "^OMX",
}

COMMODITY_DISPLAY_NAMES: dict[str, str] = {
    "GC=F": "Or",
    "SI=F": "Argent",
    "CL=F": "WTI",
    "BZ=F": "Brent",
    "NG=F": "Gaz naturel",
    "HG=F": "Cuivre",
    "ZW=F": "Blé",
    "ZC=F": "Maïs",
    "PL=F": "Platine",
}


def get_index_for_ticker(ticker: str | None) -> str | None:
    """Retourne le ticker indice de référence ou None."""
    if not ticker:
        return None
    return PORTFOLIO_INDEX_MAPPING.get(ticker.upper())


def get_commodities_for_ticker(ticker: str | None) -> list[str]:
    """Retourne la liste des commodities corrélées (peut être vide)."""
    if not ticker:
        return []
    return list(PORTFOLIO_COMMODITY_MAPPING.get(ticker.upper(), []))


def index_display_name(symbol: str) -> str:
    return INDEX_DISPLAY_NAMES.get(symbol, symbol)


def commodity_display_name(symbol: str) -> str:
    return COMMODITY_DISPLAY_NAMES.get(symbol, symbol)


# --- Benchmark du portefeuille ------------------------------------------------
#
# Le comparateur du DCA (`/api/v1/portfolio/benchmark`). Il vit ICI, dans un
# fichier édité par PR, versionné et revu — pas dans une table. C'est la même
# réponse qu'à l'item 24 sur la cible d'allocation, et pour la même raison :
# `transactions` est la SEULE table non reconstructible du dépôt, sans
# migration ni sauvegarde automatique, et en ajouter une seconde doublerait ce
# risque pour trois constantes.
#
# ## Pourquoi ISDW.L, mesuré (Phase 0 §3.4)
#
#     symbole   1re séance   séances   dev.   libellé
#     ISDW.L    2008-01-02      4708   USD    iShares MSCI World Islamic UCITS
#     SPUS      2019-12-18      1677   USD    SP Funds S&P 500 Sharia
#
# **18,6 ans contre 6,7.** ISDW.L traverse 2008, 2020 et 2022 — les trois
# seuls régimes qui rendent une comparaison de risque instructive. Et son
# PÉRIMÈTRE colle : le portefeuille tient du UK, du DE, du US et du CA, donc il
# est mondial ; le comparer au S&P 500 Sharia mesurerait surtout un écart
# géographique. Sur la fenêtre exploitée (5 ans), ISDW.L affiche **0,4 % de
# clôtures plates** contre 1,5 % pour SPUS.
#
# ## Deux pièges, tous deux mesurés — ne pas « corriger » par intuition
#
# 1. **`ISWD.L` est le MÊME FONDS coté en PENCE (`GBp`).** Le confondre avec
#    `ISDW.L` introduit un facteur ~100 ET un change GBP que ce dépôt ne câble
#    pas. C'est pourquoi `currency` est déclarée ici et contrôlée au calcul :
#    une devise hors EUR/USD est REFUSÉE avec sa raison, jamais convertie au
#    taux du dollar.
# 2. **Aucune ligne EUR n'existe.** Testées et absentes : `ISDW.AS`, `ISDW.MI`,
#    `ISDW.SW`, `ISDW.PA`, `IGDA.MI/DE/AS`, `ISDU.MI/AS`, `ISDE.MI`, `WSRI.DE`,
#    `IISW.DE`, `ISLM.MI/L`. Le seul `.DE` qui répond, `IUSL.DE`, est du
#    *Sustainability screened* — de l'ESG, pas du Sharia. **La conversion est
#    donc obligatoire quel que soit le choix.**
#
# `ISDW.AS` et `ISDW.MI` lèvent d'ailleurs `AttributeError` et non un 404 : le
# défaut amont yfinance documenté dans `CLAUDE.md`. Toute sonde de symbole
# benchmark attrape `Exception`, jamais un statut.
PORTFOLIO_BENCHMARK: dict[str, str] = {
    "symbol": "ISDW.L",
    "currency": "USD",
    "name": "iShares MSCI World Islamic UCITS ETF USD",
    # Le calendrier PUBLIÉ de sa place (exchange_calendars), pour séparer un
    # férié de Londres d'une clôture en retard (D91).
    "exchange_calendar": "XLON",
    "rationale": (
        "MSCI World Islamic, USD, 4 708 séances depuis 2008 : périmètre mondial "
        "comme le portefeuille, et trois régimes de marché traversés. SPUS "
        "(S&P 500 Sharia, 2019) est plus court et plus étroit."
    ),
}

# Devises que le comparateur sait convertir. Même contrainte, et même raison,
# que `CURRENCIES` dans `app/routes/portfolio.py` : le seul taux câblé est
# EUR/USD, et accepter une devise de plus reviendrait à lui appliquer le taux
# du dollar en silence.
BENCHMARK_SUPPORTED_CURRENCIES: tuple[str, ...] = ("EUR", "USD")

# Devises qu'une transaction peut porter, saisie comme import (D64). Même
# raison : un seul taux câblé.
TRANSACTION_CURRENCIES: tuple[str, ...] = ("EUR", "USD")

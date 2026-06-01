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

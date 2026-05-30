"""Classification rapide d'un ticker (US vs marchés internationaux).

Sert UNIQUEMENT à optimiser le routing (skip d'office les sources qui ne
couvrent pas les internationaux, ex: Finnhub free). Le ticker stocké et
affiché reste inchangé.

NOTE : la fonction `is_us_ticker` ici est distincte de `app.routing.is_us_ticker`
qui utilise une regex stricte 1-5 lettres (limitation MVP pour BRK.B etc.).
Ici on classe par suffixe : un ticker sans suffixe non-US est considéré US.
"""

from __future__ import annotations

# Suffixes Yahoo Finance des marchés non-US (couverture large mais pas exhaustive).
NON_US_SUFFIXES: set[str] = {
    # Europe
    ".DE", ".F",  # XETRA, Francfort (Allemagne)
    ".PA",        # Euronext Paris (France)
    ".AS",        # Euronext Amsterdam (Pays-Bas)
    ".BR",        # Euronext Bruxelles (Belgique)
    ".LS",        # Euronext Lisbonne (Portugal)
    ".MI",        # Borsa Italiana (Italie)
    ".MC",        # BME Madrid (Espagne)
    ".L",         # London Stock Exchange (UK)
    ".SW", ".VX", # SIX Swiss Exchange
    ".ST",        # Stockholm
    ".HE",        # Helsinki
    ".CO",        # Copenhague
    ".OL",        # Oslo
    ".WA",        # Varsovie
    ".VI",        # Vienne
    ".IR",        # Dublin
    ".AT",        # Athènes
    # Amériques (hors NYSE/NASDAQ/AMEX)
    ".TO", ".V",  # Toronto, TSX Venture
    ".SA",        # São Paulo
    ".MX",        # Mexico
    # Asie-Pacifique
    ".T",         # Tokyo
    ".HK",        # Hong Kong
    ".SS", ".SZ", # Shanghai, Shenzhen
    ".KS", ".KQ", # KOSPI, KOSDAQ
    ".AX",        # Australie
    ".NS", ".BO", # NSE / BSE (Inde)
    ".SI",        # Singapour
    ".TW", ".TWO",# Taïwan
    # Moyen-Orient
    ".TA",        # Tel Aviv
}


def is_us_ticker(ticker: str | None) -> bool:
    """True si le ticker est probablement coté US (NYSE/NASDAQ/AMEX).

    Heuristique : aucun suffixe non-US connu. Insensible à la casse.
    AAPL, MSFT, RIO → True ; AIXA.DE, LVMH.PA, 7203.T → False.
    Pour `None` ou chaîne vide → False (cas dégénéré).
    """
    if not ticker:
        return False
    t = ticker.strip().upper()
    if not t:
        return False
    for suffix in NON_US_SUFFIXES:
        if t.endswith(suffix):
            return False
    return True

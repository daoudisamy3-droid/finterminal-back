"""Politiques de routing par famille de données. Ordre = priorité décroissante.

Sert au routeur multi-source (`try_sources_chain`). Chaque famille liste les
sources à essayer dans l'ordre ; on retourne dès qu'une source répond.
"""

from __future__ import annotations

ROUTING_POLICY: dict[str, list[str]] = {
    # News : Finnhub d'abord (qualité supérieure), FMP en backup, TwelveData en dernier.
    "news": ["finnhub", "fmp", "twelvedata"],
    # Quote : FMP prioritaire (format historique attendu par le front), backups en plus.
    "quote": ["fmp", "yfinance", "twelvedata"],
    # OHLCV daily : FMP prioritaire (déjà câblé), yfinance et TwelveData en backup.
    "ohlcv_daily": ["fmp", "yfinance", "twelvedata"],
    # Earnings calendar : Finnhub meilleur que FMP (couverture mondiale).
    "earnings_calendar": ["finnhub", "fmp"],
    # Macro US : FRED uniquement (illimité).
    "macro_us": ["fred"],
    # Marchés globaux (indices, forex, commodities) : yfinance prioritaire
    # (TwelveData free ne couvre pas les indices), TwelveData en backup.
    "markets_global": ["yfinance", "twelvedata"],
    # IPO calendar : Finnhub uniquement (gratuit).
    "ipo_calendar": ["finnhub"],
    # Holders 13F : FMP agrégat primaire (positions-summary), yfinance fallback
    # pour l'agrégat ET source unique du top détenteurs. US-only (couverture SEC).
    # Politique consommée directement par app.services.holders (pas via try_sources_chain).
    "holders": ["fmp", "yfinance"],
    # Short interest : FINRA est la source unique et le restera. Aucune autre
    # source publique ne publie les positions courtes déclarées sous Rule 4560 ;
    # les agrégateurs commerciaux ne font que republier ce même dépôt.
    "short_interest": ["finra"],
}

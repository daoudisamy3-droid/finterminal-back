"""Mapping ticker portfolio -> ticker de cotation yfinance.

Sert UNIQUEMENT à récupérer le prix live d'une position. N'altère jamais
le ticker stocké en DB ni affiché dans la réponse API.

Mapping EXPLICITE (pas de règle automatique devise -> suffixe : faux pour
.PA françaises, .AS néerlandaises, etc.). À étendre au fil des positions,
en se basant sur l'ISIN / la bourse réelle de cotation.
"""

from __future__ import annotations

PORTFOLIO_TICKER_TO_QUOTE: dict[str, str] = {
    "AIXA": "AIXA.DE",  # Aixtron SE, XETRA (ISIN DE000A0WMPJ6)
    # ajouter ici les futures positions EU si besoin (ex: "MC": "MC.PA")
}


def resolve_quote_ticker(portfolio_ticker: str) -> str:
    """Ticker à utiliser pour le prix live. Identité si non mappé."""
    return PORTFOLIO_TICKER_TO_QUOTE.get(portfolio_ticker.upper(), portfolio_ticker)

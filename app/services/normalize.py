"""Normalisation des réponses des sources de fallback vers le format FMP.

Objectif : les endpoints migrés (news, quote, earnings-calendar) renvoient
EXACTEMENT la même structure JSON quelle que soit la source qui a répondu,
pour que le front ne voie aucune différence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _iso_from_unix(ts: Any) -> str | None:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
    except (ValueError, OSError, TypeError):
        return None


def finnhub_news_to_fmp(items: list[dict] | None, symbol: str) -> list[dict]:
    """Mappe une liste de news Finnhub vers le format FMP.

    FMP : {symbol, publishedDate, title, image, site, text, url}
    """
    if not items:
        return []
    out: list[dict] = []
    for it in items:
        out.append(
            {
                "symbol": symbol,
                "publishedDate": _iso_from_unix(it.get("datetime")),
                "title": it.get("headline"),
                "image": it.get("image"),
                "site": it.get("source"),
                "text": it.get("summary"),
                "url": it.get("url"),
            }
        )
    return out


def yfinance_quote_to_fmp(info: dict | None, symbol: str) -> list[dict]:
    """Mappe un .info yfinance vers le format FMP quote (liste à 1 objet)."""
    if not info:
        return []
    return [
        {
            "symbol": symbol,
            "name": info.get("shortName") or info.get("longName"),
            "price": info.get("currentPrice") or info.get("regularMarketPrice"),
            "changePercentage": info.get("regularMarketChangePercent"),
            "change": info.get("regularMarketChange"),
            "dayLow": info.get("dayLow"),
            "dayHigh": info.get("dayHigh"),
            "yearHigh": info.get("fiftyTwoWeekHigh"),
            "yearLow": info.get("fiftyTwoWeekLow"),
            "marketCap": info.get("marketCap"),
            "volume": info.get("volume") or info.get("regularMarketVolume"),
            "avgVolume": info.get("averageVolume"),
            "open": info.get("open") or info.get("regularMarketOpen"),
            "previousClose": info.get("previousClose")
            or info.get("regularMarketPreviousClose"),
        }
    ]


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def twelvedata_quote_to_fmp(quote: dict | None, symbol: str) -> list[dict]:
    """Mappe une quote TwelveData vers le format FMP quote (liste à 1 objet)."""
    if not quote:
        return []
    week52 = quote.get("fifty_two_week") or {}
    return [
        {
            "symbol": symbol,
            "name": quote.get("name"),
            "price": _to_float(quote.get("close")),
            "changePercentage": _to_float(quote.get("percent_change")),
            "change": _to_float(quote.get("change")),
            "dayLow": _to_float(quote.get("low")),
            "dayHigh": _to_float(quote.get("high")),
            "yearHigh": _to_float(week52.get("high")),
            "yearLow": _to_float(week52.get("low")),
            "marketCap": None,
            "volume": _to_float(quote.get("volume")),
            "avgVolume": _to_float(quote.get("average_volume")),
            "open": _to_float(quote.get("open")),
            "previousClose": _to_float(quote.get("previous_close")),
        }
    ]


def twelvedata_market_entry(quote: dict | None) -> dict | None:
    """Normalise une quote TwelveData pour /markets/* (indices/forex/commodities).

    Format de sortie : {symbol, name, price, change, percent_change, currency}.
    """
    if not quote:
        return None
    return {
        "symbol": quote.get("symbol"),
        "name": quote.get("name") or quote.get("symbol"),
        "price": _to_float(quote.get("close")),
        "change": _to_float(quote.get("change")),
        "percent_change": _to_float(quote.get("percent_change")),
        "currency": quote.get("currency"),
    }


def finnhub_earnings_to_fmp(payload: dict | None) -> list[dict]:
    """Mappe le calendrier earnings Finnhub vers le format FMP earnings-surprises."""
    if not payload:
        return []
    items = payload.get("earningsCalendar") or []
    out: list[dict] = []
    for it in items:
        out.append(
            {
                "date": it.get("date"),
                "symbol": it.get("symbol"),
                "actualEarningResult": it.get("epsActual"),
                "estimatedEarning": it.get("epsEstimate"),
                "revenueActual": it.get("revenueActual"),
                "revenueEstimate": it.get("revenueEstimate"),
                "quarter": it.get("quarter"),
                "year": it.get("year"),
            }
        )
    return out

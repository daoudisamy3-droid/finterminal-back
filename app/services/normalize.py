"""Normalisation des réponses des sources de fallback vers le format FMP.

Objectif : les endpoints migrés (news, quote, earnings-calendar) renvoient
EXACTEMENT la même structure JSON quelle que soit la source qui a répondu,
pour que le front ne voie aucune différence.

Une seule dérogation, additive et documentée : le quote yfinance porte trois
clés de datation en plus du contrat FMP (`priced_at`, `market_state`,
`price_source`, cf. `_YF_QUOTE_DATING_KEYS`). Elles n'enlèvent ni ne renomment
rien — le front lit les mêmes champs qu'avant. La règle qu'elles servent prime
ici sur l'uniformité : un prix servi par un fallback doit pouvoir être daté,
sinon rien ne distingue une cotation de l'instant d'une clôture d'il y a une
semaine. Aligner le chemin FMP sur la même datation reste à faire.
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


# Champs de datation ajoutés au quote yfinance, mêmes noms que dans
# `/portfolio/summary`. Ils ne viennent PAS de FMP : ce sont trois clés en plus
# du contrat FMP, additives, jamais en remplacement. Le front lit `price` comme
# avant ; qui veut savoir de quand date ce prix a désormais de quoi répondre.
#
# Raison d'être : la chaîne quote tombe réellement sur yfinance en prod (mesuré
# le 20/08 — EOG et RIO servis par le fallback pendant qu'AAPL passait par FMP)
# et ce fallback servait un prix sans aucune indication d'âge. Un prix nu est
# exactement ce qui a permis au bug de fraîcheur de la PR #32 de vivre une
# semaine sans être vu.
_YF_QUOTE_DATING_KEYS = ("priced_at", "market_state", "price_source")


def yfinance_quote_to_fmp(info: dict | None, symbol: str) -> list[dict]:
    """Mappe un .info yfinance vers le format FMP quote (liste à 1 objet).

    Format FMP préservé à l'identique, plus les trois clés de datation
    (`priced_at`, `market_state`, `price_source`) — cf. `_YF_QUOTE_DATING_KEYS`.
    """
    if not info:
        return []
    # `regularMarketPrice` d'abord : c'est lui que date `regularMarketTime`.
    # Même arbitrage que `portfolio_service._get_quote` — servir un prix qu'on
    # ne sait pas dater est précisément ce qu'on corrige.
    price = info.get("regularMarketPrice")
    price_source = "regularMarketPrice"
    if not price:
        price = info.get("currentPrice")
        price_source = "currentPrice" if price else None
    return [
        {
            "symbol": symbol,
            "name": info.get("shortName") or info.get("longName"),
            "price": price,
            "priced_at": _iso_from_unix(info.get("regularMarketTime")) if price else None,
            "market_state": info.get("marketState"),
            "price_source": price_source,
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

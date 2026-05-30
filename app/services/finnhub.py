"""Client Finnhub (plan gratuit : 60 calls/min).

Auth : query param ?token={key}. Base : https://finnhub.io/api/v1
Pattern calqué sur FMPService : helper async _get, cache Redis isolé par source,
traduction d'erreurs. Les méthodes publiques renvoient None + logger.warning
en cas d'échec (jamais d'exception remontée au caller).
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import CACHE_TTL, FINNHUB_BASE_URL
from app.exceptions import RateLimitError, SourceUnavailableError

logger = logging.getLogger(__name__)


class FinnhubClient:
    """Wrapper async pour l'API Finnhub."""

    def __init__(self, api_key: str | None, cache: Cache) -> None:
        self.api_key = api_key
        self.cache = cache
        self.client = httpx.AsyncClient(timeout=15.0)

    async def close(self) -> None:
        await self.client.aclose()

    async def _get(
        self,
        endpoint: str,
        params: dict[str, Any],
        cache_namespace: str,
        cache_id: str,
        ttl_key: str,
    ) -> Any:
        if self.api_key is None:
            raise SourceUnavailableError("finnhub", "clé absente")

        cache_key = Cache.build_key("finnhub", cache_namespace, cache_id)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        full_params = {**params, "token": self.api_key}
        url = f"{FINNHUB_BASE_URL}{endpoint}"
        try:
            resp = await self.client.get(url, params=full_params)
        except httpx.RequestError as e:
            raise SourceUnavailableError("finnhub", f"erreur réseau : {e}")

        if resp.status_code == 429:
            raise RateLimitError("finnhub")
        if resp.status_code in (401, 403):
            raise SourceUnavailableError("finnhub", "clé invalide")
        if resp.status_code >= 400:
            raise SourceUnavailableError("finnhub", f"HTTP {resp.status_code}")

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError("finnhub", "réponse non JSON")

        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def _safe(self, coro_factory, label: str) -> Any:
        try:
            return await coro_factory()
        except (SourceUnavailableError, RateLimitError) as e:
            logger.warning("finnhub %s failed: %s", label, e)
            return None
        except Exception as e:  # noqa: BLE001
            logger.warning("finnhub %s unexpected error: %s", label, e)
            return None

    async def get_company_news(
        self, symbol: str, from_date: str, to_date: str
    ) -> list[dict] | None:
        return await self._safe(
            lambda: self._get(
                "/company-news",
                {"symbol": symbol, "from": from_date, "to": to_date},
                "company_news",
                f"{symbol}:{from_date}:{to_date}",
                "news",
            ),
            f"company-news {symbol}",
        )

    async def get_news_sentiment(self, symbol: str) -> dict | None:
        return await self._safe(
            lambda: self._get(
                "/news-sentiment", {"symbol": symbol}, "news_sentiment", symbol, "news"
            ),
            f"news-sentiment {symbol}",
        )

    async def get_earnings_calendar(
        self, from_date: str, to_date: str, symbol: str | None = None
    ) -> dict | None:
        params: dict[str, Any] = {"from": from_date, "to": to_date}
        if symbol:
            params["symbol"] = symbol
        cache_id = f"{symbol or 'ALL'}:{from_date}:{to_date}"
        return await self._safe(
            lambda: self._get(
                "/calendar/earnings", params, "earnings_calendar", cache_id, "earnings_calendar"
            ),
            f"earnings-calendar {symbol}",
        )

    async def get_ipo_calendar(self, from_date: str, to_date: str) -> dict | None:
        return await self._safe(
            lambda: self._get(
                "/calendar/ipo",
                {"from": from_date, "to": to_date},
                "ipo_calendar",
                f"{from_date}:{to_date}",
                "ipo_calendar",
            ),
            "ipo-calendar",
        )

    async def get_recommendation_trends(self, symbol: str) -> list[dict] | None:
        return await self._safe(
            lambda: self._get(
                "/stock/recommendation", {"symbol": symbol}, "reco_trends", symbol, "analyst_grades"
            ),
            f"recommendation {symbol}",
        )

    async def get_insider_transactions(
        self, symbol: str, from_date: str, to_date: str
    ) -> dict | None:
        return await self._safe(
            lambda: self._get(
                "/stock/insider-transactions",
                {"symbol": symbol, "from": from_date, "to": to_date},
                "insider_tx",
                f"{symbol}:{from_date}:{to_date}",
                "fundamentals",
            ),
            f"insider-transactions {symbol}",
        )

    async def get_quote(self, symbol: str) -> dict | None:
        return await self._safe(
            lambda: self._get("/quote", {"symbol": symbol}, "quote", symbol, "quote"),
            f"quote {symbol}",
        )

"""Service Financial Modeling Prep (FMP).

Toutes les méthodes publiques sont async, passent par _get qui gère :
le cache, les erreurs HTTP, et la traduction en exceptions custom.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import CACHE_TTL, FMP_BASE_URL
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)

logger = logging.getLogger(__name__)


class FMPService:
    """Wrapper async pour l'API Financial Modeling Prep."""

    def __init__(self, api_key: str | None, cache: Cache) -> None:
        self.api_key = api_key
        self.cache = cache
        self.client = httpx.AsyncClient(timeout=15.0)

    async def close(self) -> None:
        """Ferme le client httpx."""
        await self.client.aclose()

    async def _get(
        self,
        endpoint: str,
        params: dict[str, Any],
        cache_namespace: str,
        ttl_key: str,
        symbol: str | None = None,
    ) -> Any:
        if self.api_key is None:
            raise SourceUnavailableError("fmp", "clé absente")

        cache_key = Cache.build_key("fmp", cache_namespace, symbol or endpoint)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        full_params = {**params, "apikey": self.api_key}
        url = FMP_BASE_URL + endpoint
        try:
            resp = await self.client.get(url, params=full_params)
        except httpx.RequestError as e:
            raise SourceUnavailableError("fmp", f"erreur réseau : {e}")

        if resp.status_code == 429:
            raise RateLimitError("fmp")
        if resp.status_code in (401, 403):
            raise SourceUnavailableError("fmp", "clé invalide")
        if resp.status_code == 404:
            raise TickerNotFoundError()
        if resp.status_code >= 500:
            raise SourceUnavailableError("fmp", f"HTTP {resp.status_code}")

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError("fmp", "réponse non JSON")

        if isinstance(data, dict) and "Error Message" in data:
            raise SourceUnavailableError("fmp", data["Error Message"])

        if not data or (isinstance(data, list) and len(data) == 0):
            raise DataIncompleteError()

        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def get_profile(self, symbol: str) -> Any:
        return await self._get(
            f"/api/v3/profile/{symbol}", {}, "profile", "profile", symbol
        )

    async def get_quote(self, symbol: str) -> Any:
        return await self._get(
            f"/api/v3/quote/{symbol}", {}, "quote", "quote", symbol
        )

    async def get_historical_prices(self, symbol: str) -> Any:
        return await self._get(
            f"/api/v3/historical-price-full/{symbol}",
            {},
            "ohlcv",
            "ohlcv_daily",
            symbol,
        )

    async def get_income_statement(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            f"/api/v3/income-statement/{symbol}",
            {"period": period, "limit": limit},
            f"income_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_balance_sheet(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            f"/api/v3/balance-sheet-statement/{symbol}",
            {"period": period, "limit": limit},
            f"balance_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_cash_flow(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            f"/api/v3/cash-flow-statement/{symbol}",
            {"period": period, "limit": limit},
            f"cashflow_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_ratios(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            f"/api/v3/ratios/{symbol}",
            {"period": period, "limit": limit},
            f"ratios_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_key_metrics(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            f"/api/v3/key-metrics/{symbol}",
            {"period": period, "limit": limit},
            f"keymetrics_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_analyst_estimates(self, symbol: str) -> Any:
        return await self._get(
            f"/api/v3/analyst-estimates/{symbol}",
            {},
            "analyst_estimates",
            "fundamentals",
            symbol,
        )

    async def get_earnings_surprises(self, symbol: str) -> Any:
        return await self._get(
            f"/api/v3/earnings-surprises/{symbol}",
            {},
            "earnings_surprises",
            "fundamentals",
            symbol,
        )

    async def get_dividends_history(self, symbol: str) -> Any:
        return await self._get(
            f"/api/v3/historical-price-full/stock_dividend/{symbol}",
            {},
            "dividends",
            "fundamentals",
            symbol,
        )

    async def get_splits_history(self, symbol: str) -> Any:
        return await self._get(
            f"/api/v3/historical-price-full/stock_split/{symbol}",
            {},
            "splits",
            "fundamentals",
            symbol,
        )

    async def get_insider_trading(self, symbol: str) -> Any:
        return await self._get(
            "/api/v4/insider-trading",
            {"symbol": symbol},
            "insider_trading",
            "fundamentals",
            symbol,
        )

    async def get_institutional_holders(self, symbol: str) -> Any:
        return await self._get(
            f"/api/v3/institutional-holder/{symbol}",
            {},
            "institutional_holders",
            "fundamentals",
            symbol,
        )

    async def get_news(self, symbol: str, limit: int = 20) -> Any:
        return await self._get(
            "/api/v3/stock_news",
            {"tickers": symbol, "limit": limit},
            f"news_{limit}",
            "news",
            symbol,
        )

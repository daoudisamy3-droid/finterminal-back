"""Client TwelveData (plan gratuit : 800 calls/jour, 8/min).

Auth : query param ?apikey={key}. Base : https://api.twelvedata.com
Snapshots (indices/forex/commodities) parallélisés et robustes aux échecs
partiels : un symbole qui rate n'empêche pas les autres.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import CACHE_TTL, TWELVEDATA_BASE_URL
from app.exceptions import RateLimitError, SourceUnavailableError

logger = logging.getLogger(__name__)


class TwelveDataClient:
    """Wrapper async pour l'API TwelveData."""

    INDICES: dict[str, str] = {
        "SP500": "SPX", "NASDAQ": "IXIC", "DOW": "DJI", "RUSSELL2000": "RUT", "VIX": "VIX",
        "CAC40": "CAC", "DAX": "DAX", "FTSE100": "UKX", "EURO_STOXX_50": "SX5E",
        "NIKKEI": "N225", "HANG_SENG": "HSI", "KOSPI": "KS11", "ASX200": "AXJO",
    }

    FOREX: list[str] = [
        "EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "USD/CAD", "AUD/USD",
        "EUR/GBP", "EUR/JPY", "EUR/CHF",
    ]

    COMMODITIES: dict[str, str] = {
        "GOLD": "XAU/USD", "SILVER": "XAG/USD", "WTI": "WTI/USD", "BRENT": "BRENT/USD",
        "NATGAS": "NG/USD", "COPPER": "HG/USD", "WHEAT": "ZW/USD",
    }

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
            raise SourceUnavailableError("twelvedata", "clé absente")

        cache_key = Cache.build_key("twelvedata", cache_namespace, cache_id)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        full_params = {**params, "apikey": self.api_key}
        url = f"{TWELVEDATA_BASE_URL}{endpoint}"
        try:
            resp = await self.client.get(url, params=full_params)
        except httpx.RequestError as e:
            raise SourceUnavailableError("twelvedata", f"erreur réseau : {e}")

        if resp.status_code == 429:
            raise RateLimitError("twelvedata")
        if resp.status_code in (401, 403):
            raise SourceUnavailableError("twelvedata", "clé invalide")
        if resp.status_code >= 400:
            raise SourceUnavailableError("twelvedata", f"HTTP {resp.status_code}")

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError("twelvedata", "réponse non JSON")

        # TwelveData signale les erreurs applicatives via {"status": "error", ...}
        if isinstance(data, dict) and data.get("status") == "error":
            message = data.get("message", "erreur API")
            if "limit" in str(message).lower() or data.get("code") == 429:
                raise RateLimitError("twelvedata")
            raise SourceUnavailableError("twelvedata", str(message))

        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def _safe(self, coro_factory, label: str) -> Any:
        try:
            return await coro_factory()
        except (SourceUnavailableError, RateLimitError) as e:
            logger.warning("twelvedata %s failed: %s", label, e)
            return None
        except Exception as e:  # noqa: BLE001
            logger.warning("twelvedata %s unexpected error: %s", label, e)
            return None

    async def get_quote(self, symbol: str) -> dict | None:
        return await self._safe(
            lambda: self._get("/quote", {"symbol": symbol}, "quote", symbol, "quote"),
            f"quote {symbol}",
        )

    async def get_time_series(
        self, symbol: str, interval: str = "1day", outputsize: int = 30
    ) -> dict | None:
        return await self._safe(
            lambda: self._get(
                "/time_series",
                {"symbol": symbol, "interval": interval, "outputsize": outputsize},
                "time_series",
                f"{symbol}:{interval}:{outputsize}",
                "ohlcv_daily",
            ),
            f"time_series {symbol}",
        )

    async def get_news(self, symbol: str) -> list[dict] | None:
        # TwelveData n'expose pas de vrai endpoint news en plan gratuit : backup best-effort.
        result = await self._safe(
            lambda: self._get("/quote", {"symbol": symbol}, "news_quote", symbol, "news"),
            f"news {symbol}",
        )
        return [] if result is None else []

    async def get_statistics(self, symbol: str) -> dict | None:
        return await self._safe(
            lambda: self._get(
                "/statistics", {"symbol": symbol}, "statistics", symbol, "fundamentals"
            ),
            f"statistics {symbol}",
        )

    async def _snapshot(self, mapping: dict[str, str]) -> dict[str, Any]:
        labels = list(mapping.keys())
        results = await asyncio.gather(
            *(self.get_quote(mapping[k]) for k in labels),
            return_exceptions=True,
        )
        out: dict[str, Any] = {}
        for label, res in zip(labels, results):
            out[label] = None if isinstance(res, Exception) else res
        return out

    async def get_index_snapshot(self) -> dict[str, Any]:
        return await self._snapshot(self.INDICES)

    async def get_forex_snapshot(self) -> dict[str, Any]:
        return await self._snapshot({pair: pair for pair in self.FOREX})

    async def get_commodities_snapshot(self) -> dict[str, Any]:
        return await self._snapshot(self.COMMODITIES)

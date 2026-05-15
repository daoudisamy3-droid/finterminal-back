"""Service SEC EDGAR.

Nécessite SEC_EDGAR_USER_AGENT (politique SEC : User-Agent obligatoire).
Mapping ticker → CIK chargé en lazy depuis company_tickers.json et caché.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    SEC_EDGAR_DATA_URL,
    SEC_EDGAR_SEARCH_URL,
    SEC_RATE_LIMIT_PER_SEC,
    SEC_TICKERS_URL,
)
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)

logger = logging.getLogger(__name__)


class EDGARService:
    """Wrapper async pour les endpoints SEC EDGAR."""

    def __init__(self, user_agent: str | None, cache: Cache) -> None:
        self.user_agent = user_agent
        self.cache = cache
        self.ticker_to_cik: dict[str, str] | None = None
        self.semaphore = asyncio.Semaphore(SEC_RATE_LIMIT_PER_SEC)
        if user_agent:
            self.client: httpx.AsyncClient | None = httpx.AsyncClient(
                timeout=15.0,
                headers={
                    "User-Agent": user_agent,
                    "Accept-Encoding": "gzip, deflate",
                },
            )
        else:
            self.client = None

    async def close(self) -> None:
        """Ferme le client httpx si présent."""
        if self.client is not None:
            await self.client.aclose()

    def _ensure_enabled(self) -> None:
        if self.user_agent is None or self.client is None:
            raise SourceUnavailableError("edgar", "User-Agent absent")

    async def _load_cik_mapping(self) -> None:
        cache_key = Cache.build_key("edgar", "cik_mapping")
        cached = await self.cache.get(cache_key)
        if cached is not None and isinstance(cached, dict):
            self.ticker_to_cik = cached
            return

        self._ensure_enabled()
        assert self.client is not None
        try:
            async with self.semaphore:
                resp = await self.client.get(SEC_TICKERS_URL)
        except httpx.RequestError as e:
            raise SourceUnavailableError("edgar", f"erreur réseau : {e}")

        if resp.status_code == 429:
            raise RateLimitError("edgar")
        if resp.status_code >= 500:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")

        try:
            raw = resp.json()
        except Exception:
            raise SourceUnavailableError("edgar", "réponse non JSON")

        mapping: dict[str, str] = {}
        for _, entry in raw.items():
            ticker = str(entry.get("ticker", "")).upper()
            cik_str = str(entry.get("cik_str", "")).zfill(10)
            if ticker and cik_str:
                mapping[ticker] = cik_str

        self.ticker_to_cik = mapping
        await self.cache.set(cache_key, mapping, CACHE_TTL["cik_mapping"])

    async def get_cik(self, symbol: str) -> str:
        """Résout le ticker en CIK (10 chiffres, zéros à gauche)."""
        self._ensure_enabled()
        if self.ticker_to_cik is None:
            await self._load_cik_mapping()
        assert self.ticker_to_cik is not None
        cik = self.ticker_to_cik.get(symbol.upper())
        if cik is None:
            raise TickerNotFoundError()
        return cik

    async def _get(
        self,
        url: str,
        cache_namespace: str,
        cache_id: str,
        ttl_key: str,
    ) -> Any:
        self._ensure_enabled()
        assert self.client is not None

        cache_key = Cache.build_key("edgar", cache_namespace, cache_id)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            async with self.semaphore:
                resp = await self.client.get(url)
        except httpx.RequestError as e:
            raise SourceUnavailableError("edgar", f"erreur réseau : {e}")

        if resp.status_code == 429:
            raise RateLimitError("edgar")
        if resp.status_code == 404:
            raise TickerNotFoundError()
        if resp.status_code >= 500:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError("edgar", "réponse non JSON")

        if not data:
            raise DataIncompleteError()

        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def get_company_facts(self, symbol: str) -> Any:
        cik = await self.get_cik(symbol)
        url = f"{SEC_EDGAR_DATA_URL}/api/xbrl/companyfacts/CIK{cik}.json"
        return await self._get(url, "companyfacts", symbol, "fundamentals")

    async def get_submissions(self, symbol: str) -> Any:
        cik = await self.get_cik(symbol)
        url = f"{SEC_EDGAR_DATA_URL}/submissions/CIK{cik}.json"
        return await self._get(url, "submissions", symbol, "filings")

    async def search_filings(self, symbol: str, query: str) -> Any:
        cik = await self.get_cik(symbol)
        url = f"{SEC_EDGAR_SEARCH_URL}?q={query}&ciks={cik}"
        return await self._get(
            url, "filings_search", f"{symbol}:{query}", "filings"
        )

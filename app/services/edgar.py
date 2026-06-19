"""Service SEC EDGAR.

Nécessite SEC_EDGAR_USER_AGENT (politique SEC : User-Agent obligatoire).
Mapping ticker → CIK chargé en lazy depuis company_tickers.json et caché.
"""

from __future__ import annotations

import asyncio
import logging
import os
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
from app.services.edgar_smart_money import (
    compute_smart_money_signal,
    extract_market_transactions,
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

    # ------------------------------------------------------------------
    # Smart Money (Form 4) — 1er usage edgartools en prod.
    # N'altère PAS le pipeline httpx ci-dessus.
    # ------------------------------------------------------------------

    _SMART_MONEY_HARD_CAP = 100

    async def get_smart_money(
        self, symbol: str, max_filings: int = 40
    ) -> dict[str, Any]:
        """Agrège les N Form 4 les plus récents en signal Smart Money.

        Cache 6h sur (symbol, N). edgartools est synchrone : exécuté dans un
        thread via asyncio.to_thread (= run_in_executor).
        """
        if not os.environ.get("EDGAR_IDENTITY"):
            raise SourceUnavailableError("edgar", "EDGAR_IDENTITY absent")

        max_filings = max(1, min(int(max_filings), self._SMART_MONEY_HARD_CAP))
        cache_key = Cache.build_key(
            "edgar", "smart_money", f"{symbol.upper()}:{max_filings}"
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            result = await asyncio.to_thread(
                _fetch_smart_money_sync, symbol.upper(), max_filings
            )
        except TickerNotFoundError:
            raise
        except SourceUnavailableError:
            raise
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "edgar smart_money %s failed: %s: %s",
                symbol,
                type(e).__name__,
                e,
            )
            raise SourceUnavailableError(
                "edgar",
                f"smart_money failed: {type(e).__name__}: {e}",
            )

        await self.cache.set(cache_key, result, CACHE_TTL["smart_money"])
        return result


def _fetch_smart_money_sync(symbol: str, max_filings: int) -> dict[str, Any]:
    """Bloc synchrone exécuté en thread : fetch borné + extraction Form4."""
    from edgar import Company  # import local : ne charge pas edgartools au boot.

    company = Company(symbol)
    cik = getattr(company, "cik", None)
    if not cik:
        raise TickerNotFoundError()

    filings = company.get_filings(form="4")
    if filings is None:
        raise SourceUnavailableError("edgar", "get_filings returned None")

    if hasattr(filings, "head"):
        bounded = filings.head(max_filings)
    else:
        bounded = filings[:max_filings]
    filings_list = list(bounded)

    if not filings_list:
        empty_signal = compute_smart_money_signal([], 0, 0)
        return {"transactions": [], "signal": empty_signal}

    transactions: list[dict] = []
    failed = 0
    for filing in filings_list:
        try:
            form4 = filing.obj()
            if form4 is None:
                failed += 1
                continue
            insider = getattr(form4, "insider_name", None) or None
            transactions.extend(extract_market_transactions(form4, insider))
        except Exception as e:  # noqa: BLE001
            failed += 1
            logger.warning(
                "edgar form4.obj() failed for %s: %s: %s",
                symbol,
                type(e).__name__,
                e,
            )

    if failed == len(filings_list):
        raise SourceUnavailableError(
            "edgar",
            f"All {failed} Form 4 filings failed to parse for {symbol}",
        )

    signal = compute_smart_money_signal(
        transactions,
        filings_count=len(filings_list),
        filings_failed=failed,
    )
    return {"transactions": transactions, "signal": signal}

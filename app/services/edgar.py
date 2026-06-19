"""Service SEC EDGAR.

Nécessite SEC_EDGAR_USER_AGENT (politique SEC : User-Agent obligatoire).
Mapping ticker → CIK chargé en lazy depuis company_tickers.json et caché.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import date, timedelta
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

    # Garde-fou perf/rate-limit : nombre max de Form 4 effectivement .obj()-parsés
    # (les plus récents d'abord). Cap appliqué APRÈS le filtre date.
    _SMART_MONEY_MAX_FILINGS = 50

    # Bornes du paramètre `window_days` (validé côté route, ici en défense en profondeur).
    _WINDOW_DAYS_MIN = 1
    _WINDOW_DAYS_MAX = 730

    async def get_smart_money(
        self, symbol: str, window_days: int = 180
    ) -> dict[str, Any]:
        """Form 4 dans la fenêtre `window_days` (par défaut 180j) → signal Smart Money.

        Sélection métadonnées via `filing_date="YYYY-MM-DD:"` (cheap, aucun `.obj()`),
        tri DESC, cap dur `_SMART_MONEY_MAX_FILINGS` sur les plus récents. Cache 6h
        par (symbol, window_days). edgartools sync → asyncio.to_thread.
        """
        if not os.environ.get("EDGAR_IDENTITY"):
            raise SourceUnavailableError("edgar", "EDGAR_IDENTITY absent")

        window_days = max(
            self._WINDOW_DAYS_MIN, min(int(window_days), self._WINDOW_DAYS_MAX)
        )
        cache_key = Cache.build_key(
            "edgar", "smart_money", f"{symbol.upper()}:w{window_days}"
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            result = await asyncio.to_thread(
                _fetch_smart_money_sync,
                symbol.upper(),
                window_days,
                self._SMART_MONEY_MAX_FILINGS,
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


def _fetch_smart_money_sync(
    symbol: str, window_days: int, max_filings: int
) -> dict[str, Any]:
    """Bloc synchrone exécuté en thread : filtre date métadonnées + cap + extraction."""
    from edgar import Company  # import local : ne charge pas edgartools au boot.

    company = Company(symbol)
    cik = getattr(company, "cik", None)
    if not cik:
        raise TickerNotFoundError()

    cutoff = (date.today() - timedelta(days=window_days)).isoformat()
    # Filtre date AU NIVEAU MÉTADONNÉES (pyarrow), pas de .obj() ici. Format
    # documenté dans edgar/dates.py : "YYYY-MM-DD:" = range ouvert à droite.
    filings = company.get_filings(form="4", filing_date=f"{cutoff}:")
    if filings is None:
        raise SourceUnavailableError("edgar", "get_filings returned None")

    # Tri DESC explicite (format pyarrow utilisé par edgartools en interne).
    try:
        filings = filings.sort_by([("filing_date", "descending")])
    except Exception as e:  # noqa: BLE001
        # sort_by indisponible → on continue avec l'ordre natif (best-effort).
        logger.debug("edgar sort_by descending échec : %s", e)

    try:
        total_in_window = len(filings)
    except TypeError:
        total_in_window = 0

    window_truncated = total_in_window > max_filings

    if hasattr(filings, "head"):
        bounded = filings.head(max_filings)
    else:
        bounded = filings[:max_filings]
    filings_list = list(bounded)

    if not filings_list:
        empty_signal = compute_smart_money_signal(
            [], filings_count=0, filings_failed=0, window_truncated=False
        )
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
        window_truncated=window_truncated,
    )
    return {"transactions": transactions, "signal": signal}

"""Service yfinance (wrapper async).

yfinance est synchrone : on délègue chaque appel à un thread via asyncio.to_thread.
Toutes les exceptions yfinance sont traduites en exceptions custom.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

import yfinance as yf
from curl_cffi import requests as curl_requests

from app.cache import Cache
from app.config import CACHE_TTL
from app.exceptions import (
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)

logger = logging.getLogger(__name__)


def _stringify_keys(obj: Any) -> Any:
    """Convertit récursivement les clés non-str (Timestamp...) en str."""
    if isinstance(obj, dict):
        return {str(k): _stringify_keys(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stringify_keys(v) for v in obj]
    return obj


def _df_to_records(df: Any) -> list[dict[str, Any]]:
    """DataFrame → list[dict] avec dates en isoformat."""
    if df is None:
        return []
    try:
        if hasattr(df, "empty") and df.empty:
            return []
        records = df.reset_index().to_dict("records")
        cleaned: list[dict[str, Any]] = []
        for rec in records:
            cleaned_rec: dict[str, Any] = {}
            for k, v in rec.items():
                key = str(k)
                if hasattr(v, "isoformat"):
                    cleaned_rec[key] = v.isoformat()
                else:
                    cleaned_rec[key] = v
            cleaned.append(cleaned_rec)
        return cleaned
    except Exception as e:
        logger.debug("DataFrame conversion error : %s", e)
        return []


def _df_to_dict(df: Any) -> dict[str, Any]:
    """DataFrame → dict (orient='index') avec dates stringifiées."""
    if df is None:
        return {}
    try:
        if hasattr(df, "empty") and df.empty:
            return {}
        d = df.to_dict(orient="index")
        return _stringify_keys(d)
    except Exception as e:
        logger.debug("DataFrame to_dict error : %s", e)
        return {}


def _series_to_dict(series: Any) -> dict[str, Any]:
    """Series pandas → dict avec dates stringifiées."""
    if series is None:
        return {}
    try:
        if hasattr(series, "empty") and series.empty:
            return {}
        return _stringify_keys(series.to_dict())
    except Exception as e:
        logger.debug("Series to_dict error : %s", e)
        return {}


class YFinanceService:
    """Wrapper async pour yfinance."""

    def __init__(self, cache: Cache) -> None:
        self.cache = cache
        self.session = curl_requests.Session(impersonate="chrome124")

    async def close(self) -> None:
        """Ferme la session curl_cffi."""
        try:
            self.session.close()
        except Exception:
            pass

    @staticmethod
    def _classify_error(e: Exception) -> Exception:
        msg = str(e)
        msg_lower = msg.lower()
        if (
            "expecting value" in msg_lower
            or "429" in msg
            or "rate limit" in msg_lower
            or "too many requests" in msg_lower
        ):
            return RateLimitError("yfinance")
        if (
            "delisted" in msg_lower
            or "not found" in msg_lower
            or "no data found" in msg_lower
        ):
            return TickerNotFoundError()
        return SourceUnavailableError("yfinance", msg)

    async def _safe_call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return await asyncio.to_thread(func, *args, **kwargs)
        except (TickerNotFoundError, RateLimitError, SourceUnavailableError):
            raise
        except Exception as e:
            logger.exception("yfinance call failed (func=%s)", getattr(func, "__name__", "?"))
            raise self._classify_error(e)

    async def _get_or_fetch(
        self,
        symbol: str,
        namespace: str,
        ttl_key: str,
        fetch_callable: Callable[[], Any],
    ) -> Any:
        cache_key = Cache.build_key("yfinance", namespace, symbol)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        data = await self._safe_call(fetch_callable)
        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def get_info(self, symbol: str) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            info = ticker.info or {}
            if not info or not any(
                info.get(k) for k in ("symbol", "shortName", "longName")
            ):
                raise TickerNotFoundError()
            return _stringify_keys(info)

        return await self._get_or_fetch(symbol, "info", "profile", _fetch)

    async def get_history(
        self, symbol: str, period: str = "max", interval: str = "1d"
    ) -> list[dict[str, Any]]:
        def _fetch() -> list[dict[str, Any]]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = ticker.history(period=period, interval=interval)
            if df is None or df.empty:
                raise TickerNotFoundError()
            return _df_to_records(df)

        namespace = f"history_{period}_{interval}"
        return await self._get_or_fetch(symbol, namespace, "ohlcv_daily", _fetch)

    async def get_financials(
        self, symbol: str, period: str = "annual"
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = (
                ticker.financials if period == "annual" else ticker.quarterly_financials
            )
            return _df_to_dict(df)

        namespace = f"financials_{period}"
        return await self._get_or_fetch(symbol, namespace, "fundamentals", _fetch)

    async def get_balance_sheet(
        self, symbol: str, period: str = "annual"
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = (
                ticker.balance_sheet
                if period == "annual"
                else ticker.quarterly_balance_sheet
            )
            return _df_to_dict(df)

        namespace = f"balance_{period}"
        return await self._get_or_fetch(symbol, namespace, "fundamentals", _fetch)

    async def get_cashflow(
        self, symbol: str, period: str = "annual"
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = ticker.cashflow if period == "annual" else ticker.quarterly_cashflow
            return _df_to_dict(df)

        namespace = f"cashflow_{period}"
        return await self._get_or_fetch(symbol, namespace, "fundamentals", _fetch)

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            return _series_to_dict(yf.Ticker(symbol, session=self.session).dividends)

        return await self._get_or_fetch(symbol, "dividends", "fundamentals", _fetch)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            return _series_to_dict(yf.Ticker(symbol, session=self.session).splits)

        return await self._get_or_fetch(symbol, "splits", "fundamentals", _fetch)

    async def get_major_holders(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).major_holders
            if df is None:
                return []
            try:
                return _df_to_records(df)
            except Exception:
                return []

        return await self._get_or_fetch(symbol, "major_holders", "fundamentals", _fetch)

    async def get_institutional_holders(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).institutional_holders
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "institutional_holders", "fundamentals", _fetch
        )

    async def get_mutualfund_holders(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).mutualfund_holders
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "mutualfund_holders", "fundamentals", _fetch
        )

    async def get_insider_transactions(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).insider_transactions
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "insider_transactions", "fundamentals", _fetch
        )

    async def get_recommendations(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).recommendations
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "recommendations", "fundamentals", _fetch
        )

    async def get_earnings_dates(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).earnings_dates
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "earnings_dates", "fundamentals", _fetch
        )

    async def get_news(self, symbol: str) -> list[dict[str, Any]]:
        def _fetch() -> list[dict[str, Any]]:
            news = yf.Ticker(symbol, session=self.session).news or []
            return list(news)

        return await self._get_or_fetch(symbol, "news", "news", _fetch)

    async def get_price_target(self, symbol: str) -> dict[str, Any]:
        """Récupère les price targets analystes depuis yfinance .info."""

        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            info = ticker.info or {}
            return {
                "targetMeanPrice": info.get("targetMeanPrice"),
                "targetHighPrice": info.get("targetHighPrice"),
                "targetLowPrice": info.get("targetLowPrice"),
                "numberOfAnalystOpinions": info.get("numberOfAnalystOpinions"),
            }

        return await self._get_or_fetch(
            symbol, "price_target", "fundamentals", _fetch
        )

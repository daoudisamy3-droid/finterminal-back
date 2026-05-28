"""Taux de change EUR/USD via yfinance (EURUSD=X).

EUR/USD = combien de USD vaut 1 EUR (ex: 1.08).
usd_to_eur_rate convertit ce taux en EUR par USD (ex: 0.926).

Source yfinance volontairement (pas FMP) : robuste au rate limit FMP.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any

import yfinance as yf
from curl_cffi import requests as curl_requests

from app.cache import Cache

logger = logging.getLogger(__name__)

_PAIR = "EURUSD=X"
_TTL_CURRENT = 3600  # 1h
_TTL_HISTORICAL = 604800  # 7j (le passé ne change pas)


def usd_to_eur_rate(eurusd: float | None) -> float | None:
    """Convertit EUR/USD (USD par EUR) en taux USD->EUR (EUR par USD)."""
    if eurusd and eurusd > 0:
        return 1.0 / eurusd
    return None


class FXService:
    """Récupère les taux EUR/USD courants et historiques (caché Redis)."""

    def __init__(self, cache: Cache) -> None:
        self.cache = cache
        self.session = curl_requests.Session(impersonate="chrome124")

    async def close(self) -> None:
        """Ferme la session curl_cffi."""
        try:
            self.session.close()
        except Exception:
            pass

    async def get_eurusd_rate_current(self) -> float | None:
        """Taux EUR/USD courant (dernier close). None si indisponible."""
        cache_key = Cache.build_key("fx", "eurusd", "current")
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        def _fetch() -> float | None:
            ticker = yf.Ticker(_PAIR, session=self.session)
            df = ticker.history(period="5d")
            if df is None or df.empty:
                return None
            return float(df["Close"].dropna().iloc[-1])

        try:
            rate = await asyncio.to_thread(_fetch)
        except Exception as e:
            logger.warning("EUR/USD courant indisponible : %s", e)
            return None

        if rate is not None:
            await self.cache.set(cache_key, rate, _TTL_CURRENT)
        return rate

    async def get_eurusd_rate_at_date(self, at_date: date) -> float | None:
        """Taux EUR/USD à une date passée (jour ouvré <= date). None si KO."""
        cache_key = Cache.build_key("fx", "eurusd", at_date.isoformat())
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        def _fetch() -> float | None:
            ticker = yf.Ticker(_PAIR, session=self.session)
            start = at_date - timedelta(days=7)
            end = at_date + timedelta(days=1)
            df = ticker.history(start=start.isoformat(), end=end.isoformat())
            if df is None or df.empty:
                return None
            closes = df["Close"].dropna()
            if closes.empty:
                return None
            return float(closes.iloc[-1])

        try:
            rate = await asyncio.to_thread(_fetch)
        except Exception as e:
            logger.warning("EUR/USD au %s indisponible : %s", at_date, e)
            return None

        if rate is not None:
            await self.cache.set(cache_key, rate, _TTL_HISTORICAL)
        return rate

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return usd_to_eur_rate(eurusd)

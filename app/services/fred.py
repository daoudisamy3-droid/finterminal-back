"""Client FRED (St. Louis Fed) — plan gratuit illimité (~10 req/sec).

Auth : query params ?api_key={key}&file_type=json. Base : https://api.stlouisfed.org/fred
Une valeur d'observation peut être '.' (donnée manquante) : traitée comme None.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import CACHE_TTL, FRED_BASE_URL
from app.exceptions import RateLimitError, SourceUnavailableError

logger = logging.getLogger(__name__)


class FredClient:
    """Wrapper async pour l'API FRED."""

    SERIES: dict[str, str] = {
        "FED_FUNDS_RATE": "FEDFUNDS",
        "TREASURY_10Y": "DGS10",
        "TREASURY_2Y": "DGS2",
        "TREASURY_30Y": "DGS30",
        "SPREAD_10Y_2Y": "T10Y2Y",
        "CPI": "CPIAUCSL",
        "CORE_CPI": "CPILFESL",
        "PCE": "PCEPI",
        "GDP": "A191RL1Q225SBEA",
        "UNEMPLOYMENT": "UNRATE",
        "HIGH_YIELD_SPREAD": "BAMLH0A0HYM2",
        "DXY": "DTWEXBGS",
        "RETAIL_SALES": "RSAFS",
        "M2": "M2SL",
    }

    def __init__(self, api_key: str | None, cache: Cache) -> None:
        self.api_key = api_key
        self.cache = cache
        # Timeout 30s (lecture) / 10s (connect) : FRED depuis Railway EU peut
        # dépasser 15s sur la première requête.
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0)
        )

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
            raise SourceUnavailableError("fred", "clé absente")

        cache_key = Cache.build_key("fred", cache_namespace, cache_id)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        full_params = {**params, "api_key": self.api_key, "file_type": "json"}
        url = f"{FRED_BASE_URL}{endpoint}"
        try:
            resp = await self.client.get(url, params=full_params)
        except httpx.TimeoutException as e:
            raise SourceUnavailableError(
                "fred", f"timeout 30s ({type(e).__name__}: {e!r})"
            )
        except httpx.RequestError as e:
            raise SourceUnavailableError(
                "fred", f"erreur réseau {type(e).__name__}: {e!r}"
            )

        if resp.status_code == 429:
            raise RateLimitError("fred")
        if resp.status_code in (400, 401, 403):
            raise SourceUnavailableError("fred", f"HTTP {resp.status_code}")
        if resp.status_code >= 500:
            raise SourceUnavailableError("fred", f"HTTP {resp.status_code}")

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError("fred", "réponse non JSON")

        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def get_series_observations(
        self, series_id: str, limit: int = 100
    ) -> dict | None:
        try:
            return await self._get(
                "/series/observations",
                {"series_id": series_id, "sort_order": "desc", "limit": limit},
                "observations",
                f"{series_id}:{limit}",
                "macro",
            )
        except (SourceUnavailableError, RateLimitError) as e:
            logger.warning(
                "fred observations %s failed: %s: %s",
                series_id,
                type(e).__name__,
                e,
            )
            return None
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "fred observations %s unexpected: %s: %s",
                series_id,
                type(e).__name__,
                str(e) or repr(e),
            )
            return None

    @staticmethod
    def _parse_value(raw: Any) -> float | None:
        """Convertit une valeur FRED en float, '.' -> None."""
        if raw is None:
            return None
        s = str(raw).strip()
        if s in ("", "."):
            return None
        try:
            return float(s)
        except ValueError:
            return None

    async def get_series_latest(self, series_id: str) -> dict | None:
        """Dernière observation VALIDE (skip les '.'). {value, date} ou None."""
        data = await self.get_series_observations(series_id, limit=20)
        if not data:
            return None
        for obs in data.get("observations", []):
            value = self._parse_value(obs.get("value"))
            if value is not None:
                return {"value": value, "date": obs.get("date")}
        return None

    async def get_macro_dashboard(self) -> dict[str, Any]:
        """Dernières valeurs des séries clés (appels parallélisés)."""
        keys = list(self.SERIES.keys())
        results = await asyncio.gather(
            *(self.get_series_latest(self.SERIES[k]) for k in keys),
            return_exceptions=True,
        )
        dashboard: dict[str, Any] = {}
        for key, res in zip(keys, results):
            dashboard[key.lower()] = None if isinstance(res, Exception) else res
        return dashboard

"""Client European Central Bank Statistical Data Warehouse.

Gratuit, illimité, sans clé API. SDMX-JSON via header Accept.
Doc : https://data.ecb.europa.eu/help/api/data
Base : https://data-api.ecb.europa.eu/service/data/{flowRef}/{seriesKey}
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any

import httpx

from app.cache import Cache
from app.config import CACHE_TTL
from app.services.macro_enrichment import (
    build_enriched_indicator,
    parse_ecb_period,
)

logger = logging.getLogger(__name__)

_ECB_BASE_URL = "https://data-api.ecb.europa.eu/service/data"

# Séries dont la valeur est déjà un taux / % / spread : variation en points
# uniquement (pas de change_*_pct). Seul HICP n'est pas rate-like.
_RATE_LIKE_SERIES_ECB: set[str] = {
    "ECB_MAIN_RATE",
    "GDP_EUR",
    "UNEMPLOYMENT_EUR",
    "EURIBOR_3M",
    "ESTR",
}


class EcbClient:
    """Wrapper async pour l'API ECB SDW (SDMX-JSON)."""

    # SERIES key = flowRef + "." + clé complète (sera splittée sur le 1er '.')
    SERIES: dict[str, str] = {
        # Taux directeur BCE (Main Refinancing Operations Rate)
        "ECB_MAIN_RATE": "FM.D.U2.EUR.4F.KR.MRR_FR.LEV",
        # Inflation zone euro HICP (Harmonized Index of Consumer Prices)
        "HICP": "ICP.M.U2.N.000000.4.ANR",
        # PIB zone euro (Quarterly GDP, growth rate)
        "GDP_EUR": "MNA.Q.Y.I9.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.LR.GY",
        # Chômage zone euro
        "UNEMPLOYMENT_EUR": "LFSI.M.I9.S.UNEHRT.TOTAL0.15_74.T",
        # Euribor 3 mois
        "EURIBOR_3M": "FM.M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA",
        # €STR (Euro Short-Term Rate)
        "ESTR": "EST.B.EU000A2X2A25.WT",
    }

    def __init__(self, cache: Cache) -> None:
        self.cache = cache
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            headers={"Accept": "application/json"},
        )

    async def close(self) -> None:
        await self.client.aclose()

    @staticmethod
    def _split_series(full_key: str) -> tuple[str, str]:
        flow, _, key = full_key.partition(".")
        return flow, key

    async def _fetch_raw(self, full_key: str, last_n: int) -> dict | None:
        flow, key = self._split_series(full_key)
        url = f"{_ECB_BASE_URL}/{flow}/{key}"
        try:
            resp = await self.client.get(
                url, params={"lastNObservations": last_n}
            )
        except httpx.TimeoutException as e:
            logger.warning(
                "ecb %s timeout: %s: %s", full_key, type(e).__name__, e
            )
            return None
        except httpx.RequestError as e:
            logger.warning(
                "ecb %s network error: %s: %s",
                full_key,
                type(e).__name__,
                e or repr(e),
            )
            return None

        if resp.status_code >= 400:
            logger.warning(
                "ecb %s HTTP %s", full_key, resp.status_code
            )
            return None

        try:
            return resp.json()
        except Exception:
            logger.warning("ecb %s réponse non JSON", full_key)
            return None

    @staticmethod
    def _parse_latest(payload: dict | None) -> dict | None:
        """Extrait la dernière observation valide d'une réponse SDMX-JSON."""
        if not payload:
            return None
        try:
            dataset = payload.get("dataSets", [])
            if not dataset:
                return None
            series_map = dataset[0].get("series", {})
            if not series_map:
                return None
            series = next(iter(series_map.values()))
            observations = series.get("observations", {})
            if not observations:
                return None
            time_dim = (
                payload.get("structure", {})
                .get("dimensions", {})
                .get("observation", [])
            )
            time_values = time_dim[0].get("values", []) if time_dim else []
        except (AttributeError, IndexError, TypeError):
            return None

        try:
            sorted_keys = sorted(observations.keys(), key=lambda k: int(k), reverse=True)
        except (TypeError, ValueError):
            sorted_keys = list(observations.keys())[::-1]

        for k in sorted_keys:
            entry = observations.get(k) or []
            if not entry:
                continue
            value = entry[0]
            if value is None:
                continue
            try:
                idx = int(k)
                date_label = (
                    time_values[idx].get("id") if 0 <= idx < len(time_values) else None
                )
            except (ValueError, AttributeError):
                date_label = None
            try:
                return {"value": float(value), "date": date_label}
            except (TypeError, ValueError):
                continue
        return None

    async def get_series_latest(self, series_key: str) -> dict | None:
        """Dernière valeur d'une série ECB. None si indisponible."""
        full = self.SERIES.get(series_key.upper())
        if full is None:
            logger.warning("ecb série inconnue : %s", series_key)
            return None

        cache_key = Cache.build_key("ecb", "latest", series_key)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        payload = await self._fetch_raw(full, last_n=10)
        result = self._parse_latest(payload)
        if result is not None:
            await self.cache.set(cache_key, result, CACHE_TTL["macro"])
        return result

    async def get_series_observations(
        self, series_key: str, last_n: int = 120
    ) -> dict | None:
        """Observations brutes (SDMX-JSON) d'une série ECB."""
        full = self.SERIES.get(series_key.upper())
        if full is None:
            return None
        cache_key = Cache.build_key("ecb", "obs", f"{series_key}:{last_n}")
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        payload = await self._fetch_raw(full, last_n=last_n)
        if payload is not None:
            await self.cache.set(cache_key, payload, CACHE_TTL["macro"])
        return payload

    async def get_series_history(
        self, series_key: str, last_n: int = 400
    ) -> list[tuple[date, float]] | None:
        """Historique parsé (date, value) trié ASC, filtré non-null. None si KO."""
        full = self.SERIES.get(series_key.upper())
        if full is None:
            return None
        cache_key = Cache.build_key("ecb", "history", f"{series_key}:{last_n}")
        cached = await self.cache.get(cache_key)
        if cached is not None:
            try:
                return [(date.fromisoformat(d), float(v)) for d, v in cached]
            except (ValueError, TypeError):
                pass

        payload = await self._fetch_raw(full, last_n=last_n)
        if not payload:
            return None
        try:
            dataset = payload["dataSets"][0]
            series_map = dataset.get("series", {})
            if not series_map:
                return None
            series = next(iter(series_map.values()))
            observations = series.get("observations", {})
            time_dim = (
                payload.get("structure", {})
                .get("dimensions", {})
                .get("observation", [])
            )
            time_values = time_dim[0].get("values", []) if time_dim else []
        except (KeyError, IndexError, StopIteration, TypeError):
            return None

        history: list[tuple[date, float]] = []
        for k, entry in observations.items():
            if not entry:
                continue
            v = entry[0]
            if v is None:
                continue
            try:
                idx = int(k)
            except (ValueError, TypeError):
                continue
            if not (0 <= idx < len(time_values)):
                continue
            period = parse_ecb_period(time_values[idx].get("id"))
            if period is None:
                continue
            try:
                history.append((period, float(v)))
            except (ValueError, TypeError):
                continue
        history.sort(key=lambda x: x[0])
        if history:
            await self.cache.set(
                cache_key,
                [[d.isoformat(), v] for d, v in history],
                CACHE_TTL["macro"],
            )
        return history or None

    async def get_macro_dashboard_eu(self) -> dict[str, Any]:
        """Dashboard zone euro enrichi : valeurs courantes + 3mo/6mo/1y + history 12 mois."""
        keys = list(self.SERIES.keys())
        results = await asyncio.gather(
            *(self.get_series_history(k) for k in keys),
            return_exceptions=True,
        )
        out: dict[str, Any] = {}
        for k, r in zip(keys, results):
            if isinstance(r, Exception) or not r:
                out[k.lower()] = None
                continue
            out[k.lower()] = build_enriched_indicator(
                r, is_rate_like=(k in _RATE_LIKE_SERIES_ECB)
            )
        return out

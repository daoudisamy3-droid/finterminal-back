"""Endpoints macro US (préfixe /api/v1/macro). Source : FRED.

Graceful degradation : si FRED est indisponible, retourne data vide + 200,
jamais 500.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.cache import Cache
from app.config import CACHE_TTL
from app.services.ecb import EcbClient
from app.services.fred import FredClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro", tags=["macro"])


def _fred(request: Request) -> FredClient | None:
    return getattr(request.app.state, "fred", None)


def _ecb(request: Request) -> EcbClient | None:
    return getattr(request.app.state, "ecb", None)


@router.get("/us/dashboard")
async def macro_dashboard(request: Request) -> dict[str, Any]:
    """Tableau de bord macro US (séries clés FRED, dernières valeurs)."""
    fred = _fred(request)
    cache = request.app.state.cache
    if fred is None:
        return {"source": "none", "data": {}}

    cache_key = Cache.build_key("fred", "dashboard")
    cached = await cache.get(cache_key)
    if cached is not None:
        return {"source": "fred", "data": cached, "cached": True}

    started = time.monotonic()
    data = await fred.get_macro_dashboard()
    logger.info("macro/dashboard fred en %.0fms", (time.monotonic() - started) * 1000)

    if any(v is not None for v in data.values()):
        await cache.set(cache_key, data, CACHE_TTL["macro"])
        return {"source": "fred", "data": data, "cached": False}
    return {"source": "none", "data": data}


@router.get("/us/series/{series_key}")
async def macro_series(series_key: str, request: Request) -> dict[str, Any]:
    """Historique d'une série FRED (series_key parmi FredClient.SERIES)."""
    fred = _fred(request)
    key = series_key.upper()
    if key not in FredClient.SERIES:
        raise HTTPException(
            400,
            f"Série inconnue : {series_key}. Clés valides : {sorted(FredClient.SERIES)}",
        )
    if fred is None:
        return {"source": "none", "series": key, "data": []}

    series_id = FredClient.SERIES[key]
    data = await fred.get_series_observations(series_id, limit=120)
    if data is None:
        return {"source": "none", "series": key, "data": []}
    return {
        "source": "fred",
        "series": key,
        "series_id": series_id,
        "data": data.get("observations", []),
    }


@router.get("/eu/dashboard")
async def macro_dashboard_eu(request: Request) -> dict[str, Any]:
    """Tableau de bord macro zone euro (séries clés ECB, dernières valeurs)."""
    ecb = _ecb(request)
    cache = request.app.state.cache
    if ecb is None:
        return {"source": "none", "data": {}}

    cache_key = Cache.build_key("ecb", "dashboard")
    cached = await cache.get(cache_key)
    if cached is not None:
        return {"source": "ecb", "data": cached, "cached": True}

    started = time.monotonic()
    data = await ecb.get_macro_dashboard_eu()
    logger.info("macro/eu/dashboard ecb en %.0fms", (time.monotonic() - started) * 1000)

    if any(v is not None for v in data.values()):
        await cache.set(cache_key, data, CACHE_TTL["macro"])
        return {"source": "ecb", "data": data, "cached": False}
    return {"source": "none", "data": data}


@router.get("/eu/series/{series_key}")
async def macro_series_eu(series_key: str, request: Request) -> dict[str, Any]:
    """Observations brutes d'une série ECB (series_key parmi EcbClient.SERIES)."""
    ecb = _ecb(request)
    key = series_key.upper()
    if key not in EcbClient.SERIES:
        raise HTTPException(
            400,
            f"Série inconnue : {series_key}. Clés valides : {sorted(EcbClient.SERIES)}",
        )
    if ecb is None:
        return {"source": "none", "series": key, "data": None}
    payload = await ecb.get_series_observations(key, last_n=120)
    if payload is None:
        return {"source": "none", "series": key, "data": None}
    return {"source": "ecb", "series": key, "data": payload}

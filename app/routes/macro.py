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
from app.services.fred import FredClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro", tags=["macro"])


def _fred(request: Request) -> FredClient | None:
    return getattr(request.app.state, "fred", None)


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

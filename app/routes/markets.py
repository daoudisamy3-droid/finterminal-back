"""Endpoints marchés globaux (préfixe /api/v1/markets).

Indices/forex/commodities via TwelveData, IPO calendar via Finnhub.
Graceful degradation : data vide + 200 si source indisponible, jamais 500.
"""

from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Request

from app.cache import Cache
from app.config import CACHE_TTL

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/markets", tags=["markets"])


async def _cached_snapshot(
    request: Request, kind: str, fetch_name: str
) -> dict[str, Any]:
    """Helper commun pour indices/forex/commodities via TwelveData (caché 5min)."""
    twelvedata = getattr(request.app.state, "twelvedata", None)
    cache = request.app.state.cache
    if twelvedata is None:
        return {"source": "none", "data": {}}

    cache_key = Cache.build_key("twelvedata", "snapshot", kind)
    cached = await cache.get(cache_key)
    if cached is not None:
        return {"source": "twelvedata", "data": cached, "cached": True}

    started = time.monotonic()
    data = await getattr(twelvedata, fetch_name)()
    logger.info("markets/%s twelvedata en %.0fms", kind, (time.monotonic() - started) * 1000)

    if isinstance(data, dict) and any(v is not None for v in data.values()):
        await cache.set(cache_key, data, CACHE_TTL["markets"])
        return {"source": "twelvedata", "data": data, "cached": False}
    return {"source": "none", "data": data or {}}


@router.get("/indices")
async def indices(request: Request) -> dict[str, Any]:
    """Snapshot des principaux indices mondiaux."""
    return await _cached_snapshot(request, "indices", "get_index_snapshot")


@router.get("/forex")
async def forex(request: Request) -> dict[str, Any]:
    """Snapshot des principales paires forex."""
    return await _cached_snapshot(request, "forex", "get_forex_snapshot")


@router.get("/commodities")
async def commodities(request: Request) -> dict[str, Any]:
    """Snapshot des principales matières premières."""
    return await _cached_snapshot(request, "commodities", "get_commodities_snapshot")


@router.get("/ipo-calendar")
async def ipo_calendar(request: Request) -> dict[str, Any]:
    """Calendrier des IPO à venir (30 prochains jours, Finnhub)."""
    finnhub = getattr(request.app.state, "finnhub", None)
    cache = request.app.state.cache
    if finnhub is None:
        return {"source": "none", "data": []}

    from_date = date.today()
    to_date = from_date + timedelta(days=30)
    cache_key = Cache.build_key(
        "finnhub", "ipo", f"{from_date.isoformat()}:{to_date.isoformat()}"
    )
    cached = await cache.get(cache_key)
    if cached is not None:
        return {"source": "finnhub", "data": cached, "cached": True}

    payload = await finnhub.get_ipo_calendar(from_date.isoformat(), to_date.isoformat())
    if payload is None:
        return {"source": "none", "data": []}
    ipos = payload.get("ipoCalendar", []) if isinstance(payload, dict) else []
    await cache.set(cache_key, ipos, CACHE_TTL["ipo_calendar"])
    return {"source": "finnhub", "data": ipos, "cached": False}

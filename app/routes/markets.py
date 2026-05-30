"""Endpoints marchés globaux (préfixe /api/v1/markets).

Indices/forex/commodities : **yfinance prioritaire** (gratuit, illimité,
tickers Yahoo officiels — TwelveData free ne couvre pas les indices et
retourne parfois des actions homonymes). TwelveData reste en backup.
Format de réponse identique quelle que soit la source (normalisation).
IPO calendar via Finnhub.
"""

from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Request

from app.cache import Cache
from app.config import CACHE_TTL
from app.config_routing import ROUTING_POLICY
from app.routing import try_sources_chain
from app.services import normalize

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/markets", tags=["markets"])


def _has_data(snapshot: dict | None) -> bool:
    return bool(snapshot) and any(v is not None for v in snapshot.values())


async def _resolve_snapshot(
    request: Request,
    kind: str,
    yf_method: str,
    td_method: str,
) -> dict[str, Any]:
    """Routing yfinance -> twelvedata avec cache et normalisation."""
    cache = request.app.state.cache
    yfsvc = getattr(request.app.state, "yfinance", None)
    twelvedata = getattr(request.app.state, "twelvedata", None)

    cache_key = Cache.build_key("markets", "snapshot", kind)
    cached = await cache.get(cache_key)
    if cached is not None:
        return {
            "source": cached.get("source", "yfinance"),
            "data": cached.get("data", {}),
            "cached": True,
        }

    async def _yf() -> dict | None:
        if yfsvc is None:
            return None
        snap = await getattr(yfsvc, yf_method)()
        return snap if _has_data(snap) else None

    async def _td() -> dict | None:
        if twelvedata is None:
            return None
        raw = await getattr(twelvedata, td_method)()
        if not raw:
            return None
        normalized = {k: normalize.twelvedata_market_entry(v) for k, v in raw.items()}
        return normalized if _has_data(normalized) else None

    builders = {"yfinance": _yf, "twelvedata": _td}
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY["markets_global"]
        if name in builders
    ]

    started = time.monotonic()
    source, data = await try_sources_chain(sources, kind)
    logger.info(
        "markets/%s résolu par %s en %.0fms",
        kind,
        source,
        (time.monotonic() - started) * 1000,
    )

    if data is None:
        return {"source": "none", "data": {}}

    payload = {"source": source, "data": data}
    await cache.set(cache_key, payload, CACHE_TTL["markets"])
    return {**payload, "cached": False}


@router.get("/indices")
async def indices(request: Request) -> dict[str, Any]:
    """Snapshot des principaux indices mondiaux (yfinance prioritaire)."""
    return await _resolve_snapshot(
        request, "indices", "get_indices_snapshot", "get_index_snapshot"
    )


@router.get("/forex")
async def forex(request: Request) -> dict[str, Any]:
    """Snapshot des principales paires forex (yfinance prioritaire)."""
    return await _resolve_snapshot(
        request, "forex", "get_yfx_snapshot", "get_forex_snapshot"
    )


@router.get("/commodities")
async def commodities(request: Request) -> dict[str, Any]:
    """Snapshot des principales matières premières (yfinance prioritaire)."""
    return await _resolve_snapshot(
        request, "commodities", "get_ycommodities_snapshot", "get_commodities_snapshot"
    )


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

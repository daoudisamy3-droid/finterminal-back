"""Observabilité légère (préfixe /api/v1/health).

Par défaut : ne ping PAS les API externes (économie de quota). Vérifie la
présence des clés, Redis et Postgres. Mode ?deep=true : ping réel de chaque
source (à la demande, pour debug).
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import text

from app import config
from app.db.database import engine
from app.services.fred import FredClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/health", tags=["health"])


async def _postgres_connected() -> bool:
    if engine is None:
        return False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("health: postgres KO : %s", e)
        return False


async def _ping(label: str, coro_factory) -> dict[str, Any]:
    started = time.monotonic()
    try:
        result = await asyncio.wait_for(coro_factory(), timeout=5.0)
        ok = result is not None
    except Exception as e:  # noqa: BLE001
        logger.info("health deep %s KO : %s", label, e)
        ok = False
    return {"ok": ok, "latency_ms": round((time.monotonic() - started) * 1000, 1)}


@router.get("")
async def health(request: Request, deep: bool = Query(False)) -> dict[str, Any]:
    """Statut du service. Sans deep : pas de hit des API externes.

    **Cet endpoint est joignable sans clé, et c'est délibéré.** Il porte le
    bloc `access_control`, qui rend la fermeture de l'API vérifiable de
    l'extérieur :

    - `configured` — une clé partagée est-elle posée sur ce service ? Sans
      elle le middleware est inerte, et rien d'autre ne distingue de
      l'extérieur « clé posée, tout le monde l'envoie » de « clé jamais posée,
      contrôle éteint » : les deux servent 200.
    - `request_authenticated` — la requête COURANTE portait-elle une clé
      valide ? C'est le seul moyen de valider une clé avant de s'en servir
      ailleurs, sans avoir à provoquer un 401 sur un vrai endpoint.

    Deux booléens, jamais la valeur, jamais un fragment de la valeur.

    `?deep=true` en revanche EXIGE une clé valide : il émet six appels
    sortants vers nos fournisseurs, et une sonde anonyme laisse un inconnu
    consommer nos quotas. L'état est public, la sonde ne l'est pas.
    """
    configured = bool(getattr(request.state, "api_key_configured", False))
    authenticated = bool(getattr(request.state, "api_key_valid", False))

    if deep and configured and not authenticated:
        logger.warning("health deep refusé : clé partagée absente ou invalide")
        raise HTTPException(
            status_code=401,
            detail=(
                "La sonde ?deep=true exige une clé valide : elle émet des "
                "appels vers les fournisseurs. L'état du service, lui, est "
                "servi sans clé."
            ),
        )

    cache = getattr(request.app.state, "cache", None)
    cache_connected = bool(getattr(cache, "enabled", False))
    pg_connected = await _postgres_connected()

    sources: dict[str, Any] = {
        "fmp": {"configured": True, "key_present": config.FMP_API_KEY is not None},
        "yfinance": {"configured": True},
        "finnhub": {"configured": True, "key_present": config.FINNHUB_API_KEY is not None},
        "fred": {"configured": True, "key_present": config.FRED_API_KEY is not None},
        "twelvedata": {
            "configured": True,
            "key_present": config.TWELVEDATA_API_KEY is not None,
        },
        "ecb": {"configured": True, "key_required": False},
    }

    payload: dict[str, Any] = {
        "status": "ok",
        # Deux booléens, jamais la valeur. C'est ce bloc qui rend la
        # fermeture de l'API mesurable de l'extérieur.
        "access_control": {
            "configured": configured,
            "request_authenticated": authenticated,
        },
        "sources": sources,
        "cache": {"redis_connected": cache_connected},
        "db": {"postgres_connected": pg_connected},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    if deep:
        state = request.app.state
        fmp = getattr(state, "fmp", None)
        yfsvc = getattr(state, "yfinance", None)
        finnhub = getattr(state, "finnhub", None)
        fred = getattr(state, "fred", None)
        twelvedata = getattr(state, "twelvedata", None)

        checks: dict[str, Any] = {}
        if fmp is not None:
            checks["fmp"] = await _ping("fmp", lambda: fmp.get_quote("AAPL"))
        if yfsvc is not None:
            checks["yfinance"] = await _ping("yfinance", lambda: yfsvc.get_info("AAPL"))
        if finnhub is not None:
            checks["finnhub"] = await _ping("finnhub", lambda: finnhub.get_quote("AAPL"))
        if fred is not None:
            checks["fred"] = await _ping(
                "fred", lambda: fred.get_series_latest(FredClient.SERIES["FED_FUNDS_RATE"])
            )
        if twelvedata is not None:
            checks["twelvedata"] = await _ping(
                "twelvedata", lambda: twelvedata.get_quote("AAPL")
            )
        ecb = getattr(state, "ecb", None)
        if ecb is not None:
            # `ECB_MAIN_RATE` = facilité de dépôt (DFR) depuis le 2026-09-16 :
            # la sonde interroge la série que le tableau de bord sert en tête.
            checks["ecb"] = await _ping(
                "ecb", lambda: ecb.get_series_latest("ECB_MAIN_RATE")
            )
        payload["deep_checks"] = checks

    return payload

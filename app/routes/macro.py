"""Endpoints macro (préfixe /api/v1/macro). Sources : FRED (US), BCE (zone euro).

Graceful degradation : si la source est indisponible, retourne data vide + 200,
jamais 500.

Historique long (`docs/macro-history.md`) : les deux routes `/series/{key}`
acceptent des paramètres d'historique, tous optionnels. Sans eux, la requête
envoyée à la source est exactement celle d'avant (120 derniers points). Une
valeur invalide est refusée en **422** AVANT l'appel : laissée passer, elle
reviendrait en 400 de la source, que les clients traduisent en panne, donc en
`source: "none"` — une erreur d'appelant déguisée en indisponibilité.
"""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.cache import Cache
from app.config import CACHE_TTL
from app.services import ecb as ecb_module
from app.services import fred as fred_module
from app.services.ecb import EcbClient
from app.services.fred import FRED_MAX_LIMIT, FredClient, FredParameterError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro", tags=["macro"])

# Nombre de points servis sans paramètre d'historique. Inchangé.
DEFAULT_SERIES_LIMIT = 120
# Plafond de `limit` côté BCE. L'API SDMX n'en annonce pas ; 100 000 couvre
# 270 ans de quotidien calendaire, comme le plafond FRED.
ECB_MAX_LIMIT = 100_000

# Les `Literal` sont recopiés des tuples du client FRED — un test vérifie
# qu'ils coïncident. Ils donnent le 422 et l'énumération dans l'OpenAPI.
FredUnits = Literal["lin", "chg", "ch1", "pch", "pc1", "pca", "cch", "cca", "log"]
FredFrequency = Literal[
    "d", "w", "bw", "m", "q", "sa", "a",
    "wef", "weth", "wew", "wetu", "wem", "wesu", "wesa", "bwew", "bwem",
]
FredAggregation = Literal["avg", "sum", "eop"]


def _fred(request: Request) -> FredClient | None:
    return getattr(request.app.state, "fred", None)


def _ecb(request: Request) -> EcbClient | None:
    return getattr(request.app.state, "ecb", None)


def _reject_future(name: str, value: date | None) -> None:
    """422 sur une date de début postérieure à aujourd'hui.

    Mesuré côté BCE : `startPeriod=2030-01-01` rend un 400 HTML, qui
    sortirait en `source: "none"`. Une date future est une erreur d'appelant.
    """
    if value is not None and value > date.today():
        raise HTTPException(422, f"{name} est dans le futur : {value.isoformat()}")


@router.get("/us/dashboard")
async def macro_dashboard(request: Request) -> dict[str, Any]:
    """Tableau de bord macro US (séries clés FRED, dernières valeurs)."""
    fred = _fred(request)
    cache = request.app.state.cache
    if fred is None:
        return {"source": "none", "data": {}}

    cache_key = Cache.build_key(
        "fred", "dashboard", fred_module.DASHBOARD_CACHE_VERSION
    )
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
async def macro_series(
    series_key: str,
    request: Request,
    observation_start: date | None = Query(
        None, description="Première date servie (AAAA-MM-JJ)."
    ),
    observation_end: date | None = Query(
        None, description="Dernière date servie (AAAA-MM-JJ)."
    ),
    units: FredUnits | None = Query(
        None,
        description="Transformation calculée par FRED (pc1 = glissement annuel en %).",
    ),
    frequency: FredFrequency | None = Query(
        None, description="Agrégation vers une fréquence plus basse (m, q, a…)."
    ),
    aggregation_method: FredAggregation | None = Query(
        None, description="Méthode d'agrégation ; exige `frequency`."
    ),
    limit: int | None = Query(
        None,
        ge=1,
        le=FRED_MAX_LIMIT,
        description=(
            "Nombre maximal de points, les plus récents d'abord. Défaut : 120 "
            "sans `observation_start`, tout l'historique demandé avec."
        ),
    ),
) -> dict[str, Any]:
    """Historique d'une série FRED (series_key parmi FredClient.SERIES).

    Observations les plus récentes d'abord. Sans paramètre, 120 points.
    """
    fred = _fred(request)
    key = series_key.upper()
    if key not in FredClient.SERIES:
        raise HTTPException(
            400,
            f"Série inconnue : {series_key}. Clés valides : {sorted(FredClient.SERIES)}",
        )
    _reject_future("observation_start", observation_start)
    if (
        observation_start is not None
        and observation_end is not None
        and observation_start > observation_end
    ):
        raise HTTPException(422, "observation_start est postérieure à observation_end")
    if aggregation_method is not None and frequency is None:
        # FRED l'ignorerait en silence : l'appelant croirait avoir une moyenne.
        raise HTTPException(422, "aggregation_method n'a d'effet qu'avec frequency")

    # Avec une date de début et sans limite, on sert tout l'intervalle : une
    # limite de 120 sur un tri descendant rendrait les 120 DERNIERS points et
    # ignorerait la date demandée sans le dire.
    effective_limit = limit
    if effective_limit is None:
        effective_limit = (
            FRED_MAX_LIMIT if observation_start is not None else DEFAULT_SERIES_LIMIT
        )

    series_id = FredClient.SERIES[key]
    envelope: dict[str, Any] = {
        "series": key,
        "series_id": series_id,
        "label": FredClient.LABELS[key],
        "params": {
            "observation_start": observation_start.isoformat() if observation_start else None,
            "observation_end": observation_end.isoformat() if observation_end else None,
            "units": units or "lin",
            "frequency": frequency,
            "aggregation_method": aggregation_method,
            "limit": effective_limit,
            "sort_order": "desc",
        },
    }
    if fred is None:
        return {"source": "none", **envelope, "data": []}

    try:
        data = await fred.get_series_observations(
            series_id,
            limit=effective_limit,
            observation_start=observation_start,
            observation_end=observation_end,
            units=units,
            frequency=frequency,
            aggregation_method=aggregation_method,
        )
    except FredParameterError as e:
        raise HTTPException(422, f"FRED refuse la requête : {e.message}")
    if data is None:
        return {"source": "none", **envelope, "data": []}
    observations = data.get("observations", [])
    return {
        "source": "fred",
        **envelope,
        "count": len(observations),
        "data": observations,
    }


@router.get("/eu/dashboard")
async def macro_dashboard_eu(request: Request) -> dict[str, Any]:
    """Tableau de bord macro zone euro (séries clés ECB, dernières valeurs)."""
    ecb = _ecb(request)
    cache = request.app.state.cache
    if ecb is None:
        return {"source": "none", "data": {}}

    cache_key = Cache.build_key(
        "ecb", "dashboard", ecb_module.DASHBOARD_CACHE_VERSION
    )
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
async def macro_series_eu(
    series_key: str,
    request: Request,
    start_period: date | None = Query(
        None, description="Première date servie (AAAA-MM-JJ), `startPeriod` SDMX."
    ),
    limit: int | None = Query(
        None,
        ge=1,
        le=ECB_MAX_LIMIT,
        description=(
            "N dernières observations (`lastNObservations`). Défaut : 120 sans "
            "`start_period`, tout l'historique demandé avec."
        ),
    ),
) -> dict[str, Any]:
    """Observations brutes d'une série ECB (series_key parmi EcbClient.SERIES)."""
    ecb = _ecb(request)
    key = series_key.upper()
    if key not in EcbClient.SERIES:
        raise HTTPException(
            400,
            f"Série inconnue : {series_key}. Clés valides : {sorted(EcbClient.SERIES)}",
        )
    _reject_future("start_period", start_period)

    effective_limit: int | None = limit
    if effective_limit is None and start_period is None:
        effective_limit = DEFAULT_SERIES_LIMIT

    envelope: dict[str, Any] = {
        "series": key,
        "series_id": EcbClient.SERIES[key],
        "label": EcbClient.LABELS[key],
        "params": {
            "start_period": start_period.isoformat() if start_period else None,
            "limit": effective_limit,
        },
    }
    if ecb is None:
        return {"source": "none", **envelope, "data": None}
    payload = await ecb.get_series_observations(
        key, last_n=effective_limit, start_period=start_period
    )
    if payload is None:
        return {"source": "none", **envelope, "data": None}
    return {"source": "ecb", **envelope, "data": payload}

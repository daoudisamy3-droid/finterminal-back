"""Endpoints macro (préfixe /api/v1/macro). Sources : FRED (US), BCE (zone euro).

Graceful degradation : si la source est indisponible, retourne data vide + 200,
jamais 500.

Historique long (`docs/macro-history.md`) : les deux routes `/series/{key}`
acceptent des paramètres d'historique, tous optionnels. Sans eux, la requête
envoyée à la source est exactement celle d'avant (120 derniers points). Une
valeur invalide est refusée en **422** AVANT l'appel : laissée passer, elle
reviendrait en 400 de la source, que les clients traduisent en panne, donc en
`source: "none"` — une erreur d'appelant déguisée en indisponibilité.

Macro étendue (`docs/macro-extended.md`) : groupes `/us/extended`, courbe
`/us/curve`, liquidité nette `/us/net-liquidity`, calendrier `/us/calendar`
(FRED) et positionnement `/cftc/positioning` (CFTC). Même règle : dégradation
en 200, jamais 500 ; paramètre invalide en 422 avant tout appel.
"""

from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.cache import Cache
from app.config import CACHE_TTL
from app.services import cot_positioning as cot
from app.services import ecb as ecb_module
from app.services import fred as fred_module
from app.services import macro_extended as mx
from app.services.cftc import CftcClient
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


def _cftc(request: Request) -> CftcClient | None:
    return getattr(request.app.state, "cftc", None)


def _fred_usable(fred: FredClient | None) -> bool:
    """Client présent ET clé configurée. Sans clé, aucun appel n'est tenté."""
    return fred is not None and fred.api_key is not None


def _parse_csv_choices(
    name: str, raw: str | None, allowed: tuple[str, ...]
) -> list[str] | None:
    """Liste séparée par des virgules, validée contre `allowed` (422 sinon).

    `None` ou vide -> `None` (tout). Casse normalisée comme les clés de série :
    `allowed` fixe la casse de référence.
    """
    if raw is None or not raw.strip():
        return None
    by_norm = {a.lower(): a for a in allowed}
    out: list[str] = []
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        match = by_norm.get(token.lower())
        if match is None:
            raise HTTPException(
                422, f"{name} inconnu : {token}. Valeurs admises : {list(allowed)}"
            )
        if match not in out:
            out.append(match)
    return out or None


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
    spec = mx.spec_for(key)
    envelope: dict[str, Any] = {
        "series": key,
        "series_id": series_id,
        "label": FredClient.LABELS[key],
        # Unité et fréquence MESURÉES (fiche FRED) pour les clés du registre
        # étendu ; `null` pour les clés historiques non décrites. `units`
        # (transformation FRED) peut changer l'unité servie : `pc1` rend des %.
        "unit": spec.unit if spec else None,
        "frequency": spec.frequency if spec else None,
        "note": FredClient.NOTES.get(key),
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


# --- Macro étendue (FRED) ---------------------------------------------------


@router.get("/us/extended")
async def macro_extended(
    request: Request,
    groups: str | None = Query(
        None,
        description=(
            "Groupes séparés par des virgules, parmi : "
            + ", ".join(mx.GROUP_IDS)
            + ". Défaut : tous."
        ),
    ),
) -> dict[str, Any]:
    """Macro US étendue, par groupes (valeur, date, deltas, historique court).

    Chaque groupe est caché à part, au TTL de sa série la plus rapide ; chaque
    série l'est en dessous, au TTL de sa fréquence. Clé FRED absente -> tous
    les groupes `unavailable`, `source: "none"`, sans aucun appel.
    """
    wanted = _parse_csv_choices("groupe", groups, mx.GROUP_IDS) or list(mx.GROUP_IDS)
    fred = _fred(request)
    cache = request.app.state.cache

    if not _fred_usable(fred):
        data = {
            g: {
                "label": mx.GROUP_LABELS[g],
                "status": "unavailable",
                "unavailable_reason": "fred_key_missing",
                "indicators": {},
            }
            for g in wanted
        }
        return {"source": "none", "data": data, "cached": False}

    started = time.monotonic()
    data = {}
    all_cached = True
    for g in wanted:
        key = Cache.build_key(
            "fred", "extended", fred_module.EXTENDED_CACHE_VERSION, g
        )
        cached = await cache.get(key)
        if cached is not None:
            data[g] = cached
            continue
        all_cached = False
        payload = await fred.get_extended_group(g)  # type: ignore[union-attr]
        if payload["status"] != "unavailable":
            await cache.set(key, payload, CACHE_TTL[mx.group_ttl_key(g)])
        data[g] = payload
    logger.info(
        "macro/us/extended %s en %.0fms",
        ",".join(wanted),
        (time.monotonic() - started) * 1000,
    )
    served = any(v.get("status") != "unavailable" for v in data.values())
    return {
        "source": "fred" if served else "none",
        "data": data,
        "cached": all_cached,
    }


@router.get("/us/curve")
async def macro_curve(
    request: Request,
    curve_date: date | None = Query(
        None,
        alias="date",
        description="Date de la courbe (AAAA-MM-JJ). Défaut : dernière séance.",
    ),
) -> dict[str, Any]:
    """Courbe du Trésor US (1 mois à 30 ans) et réelle (TIPS), à une date.

    Comparaisons servies : un mois et un an avant, chacune lue à UNE séance.
    """
    _reject_future("date", curve_date)
    if curve_date is not None and curve_date < CURVE_MIN_DATE:
        raise HTTPException(
            422, "date antérieure au premier point du 10 ans (1962-01-02)"
        )
    fred = _fred(request)
    if not _fred_usable(fred):
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "fred_key_missing",
        }

    cache = request.app.state.cache
    key = Cache.build_key(
        "fred",
        "curve",
        fred_module.EXTENDED_CACHE_VERSION,
        curve_date.isoformat() if curve_date else "latest",
    )
    cached = await cache.get(key)
    if cached is not None:
        return {"source": "fred", "data": cached, "cached": True}
    curve = await fred.get_curve(curve_date)  # type: ignore[union-attr]
    if curve is None:
        return {"source": "none", "data": None, "cached": False}
    await cache.set(key, curve, CACHE_TTL["macro"])
    return {"source": "fred", "data": curve, "cached": False}


# Premier point de DGS10, la maturité de référence de la courbe.
CURVE_MIN_DATE = date(1962, 1, 2)


@router.get("/us/net-liquidity")
async def macro_net_liquidity(
    request: Request,
    observation_start: date | None = Query(
        None,
        description=(
            "Première date (AAAA-MM-JJ), au plus tôt 2014-01-01. Défaut : "
            "deux ans avant aujourd'hui."
        ),
    ),
) -> dict[str, Any]:
    """Liquidité nette de la Fed, série hebdomadaire longue (mercredis alignés)."""
    _reject_future("observation_start", observation_start)
    if (
        observation_start is not None
        and observation_start < mx.NET_LIQUIDITY_MIN_START
    ):
        raise HTTPException(
            422,
            "observation_start avant 2014-01-01 : l'ON RRP n'existe en continu "
            "que depuis la facilité permanente (fin 2013), la série serait "
            "trouée.",
        )
    start = observation_start or (
        date.today() - timedelta(days=365 * mx.NET_LIQUIDITY_DEFAULT_YEARS)
    )
    fred = _fred(request)
    if not _fred_usable(fred):
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "fred_key_missing",
        }
    data = await fred.get_net_liquidity(start)  # type: ignore[union-attr]
    if data is None:
        return {"source": "none", "data": None}
    return {"source": "fred", "data": data}


@router.get("/us/calendar")
async def macro_calendar(
    request: Request,
    days: int = Query(
        mx.CALENDAR_DEFAULT_DAYS,
        ge=1,
        le=mx.CALENDAR_MAX_DAYS,
        description="Horizon en jours à partir d'aujourd'hui (1 à 90).",
    ),
) -> dict[str, Any]:
    """Prochaines publications macro US suivies (CPI, emploi, PIB, PCE…).

    Source : calendrier FRED (`releases/dates`), filtré sur une liste explicite
    de publications. Aucune heure servie : l'API FRED n'en donne pas.
    """
    today = date.today()
    start, end = mx.calendar_window(today, days)
    envelope: dict[str, Any] = {
        "window": {"start": start.isoformat(), "end": end.isoformat(), "days": days},
        "tracked": [
            {"release_id": rid, "key": k, "label": label}
            for rid, (k, label) in mx.TRACKED_RELEASES.items()
        ],
    }
    fred = _fred(request)
    if not _fred_usable(fred):
        return {
            "source": "none",
            "data": {
                **envelope,
                "releases": [],
                "unavailable_reason": "fred_key_missing",
            },
        }
    raw = await fred.get_release_dates(start, end)  # type: ignore[union-attr]
    if raw is None:
        return {"source": "none", "data": {**envelope, "releases": []}}
    return {
        "source": "fred",
        "data": {
            **envelope,
            "releases": mx.build_calendar(raw["rows"], start, end, today),
            "fred_rows_read": len(raw["rows"]),
            "fred_rows_total": raw["count"],
            "truncated": raw["truncated"],
        },
    }


# --- Positionnement CFTC ----------------------------------------------------


@router.get("/cftc/positioning")
async def cftc_positioning(
    request: Request,
    contracts: str | None = Query(
        None,
        description=(
            "Contrats séparés par des virgules, parmi : "
            + ", ".join(cot.CONTRACT_KEYS)
            + ". Défaut : tous."
        ),
    ),
) -> dict[str, Any]:
    """Positionnement hebdomadaire CFTC (COT) sur une liste explicite de contrats.

    Matières premières : rapport Disaggregated, `managed money`. Financiers :
    rapport TFF, `leveraged funds`. Données du mardi, publiées le vendredi.
    """
    wanted = _parse_csv_choices("contrat", contracts, cot.CONTRACT_KEYS)
    client = _cftc(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data = await client.get_positioning(wanted)
    if data is None:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "cftc_unreachable",
        }
    return {"source": "cftc", "data": data}

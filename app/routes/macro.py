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

Primary dealers (`docs/phase0/primary-dealers.md`) : `/primary-dealers/positions`
(NY Fed), à la requête comme la CFTC, sans paramètre. Titres de la Fed
(`docs/phase0/soma.md`) : `/soma/holdings`, même client, deux appels à froid.

Trafic maritime (`docs/phase0/portwatch.md`) : `/portwatch/chokepoints` et
`/portwatch/ports/{port_id}` (FMI PortWatch), à la requête, cachés 6 h.

Documents du FOMC (`docs/phase0/fomc-documents.md`) : `/fomc/meetings` et
`/fomc/meetings/{meeting_date}` (site du Board), à la requête, sans table.

Valeurs telles que publiées (`docs/phase0/alfred-revisions.md`) :
`/us/revisions/{series_key}`, millésimes FRED lus à la requête, un appel par clé.

Énergie (`docs/eia-energy.md`) : `/energy/petroleum` et `/energy/gas-storage`
(EIA). Les deux répondent **sans aucune clé** ; `EIA_API_KEY` n'ouvre que le
bloc `seasonal` du pétrole, dont la raison d'indisponibilité nomme la variable
à poser plutôt qu'une panne.

Régime (`docs/phase0/regime-macro.md`) : `/us/regime/stress` LIT la table
`macro_regime_stress` écrite par le job hebdomadaire (lot 10a-2) — elle ne
calcule rien, et ne va jamais chez FRED. `/us/regime/inflation-liquidity`,
elle, calcule à la requête (`docs/phase0/regime-inflation-liquidite.md` §4).

GDPNow (`docs/phase0/gdpnow.md`) : `/us/gdpnow` sert une ESTIMATION DE MODÈLE,
seule exception à la règle « séries publiées » (`docs/macro-extended.md`), à
part de `EXTENDED_SERIES`, sans seuil ni régime.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy import func

from app.cache import Cache
from app.config import CACHE_TTL
from app.db import database as db_module
from app.db.models import MacroRegimeStress
from app.db.models import WorldBankIndicatorValue
from app.models.responses import ErrorResponse
from app.services import alfred_revisions as alfred
from app.services import cot_positioning as cot
from app.services import ecb as ecb_module
from app.services import euro_curve
from app.services import euro_curve_detail as ecd
from app.services import eia_energy
from app.services import fred as fred_module
from app.services import fred_search
from app.services import unit_labels
from app.services import wdi
from app.services import gdpnow as gdp
from app.services import macro_extended as mx
from app.services import macro_level_detail as mld
from app.services import macro_inflation_liquidity as mil
from app.services.cftc import CftcClient
from app.services.euro_curve_service import fetch_euro_curve
from app.services.ecb import EcbClient
from app.services.eia import FAILURE_REFUSED, EiaClient
from app.services.fred import FRED_MAX_LIMIT, FredClient, FredParameterError
from app.services.nyfed import NyFedClient
from app.services import fomc as fomc_module
from app.services.fomc import FomcClient
from app.services.portwatch import PORT_ID_RE, PortWatchClient
from app.services import gpr, pink_sheet
from app.services.worldbank import WorldBankClient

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


def today_local() -> date:
    """Jour de référence des routes macro. Une FONCTION, et une seule.

    Elle existe pour être FIGÉE par un test. Deux paramètres de
    `/macro/{us,eu}/series/{clé}` étaient vérifiés contre `date.today() + 1
    jour`, valeur que `parametrize` évalue à la COLLECTE quand la route lit son
    horloge à la REQUÊTE : un run qui enjambe minuit compare un paramètre
    d'hier à un aujourd'hui qui a changé, la date cesse d'être future, le 422
    devient 200 — et l'appel sortant que le test interdit PART réellement.

    Les DOUZE lectures d'horloge du module passent par ici, pas seulement les
    deux de `_reject_future`. Figer une horloge en laissant les autres lire le
    temps réel est exactement l'asymétrie qui avait rendu invisible le défaut
    de `/analyst-actions` : les deux chemins affichaient le même nombre, et
    rien ne distinguait celui qui était figé de celui qui ne l'était pas.

    Reste LOCALE, comme l'était `date.today()` : zéro changement de ce qui est
    servi. Que l'âge d'une donnée doive se compter en UTC est une autre
    question, mesurée et argumentée ailleurs (`freshness`, dans
    `app/routes/health.py`) ; elle n'est pas tranchée ici.
    """
    return date.today()


def now_utc() -> datetime:
    """Instant de référence, pour ce qui dépend de l'HEURE et pas du jour :
    le prochain rapport pétrole sort à 10:30 ET (R169). Une fonction, pour
    être figée par un test, comme `today_local`."""
    return datetime.now(timezone.utc)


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
    if value is not None and value > today_local():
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


# Déclarée AVANT `/us/series/{series_key}` : sinon « search » y serait lu comme
# une clé et rendrait 400 « Série inconnue ».
@router.get("/us/series/search")
async def macro_series_search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=200, description="Texte cherché chez FRED."),
    order_by: Literal["search_rank", "popularity"] = Query(
        "search_rank",
        description="`search_rank` (pertinence, défaut de FRED) ou `popularity`.",
    ),
    limit: int = Query(
        fred_search.DEFAULT_LIMIT,
        ge=1,
        le=fred_search.MAX_LIMIT,
        description=f"Lignes servies, {fred_search.MAX_LIMIT} au plus (borne mesurée).",
    ),
) -> dict[str, Any]:
    """Recherche libre de séries FRED (R27-1) : métadonnées, aucune observation.

    `series_key` de chaque ligne : la clé sous laquelle `/us/series/{clé}` la
    sert, `null` si le terminal ne la sert pas. Décision et mesures :
    `docs/phase0/recherche-fred.md`.
    """
    text = " ".join(q.split())
    if not text:
        raise HTTPException(422, "q est vide")
    envelope: dict[str, Any] = {
        "query": {"q": text, "order_by": order_by, "limit": limit},
        "read_at": None,
        "count": None,
        "returned": 0,
        "observation_end_over_2y": None,
        "note": fred_search.NOTE,
        "data": [],
    }
    fred = _fred(request)
    if not _fred_usable(fred):
        return {"source": "none", **envelope}

    cache = request.app.state.cache
    cache_key = Cache.build_key(
        "fred", "series_search", "v1", order_by, limit, text.lower()
    )
    cached = await cache.get(cache_key)
    if cached is not None:
        return {"source": "fred", **cached, "query": envelope["query"], "cached": True}

    try:
        body = await fred.search_series(text, limit=limit, order_by=order_by)  # type: ignore[union-attr]
    except FredParameterError as e:
        raise HTTPException(422, f"FRED refuse la requête : {e.message}")
    except Exception as e:  # noqa: BLE001
        logger.warning("fred series/search failed: %s: %s", type(e).__name__, e)
        return {"source": "none", **envelope}
    if not isinstance(body, dict):
        return {"source": "none", **envelope}

    payload = fred_search.build_payload(
        q=text,
        order_by=order_by,
        limit=limit,
        body=body,
        keys_by_id=fred_search.servable_keys(FredClient.SERIES),
        today=today_local(),
        read_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    await cache.set(cache_key, payload, CACHE_TTL["macro_search"])
    return {"source": "fred", **payload, "cached": False}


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
        # étendu ; `null` pour les clés historiques non décrites.
        #
        # D268 : `units` (transformation FRED) CHANGE l'unité servie — `pc1` rend
        # des %, `chg` une différence, `log` un logarithme — et ce champ servait
        # l'unité du registre quelle que soit la transformation. Le commentaire
        # qui tenait ici le reconnaissait déjà ; il disait vrai, le champ non.
        # `unit` reste l'unité DE LA SÉRIE (contrat inchangé) et `unit_served`
        # dit celle des valeurs réellement rendues.
        "unit": spec.unit if spec else None,
        "unit_served": unit_labels.unit_after_fred_transform(
            spec.unit if spec else None, units
        ),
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


# --- Une série macro en détail (R89-4b : les taux ; R89-5b : les niveaux) -----

# v2 (R89-5b) : unité de variation par série, % à côté, règle de rang nommée,
# dates sans valeur, révisions.
LEVEL_DETAIL_CACHE_VERSION = "v2"


@router.get("/us/series/{series_key}/detail")
async def macro_series_detail(series_key: str, request: Request) -> dict[str, Any]:
    """Une série macro en détail, sur tout son historique FRED (R89-4b, R89-5b).

    Les 37 clés des groupes `rates`, `real_rates` et `credit`. Gabarit mesuré
    par `docs/phase0/detail-serie-niveau.md` : variations en POINTS, plus haut
    et plus bas datés, deux rangs du jour, trous nommés ; épisodes sous zéro
    des deux écarts de courbe ; moyenne mensuelle longue du 10 ans, d'Aaa et
    de Baa ; « 10 ans moins inflation, calcul » sur le taux réel à 10 ans.

    Et les 40 « autres séries » (liquidité, cycle hors NBER, stress, profits,
    incertitude), mesurées par `docs/phase0/detail-serie-niveau-autres.md` :
    variation dans l'unité de la série et en % si toute l'histoire est
    strictement positive, un seul rang (aucun pour les 7 séries de tendance),
    et pour les 7 séries révisées la première publication de la dernière
    valeur, lue dans ALFRED APRÈS la série (il faut sa dernière date).

    Clé hors du panel → 422 avant tout appel ; clé FRED absente →
    `fred_key_missing`, sans appel. Une lecture annexe muette sort à `null`
    avec sa raison, sans faire tomber la série.

    **Le payload CALCULÉ se cache, pas les observations** : le 10 ans entier
    pèse plus que le plafond d'écriture du cache (16 955 observations
    brutes), sa vue servie 70 Ko au plus lourd (C6). Un payload dont un bloc
    annexe a manqué ne se cache pas : il se relit à l'appel suivant.
    """
    key = series_key.upper()
    if key not in mld.PANEL:
        raise HTTPException(
            422,
            detail={
                "error": "unknown_series",
                "detail": f"Série inconnue pour la vue détaillée : {series_key}",
                "valid_keys": list(mld.PANEL),
            },
        )
    fred = _fred(request)
    if not _fred_usable(fred):
        return {"source": "none", "data": None, "unavailable_reason": "fred_key_missing"}

    spec = mx.spec_for(key)
    cache = request.app.state.cache
    cache_key = Cache.build_key("fred", "level_detail", LEVEL_DETAIL_CACHE_VERSION, key)
    cached = await cache.get(cache_key)
    if cached is not None:
        return {"source": mld.SOURCE, "data": cached, "cached": True}

    reads: dict[str, tuple[str, str]] = {"main": (spec.series_id, mx.ttl_key_for(spec))}  # type: ignore[union-attr]
    if key in mld.CURVE_SPREADS:
        reads["usrec"] = (mld.RECESSION_SERIES, "macro_monthly")
    if key in mld.LONG_MONTHLY:
        reads["monthly"] = (mld.LONG_MONTHLY[key], "macro_monthly")
    if key == mld.APPROX_REAL_KEY:
        reads["gs10"] = (mld.APPROX_REAL_SERIES[0], "macro_monthly")
        reads["cpi"] = (mld.APPROX_REAL_SERIES[1], "macro_monthly")
    started = time.monotonic()
    # La série elle-même se lit BRUTE : les dates sans valeur (« . ») que
    # `get_series_history` écarte se comptent (ON RRP : 2 836, mesuré).
    results = await asyncio.gather(
        *(
            fred.get_series_observations(sid, limit=FRED_MAX_LIMIT, ttl_key=ttl)  # type: ignore[union-attr]
            if name == "main"
            else fred.get_series_history(sid, last_n=FRED_MAX_LIMIT, ttl_key=ttl)  # type: ignore[union-attr]
            for name, (sid, ttl) in reads.items()
        ),
        return_exceptions=True,
    )
    histories: dict[str, list[tuple[date, float]] | None] = {}
    missing: int | None = None
    for name, res in zip(reads, results):
        if isinstance(res, BaseException):
            logger.warning("macro/us/series/%s/detail %s : %s", key, name, type(res).__name__)
            res = None
        if name == "main" and isinstance(res, dict):
            raw = [o for o in res.get("observations") or [] if isinstance(o, dict)]
            missing = sum(1 for o in raw if FredClient._parse_value(o.get("value")) is None)
            res = FredClient._parse_history(res)
        histories[name] = res
    if not histories["main"]:
        return {"source": "none", "data": None, "unavailable_reason": "source_unavailable"}

    realtime: list[dict[str, Any]] | None = None
    realtime_reason: str | None = None
    if key in mld.REVISIONS_MEASURED:
        last_day = max(d for d, _ in histories["main"])
        realtime, realtime_reason = await fred.get_realtime_observations(  # type: ignore[union-attr]
            spec.series_id, realtime_start=last_day, observation_start=last_day,  # type: ignore[union-attr]
        )
    logger.info(
        "macro/us/series/%s/detail en %.0fms, %d lectures",
        key, (time.monotonic() - started) * 1000,
        len(reads) + (key in mld.REVISIONS_MEASURED),
    )

    data = mld.build(
        key,
        spec,  # type: ignore[arg-type]
        FredClient.LABELS[key],
        histories["main"],
        usrec=histories.get("usrec"),
        monthly=histories.get("monthly"),
        gs10=histories.get("gs10"),
        cpi=histories.get("cpi"),
        missing=missing,
        realtime=realtime,
        realtime_reason=realtime_reason,
    )
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": "empty_series"}
    if mld.is_complete(data):
        await cache.set(cache_key, data, CACHE_TTL[mx.ttl_key_for(spec)])  # type: ignore[arg-type]
    return {"source": mld.SOURCE, "data": data, "cached": False}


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

# Première séance du flux `YC` de la BCE, MESURÉE et uniforme sur les onze
# maturités et les deux variantes de notation — pas une maturité plus courte
# que les autres, contrairement à la courbe américaine (1 mois après 2001,
# trou de 1987-1993 sur le 20 ans).
EURO_CURVE_MIN_DATE = date(2004, 9, 6)


@router.get("/eu/curve")
async def macro_eu_curve(
    request: Request,
    curve_date: date | None = Query(
        None,
        alias="date",
        description="Date de la courbe (AAAA-MM-JJ). Défaut : dernière séance.",
    ),
) -> dict[str, Any]:
    """Courbe des taux zone euro (3 mois à 30 ans) et Bund 10 ans, à une date.

    Servie dans LES DEUX variantes de notation — AAA et toutes notations —
    parce que l'écart entre elles vaut 71,93 pb au 10 ans : servir « la courbe
    zone euro » sans dire laquelle serait se tromper de 72 pb au point le plus
    lu. Le modèle est nommé : la BCE ne publie la courbe euro qu'en ajustement
    de Svensson, en capitalisation continue.
    """
    _reject_future("date", curve_date)
    if curve_date is not None and curve_date < EURO_CURVE_MIN_DATE:
        raise HTTPException(
            422,
            "date antérieure à la première séance du flux YC de la BCE "
            f"({EURO_CURVE_MIN_DATE.isoformat()})",
        )
    ecb = getattr(request.app.state, "ecb", None)
    if ecb is None:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "ecb_unavailable",
        }

    cache = request.app.state.cache
    key = Cache.build_key(
        "macro",
        "eu_curve",
        euro_curve.CURVE_CACHE_VERSION,
        curve_date.isoformat() if curve_date else "latest",
    )
    cached = await cache.get(key)
    if cached is not None:
        return {"source": "ecb", "data": cached, "cached": True}

    curve = await fetch_euro_curve(
        ecb, getattr(request.app.state, "bundesbank", None), curve_date
    )
    if curve is None:
        return {"source": "none", "data": None, "cached": False}
    await cache.set(key, curve, CACHE_TTL["macro"])
    return {"source": "ecb", "data": curve, "cached": False}


EURO_CURVE_DETAIL_CACHE_VERSION = "v1"


@router.get("/eu/curve/{variant}/{key}/detail")
async def macro_eu_curve_detail(variant: str, key: str, request: Request) -> dict[str, Any]:
    """Une maturité de la courbe zone euro en détail, depuis le 2004-09-06 (R89-5c).

    `variant` : `aaa` ou `all_ratings` ; `key` : une des onze maturités (`3M`
    à `30Y`) ou un des deux écarts (`10Y_2Y`, `10Y_3M`). Gabarit mesuré par
    `docs/phase0/detail-serie-niveau-autres.md` (partie BCE) : variations en
    points, plus haut et plus bas datés, un seul rang, et pour un écart les
    épisodes sous zéro fusionnés à 20 séances, sans récession datée.

    Clé ou variante inconnue → 422 avant tout appel. **Le payload CALCULÉ se
    cache**, pas les séries : l'historique entier d'une maturité compte
    environ 5 700 séances, sa vue à la semaine 41 Ko au plus lourd (C5).
    """
    variant_l, key_u = variant.lower(), key.upper()
    if variant_l not in ecd.VARIANTS or key_u not in ecd.KEYS:
        raise HTTPException(
            422,
            detail={
                "error": "unknown_series",
                "detail": f"Courbe zone euro inconnue pour la vue détaillée : {variant}/{key}",
                "valid_variants": list(ecd.VARIANTS),
                "valid_keys": list(ecd.KEYS),
            },
        )
    ecb = getattr(request.app.state, "ecb", None)
    if ecb is None:
        return {"source": "none", "data": None, "unavailable_reason": "ecb_unavailable"}

    cache = request.app.state.cache
    cache_key = Cache.build_key(
        "macro", "eu_curve_detail", EURO_CURVE_DETAIL_CACHE_VERSION, variant_l, key_u
    )
    cached = await cache.get(cache_key)
    if cached is not None:
        return {"source": ecd.SOURCE, "data": cached, "cached": True}

    tenors = ecd.tenors_for(key_u)
    started = time.monotonic()
    results = await asyncio.gather(
        *(
            ecb.get_curve_series_history(
                ecd.series_key(variant_l, t), ecd.FIRST_SESSION, today_local()
            )
            for t in tenors
        ),
        return_exceptions=True,
    )
    histories: dict[str, list[tuple[date, float]]] = {}
    for tenor, res in zip(tenors, results):
        if isinstance(res, BaseException):
            logger.warning("macro/eu/curve/%s/%s/detail %s : %s", variant_l, key_u, tenor, type(res).__name__)
            continue
        if res:
            histories[tenor] = res
    logger.info(
        "macro/eu/curve/%s/%s/detail en %.0fms, %d lectures",
        variant_l, key_u, (time.monotonic() - started) * 1000, len(tenors),
    )
    data = ecd.build(variant_l, key_u, histories)
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": "source_unavailable"}
    await cache.set(cache_key, data, CACHE_TTL["macro"])
    return {"source": ecd.SOURCE, "data": data, "cached": False}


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
        today_local() - timedelta(days=365 * mx.NET_LIQUIDITY_DEFAULT_YEARS)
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
    today = today_local()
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


# --- GDPNow : estimation de modèle (exception du 2026-11-17) ------------------


@router.get("/us/gdpnow")
async def macro_gdpnow(request: Request) -> dict[str, Any]:
    """Estimation GDPNow du PIB réel US du trimestre, ÉTIQUETÉE estimation de modèle.

    Deux blocs, chacun avec son `status` (`docs/phase0/gdpnow.md` §6, §7) :
    `current`, la valeur FRED datée par `last_updated` et l'erreur moyenne de
    sa classe de position ; `workbook`, le palmarès, l'évolution du trimestre
    et la précision, lus dans le classeur de l'Atlanta Fed. Classeur muet : la
    valeur reste servie. `source` nomme ce qui a donné la valeur : `fred`,
    sinon `atlantafed` si seul le classeur a répondu, sinon `none`.
    """
    fred = _fred(request)
    atl = getattr(request.app.state, "atlantafed", None)

    async def _none() -> None:
        return None

    fred_ok = _fred_usable(fred)
    observations, info, summary = await asyncio.gather(
        fred.get_series_observations(gdp.SERIES_ID, limit=5, ttl_key="gdpnow_fred")  # type: ignore[union-attr]
        if fred_ok else _none(),
        fred.get_series_info(gdp.SERIES_ID, ttl_key="gdpnow_fred")  # type: ignore[union-attr]
        if fred_ok else _none(),
        atl.gdpnow_summary() if atl is not None else _none(),
    )
    current = gdp.build_current(
        observations, info, summary,
        reason="source_unavailable" if fred_ok else "fred_key_missing",
    )
    workbook = gdp.build_workbook_block(
        summary, reason="source_unavailable" if atl is not None else "client_missing"
    )
    if current["status"] == "ok":
        source = "fred"
    elif workbook["status"] == "ok":
        source = "atlantafed"
    else:
        source = "none"
    return {"source": source, "data": gdp.build_payload(current, workbook)}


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


@router.get("/cftc/positioning/{contract}/history")
async def cftc_positioning_history(contract: str, request: Request) -> dict[str, Any]:
    """Les rapports COT hebdomadaires d'un contrat, ~3 ans, du plus récent au plus ancien.

    Même population que `/cftc/positioning` (`managed_money` ou
    `leveraged_funds`, nommée dans `category`), mêmes champs par rapport ;
    aucun percentile par ligne. Contrat hors liste -> 422 avant tout appel.
    """
    key = contract.strip().upper()
    if key not in cot.CONTRACT_KEYS:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_contract",
                "detail": f"Contrat inconnu : {contract}",
                "valid_contracts": list(cot.CONTRACT_KEYS),
            },
        )
    client = _cftc(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data = await client.get_history(key)
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": "cftc_unreachable"}
    return {"source": "cftc", "data": data}


# --- Primary dealers (NY Fed) ----------------------------------------------


def _nyfed(request: Request) -> NyFedClient | None:
    return getattr(request.app.state, "nyfed", None)


@router.get("/primary-dealers/positions")
async def primary_dealers_positions(request: Request) -> dict[str, Any]:
    """Positions nettes hebdomadaires des primary dealers (NY Fed, FR 2004).

    19 lignes en millions de dollars : net, variation d'une semaine, percentile
    sur la rupture `SBN2024` seule (fenêtre servie avec lui). Le total Trésor
    se sert « y compris TIPS » : R55-0 a mesuré que le total publié « hors
    TIPS » les contient, 123 semaines sur 123 ; l'identité se revérifie sur la
    semaine servie. Données du mercredi, publiées le jeudi suivant.
    """
    client = _nyfed(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data = await client.get_positions(today_local())
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": "nyfed_unreachable"}
    return {"source": "nyfed", "data": data}


@router.get("/soma/holdings")
async def soma_holdings(request: Request) -> dict[str, Any]:
    """Portefeuille de titres détenus par la Fed (SOMA, NY Fed), sans verdict.

    Dernière date publiée : total, sept postes avec leur variation sur une
    semaine et sur un an, identité total = somme des sept revérifiée, la
    compensation d'inflation des TIPS à part (hors du total), deux ans du
    total, et le profil d'échéances du Trésor tiré du détail ligne à ligne
    (servi seulement s'il se rapproche du résumé à 0,01 % près). Fenêtre
    depuis le 2014-05-21, choisie après la mesure (`docs/phase0/soma.md`).
    """
    client = _nyfed(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data = await client.get_soma(today_local())
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": "nyfed_unreachable"}
    return {"source": "nyfed", "data": data}


# --- Trafic des détroits et des ports (FMI PortWatch) ---------------------


def _portwatch(request: Request) -> PortWatchClient | None:
    return getattr(request.app.state, "portwatch", None)


@router.get("/portwatch/chokepoints")
async def portwatch_chokepoints(request: Request) -> dict[str, Any]:
    """Passages des 28 détroits et canaux suivis par PortWatch (FMI), sans verdict.

    Par détroit : passages sur les 7 derniers jours publiés (total, cargo,
    pétroliers — `total = cargo + pétroliers`, mesuré sur 100 % des lignes à
    R60-0), les mêmes 7 jours 364 jours plus tôt, la variation, 52 semaines de
    passages, et le tonnage ESTIMÉ servi seul. Données hebdomadaires :
    `as_of` est la date des données, jamais « aujourd'hui ».
    """
    client = _portwatch(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data, reason = await client.get_chokepoints(today_local())
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    return {"source": "imf_portwatch", "data": data}


@router.get("/portwatch/ports/{port_id}", response_model=None)
async def portwatch_port(request: Request, port_id: str) -> dict[str, Any] | JSONResponse:
    """Escales et échanges estimés d'un port, par son identifiant PortWatch (`port276`).

    Identifiant mal formé → 422 avant tout appel (il entre dans une clause
    `where`). Aucune ligne dans la fenêtre → 404 `data_unavailable` : la
    source ne distingue pas un identifiant inconnu d'un port muet.
    """
    if not PORT_ID_RE.match(port_id):
        raise HTTPException(status_code=422, detail="port_id attendu sous la forme PortWatch « port<nombre> », ex. port276")
    client = _portwatch(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data, reason = await client.get_port(port_id, today_local())
    if reason == "no_rows_in_window":
        return JSONResponse(
            status_code=404,
            content=ErrorResponse(
                error="data_unavailable",
                detail=f"Aucune ligne PortWatch pour {port_id} sur les 400 derniers jours (identifiant inconnu ou port muet).",
            ).model_dump(),
        )
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    return {"source": "imf_portwatch", "data": data}


# --- Documents du FOMC (Federal Reserve Board) -----------------------------


def _fomc(request: Request) -> FomcClient | None:
    return getattr(request.app.state, "fomc", None)


@router.get("/fomc/meetings")
async def fomc_meetings(request: Request) -> dict[str, Any]:
    """Réunions du FOMC de la page du calendrier de la Fed (2021 à l'an prochain), sans verdict.

    Par réunion : dates, réunion à projections, programmée, tenue, liens du
    communiqué, des minutes (et leur date de publication), de la conférence de
    presse et des projections ; réunions à venir comprises. Le flux de la Fed
    sert de témoin de fraîcheur : un communiqué du FOMC absent de la page (cache
    de 3 h) se sert depuis le flux, marqué (R63-0 §5, C4).
    """
    client = _fomc(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data, reason = await client.get_meetings(today_local())
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    return {"source": "federal_reserve", "data": data}


@router.get("/fomc/meetings/{meeting_date}", response_model=None)
async def fomc_meeting_documents(request: Request, meeting_date: str) -> dict[str, Any] | JSONResponse:
    """Texte du communiqué et des minutes d'UNE réunion, désignée par son dernier jour (AAAA-MM-JJ).

    Date mal formée → 422 avant tout appel. Aucune réunion à cette date sur la
    page → 404 `data_unavailable`. Un document sans lien (réunion à venir,
    minutes pas encore publiées) sort `text: null` avec sa raison.
    """
    if not fomc_module.MEETING_DATE_RE.match(meeting_date):
        raise HTTPException(status_code=422, detail="meeting_date attendu sous la forme AAAA-MM-JJ (dernier jour de la réunion)")
    try:
        date.fromisoformat(meeting_date)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"meeting_date n'est pas une date : {meeting_date}") from None
    client = _fomc(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data, reason = await client.get_documents(meeting_date, today_local())
    if reason == "no_meeting_on_calendar":
        return JSONResponse(
            status_code=404,
            content=ErrorResponse(
                error="data_unavailable",
                detail=f"Aucune réunion du FOMC ne finit le {meeting_date} sur la page du calendrier de la Fed (2021 et après).",
            ).model_dump(),
        )
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    return {"source": "federal_reserve", "data": data}


# --- Énergie EIA ------------------------------------------------------------
#
# POURQUOI `/macro/energy/*` ET PAS `/markets/energy/*`. `/markets/*` sert des
# INSTANTANÉS DE PRIX (indices, devises, matières) : TTL de 300 s, chaîne de
# sources avec repli, forme normalisée vers FMP. Ce que sert l'EIA n'est pas
# un prix, c'est une STATISTIQUE PUBLIQUE avec un calendrier de publication —
# exactement la nature de ce que servent FRED, la BCE et la CFTC, qui vivent
# tous les trois sous `/macro`. Le positionnement CFTC a déjà tranché le cas :
# il porte sur des contrats à terme de matières premières et il est sous
# `/macro/cftc/positioning`, pas sous `/markets`. Ranger des stocks de brut
# hebdomadaires à côté d'une cotation de CL=F ferait cohabiter un chiffre
# arrêté au vendredi d'avant avec un prix de la seconde, sous un même préfixe
# dont le TTL ne peut pas convenir aux deux.


def _eia(request: Request) -> EiaClient | None:
    return getattr(request.app.state, "eia", None)


@router.get("/energy/petroleum")
async def energy_petroleum(request: Request) -> dict[str, Any]:
    """Weekly Petroleum Status Report : stocks, offre, raffinage, saisonnalité.

    Trois blocs de données mesurées (`stocks`, `supply`, `refining`), servis
    sans aucune clé depuis les CSV publics du rapport, plus un bloc
    `seasonal` (écart à la moyenne 5 ans) qui exige `EIA_API_KEY` : le rapport
    pétrole ne publie pas de moyenne pluriannuelle, contrairement au rapport
    gaz.
    """
    client = _eia(request)
    today = today_local()
    if client is None:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "client_missing",
        }
    # D302 : l'API v2 D'ABORD, les CSV du rapport en REPLI. Mesuré le
    # 2026-12-28 : `wpsr/table{1,2,4}.csv` rendent 403 depuis le 2026-12-20,
    # quand la v2 sert la même semaine. Les historiques sont ceux que la
    # moyenne 5 ans lit déjà : la semaine servie ne coûte aucun appel de plus.
    histories: dict[str, list[tuple[date, float]] | None] | None = None
    v2_week: date | None = None
    series: dict[str, dict[str, Any]] = {}
    if client.api_v2_enabled:
        histories = await client.get_seasonal_histories(today)
        v2_week, series = eia_energy.build_petroleum_series_from_v2(histories)
        if not any(v.get("status") == "ok" for v in series.values()):
            v2_week = None

    origin_fields: dict[str, Any]
    if v2_week is not None:
        period_end = v2_week
        previous_period_end = v2_week - timedelta(days=eia_energy.V2_PREVIOUS_DAYS)
        year_ago_period_end = v2_week - timedelta(days=eia_energy.V2_YEAR_AGO_DAYS)
        origin_fields = {
            "origin": "eia_api_v2",
            # Aucun tableau lu, et toutes les séries servies portent la
            # semaine servie, par construction (`week_missing` sinon).
            "tables_read": [],
            "tables_aligned": True,
            # L'heure de parution venait du `Last-Modified` des CSV ; la v2
            # n'en sert aucun équivalent. On ne la reconstruit PAS depuis le
            # calendrier annoncé (`release`), qui reste servi à part.
            "published_at": None,
            "published_at_unavailable_reason": "api_v2_serves_no_release_time",
            "published_at_by_table": {},
        }
    else:
        failures: list[str] = []
        report = await client.get_petroleum_report(failures)
        if report is None:
            refused = bool(failures) and all(
                f == FAILURE_REFUSED for f in failures
            )
            body: dict[str, Any] = {
                "source": "none",
                "data": None,
                "unavailable_reason": "eia_refused" if refused else "eia_unreachable",
            }
            if client.api_v2_enabled:
                body["api_v2"] = "no_observation"
            return body

        tables: dict[int, eia_energy.WpsrTable] = {}
        for raw_number, text in report["raw"].items():
            number = int(raw_number)
            parsed = eia_energy.parse_wpsr_table(
                number, text, eia_energy.WPSR_TABLES[number]
            )
            if parsed is not None:
                tables[number] = parsed
        if not tables:
            return {
                "source": "none",
                "data": None,
                "unavailable_reason": "report_unparseable",
            }

        series = eia_energy.build_petroleum_series(tables)
        reference = tables[min(tables)].columns
        period_end = reference.current_date
        previous_period_end = reference.previous_date
        year_ago_period_end = reference.year_ago_date
        # Les tableaux du rapport portent la MÊME semaine (mesuré) ; si l'un
        # divergeait, on le dirait plutôt que de dater tout le payload sur le
        # premier venu.
        period_ends = {t.columns.current_date for t in tables.values()}

        published = {
            number: eia_energy.http_date_to_iso(stamp)
            for number, stamp in report["tables"].items()
        }
        origin_fields = {
            "origin": "wpsr_csv",
            "tables_read": sorted(tables),
            "tables_aligned": len(period_ends) == 1,
            "published_at": max((p for p in published.values() if p), default=None),
            "published_at_by_table": published,
        }

    blocks: dict[str, Any] = {}
    for block in eia_energy.PETROLEUM_BLOCKS:
        entries = {
            key: value
            for key, value in series.items()
            if any(m.key == key and m.block == block for m in eia_energy.PETROLEUM_METRICS)
        }
        served = any(v.get("status") == "ok" for v in entries.values())
        blocks[block] = {
            "label": eia_energy.BLOCK_LABELS[block],
            "status": "ok" if served else "unavailable",
            "series": entries,
        }

    if not client.api_v2_enabled:
        seasonal = {
            "status": "unavailable",
            # La raison nomme la variable À POSER, pas « source
            # indisponible » : c'est une configuration manquante, pas une
            # panne, et le lecteur de l'API doit pouvoir la corriger sans
            # ouvrir le dépôt.
            "unavailable_reason": "eia_key_missing",
            "detail": (
                "L'écart à la moyenne 5 ans du rapport PÉTROLE exige "
                "l'historique de l'API v2 de l'EIA, donc la variable "
                "EIA_API_KEY (clé gratuite : "
                "https://www.eia.gov/opendata/register.php). Le rapport GAZ "
                "publie sa propre moyenne 5 ans et reste servi sans clé sur "
                "/api/v1/macro/energy/gas-storage."
            ),
            "series": {},
        }
    else:
        if histories is None:
            histories = await client.get_seasonal_histories(today)
        computed = eia_energy.build_seasonal_block(series, histories, period_end)
        seasonal = {
            "status": (
                "ok"
                if any(v.get("status") == "ok" for v in computed.values())
                else "unavailable"
            ),
            "source": "eia_api_v2",
            "method": (
                "moyenne des observations situées à +/- "
                f"{eia_energy.SEASONAL_WINDOW_DAYS} jours de la même semaine "
                f"calendaire, sur les {eia_energy.SEASONAL_YEARS} années "
                "précédentes"
            ),
            "route_names_verified": eia_energy.V2_ROUTE_VERIFIED,
            "series": computed,
        }
    blocks["seasonal"] = seasonal

    return {
        "source": "eia",
        "data": {
            "report": "weekly_petroleum_status_report",
            "period_end": period_end.isoformat(),
            "previous_period_end": previous_period_end.isoformat(),
            "year_ago_period_end": year_ago_period_end.isoformat(),
            **origin_fields,
            "data_age_days": (today - period_end).days,
            "release": eia_energy.PETROLEUM_RELEASE,
            "next_release": eia_energy.next_petroleum_release(now_utc()),
            "blocks": blocks,
            "portfolio_links": eia_energy.portfolio_links(
                eia_energy.PETROLEUM_YAHOO_SYMBOLS
            ),
            "no_signal": (
                "Niveaux et flux publiés par l'EIA. Aucun signal, aucun "
                "verdict : un stock n'est pas un avis sur un titre."
            ),
        },
    }


@router.get("/energy/gas-storage")
async def energy_gas_storage(request: Request) -> dict[str, Any]:
    """Weekly Natural Gas Storage Report : stocks par région et écart 5 ans.

    Aucune clé requise, y compris pour l'écart à la moyenne 5 ans : l'EIA
    publie cette moyenne dans le fichier lui-même.
    """
    client = _eia(request)
    today = today_local()
    if client is None:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "client_missing",
        }
    report = await client.get_gas_storage_report()
    if report is None:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "eia_unreachable",
        }
    parsed = eia_energy.parse_gas_storage(report["raw"])
    if parsed is None:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "report_unparseable",
        }
    return {
        "source": "eia",
        "data": {
            **parsed,
            "published_at": eia_energy.http_date_to_iso(report["last_modified"]),
            "data_age_days": eia_energy.age_in_days(parsed["period_end"], today),
            "release": eia_energy.GAS_RELEASE,
            "portfolio_links": eia_energy.portfolio_links(
                eia_energy.GAS_YAHOO_SYMBOLS
            ),
            "no_signal": (
                "Volumes en stockage publiés par l'EIA, et la moyenne 5 ans "
                "est celle de l'EIA. Aucun signal, aucun verdict."
            ),
        },
    }


# Lot 10a-3. Défaut : un an de semaines. Plafond de la ROUTE : 5 000, au-dessus
# des 2 913 observations de `NFCI` au 2026-10-30. Le plafond du TRANSPORT MCP
# (200 Ko) mord avant : 52 octets par point en JSON compact, mesuré, donc la
# série entière (151 Ko) passe, et passera jusqu'à ~3 900 points — vers 2045 à
# 52 par an. Au-delà, le relais refuse en nommant `weeks` : c'est un refus
# explicite, pas une troncature. Un agent PEUT demander la série entière, il ne
# la reçoit pas par défaut.
REGIME_DEFAULT_WEEKS = 52
REGIME_MAX_WEEKS = 5_000
REGIME_STRESS_SERIES_ID = "NFCI"


def _stress_payload(row: MacroRegimeStress, *, today: date, weeks: int) -> dict[str, Any]:
    """La ligne du dernier calcul, telle qu'écrite, plus ses DEUX âges.

    `computed_age_days` dit si le JOB tourne ; `last_observation_age_days` dit
    de quand date la DONNÉE — 7 à 13 jours quand tout va bien, puisque FRED
    livre `NFCI` le jeudi pour la semaine close le vendredi d'avant. Servir le
    premier seul ferait passer une probabilité d'il y a deux semaines pour celle
    du jour.
    """
    series = json.loads(row.series or "[]")
    tail = series[-weeks:] if series else []
    return {
        "series_id": row.series_id,
        "probability_basis": row.probability_basis,
        "threshold": row.threshold,
        "stress_probability": row.stress_probability,
        "regime": row.regime,
        "stressed_regime_index": row.stressed_regime_index,
        "variances": json.loads(row.variances) if row.variances else None,
        "converged": row.converged,
        "unavailable_reason": row.unavailable_reason,
        "fit_error": row.fit_error,
        "computed_on": row.computed_on.isoformat(),
        "computed_at": row.computed_at.isoformat() if row.computed_at else None,
        "computed_age_days": (today - row.computed_on).days,
        "first_observation": (
            row.first_observation.isoformat() if row.first_observation else None
        ),
        "last_observation": (
            row.last_observation.isoformat() if row.last_observation else None
        ),
        "last_observation_age_days": (
            (today - row.last_observation).days if row.last_observation else None
        ),
        "observations": row.observations,
        "series_points_total": len(series),
        "series_points_served": len(tail),
        "series": tail,
    }


@router.get("/us/regime/stress")
async def macro_regime_stress(
    weeks: int = Query(
        REGIME_DEFAULT_WEEKS,
        ge=1,
        le=REGIME_MAX_WEEKS,
        description=(
            "Nombre de semaines de la série filtrée servies, les plus récentes. "
            f"Défaut {REGIME_DEFAULT_WEEKS}, au plus {REGIME_MAX_WEEKS}."
        ),
    ),
) -> dict[str, Any]:
    """L'axe stress du régime macro : le dernier calcul écrit, jamais un calcul à la requête.

    Aucune ligne → `no_rows` (le job n'a jamais écrit : service `cron-regime`
    absent, ou pas encore passé). Base injoignable → `store_unreachable`. Les
    deux en 200 : une absence nommée, jamais une probabilité par défaut.
    """
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return {"source": "none", "data": None, "unavailable_reason": "store_unreachable"}
    try:
        async with factory() as session:
            row = (
                await session.execute(
                    select(MacroRegimeStress)
                    .where(MacroRegimeStress.series_id == REGIME_STRESS_SERIES_ID)
                    .order_by(MacroRegimeStress.computed_on.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/us/regime/stress indisponible : %s", type(exc).__name__)
        return {"source": "none", "data": None, "unavailable_reason": "store_unreachable"}
    if row is None:
        return {"source": "none", "data": None, "unavailable_reason": "no_rows"}
    today = datetime.now(timezone.utc).date()
    return {"source": "database", "data": _stress_payload(row, today=today, weeks=weeks)}


async def _read_inflation_liquidity(
    fred: FredClient,
) -> tuple[dict[str, list[tuple[date, float]]], list[str]]:
    """Les douze lectures du §3.1 de la Phase 0, et elles seules.

    Neuf histoires entières au TTL de leur fréquence, plus les trois
    composantes de la liquidité nette depuis 2014. Mesuré le 2026-11-15 : à
    froid ≤ 2,7 s en production, à chaud 120 ms — d'où le calcul à la requête,
    sans jeu reconstruit. Une lecture vide ou en panne rend la clé dans
    `not_read` : `describe_axes` sert alors la série à `null` avec sa raison.
    """
    keys = [k for k in mil.SERIES if k != "NET_LIQUIDITY"]
    results = await asyncio.gather(
        *(
            fred.get_series_history(
                mil.SERIES[k][1],
                last_n=FRED_MAX_LIMIT,
                ttl_key=mx.FREQUENCY_TTL_KEY[mil.SERIES[k][2]],
            )
            for k in keys
        ),
        fred.get_net_liquidity(mx.NET_LIQUIDITY_MIN_START),
        return_exceptions=True,
    )
    raw: dict[str, list[tuple[date, float]]] = {}
    for key, res in zip([*keys, "NET_LIQUIDITY"], results):
        if isinstance(res, BaseException):
            logger.warning(
                "regime/inflation-liquidity %s : %s", key, type(res).__name__
            )
            continue
        if key == "NET_LIQUIDITY":
            res = [
                (date.fromisoformat(p["date"]), p["value"])
                for p in (res or {}).get("points", [])
            ]
        if res:
            raw[key] = res
    return raw, [k for k in mil.SERIES if k not in raw]


@router.get("/us/regime/inflation-liquidity")
async def macro_regime_inflation_liquidity(request: Request) -> dict[str, Any]:
    """Inflation et liquidité : valeur, date et percentile historique par série.

    Arbitrage `#204`, option A : aucun seuil, aucun régime étiqueté. Calculé à
    la requête sur les séries FRED cachées (lot 10c-1b). Clé FRED absente →
    `fred_key_missing`, sans aucun appel ; aucune série lue → `source: "none"`.
    """
    fred = _fred(request)
    if not _fred_usable(fred):
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "fred_key_missing",
        }
    started = time.monotonic()
    raw, not_read = await _read_inflation_liquidity(fred)  # type: ignore[arg-type]
    logger.info(
        "macro/us/regime/inflation-liquidity en %.0fms, %d séries muettes",
        (time.monotonic() - started) * 1000,
        len(not_read),
    )
    data = {**mil.describe_axes(raw), "series_not_read": not_read}
    return {"source": "fred" if raw else "none", "data": data}


# --- Valeurs telles que publiées (millésimes FRED / ALFRED) ---------------


@router.get("/us/revisions/{series_key}")
async def macro_us_revisions(series_key: str, request: Request) -> dict[str, Any]:
    """Première publication, dernière valeur et révision, par observation (R61-1).

    Clés : le panel de R61-0, servable sur les six (`alfred.PANEL`). Fenêtre :
    observations depuis 2016-01 dont la première publication a au moins
    90 jours. Une grandeur de variation se calcule dans un même millésime.
    Clé inconnue → 422 avant tout appel ; clé FRED absente →
    `fred_key_missing`, sans appel.
    """
    key = series_key.upper()
    if key not in alfred.PANEL:
        raise HTTPException(
            422, f"Série inconnue : {series_key}. Clés valides : {sorted(alfred.PANEL)}"
        )
    fred = _fred(request)
    if not _fred_usable(fred):
        return {"source": "none", "data": None, "unavailable_reason": "fred_key_missing"}
    rows, reason = await fred.get_realtime_observations(  # type: ignore[union-attr]
        alfred.PANEL[key].series_id,
        realtime_start=alfred.REALTIME_FROM,
        observation_start=alfred.OBSERVATIONS_FROM,
    )
    if rows is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    data = alfred.build_revisions(key, alfred.history_from_rows(rows), today_local())
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": "no_rows"}
    return {"source": "fred", "data": data}


# --- Prix mensuels des matières premières, Banque mondiale (Parallèle P14) ---


def _worldbank(request: Request) -> WorldBankClient | None:
    return getattr(request.app.state, "worldbank", None)


@router.get("/geopolitical-risk")
async def geopolitical_risk(
    request: Request,
    frequency: Literal["daily", "monthly"] = "daily",
    points: int | None = Query(
        None,
        ge=1,
        le=gpr.MAX_POINTS,
        description="Nombre de points, les plus récents (défaut : 90 jours ou 120 mois).",
    ),
) -> dict[str, Any]:
    """Risque géopolitique de Caldara et Iacoviello (licence CC BY), tel quel.

    Le mensuel porte en plus l'indice historique `gprh` depuis 1900, sur sa
    propre base ; il ne se reconstruit pas depuis le quotidien. Aucun seuil,
    aucun verdict. `docs/risque-geopolitique.md`.
    """
    client = getattr(request.app.state, "gpr", None)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    parsed, reason = await client.get(frequency)
    if parsed is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    return {"source": "gpr_authors", "data": gpr.select(parsed, frequency, points)}


@router.get("/commodities/pink-sheet")
async def pink_sheet_catalogue(request: Request) -> dict[str, Any]:
    """Catalogue des 71 séries mensuelles de la Banque mondiale, SANS les points.

    Servir les 71 séries complètes pèse **1 916 404 octets, soit 958 % du
    plafond de transport** : ce catalogue est le chemin par lequel on apprend
    quelles clés existent, leur unité et leur profondeur, sans payer la donnée.
    Les points se demandent ensuite sur `/commodities/pink-sheet/series`, huit
    séries au plus par appel.

    **71 séries et non 89 colonnes** : dix-sept colonnes du classeur sont
    entièrement vides. **Neuf unités**, dont deux qui ne sont pas des prix en
    dollars — `(2010=100)` est un INDICE et `(cents/sheet)` est en CENTS — d'où
    `unit_is_price_in_usd` par série ; les mélanger dans un même graphique est
    l'erreur déjà payée sur la liquidité nette.

    La fraîcheur est servie sous **trois formes indépendantes** (`updated_on`
    lu dans le classeur, `last_modified` de l'en-tête, `coverage.last_period`)
    et l'URL qui a répondu est dans le payload : trois identifiants de document
    répondent 200 et deux sont périmés d'un an ou deux.
    """
    client = _worldbank(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    parsed, reason = await client.get_pink_sheet()
    if parsed is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    return {
        "source": "world_bank",
        "data": {
            "label": parsed["label"],
            "updated_on": parsed["updated_on"],
            "source_url": parsed["source_url"],
            "last_modified": parsed["last_modified"],
            "read_at": parsed["read_at"],
            "coverage": parsed["coverage"],
            "catalogue": pink_sheet.catalogue(parsed),
            # R168 : les 16 indices de `Monthly Indices`, à part, dans l'ordre
            # de la grille ; clés `index_…`, demandées sur la même route.
            "index_coverage": parsed.get("index_coverage"),
            "index_catalogue": pink_sheet.index_catalogue(parsed),
        },
    }


@router.get("/commodities/pink-sheet/definitions")
async def pink_sheet_definitions(request: Request) -> dict[str, Any]:
    """Notes de définition du classeur, EN BLOC — jamais rattachées à une série.

    Une « série de 66 ans » est souvent une chaîne de produits différents :
    **45 notes sur 107 sont étoilées**, **31 chaînent au moins deux
    définitions**, **15 annoncent une définition nouvelle depuis 2024** et
    **3 portent un prix à terme**. Le cas le plus net : `Coal (Australia)` est
    un prix À TERME depuis février 2022 et était un prix COMPTANT de 2015 à
    janvier 2022, sous le même nom de colonne.

    **Les notes ne sont pas jointes aux séries, et c'est mesuré.** Les deux
    feuilles ne partagent aucune clé — `Monthly Prices` dit `Coal, Australian`,
    `Description` dit `Coal (Australia)` — et un rapprochement exact n'apparie
    que **13 séries sur 71, soit 18,3 %**. Rattacher à ce taux voudrait dire se
    tromper quatre fois sur cinq, et l'erreur ne serait pas une absence : elle
    servirait la définition du charbon sous le gaz naturel. Même doctrine que
    `issuer_changed` sur le short interest FINRA.
    """
    client = _worldbank(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    parsed, reason = await client.get_pink_sheet()
    if parsed is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    return {
        "source": "world_bank",
        "data": {
            "label": parsed["label"],
            "updated_on": parsed["updated_on"],
            "joined_to_series": False,
            **parsed["definitions"],
            # R168 : les pondérations des indices, en bloc, datées par la
            # feuille elle-même ; jamais rattachées à une série.
            "index_weights": parsed.get("index_weights"),
        },
    }


@router.get("/commodities/pink-sheet/series")
async def pink_sheet_series(
    request: Request,
    keys: str = Query(
        ...,
        description=(
            "Clés séparées par des virgules, 8 au plus "
            "(ex. crude_oil_brent,gold,copper). Catalogue : "
            "/macro/commodities/pink-sheet"
        ),
    ),
    months: int = Query(
        pink_sheet.DEFAULT_MONTHS,
        ge=1,
        le=pink_sheet.MAX_MONTHS,
        description="Profondeur en MOIS, appliquée après le cache (défaut 120).",
    ),
) -> dict[str, Any]:
    """Séries mensuelles depuis 1960M01, par clé. Huit séries au plus par appel.

    **Ces séries NE SE RACCORDENT PAS aux séries quotidiennes de FRED, et
    c'est mesuré.** Contre la moyenne mensuelle des cotations quotidiennes :
    écart absolu médian de 0,209 % sur le WTI et 0,437 % sur le Brent, mais
    jusqu'à **+26,78 %** (Brent, avril 2020) et **−4,28 %** sur un mois aussi
    récent qu'octobre 2026 ; seuls 74,3 % et 56,4 % des mois sont sous 0,5 %
    d'écart. Ce sont deux séries, pas deux résolutions d'une même série : la
    Banque mondiale construit ses propres évaluations, elle ne moyenne pas
    FRED. Aucun épissage, jamais.

    **Les absences sont `null`, jamais zéro** : le classeur les marque de trois
    façons (`…`, `...`, et `#VALUE!` qui est une erreur de formule, comptée à
    part). Et **quatre cellules valent exactement zéro** : ce sont des mesures,
    conservées.

    Une clé inconnue est **nommée** dans `unknown_keys` plutôt que de faire
    échouer l'appel : demander huit séries dont une est mal orthographiée doit
    servir les sept autres.
    """
    demandees = [k.strip().lower() for k in keys.split(",") if k.strip()]
    if not demandees:
        raise HTTPException(422, "keys attendu : au moins une clé de série.")
    if len(demandees) > pink_sheet.MAX_SERIES_PER_CALL:
        raise HTTPException(
            422,
            f"{len(demandees)} séries demandées, {pink_sheet.MAX_SERIES_PER_CALL} au plus "
            "par appel : les 71 séries complètes pèsent 958 % du plafond de transport. "
            "Catalogue : /macro/commodities/pink-sheet",
        )
    client = _worldbank(request)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    parsed, reason = await client.get_pink_sheet()
    if parsed is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    data = pink_sheet.select(parsed, demandees, months=months)
    if data["points_served"] > pink_sheet.MAX_POINTS_PER_CALL:
        # Compté sur ce qui SERAIT servi, pas sur `keys × months` : douze mois
        # demandés sur une série qui n'en a que six ne pèsent que six points.
        raise HTTPException(
            422,
            f"{data['points_served']} points demandés, {pink_sheet.MAX_POINTS_PER_CALL} au plus "
            "par appel (environ 54 octets par point servi, plafond de transport 200 Ko) : "
            "réduire months ou le nombre de clés.",
        )
    return {
        "source": "world_bank",
        "data": {
            **data,
            "source_url": parsed["source_url"],
            "last_modified": parsed["last_modified"],
            "definitions_joined_to_series": False,
        },
    }


# --- Eurostat par pays (lot P24, R130) ---------------------------------------
from app.services import eurostat as eurostat_module
from app.services import eurostat_read


@router.get("/eurostat/{indicator}")
async def macro_eurostat(
    indicator: str,
    geo: str | None = Query(
        None,
        description=(
            "Zones dont servir l'historique, codes Eurostat séparés par des "
            f"virgules (FR,DE,EA21), au plus {eurostat_read.MAX_GEOS}. Sans "
            "`geo` : la dernière valeur de chaque zone seulement."
        ),
    ),
    start: str | None = Query(
        None,
        pattern=r"^\d{4}-(\d{2}|Q[1-4])$",
        description="Première période de l'historique (AAAA-MM ou AAAA-Qn).",
    ),
) -> dict[str, Any]:
    """Inflation, chômage, PIB, production industrielle ou stocks de gaz par pays, lus dans la base.

    Jamais d'appel à Eurostat à la requête : le job `eurostat` écrit chaque
    jour. Indicateur inconnu → 400. Aucune ligne → 200 `no_rows` ; base
    injoignable → 200 `store_unreachable`. « Source : Eurostat ».
    """
    key = indicator.lower()
    if key not in eurostat_module.INDICATORS:
        raise HTTPException(
            400,
            f"indicateur inconnu : {indicator}. Valides : "
            + ", ".join(eurostat_module.INDICATORS),
        )
    geos = None
    if geo:
        geos = list(dict.fromkeys(g.strip().upper() for g in geo.split(",") if g.strip()))
        if len(geos) > eurostat_read.MAX_GEOS:
            raise HTTPException(
                422, f"{len(geos)} zones demandées, {eurostat_read.MAX_GEOS} au plus."
            )
    unavailable = {"source": "none", "data": None, "attribution": eurostat_module.ATTRIBUTION}
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return {**unavailable, "unavailable_reason": "store_unreachable"}
    try:
        async with factory() as session:
            data = await eurostat_read.read_indicator(
                session, key, geos=geos, start=start,
                today=eurostat_read.today_utc(),
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/eurostat/%s indisponible : %s", key, type(exc).__name__)
        return {**unavailable, "unavailable_reason": "store_unreachable"}
    if data is None:
        return {**unavailable, "unavailable_reason": "no_rows"}
    return eurostat_read.envelope(data)


# --- Banque mondiale, API Indicators v2 (WDI), R131 / lot P24 ---------------
#
# Les deux routes LISENT `worldbank_indicator_values`, écrite par
# `scripts/refresh_worldbank.py` ; aucune n'appelle la Banque mondiale à la
# requête. Table vide → `no_rows` en 200 (le job n'a jamais écrit) ; base
# injoignable → `store_unreachable`. Jamais un 0 ni une valeur inventée.


def _wdi_codes(raw: str) -> list[str]:
    seen: list[str] = []
    for part in raw.replace(";", ",").split(","):
        code = part.strip().upper()
        if code and code not in seen:
            seen.append(code)
    return seen


def _wdi_indicator_or_422(raw: str) -> str:
    code = wdi.resolve_indicator(raw)
    if code is not None:
        return code
    excluded = wdi.EXCLUDED_INDICATORS.get(raw.strip().upper())
    detail = f"indicateur hors périmètre : {raw!r}. Permis : " + ", ".join(
        f"{c} ({m['key']})" for c, m in wdi.INDICATORS.items()
    )
    if excluded:
        detail += f". {raw.strip().upper()} est écarté : {excluded}"
    raise HTTPException(422, detail)


async def _wdi_read(
    indicators: list[str], entities: list[str], from_year: int | None
) -> tuple[list[WorldBankIndicatorValue] | None, dict[str, int], str | None]:
    """Les lignes demandées, et le compte de lignes par indicateur dans TOUTE la table."""
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return None, {}, "store_unreachable"
    try:
        async with factory() as session:
            totals = dict(
                (
                    await session.execute(
                        select(
                            WorldBankIndicatorValue.indicator_code,
                            func.count(),
                        )
                        .where(WorldBankIndicatorValue.indicator_code.in_(indicators))
                        .group_by(WorldBankIndicatorValue.indicator_code)
                    )
                ).all()
            )
            query = select(WorldBankIndicatorValue).where(
                WorldBankIndicatorValue.indicator_code.in_(indicators),
                WorldBankIndicatorValue.entity_code.in_(entities),
            )
            if from_year is not None:
                query = query.where(WorldBankIndicatorValue.period >= f"{from_year:04d}")
            rows = list((await session.execute(query)).scalars().all())
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/world-bank indisponible : %s", type(exc).__name__)
        return None, {}, "store_unreachable"
    return rows, totals, None


def _wdi_group(rows: list[WorldBankIndicatorValue]) -> dict[tuple[str, str], list]:
    grouped: dict[tuple[str, str], list] = {}
    for row in rows:
        grouped.setdefault((row.indicator_code, row.entity_code), []).append(row)
    return grouped


def _wdi_entity(row: WorldBankIndicatorValue) -> dict[str, str]:
    return {"code": row.entity_code, "name": row.entity_name, "kind": row.entity_kind}


@router.get("/world-bank/country/{code}")
async def world_bank_country(
    code: str,
    indicators: str | None = Query(
        None,
        description=(
            "Indicateurs séparés par des virgules, code WDI ou clé courte "
            "(gdp_growth, inflation, population, reserves_ex_gold, "
            "reserves_import_months, arable_land, resource_rents, oil_rents, "
            "freshwater_per_capita, water_stress ; trimestriels : gov_debt_gross_qpsd, "
            "gov_debt_nonresident_qpsd, gov_debt_foreign_currency_qpsd, "
            "gov_debt_short_term_qpsd, gov_external_debt_usd_qeds). Défaut : "
            "les trois premiers ; les autres se demandent nommément, jamais "
            "annuels et trimestriels dans le même appel."
        ),
    ),
    from_year: int | None = Query(None, ge=1960, le=2100, description="Première année servie."),
) -> dict[str, Any]:
    """Une entité (pays ou agrégat) : croissance du PIB, inflation, population,
    réserves hors or et réserves en mois d'importations, terres arables,
    rentes des ressources et eau (figées à la source, `frozen_at_source`),
    1960 → ; ou la dette
    détaillée des administrations, trimestrielle (QPSD depuis 1995, QEDS
    depuis 1998).

    Code à trois lettres de la Banque mondiale (`FRA`, `HIC` pour « High
    income », `WLD` pour le monde). `entity_kind` dit pays ou agrégat. Chaque
    valeur porte source, date, unité, fréquence, date de publication et de
    capture ; une case vide de la source est servie `null` avec
    `unavailable_reason`. Source : Banque mondiale (WDI), CC BY 4.0.
    """
    wanted = (
        [_wdi_indicator_or_422(k) for k in _wdi_codes(indicators)]
        if indicators
        else list(wdi.DEFAULT_INDICATORS)
    )
    # Mesuré (R149-4b, C8) : les dix séries d'un pays, tout l'historique,
    # font 202 Ko en JSON, au ras du plafond MCP de 204 800 octets ; les cinq
    # trimestrielles seules 135 Ko, les cinq annuelles 62 Ko (dix depuis
    # R149-5a, même forme : épinglées sous le plafond par un test). Et une
    # fréquence par graphique (S23).
    frequencies = {wdi.frequency(k) for k in wanted}
    if len(frequencies) > 1:
        raise HTTPException(
            422,
            "indicateurs annuels et trimestriels dans le même appel : les demander "
            "séparément (une fréquence par appel, plafond de transport MCP).",
        )
    entity = code.strip().upper()
    rows, totals, reason = await _wdi_read(wanted, [entity], from_year)
    if rows is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    if not totals:
        return {"source": "none", "data": None, "unavailable_reason": "no_rows"}
    if not rows:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "unknown_entity" if from_year is None else "no_rows_in_window",
        }
    grouped = _wdi_group(rows)
    series = []
    missing: dict[str, str] = {}
    for indicator in wanted:
        lines = grouped.get((indicator, entity))
        if not lines:
            missing[indicator] = "not_loaded" if indicator not in totals else "no_rows_for_entity"
            continue
        series.append(wdi.serve_series(indicator, _wdi_entity(lines[0]), lines))
    # Les jeux qui ont réellement répondu : WDI, QPSD, QEDS ne se confondent
    # pas (R149-4b), chacun sa citation.
    answered = sorted({s["source"] for s in series}) or [wdi.SOURCE]
    return {
        "source": "+".join(answered),
        "data": {
            "entity": _wdi_entity(rows[0]),
            "series": series,
            "missing_indicators": missing,
            "attribution": {
                "citation": wdi.CITATION,
                "citations": {
                    s["indicator"]: wdi.SOURCES[wdi.source_id(s["indicator"])]["citation"]
                    for s in series
                },
                "license": wdi.LICENSE,
                "license_url": wdi.LICENSE_URL,
                "original_producers": {
                    s["indicator"]: wdi.INDICATORS[s["indicator"]]["original_producer"]
                    for s in series
                },
            },
            "excluded_indicators": wdi.EXCLUDED_INDICATORS,
        },
    }


@router.get("/world-bank/compare")
async def world_bank_compare(
    indicator: str = Query(
        ...,
        description=(
            "Un indicateur : gdp_growth, inflation, population, reserves_ex_gold, "
            "reserves_import_months, arable_land, resource_rents, oil_rents, "
            "freshwater_per_capita, water_stress, ou l'une des cinq dettes trimestrielles "
            "(gov_debt_gross_qpsd, gov_debt_nonresident_qpsd, "
            "gov_debt_foreign_currency_qpsd, gov_debt_short_term_qpsd, "
            "gov_external_debt_usd_qeds) — ou son code."
        ),
    ),
    countries: str = Query(
        ...,
        description=(
            f"Codes Banque mondiale séparés par des virgules, {wdi.MAX_COMPARE_ENTITIES} "
            f"au plus ({wdi.MAX_COMPARE_ENTITIES_QUARTERLY} pour un indicateur "
            "trimestriel) (ex. FRA,USA,DEU,JPN,SAU,MYS). Agrégats permis (WLD, HIC, EUU)."
        ),
    ),
    from_year: int | None = Query(None, ge=1960, le=2100, description="Première année servie."),
) -> dict[str, Any]:
    """Un indicateur, plusieurs entités, côte à côte. 10 entités au plus par appel.

    Un code inconnu est NOMMÉ dans `unknown_entities` au lieu de faire échouer
    l'appel. Pays et agrégats ne s'additionnent pas : `entity_kind` le dit par
    série. Source : Banque mondiale (WDI), CC BY 4.0.
    """
    code = _wdi_indicator_or_422(indicator)
    entities = _wdi_codes(countries)
    if not entities:
        raise HTTPException(422, "countries attendu : au moins un code.")
    cap = wdi.max_compare_entities(code)
    if len(entities) > cap:
        raise HTTPException(
            422,
            f"{len(entities)} entités demandées, {cap} au plus par appel pour un "
            f"indicateur {'trimestriel' if cap < wdi.MAX_COMPARE_ENTITIES else 'annuel'} "
            "(plafond de transport MCP).",
        )
    rows, totals, reason = await _wdi_read([code], entities, from_year)
    if rows is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    if not totals:
        return {"source": "none", "data": None, "unavailable_reason": "no_rows"}
    grouped = _wdi_group(rows)
    series = []
    unknown = []
    for entity in entities:
        lines = grouped.get((code, entity))
        if not lines:
            unknown.append(entity)
            continue
        series.append(wdi.serve_series(code, _wdi_entity(lines[0]), lines))
    spec = wdi.INDICATORS[code]
    out: dict[str, Any] = {
        "source": wdi.SOURCES[wdi.source_id(code)]["name"] if series else "none",
        "data": {
            "indicator": code,
            "key": spec["key"],
            "label": spec["label"],
            "unit": spec["unit"],
            "frequency": wdi.frequency(code),
            "series": series,
            "unknown_entities": unknown,
            "attribution": wdi.attribution(code),
        },
    }
    if not series:
        out["unavailable_reason"] = "unknown_entities"
    return out


# --- OFR : stress financier et financement de court terme (R128, P14) -------
#
# Lecture de `ofr_observations`, jamais de la source à la requête : la table est
# remplie par `scripts/refresh_ofr.py` (job `ofr`, jours ouvrés 16:00 UTC).
# Défaut 60 points par série : 18 séries × 60 points ≈ 35 Ko. Le FSI entier
# (6 830 jours × 9 séries) dépasse le plafond MCP : refusé, jamais tronqué.
OFR_DEFAULT_POINTS = 60
OFR_MAX_POINTS = 10_000


def _ofr_point(row: Any) -> dict[str, Any]:
    return {
        "date": row.obs_date.isoformat(),
        "value": row.value,
        "missing_reason": row.missing_reason,
        "unit": row.unit,
        "frequency": row.frequency,
        "source": row.source,
    }


@router.get("/ofr/series")
async def macro_ofr_series(
    series: str | None = Query(
        None,
        description=(
            "Identifiants séparés par des virgules (cf. `catalog`). "
            "Défaut : les 18 séries du noyau."
        ),
    ),
    points: int = Query(
        OFR_DEFAULT_POINTS,
        ge=1,
        le=OFR_MAX_POINTS,
        description=(
            f"Observations servies par série, les plus récentes. Défaut "
            f"{OFR_DEFAULT_POINTS}, au plus {OFR_MAX_POINTS}."
        ),
    ),
) -> dict[str, Any]:
    """Noyau OFR : FSI (indice, 5 catégories, 3 régions), repo par segment
    (préliminaire), repo des fonds monétaires, levier des hedge funds.

    Une valeur absente chez la source sort `null` avec `missing_reason`, jamais
    0. Table vide → `no_rows` ; base injoignable → `store_unreachable` ; les
    deux en 200, `source: "none"`. Identifiant inconnu → nommé dans
    `unknown_series` ; aucun identifiant connu → 422.
    """
    from datetime import UTC

    from sqlalchemy import func as sa_func

    from app.db.models import OfrObservation
    from app.services import ofr as ofr_module

    if series is None:
        wanted = list(ofr_module.SERIES)
        unknown: list[str] = []
    else:
        asked = [s.strip() for s in series.split(",") if s.strip()]
        wanted = [s for s in asked if s in ofr_module.SERIES]
        unknown = [s for s in asked if s not in ofr_module.SERIES]
        if not wanted:
            raise HTTPException(
                422,
                f"aucune série OFR connue dans {asked} ; catalogue : "
                f"{', '.join(ofr_module.SERIES)}",
            )
    catalog = {
        sid: {
            "label": spec.label,
            "dataset": spec.dataset,
            "unit": spec.unit,
            "frequency": spec.frequency,
            "preliminary": spec.preliminary,
        }
        for sid, spec in ofr_module.SERIES.items()
    }
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return {"source": "none", "data": None, "unavailable_reason": "store_unreachable"}
    today = datetime.now(UTC).date()
    try:
        async with factory() as session:
            stats = {
                sid: (n, first, last, checked)
                for sid, n, first, last, checked in (
                    await session.execute(
                        select(
                            OfrObservation.series_id,
                            sa_func.count(),
                            sa_func.min(OfrObservation.obs_date),
                            sa_func.max(OfrObservation.obs_date),
                            sa_func.max(OfrObservation.checked_on),
                        )
                        .where(OfrObservation.series_id.in_(wanted))
                        .group_by(OfrObservation.series_id)
                    )
                ).all()
            }
            blocks: list[dict[str, Any]] = []
            for sid in wanted:
                if sid not in stats:
                    continue
                rows = list(
                    (
                        await session.execute(
                            select(OfrObservation)
                            .where(OfrObservation.series_id == sid)
                            .order_by(OfrObservation.obs_date.desc())
                            .limit(points)
                        )
                    ).scalars()
                )
                latest_valid = (
                    await session.execute(
                        select(OfrObservation)
                        .where(
                            OfrObservation.series_id == sid,
                            OfrObservation.value.is_not(None),
                        )
                        .order_by(OfrObservation.obs_date.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                spec = ofr_module.SERIES[sid]
                n, first, last, checked = stats[sid]
                rows.reverse()
                blocks.append(
                    {
                        "series_id": sid,
                        "label": spec.label,
                        "dataset": spec.dataset,
                        "source": ofr_module.SOURCE,
                        "unit": spec.unit,
                        "frequency": spec.frequency,
                        "preliminary": spec.preliminary,
                        "note": spec.note,
                        "first_date": first.isoformat(),
                        "last_date": last.isoformat(),
                        "last_date_age_days": (today - last).days,
                        "checked_on": checked.isoformat(),
                        "checked_age_days": (today - checked).days,
                        "latest": _ofr_point(rows[-1]),
                        "latest_non_null": (
                            _ofr_point(latest_valid) if latest_valid is not None else None
                        ),
                        "points_total": n,
                        "points_served": len(rows),
                        "points": [[r.obs_date.isoformat(), r.value] for r in rows],
                        "missing": {
                            r.obs_date.isoformat(): r.missing_reason
                            for r in rows
                            if r.value is None
                        },
                    }
                )
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/ofr/series indisponible : %s", type(exc).__name__)
        return {"source": "none", "data": None, "unavailable_reason": "store_unreachable"}
    if not blocks:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "no_rows",
            "unknown_series": unknown,
            "catalog": catalog,
        }
    return {
        "source": ofr_module.SOURCE,
        "served_from": "database",
        "attribution": ofr_module.ATTRIBUTION,
        "data": {
            "series": blocks,
            "series_without_rows": [s for s in wanted if s not in stats],
            "unknown_series": unknown,
            "points_requested": points,
        },
        "catalog": catalog,
    }

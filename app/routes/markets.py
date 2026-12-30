"""Endpoints marchés globaux (préfixe /api/v1/markets).

Indices/forex/commodities : **yfinance prioritaire** (gratuit, illimité,
tickers Yahoo officiels — TwelveData free ne couvre pas les indices et
retourne parfois des actions homonymes). TwelveData reste en backup.
Format de réponse identique quelle que soit la source (normalisation).
IPO calendar via Finnhub.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, timedelta
from typing import Any

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.cache import Cache
from app.config import CACHE_TTL
from app.config_routing import ROUTING_POLICY
from app.exceptions import RateLimitError, SourceUnavailableError
from app.models.responses import ErrorResponse
from app.routing import try_sources_chain
from app.services import entrepot_prix, exchange_sessions, market_news, normalize, yahoo_splits
from app.services.markets_enrichment import passing_refusal

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/markets", tags=["markets"])

_SNAPSHOT_CACHE_VERSION = "v15"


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

    # `v2` (D59) : chaque entrée porte désormais `price_date`, `price_time` et
    # `change_unavailable_reason` ; une entrée v1 servirait l'ancienne variation.
    # `v3` (D103) : `discarded_quote` ; une entrée v2 servirait le cours du samedi.
    # `v4` (D105) : `closes_basis`, et les lignes du change lues en barres
    # d'une heure ; une entrée v3 servirait des ouvertures comme clôtures.
    # `v5` (D112) : une entrée v4 servirait le cours du dimanche matin.
    # `v6` (D115) : une entrée v5, le change du vendredi après 17:00 à New York.
    # `v7` (D118) : `futures_contract` ; une entrée v6, deux échéances mêlées.
    # `v8` (D120) : `change_basis` ; une entrée v7, une variation à 0 % à tort.
    # `v9` (D126) : une entrée v8, un indice à 0 % à tort à son ouverture.
    # `v10` (D133) : `high_low_52w_basis` ; une entrée v9 ne la porte pas.
    # `v11` (D116) : `last_row` ; une entrée v10, le change du soir pris pour la
    # clôture du jour.
    # `v12` (D148) : une entrée v11, deux échéances mêlées sur un contrat mal nommé.
    # `v13` (D149) : `futures_contract_refusal`.
    # `v14` (D145) : une entrée v13, un indice comparé à la clôture d'avant-hier.
    # `v15` (D209) : une entrée v14, des performances qui sautent une séance.
    cache_key = Cache.build_key("markets", f"snapshot_{_SNAPSHOT_CACHE_VERSION}", kind)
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
    partial = any(
        passing_refusal((entry or {}).get("futures_contract_refusal"))
        for entry in data.values()
    )
    await cache.set(cache_key, payload, CACHE_TTL["markets_partial" if partial else "markets"])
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


@router.get("/volatility")
async def volatility(request: Request) -> dict[str, Any]:
    """Courbe des futures VIX, sept indices Cboe et un an de SKEW (R23-1).

    Trois blocs, chacun avec son `status` : une panne de l'un ne retire pas les
    autres. `source: "cboe"` dès qu'un bloc est servi, `"none"` sinon.
    Décisions et mesures : `docs/phase0/vix-structure.md` §5.
    """
    client = getattr(request.app.state, "cboe", None)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    data = await client.get_volatility()
    served = (
        data["curve"]["status"] == "ok"
        or data["skew_history"]["status"] == "ok"
        or any(i["status"] == "ok" for i in data["indices"])
    )
    return {"source": "cboe" if served else "none", "data": data}


@router.get("/ipo-calendar")
async def ipo_calendar(request: Request) -> dict[str, Any]:
    """Calendrier des IPO à venir (30 prochains jours, Finnhub).

    `source: "finnhub"` avec `data: []` : Finnhub n'en liste aucune, rien de
    plus. `source: "none"` porte `unavailable_reason` (D104).
    """
    finnhub = getattr(request.app.state, "finnhub", None)
    cache = request.app.state.cache
    if finnhub is None:
        return {"source": "none", "data": [], "unavailable_reason": "client_missing"}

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
        return {"source": "none", "data": [], "unavailable_reason": "source_unavailable"}
    ipos = payload.get("ipoCalendar") if isinstance(payload, dict) else None
    if not isinstance(ipos, list):
        # Servies et cachées comme une liste vide jusqu'à D104. Les clés seules,
        # pour diagnostiquer sans journal ; jamais les valeurs.
        keys = sorted(payload) if isinstance(payload, dict) else None
        logger.warning("finnhub ipo-calendar : forme inattendue, clés %s", keys)
        return {
            "source": "none",
            "data": [],
            "unavailable_reason": "unexpected_shape",
            "received_keys": keys,
        }
    await cache.set(cache_key, ipos, CACHE_TTL["ipo_calendar"])
    return {"source": "finnhub", "data": ipos, "cached": False}


@router.get("/splits-calendar")
async def splits_calendar(
    request: Request,
    days: int = Query(
        yahoo_splits.MAX_DAYS,
        ge=7,
        le=yahoo_splits.MAX_DAYS,
        description="Jours à venir, aujourd'hui (New York) compris : un mois au plus (R57-0 §5.4).",
    ),
) -> dict[str, Any]:
    """Splits et regroupements à venir, toutes places (calendrier interne de Yahoo).

    Une ligne par cotation, rapport `null` nommé quand il n'est pas un vrai
    split (0, ou 1 pour 1). Source non officielle et réserve du témoin
    servies avec les lignes ; une réponse vide n'est jamais « aucun split ».
    """
    client = getattr(request.app.state, "yahoo_splits", None)
    if client is None:
        return {"source": "none", "data": None, "unavailable_reason": "client_missing"}
    start = yahoo_splits.today_new_york()
    data, reason = await client.get_splits(start, start + timedelta(days=days - 1))
    if data is None:
        return {"source": "none", "data": None, "unavailable_reason": reason}
    return {"source": "yahoo_visualization", "data": data}


@router.get("/sessions")
async def sessions(
    at: str | None = Query(
        None,
        description=(
            "Instant ISO 8601 AVEC fuseau (`2026-11-26T16:00:00Z`) ; maintenant "
            "par défaut. Sans fuseau -> 422 : une heure locale de quelle place ?"
        ),
    ),
) -> dict[str, Any]:
    """Ouverte, en pause ou fermée, et le prochain changement, sur huit places (F11-1).

    Calcul local sur `exchange_calendars`, sans réseau ni cache. Seules les
    huit places recoupées en F11-0 et F11-0b ont un état ; les deux autres sont nommées
    dans `not_served` avec leur cause. Une fermeture imprévue n'est dans aucun
    calendrier, et la réponse le dit (`unscheduled_closures`).
    """
    if at is None:
        now = pd.Timestamp.now(tz="UTC")
    else:
        try:
            now = pd.Timestamp(at)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"instant illisible : {at}") from exc
    try:
        data = exchange_sessions.compute_sessions(now)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"source": "computed", "data": data}


@router.get("/universe/returns")
async def universe_returns_route(
    start: date | None = Query(None, description="Date de début (AAAA-MM-JJ) ; `start` OU `horizon`."),
    end: date | None = Query(None, description="Date de fin ; la dernière séance de l'entrepôt par défaut."),
    horizon: str | None = Query(None, description=f"Fenêtre glissante jusqu'à `end` : {', '.join(entrepot_prix.HORIZONS)}."),
    place: str | None = Query(None, description="Place SEC (`Nasdaq`, `NYSE`, …) ; toutes par défaut."),
    sort: str = Query("rendement", description="rendement, volatilite ou drawdown."),
    order: str = Query("desc", description="asc ou desc."),
    limit: int = Query(50, ge=1, le=entrepot_prix.LIMIT_MAX),
    offset: int = Query(0, ge=0),
    mode: str = Query("full", description="full (une page) ou summary (en-tête et `limit` premières lignes)."),
) -> Any:
    """La performance de tout l'univers en un appel (S25, R119-2).

    Lit l'entrepôt de prix (`app/services/entrepot_prix.py`), jamais la source
    à la volée. `LIMIT_MAX = 400` : 176 Ko pour une page pleine avec les quatre
    drapeaux sur chaque ligne (mesuré le 2026-12-30 à R119-1), sous le plafond
    MCP de 204 800 octets.

    503 `entrepot_absent` tant que `ENTREPOT_PRIX_DIR` n'est pas posée ou que
    rien n'y est compacté : jamais une liste vide, qui se lirait « aucun
    titre ». Paramètre incohérent (start ET horizon, start ≥ end, tri
    inconnu) -> 422.
    """
    try:
        # DuckDB lit des fichiers et bloque : hors de la boucle, comme `portfolio`.
        rep = await asyncio.to_thread(
            entrepot_prix.universe_returns,
            start=start, end=end, horizon=horizon, place=place, sort=sort, order=order,
            limit=limit, offset=offset, mode=mode,
        )
    except entrepot_prix.EntrepotAbsent as exc:
        return JSONResponse(
            status_code=503,
            content=ErrorResponse(error="entrepot_absent", detail=str(exc)).model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"source": "entrepot_prix", "data": rep}


@router.get("/news")
async def market_news_route(
    request: Request,
    limit: int = Query(
        100,
        ge=1,
        le=100,
        description=(
            "Nombre d'articles servis, du plus récent au plus ancien. Borné à "
            "100 parce que c'est ce que la source rend par appel (mesuré le "
            "2026-10-04 : 100 articles, aucune pagination exposée sur ce "
            "fil). Hors bornes -> 422 AVANT tout appel réseau."
        ),
    ),
) -> dict[str, Any]:
    """Actualités générales de marché (Finnhub `/news?category=general`).

    Sert des titres, des liens, des dates et le nom du média. **Rien d'autre :**
    aucun classement éditorial, aucun sentiment, aucun résumé reformulé, aucun
    regroupement par thème, aucune note. Le `summary` servi est celui de la
    source, tel quel.

    CE FIL N'EST PAS UNE ÉDITION DU JOUR, et c'est la mesure qui l'impose :
    le 2026-10-04, un appel a rendu 100 articles étalés sur 92,6 heures, dont
    3 articles seulement de moins de 24 heures, avec un trou de 23,1 heures
    entre deux publications. Le bloc `window` sert l'amplitude réelle du lot et
    chaque article porte sa date — un intitulé « aujourd'hui » serait faux
    99 fois sur 100. Mesure : docs/phase0/market-news.md.

    TOUJOURS 200, JAMAIS 500. Les quatre refus sont nommés et disjoints dans
    `unavailable_reason`, avec `data: null` — jamais une liste vide, qui serait
    indiscernable d'une journée sans actualité :

    - `finnhub_key_missing` : aucune clé, aucun appel tenté ;
    - `finnhub_rate_limited` : quota dépassé (60 appels par minute et par
      endpoint, mesuré). Ce refus n'est PAS caché : il se vide en moins d'une
      minute ;
    - `finnhub_unavailable` : réseau, clé refusée, 5xx, réponse non JSON ;
    - `source_returned_empty` : la source a répondu et rien n'est servable.

    Décision et arbitrages (déduplication, fenêtre, cache, quota) :
    docs/market-news.md.
    """
    finnhub = getattr(request.app.state, "finnhub", None)
    cache = request.app.state.cache
    if finnhub is None:
        return market_news.refusal(market_news.REASON_KEY_MISSING)

    # La clé de cache ne porte PAS `limit` : la source rend le même lot de 100
    # quelle que soit la troncature demandée, et une clé par limite ferait
    # jusqu'à 100 appels là où un seul suffit. La troncature est appliquée
    # APRÈS lecture du cache.
    cache_key = Cache.build_key("finnhub", "market_news", "general")
    cached = await cache.get(cache_key)
    if cached is not None:
        return market_news.served(market_news.normalize_feed(cached, limit), True)

    try:
        items = await finnhub.get_general_news()
    except RateLimitError:
        logger.warning("market-news: quota Finnhub dépassé")
        return market_news.refusal(market_news.REASON_RATE_LIMITED)
    except SourceUnavailableError as e:
        logger.warning("market-news: source indisponible : %s", e)
        return market_news.refusal(market_news.REASON_UNAVAILABLE)
    except Exception as e:  # noqa: BLE001
        # Garde anti-500 de back #130 : une route qui rend « Internal Server
        # Error » en texte brut là où ses voisines rendent un refus propre est
        # le défaut qu'on ne repaie pas. Tout imprévu sort en refus NOMMÉ.
        logger.warning("market-news: erreur inattendue : %s", e)
        return market_news.refusal(market_news.REASON_UNAVAILABLE)

    feed = market_news.normalize_feed(items, limit)
    if feed["count"] == 0:
        # La source a répondu, correctement, et rien n'est servable. On ne
        # cache pas : un lot vide caché 900 s fige une anomalie.
        return market_news.refusal(market_news.REASON_EMPTY)

    # On cache le BRUT, pas le normalisé : la normalisation est pure et
    # rejouable, et cacher le brut laisse la troncature libre sans second
    # appel. Les refus, eux, ne sont jamais cachés.
    await cache.set(cache_key, items, CACHE_TTL["market_news"])
    return market_news.served(feed, False)

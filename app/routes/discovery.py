"""Découverte par le HAUT — secteurs, industries, marché, résolution de symbole.

Toutes les routes du dépôt partent d'un SYMBOLE. Celles-ci partent d'un
secteur, d'une industrie, d'un indicateur ou d'un nom, et arrivent à des
titres. C'est l'autre sens de la chaîne, et il manquait entièrement.

Quatre familles, quatre sources, quatre contrats de fraîcheur :

| route | source | fraîcheur | ce qu'elle refuse de dire |
|---|---|---|---|
| `/markets/sectors[/{key}]`, `/markets/industries/{key}` | Yahoo (API INTERNE) | 24 h | aucun `rating`, aucun rapport d'analyste |
| `/markets/sector-fundamentals` | cadres SEC `frames` | 7 j | aucun multiple (pas de cours dans `frames`) |
| `/markets/french-industries/{division}` | archives de Kenneth French | 24 h | aucun raccordement aux ETF, aucune condition d'utilisation inventée |
| `/markets/valuation-history` | multpl (HTML scrapé) + FRED | 24 h | aucun verdict sur le niveau |
| `/search` | Yahoo (API INTERNE) | 7 j | aucun ISIN (mesuré faux hors US) |

POURQUOI UN ROUTEUR À PART PLUTÔT QUE `markets.py`
--------------------------------------------------
`app/routes/markets.py` sert des INSTANTANÉS de marché (indices, devises,
matières) sous `{source, data, cached}` par `try_sources_chain`. Ces routes-ci
n'ont chacune qu'une source, aucune chaîne de repli à arbitrer, et trois
formes de payload différentes. Les mêler obligerait le routeur commun à porter
une sémantique d'erreur qui ne s'applique qu'à la moitié de ses routes. Même
arbitrage que `/risk-metrics` et `/short-interest`, qui n'utilisent pas
`_route` non plus.

TOUJOURS 200, JAMAIS 500
------------------------
Aucune de ces sources n'a de contrat. Une source muette rend donc **200** avec
`source: "none"`, un bloc vide et un `unavailable_reason` machine-lisible —
jamais un 503 qui pousserait le front à retenter trois fois (React Query) une
API interne déjà en train de refuser. Les seuls codes non-200 sont des **422**
émis AVANT tout appel, sur une clé ou une borne invalide : la règle de
`/macro/us/series`, pour la même raison — une faute de frappe ne doit pas se
lire « Yahoo indisponible ».

AUCUN VERDICT, NULLE PART
-------------------------
Une pondération sectorielle, un CAPE et un percentile sont des MESURES. Aucun
mot de jugement n'entre dans ces payloads — ni « cher », ni « attractif », ni
« surpondérer », ni « opportunité » — et un test le verrouille sur les quatre
familles. C'est la même doctrine que les scores de qualité, le positionnement
CFTC et le short interest : on sert la coordonnée, l'appelant décide.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db, open_session
from app.db.models import InstrumentReference, Universe
from app.exceptions import RateLimitError, SourceUnavailableError, TickerNotFoundError
from app.config import CACHE_TTL
from app.services import (
    commodity_detail,
    commodity_performance,
    esef_filings,
    french_industries,
    fx_detail,
    industry_recessions,
    instrument_reference,
    isin_annotation,
    multpl,
    sec_exchange,
    index_detail,
    sector_detail,
    sector_distribution,
    sector_markets,
    sector_performance,
    yahoo_discovery,
)
from app.services.fred import FRED_MAX_LIMIT
from app.services.ohlcv_intervals import partial_candles
from app.services.total_return import adjustment_rule_block
from app.services.relative_value import _sector_distributions

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["discovery"])

# Avertissement porté par CHAQUE payload adossé à Yahoo, pas seulement par la
# documentation : un consommateur de l'API n'a pas à ouvrir le dépôt pour
# apprendre que sa source n'a pas de contrat. Même règle que
# `fx.approximation` du bloc risque et que `assumptions` de `/performance`.
_YAHOO_DISCLAIMER = (
    "API INTERNE de Yahoo Finance, sans contrat public, sans version et sans "
    "engagement de disponibilité : la forme peut changer sans préavis. "
    "Univers couvert : cotations AMÉRICAINES uniquement (vérifié — 550 "
    "sociétés phares sur 11 secteurs, 0 symbole à suffixe de place). Une "
    "pondération servie ici est celle du marché actions US, pas du monde."
)

_MULTPL_DISCLAIMER = (
    "Page HTML de multpl.com, scrapée : ni API, ni schéma, ni versionnage, ni "
    "en-tête de fraîcheur. Les données de Shiller sont publiées par Yale ; "
    "multpl les reformate et y ajoute ses propres séries. La structure peut "
    "changer sans préavis — le parseur refuse alors de servir plutôt que de "
    "servir un nombre lu au mauvais endroit."
)


def _svc(request: Request) -> yahoo_discovery.YahooDiscoveryService | None:
    return getattr(request.app.state, "yahoo_discovery", None)


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    """Une source muette : 200, `source: "none"`, la raison nommée."""
    return {"source": "none", "data": None, "unavailable_reason": reason, **extra}


# --- Secteurs et industries -------------------------------------------------


@router.get("/markets/sectors")
async def list_sectors(request: Request) -> dict[str, Any]:
    """Les onze secteurs Yahoo et leur poids dans le marche actions AMERICAIN.

    Par secteur : son poids de marche, son nombre de societes couvertes, son
    nombre d'industries, ses effectifs cumules, sa capitalisation et sa
    description. Trie par poids decroissant.

    `weights_sum` est un controle d'integrite gratuit — mesure a 1,000000013
    le 2026-09-18. Une somme qui s'eloigne de 1 dit qu'un secteur manque, et
    `missing_sectors` le nomme ; une vue incomplete n'est jamais cachee.

    Les societes phares et les industries ne sont PAS ici : elles coutent le
    meme appel mais porteraient la reponse a ~600 Ko pour une vue dont toute
    la valeur est la colonne de poids. `/markets/sectors/{key}` les sert.
    """
    svc = _svc(request)
    if svc is None:
        return _unavailable("service_not_configured")
    result = await svc.get_all_sectors()
    if result.get("data") is None:
        return _unavailable("yahoo_sectors_unreachable")
    return {
        "source": "yahoo",
        "source_kind": yahoo_discovery.SOURCE_KIND,
        "universe": yahoo_discovery.UNIVERSE,
        "disclaimer": _YAHOO_DISCLAIMER,
        "data": result["data"],
        "cached": result.get("cached", False),
    }


@router.get("/markets/sectors/{key}")
async def get_sector(key: str, request: Request) -> dict[str, Any]:
    """Un secteur : ses industries ponderees, ses societes phares, ses fonds.

    Trois poids cohabitent et ils ne se multiplient pas entre eux au hasard —
    d'ou trois noms distincts : `overview.market_weight` est une part du
    MARCHE, `industries[].weight_in_sector` et
    `top_companies.companies[].weight_in_sector` sont des parts du SECTEUR, et
    `weight_in_market` est le produit des deux, **calcule** et nomme comme tel.

    La colonne `rating` de Yahoo (« Strong Buy »…) et ses `research_reports`
    sont RETIRES : ce sont des verdicts sans date ni methode, et ce depot ne
    sert pas de verdict. Le consensus d'analystes existe ailleurs, date et
    compte : `/ticker/{s}/recommendations` et `/ticker/{s}/analyst-grades`.

    Cle inconnue -> 422 AVANT tout appel.
    """
    normalised = key.strip().lower()
    if normalised not in yahoo_discovery.SECTOR_KEYS:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_sector_key",
                "detail": f"Cle de secteur inconnue : {key}",
                "valid_keys": list(yahoo_discovery.SECTOR_KEYS),
            },
        )
    svc = _svc(request)
    if svc is None:
        return _unavailable("service_not_configured", key=normalised)
    data = await svc.get_sector(normalised)
    if data is None:
        return _unavailable("yahoo_sector_unreachable", key=normalised)
    return {
        "source": "yahoo",
        "source_kind": yahoo_discovery.SOURCE_KIND,
        "universe": yahoo_discovery.UNIVERSE,
        "disclaimer": _YAHOO_DISCLAIMER,
        "data": data,
    }


@router.get("/markets/industries/{key}")
async def get_industry(key: str, request: Request) -> dict[str, Any]:
    """Une industrie : societes phares, plus performantes, plus forte croissance.

    `top_performing_companies` classe par rendement depuis le debut d'annee et
    porte le dernier cours et l'objectif d'analyste — relayes tels quels,
    jamais transformes en « potentiel », qui serait un verdict fabrique ici.
    `top_growth_companies` classe par estimation de croissance.

    ATTENTION A L'UNITE : `ytd_return_ratio` et `growth_estimate_ratio` sont
    des RATIOS, pas des pourcentages (mesure : 5,846 pour Micron, soit
    +584,6 %). Le nom du champ le dit ; ils ne sont pas multiplies par 100,
    parce que choisir une unite a la place de la source est exactement ce qui
    produit un chiffre cent fois faux.

    La cle d'industrie n'est PAS validee contre une liste : Yahoo en compte
    plus de 140 et elles bougent. Une cle inconnue rend donc 200 avec
    `unavailable_reason: "yahoo_industry_unreachable"` — mesure, yfinance
    journalise huit 404 puis rend `None` sans lever. Les cles valides d'un
    secteur se lisent dans `/markets/sectors/{key}`.
    """
    svc = _svc(request)
    if svc is None:
        return _unavailable("service_not_configured", key=key)
    data = await svc.get_industry(key.strip().lower())
    if data is None:
        return _unavailable("yahoo_industry_unreachable", key=key)
    return {
        "source": "yahoo",
        "source_kind": yahoo_discovery.SOURCE_KIND,
        "universe": yahoo_discovery.UNIVERSE,
        "disclaimer": _YAHOO_DISCLAIMER,
        "data": data,
    }


# --- Performances des onze secteurs (ETF SPDR) -------------------------------


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def _etf_series(
    yfsvc: Any,
    symbol: str,
    period: str = sector_performance.HISTORY_PERIOD,
    *,
    settled_day: date | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Les séances d'un ETF et sa bougie en cours, ou la raison de son absence."""
    try:
        bars = await yfsvc.get_history(
            symbol, period=period, **({"settled_day": settled_day} if settled_day else {})
        )
    except TickerNotFoundError:
        return {"unavailable_reason": "ticker_not_found"}
    except RateLimitError:
        return {"unavailable_reason": "yfinance_rate_limited"}
    except SourceUnavailableError:
        return {"unavailable_reason": "yfinance_unreachable"}
    if not bars:
        return {"unavailable_reason": "empty_series"}
    last = (partial_candles(bars, "1d", window_start=None, now=now).get("last") or {})
    partial = last.get("bucket_start")
    if settled_day and partial == settled_day.isoformat():
        partial = None  # D146 : close depuis une heure, lue après
    return {"rows": bars, "partial_last": partial}


def _check_market(market: str) -> str:
    """P30 : `us` (défaut), `world`, `europe`, `fr`, `de`, `uk`, `jp`, `au` ou `sa` ; autre chose -> 422 AVANT tout appel."""
    normalised = market.strip().lower()
    if normalised not in sector_markets.MARKETS:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_market",
                "detail": f"Marché inconnu : {market}",
                "valid_markets": list(sector_markets.MARKETS),
            },
        )
    return normalised


async def _sector_performance_market(request: Request, market: str) -> dict[str, Any]:
    """Vue Monde ou Europe (P30 étape 1) : ETF Xetra, séance close sur XETR."""
    root = sector_markets.root_fields(market)
    yfsvc = getattr(request.app.state, "yfinance", None)
    if yfsvc is None:
        return {**_unavailable("yfinance_not_configured"), **root}
    symbols = sector_markets.symbols(market)
    now = _utcnow()
    settled = sector_markets.settled(market, now)
    # En séquence, pas en `gather` : dix-neuf lectures simultanées sur un quota
    # partagé, sans mesure qui dise qu'elles tiennent, ce serait parier.
    series_list = [
        await _etf_series(yfsvc, s, settled_day=settled, now=now) for s in symbols
    ]
    rule = adjustment_rule_block("1d", "yfinance")
    data = sector_markets.build(
        market, dict(zip(symbols, series_list)), (rule or {}).get("default")
    )
    if data["served"] == 0:
        return {**_unavailable("no_etf_series_served", data=data), **root}
    return {"source": "yfinance", **root, "adjustment_rule": rule, "data": data}


def _fr_unavailable(reason: str, market: str = "fr", **extra: Any) -> dict[str, Any]:
    """`market=fr|de` sans capture lisible : la racine du marché, la raison, pas de chiffre."""
    c = sector_markets.COUNTRY[market]
    return {
        "source": "none",
        "unavailable_reason": reason,
        "market": market,
        "market_label": c["market_label"],
        "classification": c["classification"],
        "calendar_mic": c["calendar_mic"],
        "venue": c["venue"],
        "method": "calcul",
        **extra,
        "data": None,
    }


async def _fr_captures(market: str = "fr") -> tuple[Any, str | None]:
    """Les captures utiles au calcul d'un pays (P30 étape 2), lues dans notre base.

    D (la dernière séance capturée) et les captures de référence des quatre
    horizons, plus les divisions annoncées dans la plus longue fenêtre. Aucune
    lecture réseau : la capture est le job `sector_markets`.
    """
    import json

    from app.db import database as db_module
    from app.db.models import SectorConstituentSnapshot as T

    factory = db_module.AsyncSessionLocal
    if factory is None:
        return None, "store_unreachable"
    venue = sector_markets.COUNTRY[market]["venue"]
    try:
        async with factory() as session:
            dates = sorted(
                d for (d,) in (await session.execute(
                    select(T.session_date).where(T.venue == venue).distinct()
                )).all()
            )
            if not dates:
                return None, "no_capture_yet"
            d = dates[-1]
            need = {d} | {
                r for h in sector_performance.HORIZONS
                if (r := sector_markets.ref_capture(dates, d, h)) is not None
            }
            records = (await session.execute(
                select(T).where(T.venue == venue, T.session_date.in_(need))
            )).scalars().all()
            split_rows = (await session.execute(
                select(T.symbol, T.split_events).where(
                    T.venue == venue, T.split_events.is_not(None),
                    T.session_date >= min(need),
                )
            )).all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("secteurs %s : base illisible (%s)", market, type(exc).__name__)
        return None, "store_unreachable"
    cols = [c.name for c in T.__table__.columns]
    by_date: dict[date, list[dict[str, Any]]] = {x: [] for x in need}
    for rec in records:
        by_date[rec.session_date].append(
            sector_markets.read_row({c: getattr(rec, c) for c in cols}))
    splits: dict[str, list[date]] = {}
    for symbol, raw in split_rows:
        for ev in json.loads(raw):
            splits.setdefault(symbol, []).append(date.fromisoformat(ev["date"]))
    return (dates, by_date, splits), None


async def _country_fx(request: Request, market: str, found: Any) -> dict[str, float] | None:
    """Londres, Tokyo et l'ASX : les fixings BCE (devise pour un euro) de la fenêtre des captures.

    Rien à lire tant qu'il n'y a qu'une capture (aucune performance à
    convertir) ni hors des places à change (`fx` absent de `COUNTRY`). BCE
    muette ou absente : `None`, et chaque `value_eur` le dit (`fx_unavailable`).
    """
    conv = sector_markets.COUNTRY[market].get("fx")
    dates, by_date, _ = found
    # Tadawul : la BCE ne publie pas le riyal, rien à lui demander.
    if conv is None or conv.get("unavailable_reason") or len(dates) < 2:
        return None
    ecb = getattr(request.app.state, "ecb", None)
    if ecb is None:
        return None
    start = min(by_date) - timedelta(days=conv["max_age_days"] + 5)
    try:
        return await ecb.get_reference_rates(conv["currency"], start, max(by_date))
    except Exception as exc:  # noqa: BLE001
        logger.warning("secteurs %s : BCE illisible (%s)", market, type(exc).__name__)
        return None


@router.get("/markets/sector-performance")
async def sector_performance_route(
    request: Request,
    market: str = Query("us", description="us (défaut), world, europe, fr, de, uk, jp, au ou sa (P30)"),
) -> dict[str, Any]:
    """Performance des onze ETF sectoriels SPDR sur une seance, une semaine,
    un mois et un an, avec le poids Yahoo du secteur apparie (F12-1).

    Mesures : `docs/phase0/performances-sectorielles.md`. Serie lue en `2y`
    (le `1y` de Yahoo s'arrete deux jours avant la borne d'un an), `D` = derniere
    seance COMPLETE (celle du jour une heure apres la cloche publiee, D146),
    horizons calendaires, `null` nomme sans seance de reference. Le poids n'est
    servi que si les onze secteurs Yahoo repondent et
    que la bijection `top_etfs` tient : jamais un appariement devine.

    Toujours 200 : un ETF muet est une ligne `served: false` avec sa raison ;
    aucun ETF servi -> `source: "none"`.

    `market=world|europe` (P30 étape 1) : ETF Xtrackers MSCI World (GICS) ou
    iShares STOXX Europe 600 (ICB), cotés à Xetra, séance close sur XETR ;
    secteurs sans ETF fiable dans `absent`. Mesures :
    `docs/phase0/p30-etf-sectoriels.md`. `us` ou absent : réponse inchangée.

    `market=fr` (P30 étape 2) : pas d'ETF, un CALCUL sur les captures de la
    place de Paris (`sector_constituent_snapshot`) — performance pondérée par
    la capitalisation de début de période ; absente, avec sa raison, tant
    qu'il n'y a pas de capture de référence. `market=de` : même calcul sur
    les captures de Xetra (place Yahoo `GER`, calendrier XETR). `market=uk` :
    Londres (place `LSE`, calendrier XLON), valeur en livres et en euros
    (fixing BCE, `fx_convention`). `market=jp` : Tokyo (place `JPX`,
    calendrier XTKS), valeur en yens et en euros, même convention.
    `market=au` : l'ASX (place `ASX`, calendrier XASX), valeur en dollars
    australiens et en euros, même convention. `market=sa` : Tadawul (place
    `SAU`, calendrier XSAU), valeur en riyals ; aucun fixing BCE du riyal,
    `value_eur` absente avec sa raison (`fx_not_published`).
    """
    market = _check_market(market)
    if market in sector_markets.COUNTRY:
        found, reason = await _fr_captures(market)
        if found is None:
            return _fr_unavailable(reason or "no_capture_yet", market)
        return sector_markets.build_country(market, *found,
                                            fx=await _country_fx(request, market, found))
    if market != "us":
        return await _sector_performance_market(request, market)
    yfsvc = getattr(request.app.state, "yfinance", None)
    if yfsvc is None:
        return _unavailable("yfinance_not_configured")
    symbols = list(sector_performance.PANEL)
    now = _utcnow()
    settled = sector_performance.settled_evening(now)
    series_list = await asyncio.gather(
        *(_etf_series(yfsvc, s, settled_day=settled, now=now) for s in symbols)
    )
    svc = _svc(request)
    if svc is None:
        sectors: dict[str, Any] = {k: None for k in yahoo_discovery.SECTOR_KEYS}
    else:
        # Un par un, comme `get_all_sectors` : D22-0 a mesuré qu'à froid les onze
        # lectures simultanées rendent 1 à 9 secteurs sur 11 (Yahoo répond 401),
        # contre 11 sur 11 cinq manches sur cinq en séquence (+1,7 s à froid).
        # Les séries d'ETF ci-dessus restent en `gather` : 11 servies sur 40.
        sectors = {k: await svc.get_sector(k) for k in yahoo_discovery.SECTOR_KEYS}
    rule = adjustment_rule_block("1d", "yfinance")
    data = sector_performance.build(
        dict(zip(symbols, series_list)), sectors, (rule or {}).get("default")
    )
    if data["served"] == 0:
        return _unavailable("no_etf_series_served", data=data)
    return {
        "source": "yfinance",
        "weight_source": "yahoo",
        "weight_disclaimer": _YAHOO_DISCLAIMER,
        "adjustment_rule": rule,
        "data": data,
    }


@router.get("/markets/sector-performance/{symbol}")
async def sector_detail_route(
    symbol: str,
    request: Request,
    market: str = Query("us", description="us (défaut), world, europe, fr, de, uk, jp, au ou sa (P30)"),
    companies_offset: int = Query(0, ge=0, description="fr|de|uk|jp|au|sa : première société servie"),
    companies_limit: int | None = Query(
        None, ge=1, le=500,
        description="fr|de|uk|jp|au|sa : nombre de sociétés servies (défaut : toutes)"),
) -> dict[str, Any]:
    """Un secteur depuis la cotation de son ETF SPDR : courbe, baisses, saisons (R79).

    Mesures : `docs/phase0/detail-secteur.md`. Une seule lecture, la serie
    quotidienne ajustee complete (cache 24 h, la seance dans la cle). Courbe,
    rendements et rendements glissants en MENSUEL, baisses en hebdomadaire :
    chaque serie porte son debut, sa source et sa frequence. Mois entiers
    seulement.

    ETF hors des onze -> 422 AVANT tout appel ; source muette -> 200,
    `source: "none"` et sa raison.

    `market=world|europe` (P30) : l'ETF doit être du panneau de ce marché
    (`XDWT.DE`, `EXV1.DE`…), sinon 422 avec la liste valide.

    `market=fr|de|uk|jp|au|sa` : `symbol` est la clé GICS du secteur (`materials`…) ; la
    réponse sert sa ligne, ses industries, puis ses sociétés (une ligne par
    société, avec son symbole pour ouvrir la fiche). `companies_limit` et
    `companies_offset` : une page de sociétés (`companies_page`), pour l'outil
    MCP — l'industrie de Tokyo (975 sociétés) passe le plafond entière.
    """
    market = _check_market(market)
    if market in sector_markets.COUNTRY:
        key = symbol.strip().lower()
        if key not in sector_markets.GICS_SECTORS:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "unknown_sector",
                    "detail": f"Secteur inconnu pour le marché {market} : {symbol}",
                    "valid_symbols": list(sector_markets.GICS_SECTORS),
                },
            )
        found, reason = await _fr_captures(market)
        if found is None:
            return _fr_unavailable(reason or "no_capture_yet", market, sector_key=key)
        return sector_markets.build_country_detail(
            market, key, *found, fx=await _country_fx(request, market, found),
            companies_offset=companies_offset, companies_limit=companies_limit)
    normalised = symbol.strip().upper()
    if market != "us":
        return await _sector_detail_market(request, normalised, symbol, market)
    if normalised not in sector_performance.PANEL:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_sector_etf",
                "detail": f"ETF sectoriel inconnu : {symbol}",
                "valid_symbols": list(sector_performance.PANEL),
            },
        )
    yfsvc = getattr(request.app.state, "yfinance", None)
    if yfsvc is None:
        return _unavailable("yfinance_not_configured", symbol=normalised)
    series = await _etf_series(yfsvc, normalised, sector_detail.HISTORY_PERIOD, now=_utcnow())
    if "rows" not in series:
        return _unavailable(series["unavailable_reason"], symbol=normalised)
    rule = adjustment_rule_block("1d", "yfinance")
    data = sector_detail.build(
        normalised, series["rows"], series["partial_last"], (rule or {}).get("default")
    )
    if data is None:
        return _unavailable("empty_series", symbol=normalised)
    return {"source": "yfinance", "adjustment_rule": rule, "data": data}


async def _sector_detail_market(
    request: Request, normalised: str, symbol: str, market: str
) -> dict[str, Any]:
    valid = sector_markets.symbols(market)
    if normalised not in valid:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_sector_etf",
                "detail": f"ETF sectoriel inconnu pour le marché {market} : {symbol}",
                "valid_symbols": valid,
            },
        )
    root = sector_markets.root_fields(market)
    yfsvc = getattr(request.app.state, "yfinance", None)
    if yfsvc is None:
        return {**_unavailable("yfinance_not_configured", symbol=normalised), **root}
    # `now` explicite : sans lui, la bougie partielle se jugeait sur l'horloge
    # murale et non sur celle de la route. Mesuré le 2026-12-28 : la fixture
    # Xetra capturée à 15:12 UTC (séance ouverte) servait `as_of` 2026-12-23,
    # puis 2026-12-28 une fois la vraie séance close — CI rouge sans code changé.
    series = await _etf_series(yfsvc, normalised, sector_detail.HISTORY_PERIOD, now=_utcnow())
    if "rows" not in series:
        return {**_unavailable(series["unavailable_reason"], symbol=normalised), **root}
    rule = adjustment_rule_block("1d", "yfinance")
    data = sector_detail.build(
        normalised, series["rows"], series["partial_last"], (rule or {}).get("default"),
        market=market,
    )
    if data is None:
        return {**_unavailable("empty_series", symbol=normalised), **root}
    return {"source": "yfinance", **root, "adjustment_rule": rule, "data": data}


# --- Un indice de cours en detail (R89-1c) -----------------------------------


@router.get("/markets/indices/{symbol}")
async def index_detail_route(symbol: str, request: Request) -> dict[str, Any]:
    """Un indice de cours depuis sa premiere seance : courbe, baisses, saisons (R89-1c).

    Mesures : `docs/phase0/detail-indice.md` (R89-1) et
    `docs/phase0/r89-1b-decoupage-detail-indice.md` (R89-1b). Meme forme que la
    vue d'un secteur, et le meme moteur (`app/services/market_detail.py`), mais
    **la base de cloture n'est PAS la meme** : un indice de cours ne reinvestit
    rien. C0 l'a verifie plutot que suppose -- 24 850 seances comparees sur
    `^GSPC` entre ajuste et non ajuste, **0 ecart**.

    Le symbole s'ecrit avec ou sans son accent circonflexe : `%5EGSPC` comme
    `GSPC`. La normalisation est sans ambiguite -- aucun des douze ne porte un
    nom qui collisionnerait -- et elle evite d'imposer un caractere encode dans
    une URL.

    `^VIX` est REFUSE comme les autres symboles hors panel : c'est une
    volatilite implicite, pas le prix d'un panier, donc un rendement mensuel ou
    une baisse depuis le plus haut n'y ont pas de sens.

    Indice hors des douze -> 422 AVANT tout appel ; source muette -> 200,
    `source: "none"` et sa raison.
    """
    normalised = symbol.strip().upper()
    if not normalised.startswith("^"):
        normalised = f"^{normalised}"
    if normalised not in index_detail.PANEL:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_index",
                "detail": f"Indice de cours inconnu : {symbol}",
                "valid_symbols": list(index_detail.PANEL),
            },
        )
    yfsvc = getattr(request.app.state, "yfinance", None)
    if yfsvc is None:
        return _unavailable("yfinance_not_configured", symbol=normalised)
    # `_etf_series` est GENERIQUE malgre son nom : il lit l'historique de
    # n'importe quel symbole. Le reutiliser evite une seconde lecture a tenir en
    # phase avec la premiere.
    series = await _etf_series(yfsvc, normalised, index_detail.HISTORY_PERIOD, now=_utcnow())
    if "rows" not in series:
        return _unavailable(series["unavailable_reason"], symbol=normalised)
    data = index_detail.build(normalised, series["rows"], series["partial_last"])
    if data is None:
        return _unavailable("empty_series", symbol=normalised)
    return {
        "source": "yfinance",
        "adjustment_rule": adjustment_rule_block("1d", "yfinance"),
        "data": data,
    }


# --- Une devise en detail, sur les fixings BCE (R89-2d) ------------------------


@router.get("/markets/forex/{pair}")
async def fx_detail_route(pair: str, request: Request) -> dict[str, Any]:
    """Une paire de devises depuis 1999 : courbe, baisses dans les deux sens, sauts (R89-2d).

    Mesures : `docs/phase0/detail-devise.md` (R89-2, Yahoo refuse),
    `detail-devise-bce.md` (R89-2b, la BCE retenue) et
    `aller-retour-deux-sources.md` (R89-2c). Meme moteur que les secteurs et
    les indices (`app/services/market_detail.py`), mais la SOURCE n'est pas
    Yahoo : depuis 2011 sa « cloture » d'une paire est son cours d'ouverture.

    `pair` s'ecrit `EURUSD`, `EUR-USD` ou `EURUSD=X`. Paire hors des dix ->
    422 AVANT tout appel ; BCE muette sur une jambe -> 200, `source: "none"`
    et sa raison. Une paire croisee lit deux series, chacune une fois.
    """
    normalised = pair.strip().upper().removesuffix("=X").replace("-", "").replace("/", "").replace("_", "")
    if normalised not in fx_detail.PANEL:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_pair",
                "detail": f"Paire de devises inconnue : {pair}",
                "valid_symbols": list(fx_detail.PANEL),
            },
        )
    ecb = getattr(request.app.state, "ecb", None)
    if ecb is None:
        return _unavailable("ecb_not_configured", symbol=normalised)
    currencies = fx_detail.legs(normalised)
    # La serie ENTIERE, sans bornes : 1 a 1,7 s, contre 16 a 41 s bornee
    # (mesure du 2026-12-29, `EcbClient.get_reference_history`). Une heure de
    # cache : le fixing du jour parait vers 16:00 a Francfort.
    read = await asyncio.gather(
        *(ecb.get_reference_history(c, ttl=3600) for c in currencies),
        return_exceptions=True,
    )
    fixings: dict[str, dict[str, float]] = {}
    for currency, rates in zip(currencies, read):
        if isinstance(rates, BaseException) or not rates:
            return _unavailable("ecb_unreachable", symbol=normalised, missing_leg=currency)
        fixings[currency] = rates
    data = fx_detail.build(normalised, fixings)
    if data is None:
        return _unavailable("empty_series", symbol=normalised)
    return {"source": fx_detail.SOURCE, "data": data}


# --- Les neuf matieres premieres par categorie ---------------------------------


@router.get("/markets/commodities-performance")
async def commodities_performance_route(request: Request) -> dict[str, Any]:
    """Les neuf matieres premieres par categorie : seance, semaine, mois, un an.

    Meme calcul que `/markets/sector-performance` (horizons calendaires, serie
    lue en `2y`, bougie en cours ecartee et dite, `null` nomme), sur la serie
    du detail `/markets/commodities/{symbol}` : le contrat le plus proche de
    Yahoo, changements d'echeance sans raccord — PAS le contrat cote des
    cartes de `/markets/commodities`. Chaque ligne porte sa base. Aucun
    chiffre de categorie : une moyenne serait un indice invente.

    Toujours 200 : une serie muette est une ligne `served: false` avec sa
    raison ; aucune servie -> `source: "none"`.
    """
    yfsvc = getattr(request.app.state, "yfinance", None)
    if yfsvc is None:
        return _unavailable("yfinance_not_configured")
    symbols = list(commodity_performance.KEYS)
    now = _utcnow()
    series_list = await asyncio.gather(
        *(_etf_series(yfsvc, s, commodity_performance.HISTORY_PERIOD, now=now) for s in symbols)
    )
    data = commodity_performance.build(dict(zip(symbols, series_list)))
    if data["served"] == 0:
        return _unavailable("no_commodity_series_served", data=data)
    return {"source": "yfinance", "data": data}


# --- Une matiere premiere en detail (R89-3b) -----------------------------------


@router.get("/markets/commodities/{symbol}")
async def commodity_detail_route(symbol: str, request: Request) -> dict[str, Any]:
    """Une matiere premiere : le contrat le plus proche, et la reference mensuelle (R89-3b, R89-3d).

    Mesures : `docs/phase0/detail-matiere.md` (R89-3) et
    `docs/phase0/echeances-seances-sans-echange.md` (R89-3c). Meme moteur que
    les secteurs, les indices et les devises (`app/services/market_detail.py`),
    servi pour les **neuf contrats** : les cinq que R89-3 refusait (WTI, gaz,
    or, argent, platine) sont rouverts par R89-3c, et ce qui les fondait est
    nomme a cote (`round_trips`, `non_positive_closes`, `no_trade_sessions`).
    Les neuf portent `reference_monthly_level`, le niveau moyen du mois publie
    par la Banque mondiale, sans rendement ni baisse, jamais raccorde a la
    serie quotidienne. R164 ajoute les douze contrats de R159 : onze servis
    par le meme moteur, cacao et coton sans serie continue chez Yahoo (rien
    n'y est lu, `no_continuous_series`), leur reference servie seule.

    `symbol` s'ecrit `BZ=F`, `BZ` ou `BRENT`. Hors du panel -> 422 AVANT tout
    appel. `source` nomme ce qui a repondu : `yfinance` si la vue quotidienne
    est servie, `world_bank` si seule la reference l'est, `none` si rien.
    """
    normalised = commodity_detail.normalise(symbol)
    if normalised is None:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_commodity",
                "detail": f"Matière première inconnue : {symbol}",
                "valid_symbols": list(commodity_detail.PANEL),
            },
        )
    yfsvc = getattr(request.app.state, "yfinance", None)
    worldbank = getattr(request.app.state, "worldbank", None)

    async def _daily() -> dict[str, Any]:
        if normalised in commodity_detail.NO_CONTINUOUS:
            return {}  # R159 : aucune série continue chez Yahoo, rien n'y est lu
        if yfsvc is None:
            return {"unavailable_reason": "yfinance_not_configured"}
        return await _etf_series(yfsvc, normalised, commodity_detail.HISTORY_PERIOD, now=_utcnow())

    async def _reference() -> tuple[dict[str, Any] | None, str | None]:
        if worldbank is None:
            return None, "client_missing"
        return await worldbank.get_pink_sheet()

    daily, (parsed, pink_reason) = await asyncio.gather(_daily(), _reference())
    reference = commodity_detail.reference_block(normalised, parsed, pink_reason)
    data = commodity_detail.build(
        normalised, daily.get("rows"), daily.get("partial_last"), reference,
        daily.get("unavailable_reason"),
    )
    if data["detail_unavailable_reason"] is None:
        return {
            "source": "yfinance",
            "adjustment_rule": adjustment_rule_block("1d", "yfinance"),
            "data": data,
        }
    if reference["unavailable_reason"] is None:
        return {"source": commodity_detail.PINK_SOURCE, "data": data}
    return _unavailable(
        data["detail_unavailable_reason"], symbol=normalised,
        reference_unavailable_reason=reference["unavailable_reason"],
    )


# --- Douze industries pendant les récessions (French et NBER) ------------------


@router.get("/markets/industry-recessions")
async def industry_recessions_route(request: Request) -> dict[str, Any]:
    """Ce que douze industries americaines ont fait pendant les recessions (R82-3).

    Mesures : `docs/phase0/recessions-par-industrie.md`. Deux fenetres (six
    mois, recession entiere) et deux calculs cote a cote : marche retranche, et
    modele de marche. Une ligne par recession, aucun rendement mensuel de
    French. Dates fixees apres coup par le NBER ; ni prevision ni verdict.

    Toujours 200 : une source muette -> `source: "none"` et sa raison.
    """
    client = getattr(request.app.state, "french", None)
    if client is None:
        return _unavailable("french_not_configured")
    fred = getattr(request.app.state, "fred", None)
    if fred is None or fred.api_key is None:
        return _unavailable("fred_not_configured")
    returns, reason = await client.get()
    if returns is None:
        return _unavailable(f"french_{reason}")
    history = await fred.get_series_history(
        industry_recessions.USREC_SERIES, last_n=FRED_MAX_LIMIT
    )
    if not history:
        return _unavailable("fred_unreachable")
    data = industry_recessions.build(
        returns["months"], returns["industries"], returns["market"],
        [(d.isoformat()[:7], int(v)) for d, v in history],
    )
    data["sources"] = {
        "returns": returns["sources"],
        "returns_page": returns["source_page"],
        "returns_read_at": returns["read_at"],
        "recessions": {
            "name": "NBER, série USREC de FRED",
            "url": "https://fred.stlouisfed.org/series/USREC",
        },
    }
    return {"source": "french_data_library", "data": data}


# --- Portefeuilles sectoriels de Kenneth French, un par un (R92) -------------


@router.get("/markets/french-industries/{division}")
async def french_industries_route(
    request: Request,
    division: str,
    portfolio: str | None = Query(
        None,
        description=(
            "Code du portefeuille a servir, tel que la bibliotheque l'ecrit "
            "(NoDur, Enrgy, Gold...). Absent : l'INDEX du decoupage, qui ne "
            "porte que des dates et des comptes -- R78 a mesure qu'un "
            "decoupage entier pese 209 338 a 251 249 octets contre un plafond "
            "de 204 800, donc ses valeurs ne peuvent pas etre servies "
            "ensemble, et un extrait ressemblerait a une serie complete."
        ),
    ),
) -> dict[str, Any]:
    """Rendements mensuels d'UN portefeuille sectoriel de Kenneth French (R92).

    Profondeur **1926-07**, mais pas pour toutes les colonnes : dans les
    decoupages 38, 48 et 49, certaines commencent bien plus tard (`Hlth`
    en 1969-07, mesure). Le debut REEL est servi a cote de celui du fichier.

    Les marqueurs d'absence de la bibliotheque (-99.99, -999) sont des `null`
    comptes, jamais des rendements : servis tels quels ils se liraient comme
    -99,99 %, chiffre plausible pour un secteur en 1929 ou en 2008.

    **Ce ne sont pas des cours et ils ne se raccordent pas aux ETF
    sectoriels** : des rendements de portefeuilles definis par code SIC, dont
    le decoupage differe du GICS. Aucun rapprochement n'est servi.

    La bibliotheque **ne publie aucune condition d'utilisation, seulement un
    copyright**, servi dans `copyright`. Et **le passe se reecrit a chaque
    millesime CRSP** : le millesime est servi avec la serie.

    Toujours 200 pour une source muette ; 404 pour un decoupage ou un
    portefeuille inconnu, avec la liste des codes.
    """
    archive = french_industries.DIVISIONS.get(division)
    if archive is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "unknown_division",
                "division": division,
                "known_divisions": sorted(french_industries.DIVISIONS, key=int),
            },
        )
    client = getattr(request.app.state, "french", None)
    if client is None:
        return _unavailable("french_not_configured", division=division)
    lu, raison = await client.get_division(
        archive, f"industries{division}", CACHE_TTL["french_industries"],
        french_industries.BLOCK,
    )
    if lu is None:
        return _unavailable(f"french_{raison}", division=division)
    commun = {
        "division": division,
        "vintage": lu["vintage"],
        "copyright": lu["copyright"],
        "source_detail": lu["source"],
        "source_page": lu["source_page"],
        "read_at": lu["read_at"],
        "block": french_industries.BLOCK,
    }
    if portfolio is None:
        return {
            "source": "french_data_library",
            "data": {**commun, **french_industries.index_of(lu)},
        }
    servi = french_industries.serve(lu, portfolio)
    if servi is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "unknown_portfolio",
                "division": division,
                "portfolio": portfolio,
                "known_portfolios": list(lu["columns"]),
            },
        )
    return {"source": "french_data_library", "data": {**commun, **servi}}


# --- Distributions sectorielles de fondamentaux (cadres SEC) -----------------


@router.get("/markets/sector-fundamentals")
async def sector_fundamentals(
    request: Request,
    year: int | None = Query(
        None, ge=2009, le=2100,
        description=(
            "Exercice civil des cadres SEC. Defaut : l'annee precedente, "
            "parce qu'un cadre annuel se remplit pendant un an."
        ),
    ),
    metric: str | None = Query(
        None,
        description=(
            "Un seul indicateur, ou tous si absent. Valeurs : "
            "payout_ratio, fcf_dividend_coverage, shares_change_pct."
        ),
    ),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """La distribution COMPLETE de chaque secteur, pour comparer des secteurs.

    `/ticker/{s}/relative-valuation` calcule deja ces distributions et n'en
    rend qu'un percentile, celui du titre demande. Cette route sert la
    distribution elle-meme, pour les onze secteurs a la fois : on part d'un
    indicateur, pas d'un titre qu'on detient deja. **Rien n'est recalcule** —
    le cadre reduit est le meme objet, sous la meme cle de cache de 7 jours.

    TROIS LIMITES HERITEES DES CADRES, toutes servies dans `limitations` :

    1. `us-gaap` SEULEMENT. `ifrs-full` n'existe pas dans l'index `frames`
       (404 en USD, EUR, GBP et JPY). Un secteur dont les gros emetteurs
       deposent en IFRS est decrit par ses seuls deposants us-gaap.
    2. AUCUN COURS. Les trois indicateurs sont sans prix : un P/E median par
       secteur demanderait ~6 000 series de cours, mesure hors budget.
       Ce bloc dit ce que les societes FONT de leur tresorerie, pas ce
       qu'elles coutent.
    3. Le secteur vient d'`universe` par CIK -> ticker, pas de la SEC : 77,8 %
       des CIK d'un cadre sont rattaches, et les 22 % restants sont ABSENTS,
       jamais repartis au prorata.

    Et un piege propre a la comparaison entre ANNEES : `frame_completeness`
    compare l'effectif de l'annee demandee a celui de la precedente. Les
    emetteurs manquants d'un exercice recent sont ceux qui deposent tard, pas
    un echantillon au hasard.

    Un secteur de moins de 20 societes garde son `n` et ses bornes, mais ses
    quartiles sortent a `null` avec `fewer_than_twenty_sector_issuers` — meme
    seuil que `/relative-valuation`, et pour la meme raison.
    """
    if metric is not None and metric not in sector_distribution.METRIC_KEYS:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_metric",
                "detail": f"Indicateur inconnu : {metric}",
                "valid_metrics": list(sector_distribution.METRIC_KEYS),
            },
        )
    edgar = getattr(request.app.state, "edgar", None)
    if edgar is None:
        return _unavailable("edgar_not_configured")

    target = year if year is not None else date.today().year - 1
    try:
        payload = await _sector_distributions(target, edgar, session)
        previous = await _sector_distributions(target - 1, edgar, session)
    except Exception as e:  # noqa: BLE001 — la route ne rend jamais 500 ici
        logger.warning("Cadres sectoriels indisponibles (%s) : %s", target, e)
        return _unavailable("sec_frames_unreachable", year=target)

    if not (payload or {}).get("sectors"):
        return _unavailable("no_sector_in_frame", year=target)

    if metric is not None:
        data = sector_distribution.build_sector_view(payload, metric, previous)
    else:
        data = sector_distribution.build_all_metrics_view(payload, previous)
    return {"source": "sec_frames", "data": data}


# --- Valorisation du marche dans son histoire -------------------------------


@router.get("/markets/valuation-history")
async def valuation_history(
    request: Request,
    series: str | None = Query(
        None,
        description=(
            "Series separees par des virgules. Defaut : les quatre. "
            "Valeurs : " + ", ".join(multpl.SERIES_KEYS)
        ),
    ),
    start_year: int | None = Query(
        None, ge=1871, le=2100, description="Premiere annee servie (incluse)."
    ),
    end_year: int | None = Query(
        None, ge=1871, le=2100, description="Derniere annee servie (incluse)."
    ),
    include_series: bool = Query(
        True,
        description=(
            "Faux : seulement le point courant et la distribution. Les quatre "
            "series completes pesent ~1 869 points chacune."
        ),
    ),
) -> dict[str, Any]:
    """CAPE de Shiller, P/E et rendements du S&P 500 depuis 1871, plus profits.

    C'est le CONTEXTE qui manque pour juger un point d'entree sur un titre
    qu'on ne detient pas encore : un P/E de 26 n'a pas le meme sens en 1982 et
    en 1999. `/valuation-bands` situe un titre dans SON histoire ; ceci situe
    le MARCHE dans la sienne.

    Par serie : `current` (le point du jour, servi a part parce qu'il duplique
    le mois en cours), `series` (un point par mois, de 1871 a aujourd'hui) et
    `position` (percentile du point courant, quartiles, min, max, `n`).

    LE PERCENTILE EST UNE COORDONNEE, PAS UN AVIS. Un CAPE au 96e percentile de
    son histoire est au 96e percentile de son histoire : ce n'est ni « cher »,
    ni un signal, ni une recommandation. Aucun mot de jugement n'entre dans ce
    payload et un test le verrouille.

    QUATRE CHOSES À SAVOIR AVANT DE LIRE :

    - `is_estimate` par point. Mesure : 0 estimation sur le CAPE, 4 sur chacune
      des trois autres séries — les mois dont les bénéfices ne sont pas tous
      publiés. Les estimations sont EXCLUES de la distribution : une histoire
      faite de valeurs provisoires ne décrit pas l'histoire.
    - `month` (`YYYY-MM`) et `date` ne sont pas interchangeables. Mesure : le
      rendement du dividende est date en FIN de mois (`Sep 30`), les trois
      autres au PREMIER (`Sep 1`). C'est `month` qui se joint, jamais `date`.
    - le CAPE et le P/E courant ne se lisent pas l'un pour l'autre : le
      denominateur du CAPE est une moyenne sur dix ans de benefices reels.
    - les profits du BEA (`/macro/us/extended?groups=profits`, séries `CP` et
      `CPATAX`) sont le DENOMINATEUR de ces ratios. Sans eux, un P/E qui monte
      ne se distingue pas d'un benefice qui baisse. Les deux series sont
      servies separement parce qu'elles different de 8,9 % (mesure au
      2026-04-01) selon qu'on applique ou non les ajustements IVA et CCAdj.
    """
    if start_year is not None and end_year is not None and start_year > end_year:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_year_range",
                "detail": "start_year est posterieure a end_year",
            },
        )
    keys: tuple[str, ...] = multpl.SERIES_KEYS
    if series:
        # D251 (F29) : DEDUPLIQUE, en gardant l'ordre. Meme defaut que
        # `blocks=` de /morning-note : la cle est valide, c'est la REPETITION
        # qui multipliait le travail et le poids de la reponse.
        requested = tuple(dict.fromkeys(
            k.strip().upper() for k in series.split(",") if k.strip()))
        unknown = [k for k in requested if k not in multpl.SERIES]
        if unknown:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "unknown_series",
                    "detail": f"Serie inconnue : {', '.join(unknown)}",
                    "valid_series": list(multpl.SERIES_KEYS),
                },
            )
        keys = requested

    client = getattr(request.app.state, "multpl", None)
    if client is None:
        return _unavailable("service_not_configured")

    result = await client.fetch_all(multpl.SERIES_KEYS)
    raw = result.get("data") or {}
    if not raw:
        return _unavailable("multpl_unreachable")

    out: dict[str, Any] = {}
    for key in keys:
        parsed = raw.get(key)
        if parsed is None:
            out[key] = {"unavailable_reason": "series_unreachable"}
            continue
        full = parsed.get("series") or []
        # La distribution porte sur l'histoire COMPLETE, jamais sur la coupe.
        # Un percentile qui change avec un parametre d'affichage serait le pire
        # des deux mondes — la regle de `years` dans `/valuation-bands`.
        current = parsed.get("current") or {}
        position = multpl.describe_position(full, current.get("value"))
        window = multpl.slice_series(full, start_year, end_year)
        block: dict[str, Any] = {
            "key": key,
            "label": parsed.get("label"),
            "unit": parsed.get("unit"),
            "current": current or None,
            "position_in_full_history": position,
            "estimates_in_full_series": parsed.get("estimates"),
            "n_full_series": len(full),
        }
        if parsed.get("note"):
            block["note"] = parsed["note"]
        if include_series:
            block["series"] = window
            block["n_served"] = len(window)
        out[key] = block

    return {
        "source": "multpl",
        "source_kind": "unofficial_html_scrape",
        "universe": "sp500",
        "disclaimer": _MULTPL_DISCLAIMER,
        "params": {
            "series": list(keys),
            "start_year": start_year,
            "end_year": end_year,
            "include_series": include_series,
        },
        "corporate_profits": {
            "where": "/api/v1/macro/us/extended?groups=profits",
            "series": ["CORPORATE_PROFITS_AFTER_TAX", "CORPORATE_PROFITS_ADJUSTED"],
            "why": (
                "Le dénominateur de ces ratios, mesuré par le BEA. Sans lui, "
                "un P/E qui monte ne se distingue pas d'un bénéfice qui baisse."
            ),
        },
        "data": out,
        "cached": result.get("cached", False),
    }


# --- Resolution de symbole ---------------------------------------------------


@router.get("/search")
async def search_symbols(
    request: Request,
    q: str = Query(..., min_length=1, max_length=120, description="Nom ou symbole."),
    limit: int = Query(10, ge=1, le=25, description="Resultats par voie."),
    include_lookup: bool = Query(
        True, description="Ajouter la recherche par PREFIXE de symbole."
    ),
) -> dict[str, Any]:
    """Trouver un titre par son nom, et choisir sa place de cotation.

    L'autocompletion du depot passe aujourd'hui par `/screener?q=`, qui lit la
    table `universe`. `universe` est un INVENTAIRE, pas une autorite
    d'existence : `AIXA` en est absent alors qu'AIXTRON cote bel et bien.
    Cette route interroge Yahoo, qui connait la ligne.

    DEUX VOIES, SERVIES SEPAREMENT ET JAMAIS FUSIONNEES :

    - `by_name` (`yf.Search`) — recherche par NOM, groupee PAR SOCIETE.
    - `by_symbol` (`yf.Lookup`) — recherche par PREFIXE DE SYMBOLE, a plat.

    Elles ne repondent pas a la meme question et leurs classements ne sont pas
    comparables ; un tri commun devrait inventer un rang entre deux scores
    incomparables.

    LE GROUPEMENT PAR SOCIETE EST LA DECISION DE FOND, et il repare un biais
    MESURE : l'ADR americain passe systematiquement AVANT la cotation
    principale. Rio Tinto rend `RIO` (NYSE) avant `RIO.L` ; Toyota `TM` avant
    `7203.T` ; Sanofi `SNY` avant `SAN.PA` ; Banco Santander `SAN` avant
    `SAN.MC`. Un appelant qui prend le premier resultat prend l'ADR sans le
    savoir. `listings` montre les places d'une meme societe cote a cote, avec
    `is_us_listing` par ligne : le choix reste a l'appelant, et il le fait en
    voyant les options.

    Le groupement se fait sur (nom, secteur, industrie) — Yahoo ne donne aucun
    identifiant d'emetteur. C'est une HEURISTIQUE, nommee dans `grouping` :
    deux societes homonymes du meme secteur seraient fusionnees a tort.

    L'ISIN EST SERVI, ET IL NE VIENT PAS DE YAHOO (R106). Le refus
    d'hier ne portait pas sur l'ISIN mais sur sa source :
    `yfinance.Ticker.isin` n'interroge pas Yahoo mais `businessinsider.com`, et
    quand il ne trouve pas le ticker exact il prend la PREMIERE ligne des
    resultats : `ASML.AS` rend un ISIN ARGENTIN, `MC.PA` (LVMH) un ISIN
    CANADIEN, `AIXA.DE` et `RIO.L` rien du tout. Les deux faux passent la
    validation par cle de controle — ce sont de vrais ISIN, d'autres societes.
    Un identifiant faux qui passe son propre controle d'integrite ne se
    rattrape pas. Mais NOTRE referentiel hors ligne (FinanceDatabase,
    MIT, lu sans aucun paquet ajoute) a ete mesure sur ces memes cas le
    2026-12-27 et les rend TOUS justes : `ASML.AS` -> NL0010273215,
    `MC.PA` -> FR0000121014, `AIXA.DE` -> DE000A0WMPJ6, `RIO.L` ->
    GB0007188757. C'est donc une AUTRE source, verifiee sur les cas qui
    avaient disqualifie la premiere, et non un trou comble a la legere.

    L'ISIN servi est celui de la COTATION, pas de l'emetteur : `NVO`
    rend l'ISIN de l'ADR americain. Chaque absence porte toujours sa
    raison, et les QUATRE raisons ne se confondent pas —
    une classe d'actifs sans colonne ISIN en amont, un symbole que la
    source laisse vide, un symbole hors referentiel, et un referentiel
    illisible. « Je n'ai pas pu regarder » n'est pas « j'ai regarde et
    il n'y est pas ».

    LA PLACE DECLAREE A LA SEC (R30-1b) : chaque cotation porte
    `sec_exchange` (libelle SEC tel qu'ecrit : `NYSE`, `Nasdaq`, `OTC`, `CBOE`,
    `TXSE`) et `sec_exchange_unavailable_reason` (`not_a_us_listing`,
    `not_in_sec_ticker_table`, `exchange_not_reported`, `sec_table_unreachable`,
    `edgar_not_configured`). Lue dans `company_tickers_exchange.json`, un
    fichier de 522 Ko cache un jour. Mesure en R30-0 : 23 places Yahoo sur 23
    en accord avec la SEC, mais 4 lignes que la SEC ne porte pas (`AIXXF`,
    `AIIXY`, `KOKSF`, l'ETF `ASMG`) — elles existent et restent servies :
    l'absence dit « l'emetteur ne depose pas a la SEC », pas « la ligne
    n'existe pas ».

    Aucun prix non plus : `yf.Lookup` en sert cinq champs au passage, tous
    retires. Cette reponse est cachee 7 JOURS ; un prix de la semaine derniere
    sous un nom qui ne promet pas un prix est exactement le defaut que
    `/summary` a paye. Les cours se lisent dans `/ticker/{symbol}/quote`.

    Le champ `score` de Yahoo n'est pas relaye : mesure a 430 464 pour
    « Apple » et 36 168 000 pour « ASML », il n'est pas comparable d'une
    requete a l'autre. Un controle negatif (`zzzzzz-not-a-company`) rend 0
    resultat, sans erreur.
    """
    svc = _svc(request)
    if svc is None:
        return _unavailable("service_not_configured", query=q)
    data = await svc.search(q.strip(), max_results=limit, include_lookup=include_lookup)
    if data is None:
        return _unavailable("yahoo_search_unreachable", query=q)
    sec_block = await _attach_sec_exchange(request, data)
    isin_block = await _attach_isin(request, data)
    return {
        "source": "yahoo",
        "source_kind": yahoo_discovery.SOURCE_KIND,
        "disclaimer": _YAHOO_DISCLAIMER,
        "isin_policy": (
            "ISIN servi depuis NOTRE referentiel hors ligne "
            "(FinanceDatabase, MIT), jamais depuis `yfinance.Ticker.isin`, "
            "qui scrape businessinsider.com et rend l'ISIN d'une AUTRE "
            "societe hors US (mesure R30 : ASML.AS -> ISIN argentin, "
            "MC.PA -> ISIN canadien). Les memes cas, relus dans le "
            "referentiel le 2026-12-27, sont TOUS justes. C'est l'ISIN de "
            "la COTATION demandee et non celui de l'emetteur ; une absence "
            "porte toujours l'une des quatre raisons de `isin_source`."
        ),
        "isin_source": isin_block,
        "sec_exchange": sec_block,
        "data": data,
    }


async def _attach_isin(request: Request, data: dict[str, Any]) -> dict[str, Any]:
    """Pose l'ISIN sur chaque cotation, depuis NOTRE referentiel (R106).

    Deux tables, parce que l'ISIN vit a deux endroits et qu'aucune ne doit
    redoubler l'autre : `universe` porte les actions (74,54 % de couverture
    mesuree) et `instrument_reference` les six autres classes, dont les ETF
    (79,2 % des vivants). Les cinq classes restantes n'ont pas d'ISIN en
    amont, et leurs lignes portent la raison plutot qu'un trou.

    LA CONNEXION EST RENDUE AVANT TOUT TRAVAIL (D252). L'appel Yahoo a deja
    eu lieu quand cette aide est appelee, et `open_session` rend la main a la
    sortie du bloc — `Depends(get_db)` la tiendrait jusqu'a la reponse.

    Une base injoignable ne fait JAMAIS tomber la recherche : chaque ligne
    porte alors `offline_reference_unavailable`, et la reponse Yahoo reste
    servie. Meme regle qu'une table SEC illisible.
    """
    demandes = isin_annotation.symboles(data)
    if not demandes:
        return isin_annotation.annotate(data, {})
    index: dict[str, tuple[str | None, str | None]] = {}
    try:
        async with open_session() as session:
            actions = await session.execute(
                select(Universe.symbol, Universe.isin).where(
                    Universe.symbol.in_(demandes)
                )
            )
            for symbole, isin in actions.all():
                index[str(symbole).upper()] = (
                    isin or None,
                    None if isin else instrument_reference.ISIN_SYMBOLE_SANS_VALEUR,
                )
            autres = await session.execute(
                select(
                    InstrumentReference.symbol,
                    InstrumentReference.isin,
                    InstrumentReference.isin_unavailable_reason,
                ).where(InstrumentReference.symbol.in_(demandes))
            )
            for symbole, isin, raison in autres.all():
                cle = str(symbole).upper()
                # Une action deja trouvee dans `universe` gagne : c'est la
                # table de reference de sa classe, et ce referentiel-ci ne
                # porte pas les actions. La garde existe pour le symbole
                # homonyme d'une AUTRE classe.
                if cle not in index:
                    index[cle] = (isin or None, raison)
    except Exception as exc:  # base absente, injoignable, table pas encore creee
        logger.warning("Referentiel ISIN illisible : %s", exc)
        return isin_annotation.annotate(data, None)
    return isin_annotation.annotate(data, index)


async def _attach_sec_exchange(request: Request, data: dict[str, Any]) -> dict[str, Any]:
    """Pose la place SEC sur chaque cotation US des deux voies (R30-1b).

    Une table SEC illisible ne fait jamais tomber la recherche : chaque ligne
    US porte alors `sec_exchange: null` et la raison, la réponse Yahoo reste
    servie.
    """
    edgar = getattr(request.app.state, "edgar", None)
    if edgar is None or edgar.user_agent is None:
        return sec_exchange.annotate(data, None, "edgar_not_configured")
    try:
        table = await edgar.get_ticker_exchanges()
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning("company_tickers_exchange indisponible : %s", e)
        return sec_exchange.annotate(data, None, "sec_table_unreachable")
    return sec_exchange.annotate(data, table)


# --- Mouvements du jour ------------------------------------------------------


@router.get("/markets/movers")
async def movers(
    request: Request,
    screen: str = Query(
        "day_gainers",
        description="day_gainers | day_losers | most_actives | most_shorted_stocks",
    ),
    limit: int = Query(25, ge=1, le=100),
) -> dict[str, Any]:
    """Ecrans predefinis Yahoo : hausses, baisses, plus actifs, plus shortes.

    SERVIS AVEC LEUR FILTRE, et c'est la seule raison pour laquelle ils sont
    servis. Un ecran predefini est FILTRE, et le filtre n'est visible nulle
    part dans son nom : mesure, `day_gainers` impose `region=us`,
    capitalisation intraday >= 2 Md$, cours >= 5 $ et volume > 15 000. « Les
    plus fortes hausses du jour » est donc « les plus fortes hausses parmi les
    societes de plus de 2 Md$ cotees au-dessus de 5 $ ». Le champ
    `filters` porte ces criteres : un classement dont on connait le filtre est
    une mesure, un classement dont on l'ignore est une impression.

    `most_shorted_stocks` n'impose PAS de plancher de CAPITALISATION et
    abaisse celui du prix a 1 $ (contre 5 $ ailleurs) — d'ou une
    micro-capitalisation a +374,13 % en tete d'un ecran de 3 962 lignes le
    2026-09-18. C'est du bruit speculatif, et il est nomme
    (`no_market_cap_floor`) plutot qu'ecarte : ecarter l'ecran priverait de la
    seule vue transversale du short interest, que `/short-interest` ne sert que
    titre par titre.

    US SEULEMENT (`region: us` dans chacun des quatre). Cache 15 minutes :
    c'est le seul payload de ce chantier qui porte des prix de seance, donc son
    TTL se cale sur le marche et non sur la source.

    DATE (D130) : « du jour » est la derniere seance cotee — un lundi matin,
    le vendredi. Chaque ligne sert `quoted_at`, `market_state` brut et
    `session_date` au fuseau de la place ; l'ecran sert `sessions` (dates et
    nombre de lignes), `rows_without_session_date` et `read_at`.

    Les onze autres ecrans de Yahoo ne sont PAS exposes : leurs noms portent un
    JUGEMENT (`undervalued_growth_stocks`, `portfolio_anchors`), et ce depot ne
    sert pas de verdict, fut-il celui d'un tiers.
    """
    if screen not in yahoo_discovery.MOVER_SCREENS:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_screen",
                "detail": f"Ecran inconnu : {screen}",
                "valid_screens": list(yahoo_discovery.MOVER_SCREENS),
            },
        )
    svc = _svc(request)
    if svc is None:
        return _unavailable("service_not_configured", screen=screen)
    data = await svc.get_movers(screen, count=limit)
    if data is None:
        return _unavailable("yahoo_screen_unreachable", screen=screen)
    return {
        "source": "yahoo",
        "source_kind": yahoo_discovery.SOURCE_KIND,
        "universe": yahoo_discovery.UNIVERSE,
        "disclaimer": _YAHOO_DISCLAIMER,
        "data": data,
    }


# --- Rapports annuels europeens balises (ESEF) ------------------------------


@router.get("/markets/esef-filings/{lei}")
async def esef_filings_route(
    request: Request,
    lei: str,
    years: int | None = Query(None, ge=1, le=40),
) -> dict[str, Any]:
    """Les rapports annuels ESEF d'un emetteur europeen, et POURQUOI il en manque.

    Source : `filings.xbrl.org`, sans cle, et sa page « about » declare « At
    present, there are no restrictions on the ways that the data can be used ».
    Mesures : `docs/phase0/r91-esef-filings.md` ; Phase 0 de la source :
    `docs/phase0/filings-xbrl.md` (R80).

    LA SOURCE DECLARE ELLE-MEME NE PAS ETRE COMPLETE — « the repository is not
    complete. These countries include: Germany Ireland » — et c'est ce qui
    gouverne toute la forme de cette reponse. Une liste vide n'y veut PAS dire
    « cet emetteur n'a rien publie » : `window.empty_means_unknown` le dit, et
    `issuer_coverage` nomme laquelle des CINQ situations on regarde.

    - `indexed` : des depots existent ;
    - `country_not_collected` : le pays n'est pas collecte, et c'est une
      propriete DU DEPOT, pas de l'emetteur. Servir « aucun depot » pour une
      societe allemande serait exact et trompeur a la fois ;
    - `country_coverage_stopped` : le pays etait collecte et ne l'est plus,
      avec sa derniere annee (Pologne : 297 depots en 2022, 6 en 2024, 0 en
      2025) ;
    - `country_coverage_collapsing` : encore collecte, mais sous le dixieme de
      son propre pic (Ukraine 2 624 -> 5, Luxembourg 62 -> 3). Les ranger avec
      les pays sains serait aussi faux que les declarer arretes ;
    - `issuer_not_indexed` : le pays est collecte, l'emetteur non — LE SEUL CAS
      ou « on ne sait pas » est la bonne reponse.

    LA DERNIERE ANNEE N'EST JAMAIS JUGEE. Le delai median entre la cloture et
    l'indexation va de 119 a 137 jours : 2026 est a zero ou presque POUR TOUS
    LES PAYS — le Royaume-Uni y compte 167 depots contre 548 en 2025, sans que
    rien n'ait change. La lire comme un arret classerait les vingt-huit pays
    comme arretes.

    LE DOCUMENT N'EST JAMAIS SERVI. Le xBRL-JSON d'un rapport pese jusqu'a
    5,4 Mo (RIO 2025) : chaque ligne porte son lien et `document_served: false`.
    Un extrait d'un document de 5,4 Mo ressemble trait pour trait a un document
    complet — meme regle que le plafond MCP, qui refuse au lieu de tronquer.

    AUCUN MONTANT N'EST SERVI. R80 a mesure la PRESENCE des concepts XBRL,
    jamais leur exactitude, et aucun recoupement n'a ete fait : servir un
    chiffre d'affaires depuis cette source serait une conclusion posee avant la
    mesure.

    LA CLE EST LE LEI, PAS LE TICKER, et c'est une borne de structure nommee :
    `universe` n'a aucune colonne ISIN, donc un ticker ne s'y resout pas. La
    poser demanderait un `ALTER TABLE` sur une table peuplee, que ce depot ne
    sait pas migrer sans Alembic. La juridiction vient de GLEIF et JAMAIS du
    prefixe de l'ISIN : Rio Tinto plc depose en GB et porte `US7672041008`.

    Source muette -> 200, `source: "none"`, raison nommee. 422 sur un LEI mal
    forme : la requete est alors fautive, pas la ressource absente.
    """
    code = (lei or "").strip().upper()
    # La CLE, pas la forme : vingt caracteres alphanumeriques ne suffisent pas
    # — `XXXXXXXXXXXXXXXXXXXX` les a tous. Les deux derniers chiffres sont une
    # cle mod-97, et un chiffre interverti n'echoue que la.
    if not esef_filings.is_valid_lei(code):
        raise HTTPException(
            status_code=422,
            detail={
                "error": "malformed_lei",
                "detail": (
                    "Un LEI fait 20 caracteres alphanumeriques majuscules et "
                    "porte une cle mod-97 (ISO 17442)."
                ),
                "lei": lei,
            },
        )
    svc = getattr(request.app.state, "esef", None)
    if svc is None:
        return _unavailable("service_not_configured", lei=code)
    lu, raison = await svc.get(code)
    if lu is None:
        return _unavailable(raison or "source_unreachable", lei=code)
    return {
        "source": "filings.xbrl.org",
        "source_page": "https://filings.xbrl.org/docs/about",
        "data": esef_filings.serve(
            code, lu.get("jurisdiction"), lu.get("filings") or [], years=years
        ),
    }


@router.get("/markets/esef-coverage")
async def esef_coverage_route(country: str | None = Query(None, min_length=2, max_length=2)) -> dict[str, Any]:
    """La couverture pays de `filings.xbrl.org`, mesuree et datee.

    Sans `country`, les vingt-huit pays de l'index avec leur etat. Avec, un
    seul. C'est une MESURE DATEE et non une lecture en direct : relire les sept
    index couterait 14 Mo par appel, et `measured_on` le dit dans chaque bloc.

    Aucun appel sortant : ce bloc repond depuis la table mesuree.
    """
    if country:
        code = country.upper()
        return {"source": "filings.xbrl.org", "data": {code: esef_filings.country_coverage(code)}}
    codes = sorted(esef_filings.FILINGS_BY_COUNTRY) + list(esef_filings.NOT_COLLECTED)
    return {
        "source": "filings.xbrl.org",
        "data": {c: esef_filings.country_coverage(c) for c in codes},
    }


@router.get("/ticker/{symbol}/esef-filings")
async def esef_filings_by_ticker(
    request: Request,
    symbol: str,
    years: int | None = Query(None, ge=1, le=40),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Les rapports ESEF d'un TICKER : trois sauts, et chacun peut manquer.

    `ticker -> ISIN` (notre table `universe`) `-> LEI` (GLEIF) `-> depots`
    (filings.xbrl.org). Chaque saut rend sa propre raison d'echec dans
    `resolution`, parce que « rien trouve » ne veut pas dire la meme chose selon
    l'etage ou la chaine s'est rompue.

    LA COLONNE `isin` EXISTE, et ce lot a failli affirmer le contraire. Son
    protocole citait une note du depot — « `universe` n'a aucune colonne ou
    poser l'ISIN » — qui etait vraie quand elle a ete ecrite et fausse depuis le
    2026-11-01, ou un lot l'a ajoutee (`docs/phase0/universe-isin.md`). Une
    contrainte CITEE n'est pas une contrainte MESUREE.

    **Couverture de la colonne : 74,54 %** (mesuree par ce lot-la). Un quart
    des lignes n'a donc aucun ISIN en amont, et sort en
    `resolution.isin: null` avec `symbol_has_no_isin` — jamais une liste vide
    muette.

    Un ISIN qui designe PLUSIEURS fiches LEI (ADR, classes d'actions) ne rend
    AUCUN LEI : `isin_maps_to_several_leis`. Servir le premier venu donnerait
    les depots d'une entite pour une autre, et le payload serait bien forme.

    Pour le reste — les cinq etats de couverture, la derniere annee jamais
    jugee, le document lie et jamais servi, aucun montant — voir
    `markets_esef_filings`, dont cette route partage le bloc `data`.
    """
    symbol_u = (symbol or "").upper()
    svc = getattr(request.app.state, "esef", None)
    if svc is None:
        return _unavailable("service_not_configured", symbol=symbol_u)

    resolution: dict[str, Any] = {"symbol": symbol_u, "isin": None, "lei": None,
                                  "isin_source": "universe", "lei_source": "gleif"}
    if session is None:
        return _unavailable("database_unavailable", symbol=symbol_u, resolution=resolution)
    ligne = (
        await session.execute(select(Universe).where(Universe.symbol == symbol_u))
    ).scalar_one_or_none()
    if ligne is None:
        resolution["failed_at"] = "symbol"
        return _unavailable("symbol_not_in_universe", symbol=symbol_u, resolution=resolution)
    if not ligne.isin:
        resolution["failed_at"] = "isin"
        # 74,54 % de couverture : l'absence est frequente et NOMMEE.
        return _unavailable("symbol_has_no_isin", symbol=symbol_u, resolution=resolution)
    resolution["isin"] = ligne.isin

    lei, raison = await svc.lei_from_isin(ligne.isin)
    if lei is None:
        resolution["failed_at"] = "lei"
        return _unavailable(raison or "lei_unresolved", symbol=symbol_u, resolution=resolution)
    resolution["lei"] = lei

    lu, raison = await svc.get(lei)
    if lu is None:
        resolution["failed_at"] = "filings"
        return _unavailable(raison or "source_unreachable", symbol=symbol_u,
                            resolution=resolution)
    return {
        "source": "filings.xbrl.org",
        "source_page": "https://filings.xbrl.org/docs/about",
        "symbol": symbol_u,
        "resolution": resolution,
        "data": esef_filings.serve(
            lei, lu.get("jurisdiction"), lu.get("filings") or [], years=years
        ),
    }

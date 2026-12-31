"""Endpoints REST /api/v1/ticker/{symbol}/...

Chaque endpoint passe par `try_sources` qui consomme le plan de routing
défini dans `app.routing`. La source qui a effectivement répondu est
remontée dans la réponse.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import case, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils.symbol_guard import est_un_symbole_sur, pour_journal
from app.config_portfolio import MARKET_INDEX_RULE, index_display_name
from app.config_routing import ROUTING_POLICY
from app.db import database as db_module
from app.db.database import get_db, release_session
from app.db.models import DiscoveryMetrics, Universe
from app.exceptions import (
    CIKWithoutXBRLFactsError,
    DataIncompleteError,
    HistoryTruncatedError,
    OutOfCoverageError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.mcp_server import relay_get
from app.models.responses import ErrorResponse
from app.services import fraction_inputs
from app.models.universe import (
    LIST_COLUMNS,
    PEERS_MAX,
    SYMBOL_ORDER,
    UNIVERSE_SOURCE,
    WHITELIST_MIC_US,
    PeersResponse,
    read_snapshot,
)
from app.routing import (
    get_data_sources,
    is_sec_class_ticker,
    is_us_ticker,
    sec_cik_plan,
    try_sources,
    try_sources_chain,
)
from app.services import (
    also_viewed,
    analysts,
    atm_program,
    auditor,
    calendar_dates,
    comment_letters,
    dcf,
    earnings_documents,
    equity_models,
    eur_equivalent,
    event_study,
    filing_alerts,
    filings_search,
    foreign_reports,
    industry_reference,
    intraday_volatility,
    listing_metadata,
    news_name_search,
    normalize,
    off_exchange,
    peer_selection,
    proxy_contests,
    quality,
    reg_sho_daily,
    relative_value,
    sec_entity,
    shelf_registration,
    short_interest,
    split_previous_close,
    tear_sheet,
    technicals,
    valuation,
    xbrl_pit,
    xbrl_quarters,
    yahoo_discovery,
    yf_fundamentals,
)
from app.services.earnings_routes import calendar_route_sources, surprises_route_fetchers
from app.services.ohlcv_intervals import (
    TIMEFRAME_TO_INTERVAL,
    fx_closes_block,
    partial_candles,
    relative_window_start,
)
from app.services.risk import last_closed_session_date, parse_closes
from app.services.total_return import adjustment_rule_block, parse_dividends
from app.services.watchlist_filings import rows_from_index
from app.services.edgar import EDGARService
from app.services.finra import FinraService
from app.services.fmp import FMPService
from app.services.holders import get_holders as fetch_holders
from app.services.info_amounts import info_amounts, read_free_cash_flow
from app.services.ratio_currency import withhold_mixed_currency_ratios
from app.services.ratio_units import ratio_units
from app.services.yfinance_service import YFinanceService
from app.utils.ticker_classifier import is_us_ticker as is_us_listed

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ticker", tags=["ticker"])

# Message unique renvoyé au client quand toutes les sources d'une famille ont
# échoué. Volontairement sans détail : le diagnostic vit dans les logs.
SOURCES_UNAVAILABLE_DETAIL = (
    "Données temporairement indisponibles pour ce ticker "
    "(toutes les sources ont échoué)"
)


# Raisons de refus SERVIES par les familles de valorisation, et elles ne disent
# PAS « la SEC ne couvre pas ce titre ». Depuis que `/fundamentals/long` répond
# hors US par les états normalisés de Yahoo, cette phrase serait fausse : la
# donnée existe, c'est ce que ces blocs en exigent qui manque.
#
# - PROFONDEUR. Une bande de multiples, un percentile ou un DCF se calculent
#   sur dix exercices et plus ; la source hors SEC en sert 4 à 5 (mesuré sur
#   31 cotations locales le 2026-09-18). Quatre points ne font pas une
#   distribution — le dépôt refuse déjà un quartile sur quatre exercices côté
#   XBRL (`docs/relative-valuation.md`, cas WMT).
# - NOMBRE D'ACTIONS DATÉ. La capitalisation par exercice exige un nombre
#   d'actions daté de son dépôt (`filed`) pour être remis dans la base du
#   cours ; la source hors SEC ne date aucune publication.
_SEC_DEPTH_REASON = (
    "ces blocs exigent dix exercices au moins et un nombre d'actions daté de "
    "son dépôt. La source hors SEC en sert 4 à 5 et ne date aucune "
    "publication : quatre points ne font pas une distribution. "
    "`/fundamentals/long` et `/quality`, eux, répondent sur cette cotation."
)

# Le bloc sectoriel de `/relative-valuation` s'adosse à l'API SEC `frames`,
# qui ne connaît QUE `us-gaap` (mesuré : `ifrs-full/Assets` rend 404 en USD,
# EUR, GBP et JPY). Ce n'est pas un trou de couverture, c'est l'absence de la
# taxonomie dans l'index — et aucune source gratuite n'en fournit l'équivalent.
_SEC_FRAMES_REASON = (
    "les percentiles sectoriels viennent de l'API SEC `frames`, qui ne "
    "connaît que la taxonomie `us-gaap`, et les multiples exigent dix "
    "exercices que la source hors SEC ne sert pas."
)


def _require_us_coverage(symbol: str, what: str, reason: str | None = None) -> None:
    """Gate « couverture US uniquement ». Lève `OutOfCoverageError` (→ 404).

    Un seul code pour les cinq endpoints adossés à EDGAR/13F. Avant cette PR
    la même cause métier renvoyait 400 (filings, filings/search) ou 503
    (holders, insiders, fundamentals/long) selon l'endpoint.

    404 plutôt que 503 : la SEC ne couvre pas les émetteurs étrangers, donc la
    ressource n'existe pas et n'existera pas. Un 503 annonce une panne
    passagère et invite au retry — React Query en fait trois côté front, pour
    une réponse qui ne changera jamais.

    404 plutôt que 400 : la requête est parfaitement formée. C'est la
    ressource qui manque, pas la requête qui est fautive.

    Le corps porte `error: "out_of_coverage"`, distinct du `data_unavailable`
    de `/peers` et du 404 « ticker introuvable » : trois causes, trois
    étiquettes machine.

    `reason` surcharge la justification servie au client. Le défaut invoque la
    couverture SEC, ce qui est exact pour les sept endpoints EDGAR/13F. Ça ne
    l'est PAS pour FINRA : `BRKB` est bel et bien couvert par le dépôt Rule
    4560, et c'est notre propre gate — la regex `^[A-Z]{1,5}$` — qui l'écarte.
    Invoquer la SEC dans ce cas ferait dire à l'API quelque chose de faux. Le
    statut reste 404 (arbitrage assumé), seule la raison change.
    """
    if not is_us_ticker(symbol):
        default = (
            f"couverture SEC limitée aux émetteurs US. "
            f"{symbol.upper()} n'est pas un ticker US."
        )
        raise OutOfCoverageError(symbol.upper(), f"{what} — {reason or default}")


async def _require_sec_cik_coverage(
    symbol: str, what: str, family: str, edgar: Any
) -> list[str] | None:
    """Gate des familles qui ne lisent QUE le CIK : la table SEC décide (D19-1).

    Ticker US classique → `None`, le plan ordinaire. Classe à tiret (`BRK-B`)
    dont le symbole EXACT est dans `company_tickers.json` → le plan US de la
    famille. Toute autre forme, ou une classe à tiret absente de la table →
    404 `out_of_coverage`, comme avant : on n'appelle jamais la SEC sur un
    symbole deviné. Table illisible → 503, pas un « hors couverture » qu'on ne
    sait pas.
    """
    if is_us_ticker(symbol):
        return None
    if not is_sec_class_ticker(symbol):
        _require_us_coverage(symbol, what)
    try:
        await edgar.get_cik(symbol.upper())
    except TickerNotFoundError:
        raise OutOfCoverageError(
            symbol.upper(),
            f"{what} — {symbol.upper()} n'est pas dans la table "
            f"company_tickers de la SEC.",
        )
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning("table SEC illisible pour %s : %s", symbol, e)
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    return sec_cik_plan(family)


def _market_cap_provenance(
    source: str | None, as_of: str | None, reason: str | None
) -> dict[str, str | None]:
    return {
        "market_cap_source": source,
        "market_cap_as_of": as_of,
        "market_cap_as_of_unavailable_reason": reason,
    }


async def _resolve_market_cap(
    symbol: str, fmp: FMPService, yfsvc: YFinanceService
) -> tuple[float | None, dict[str, str | None]]:
    """Capitalisation, pour normaliser les ventes d'initiés, avec sa provenance.

    Sert uniquement de dénominateur : sans elle le critère de montant du signal
    insiders est simplement inopérant, jamais faussé. Ne lève donc jamais —
    l'endpoint insiders ne doit pas tomber parce qu'un profil manque.

    FMP d'abord : `/stable/profile` répond en prod et son cache est de 7 jours,
    donc le surcoût est nul après le premier appel. yfinance en repli.

    La date n'est servie que si la source la porte dans la même réponse : FMP
    n'en donne aucune, yfinance date le cours dont la capitalisation sort
    (`docs/phase0/inities-capitalisation.md`).
    """
    try:
        profile = await fmp.get_profile(symbol)
        entry = profile[0] if isinstance(profile, list) and profile else profile
        if isinstance(entry, dict):
            value = entry.get("marketCap") or entry.get("mktCap")
            if value:
                return float(value), _market_cap_provenance(
                    "fmp_profile", None, "source_gives_no_date"
                )
    except Exception as e:  # noqa: BLE001
        logger.info("market cap FMP %s indisponible : %s", symbol, e)

    try:
        info = await yfsvc.get_info(symbol)
        value = (info or {}).get("marketCap")
        if value:
            heure = info.get("regularMarketTime")
            as_of = (
                datetime.fromtimestamp(heure, timezone.utc).isoformat()
                if isinstance(heure, (int, float))
                else None
            )
            return float(value), _market_cap_provenance(
                "yfinance_info", as_of, None if as_of else "source_gives_no_date"
            )
    except Exception as e:  # noqa: BLE001
        logger.info("market cap yfinance %s indisponible : %s", symbol, e)
    return None, _market_cap_provenance(None, None, "market_cap_unavailable")


def get_services(request: Request) -> tuple[FMPService, EDGARService, YFinanceService]:
    """Récupère les services depuis app.state."""
    return (
        request.app.state.fmp,
        request.app.state.edgar,
        request.app.state.yfinance,
    )


async def _route(
    symbol: str,
    family: str,
    fmp_func: Callable[[str], Awaitable[Any]] | None,
    edgar_func: Callable[[str], Awaitable[Any]] | None,
    yf_func: Callable[[str], Awaitable[Any]] | None,
    extra_funcs: dict[str, Callable[[str], Awaitable[Any]] | None] | None = None,
    plan: list[str] | None = None,
) -> dict[str, Any]:
    """Coordonne l'appel multi-source et traduit en HTTPException.

    `plan` : celui que rend `_require_sec_cik_coverage`, `None` sinon.

    `extra_funcs` ouvre les trois sources historiques à une quatrième sans
    ajouter un paramètre nommé par fournisseur. `try_sources` accepte depuis
    toujours un dictionnaire de taille quelconque — c'est cette signature-ci
    qui figeait le plan à `fmp`/`edgar`/`yfinance`, et c'est pour ça que
    TwelveData a été déclaré sur les cours sans que personne ne l'appelle
    (`AUDIT_DATA.md` §1.4).
    """
    symbol = symbol.upper()
    fetch_funcs = {
        "fmp": fmp_func,
        "edgar": edgar_func,
        "yfinance": yf_func,
        **(extra_funcs or {}),
    }
    try:
        return await try_sources(symbol, family, fetch_funcs, plan=plan)
    except (HistoryTruncatedError, CIKWithoutXBRLFactsError):
        raise  # D134, D309 : nommées par leur handler, dans `main`
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol} introuvable")
    except SourceUnavailableError as e:
        # `e.reason` agrège les messages bruts des sources : noms de classes
        # d'exceptions, tips edgartools, fragments de traceback. Il part au log
        # serveur et s'arrête là. Le client reçoit un message stable.
        logger.warning(
            "Sources indisponibles sur %s/%s : %s", symbol, family, e.reason
        )
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    except OutOfCoverageError:
        # Gate de couverture levée par une source APRÈS le fetch (cf.
        # `EDGARService.get_fundamentals_long`). Elle a son propre handler
        # applicatif : la laisser passer, sinon elle finirait en 500.
        raise
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erreur inattendue sur %s/%s", symbol, family)
        raise HTTPException(500, "Erreur interne")


async def _route_chain(
    symbol: str,
    family: str,
    sources: list[tuple[str, Callable[[], Awaitable[Any]]]],
    empty: Any = None,
) -> dict[str, Any]:
    """Routeur multi-source à fallback. Ne lève jamais : data vide + 200 si KO.

    Conserve le format de réponse {source, data, symbol, family}.
    """
    name, data = await try_sources_chain(sources, symbol)
    if data is None:
        return {
            "source": "none",
            "data": [] if empty is None else empty,
            "symbol": symbol,
            "family": family,
        }
    return {"source": name, "data": data, "symbol": symbol, "family": family}


@router.get("/{symbol}/profile")
async def get_profile(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Fiche d'identité de l'entreprise.

    `sec_entity` est servi À CÔTÉ de `data`, jamais dedans : `data` a la forme
    de sa source (FMP ou `.info`), le bloc a celle de la SEC, et mélanger deux
    sources dans un objet ferait lire l'une pour l'autre. Il est `null` avec
    `sec_entity_unavailable_reason` hors couverture ou SEC muette — le profil,
    lui, reste servi. Décision : `docs/phase0/profil-sec.md` §5.

    `listing` (place, fuseau, première séance) est servi À CÔTÉ lui aussi, lu
    dans `.info` : FMP n'en sert que `ipoDate`, qui n'est pas une première
    séance. `docs/phase0/metadonnees-cotation.md` § R33-1.
    """
    fmp, edgar, yfsvc = services
    payload = await _route(
        symbol,
        "profile",
        fmp_func=lambda s: fmp.get_profile(s),
        edgar_func=None,
        yf_func=lambda s: yfsvc.get_info(s),
    )
    block, reason = await sec_entity.read_sec_entity(symbol.upper(), edgar)
    payload["sec_entity"] = block
    payload["sec_entity_unavailable_reason"] = reason
    listing, listing_reason = await listing_metadata.read_listing(symbol.upper(), payload, yfsvc)
    payload["listing"] = listing
    payload["listing_unavailable_reason"] = listing_reason
    return payload


async def _split_previous_close_check(
    yfsvc: YFinanceService, symbol: str, info: dict[str, Any], row: dict[str, Any]
) -> dict[str, Any]:
    """D143 : la veille de Yahoo restée à l'ancienne échelle après une division.

    Le plan des divisions est caché 6 h ; la série quotidienne n'est lue que
    dans les quatorze jours qui suivent une division. Une lecture en panne est
    nommée dans le bloc, la cotation reste servie.
    """
    try:
        events: Any = await yfsvc.get_split_events(symbol)
    except Exception as e:  # noqa: BLE001 — nommée dans le bloc, jamais muette
        logger.warning("quote %s : plan des divisions illisible (%s)", symbol, type(e).__name__)
        events = e
    daily: Any = None
    if split_previous_close.needs_daily(info, events):
        try:
            daily = await yfsvc.get_recent_daily_closes(symbol)
        except Exception as e:  # noqa: BLE001 — idem
            logger.warning("quote %s : clôtures quotidiennes illisibles (%s)", symbol, type(e).__name__)
            daily = e
    return split_previous_close.check(row, info, events, daily)


@router.get("/{symbol}/quote")
async def get_quote(
    symbol: str,
    request: Request,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Cotation temps réel. yfinance en tête, puis FMP, puis TwelveData.

    Format de réponse FMP préservé quelle que soit la source (normalisation).
    """
    symbol = symbol.upper()
    fmp, _, yfsvc = services
    twelvedata = getattr(request.app.state, "twelvedata", None)

    async def _fmp() -> Any:
        # L'enrichissement est ici, APRÈS le cache, et pas dans `FMPService` :
        # `_get` met en cache le payload FMP BRUT sous `fmp:quote:{SYMBOL}`.
        # Enrichir en amont changerait la forme de ce qui est stocké et
        # exigerait une version de clé ; enrichir en aval est une fonction pure
        # du payload caché, donc les entrées déjà chaudes sortent datées elles
        # aussi, sans invalidation et sans fenêtre de forme mixte.
        return normalize.fmp_quote_enrich(await fmp.get_quote(symbol))

    async def _yf() -> Any:
        # `get_quote_snapshot` (TTL `quote`, 60 s), PAS `get_info` (TTL
        # `profile`, 7 jours). Les deux servent le même `.info` ; sous la
        # seconde clé, ce fallback servait une cotation vieille d'une semaine.
        # Mesuré en prod le 20/08 : EOG à 142,61, la clôture du 14/08, pendant
        # qu'AAPL passait par FMP — le fallback n'est pas un cas théorique.
        info = await yfsvc.get_quote_snapshot(symbol)
        rows = normalize.yfinance_quote_to_fmp(info, symbol)
        if rows:
            rows[0]["previous_close_check"] = await _split_previous_close_check(
                yfsvc, symbol, info, rows[0]
            )
        return rows or None

    async def _td() -> Any:
        if twelvedata is None:
            return None
        q = await twelvedata.get_quote(symbol)
        return normalize.twelvedata_quote_to_fmp(q, symbol) or None

    builders = {"fmp": _fmp, "yfinance": _yf, "twelvedata": _td}
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY["quote"]
        if name in builders
    ]
    return await _route_chain(symbol, "quote", sources)


@router.get("/{symbol}/ohlcv")
async def get_ohlcv(
    symbol: str,
    request: Request,
    period: str = Query("max"),
    timeframe: str = Query(
        "1day",
        description=(
            "Bougie : 1day, 1hour, 4hour, 1week, 1month. `1week` et `1month` "
            "existent pour la PROFONDEUR : sous le plafond de transport MCP de "
            "204 800 octets, le quotidien ne passe que jusqu'à 3 ans, "
            "l'hebdomadaire jusqu'à 18 ans et le mensuel jusqu'au bout de ce "
            "que Yahoo publie (pire cas mesuré 151 708 octets, GE, 778 "
            "bougies). Deux réserves MESURÉES, et elles ne sont pas des "
            "détails : (1) la dernière bougie est la période EN COURS, servie "
            "comme une période pleine par la source — le bloc "
            "`partial_candles` la nomme sur `1day`, `1week` et `1month`, "
            "chacun avec SA règle : seau calendaire pour les deux longs, règle "
            "de SÉANCE pour le quotidien (la ligne est nommée en cours tant "
            "que sa date égale la date locale de sa place, lue sur le décalage "
            "de la ligne ; aucune heure de clôture n'est supposée, donc elle "
            "reste signalée en cours de la cloche à minuit local — excès "
            "prudent mesuré à 8 h/jour sur New York, et ZÉRO faux négatif sur "
            "48 instants). `1hour` et `4hour` portent eux aussi un bloc depuis "
            "le 2026-10-17, sous une TROISIÈME règle : la barre est nommée en "
            "cours tant que la fin de son seau — son début PLUS la durée du "
            "seau, 60 min en `1hour` et 240 min en `4hour` — n'est pas "
            "PROUVABLEMENT passée. Prouvablement, et non simplement passée : la "
            "comparaison porte sur le PLANCHER DE FRAÎCHEUR de la donnée "
            "servie, c'est-à-dire l'instant présent tronqué à la période de "
            "rotation de la clé de cache de la série (60 min), et non sur "
            "l'instant de lecture. Ce bloc ne peut pas prouver qu'une barre est "
            "finale plus finement que la grille par laquelle sa donnée lui "
            "parvient, et il préfère nommer en cours une barre déjà finale que "
            "l'inverse : sur une place dont le seau ferme entre deux rotations "
            "(New York ouvre à 09:30, ses seaux finissent à la demie), la barre "
            "reste signalée jusqu'à 30 min de plus. Le début et le décalage de "
            "la place sont lus sur la ligne servie et aucune heure de clôture "
            "n'est supposée, donc l'excès est BORNÉ par la durée du seau plus "
            "la période de rotation — au pire 90 min en `1hour` et 270 min en "
            "`4hour` sur New York, 60 min et 240 min sur une place ouvrant à "
            "l'heure pleine, contre 8 h/jour pour le quotidien. Le faux "
            "négatif, lui, est structurellement impossible : "
            "le pas intra-séance ne dépasse jamais la durée du seau (27 582 "
            "intervalles intra-journée mesurés, zéro dépassement), donc une "
            "séance ÉCOURTÉE produit un excès et jamais un silence. Mesuré : "
            "ZÉRO faux négatif sur 1 785 couples et trois places, pour un "
            "excès payé sur New York seule ; (2) sur 8 des 18 titres mesurés, "
            "dont AAPL, KO et XOM, le mensuel de Yahoo commence PLUS TARD que "
            "son propre quotidien, jusqu'à 8 400 jours plus tard. "
            "TROIS RÉSERVES PROPRES À L'INTRADAY, toutes mesurées. (a) LA "
            "PROFONDEUR EST LA PLUS COURTE DU CATALOGUE : 5 mois sous le "
            "plafond de transport MCP, pire cas 188 099 octets (AIXA.DE, "
            "91,8 % du plafond), et `6mo` est la première profondeur qui "
            "échoue (220 243 octets) — contre `1day` 3 ans, `1week` 18 ans et "
            "`1month` toute la profondeur publiée. Et `max` n'y est PAS le "
            "maximum : `max` rend 3 487 barres quand `730d` en rend 5 082, "
            "la garde de 730 jours de Yahoo portant sur la REQUÊTE et non sur "
            "ce qu'elle retourne. (b) LE VOLUME DE LA PREMIÈRE BARRE DE CHAQUE "
            "SÉANCE VAUT 0 HORS DES PLACES AMÉRICAINES : 93,2 % des séances "
            "sur AIXA.DE, 91,2 % sur BHP.AX, 82,0 % sur 6525.T, 62,5 % sur "
            "RIO.L, 0 % sur MPWR et AAPL — et la même barre change de volume "
            "selon la profondeur demandée. La ligne sort de la source "
            "INCHANGÉE : rien ne distingue ce zéro d'un vrai zéro, et le "
            "réécrire en null serait une seconde décision. (c) L'INTRADAY EST "
            "UN PRIX, LE `1day` SERVI EST UN RENDEMENT TOTAL RECONSTRUIT : "
            "`auto_adjust` est sans effet à l'intervalle horaire (6 538 barres "
            "de RIO.L dont 6 portent un dividende, 0 clôture différente), donc "
            "l'écart médian entre la barre horaire et la séance du même jour "
            "monte à 4,22 % sur BHP.AX et jusqu'à 8,93 %. Ce ne sont pas deux "
            "granularités d'une même grandeur. La dernière barre d'une séance "
            "est en outre TRONQUÉE sans que la ligne le dise (New York : "
            "dernière barre à 15:30 pour une cloche à 16:00). Mesures : "
            "docs/phase0/ohlcv-weekly-monthly.md, "
            "docs/phase0/ohlcv-bougie-quotidienne.md et "
            "docs/phase0/ohlcv-intraday-hourly.md."
        ),
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Historique de prix OHLCV.

    timeframe :
    - `1day` (défaut) : bougies daily, FMP + fallback yfinance.
    - `1hour` / `4hour` : bougies intraday, **yfinance EN TÊTE puis FMP**, par
      `_route_chain`. Ce texte disait « FMP uniquement, pas de fallback
      yfinance » : c'était vrai jusqu'au 2026-10-17 et c'est devenu faux le
      jour où la jambe yfinance a été câblée. FMP est muet sur les deux
      granularités intraday — vérifié sur les routes servies, `source: "none"`
      et `data: []` sur MPWR `1hour` et AAPL `4hour` — mais il reste en second
      parce qu'il est le seul 4 h **coté** du dépôt. Le vocabulaire diffère
      entre les deux jambes : yfinance veut `1h`/`4h`, FMP veut
      `1hour`/`4hour`, et `240m` est MUET chez la source (0 ligne, aucune
      levée) donc aucun chemin ne doit l'atteindre. Contrat d'erreur
      INCHANGÉ : 200 + `data: []` + `source: "none"` quand les deux jambes
      tombent.
    - `1week` / `1month` : bougies hebdomadaires et mensuelles, yfinance seul.
      Aucun repli : FMP ne sert plus cette famille (`AUDIT_DATA.md` §1.4) et son
      `historical-chart` n'a pas de granularité au-delà de la journée.

    Ces deux-là portent DEUX blocs que `1day` n'a pas, et ils ne sont pas
    décoratifs : `partial_candles` nomme les bougies incomplètes aux deux
    bords, `adjustment_rule` dit comment la série « dividendes réinvestis » a
    été bâtie. Décision : `docs/ohlcv-weekly-monthly.md`.

    Sur le chemin intraday, `source` ne nomme **que la source qui a réellement
    rendu de la donnée**, et `"none"` sinon. Il était posé avant le `try` et
    survivait à tous les `except` : mesuré en prod le 20/08, les trois appels
    `/ohlcv?timeframe=1hour` sur AAPL, EOG et un ticker inexistant rendaient
    `{"source":"fmp","data":[]}` pendant que `/health?deep=true` rendait
    `fmp {"ok": false}`. La garde a changé de MÉCANISME avec la chaîne :
    `try_sources_chain` tient `result is not None` pour un succès, donc chaque
    jambe lève `DataIncompleteError` sur une liste vide — sinon le même défaut
    reviendrait par une autre porte.

    **AUCUN bump de version de forme n'est dû par ce lot, et l'absence est
    écrite pour que personne ne la « répare ».** Vérifié par `inspect.getsource`
    plutôt que par grep de fichier : ni `_route`, ni `_route_chain`, ni
    `get_ohlcv` ne portent `cache.get`, `cache.set`, `build_key` ou
    `SHAPE_VERSION`, et il n'existe aucune `*_SHAPE_VERSION` pour la famille
    `ohlcv`. Ce qui est caché est la SÉRIE, dans le namespace du service, et son
    invalidation est STRUCTURELLE : le seau entre dans la clé, donc la clé
    change d'elle-même.
    """
    # D251 (F46) — 400 et non 422 : le refus de `timeframe` juste en dessous
    # rend 400, et deux tests l'épinglent. Deux codes pour la même classe
    # d'erreur dans une seule fonction se lisent comme un bug.
    period = _periode_ou_refus(period, _PERIODES_OHLCV, "period", 400)

    if timeframe not in ("1day", "1hour", "4hour", "1week", "1month"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Invalid timeframe: {timeframe}. "
                "Use 1day, 1hour, 4hour, 1week, or 1month."
            ),
        )

    fmp, _, yfsvc = services
    symbol_u = symbol.upper()

    if timeframe in ("1week", "1month"):
        # Branche AJOUTÉE, yfinance seul. Elle ne passe pas par `_route` : le
        # plan de routing de la famille `ohlcv` déclare trois sources, et
        # laisser la chaîne tenter FMP sur une granularité qu'il ne sert pas
        # rendrait un `source` menteur — le défaut même que
        # `tests/test_source_never_lies.py` verrouille.
        interval = TIMEFRAME_TO_INTERVAL[timeframe]
        try:
            data = await yfsvc.get_history(symbol_u, period=period, interval=interval)
        except HistoryTruncatedError:
            raise  # D134 : nommée par son handler, dans `main`
        except TickerNotFoundError:
            raise HTTPException(404, f"Ticker {symbol_u} introuvable")
        except (SourceUnavailableError, RateLimitError) as e:
            logger.warning(
                "yfinance %s indisponible pour %s : %s", interval, symbol_u, e
            )
            raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
        return {
            "source": "yfinance",
            "data": data,
            "symbol": symbol_u,
            "family": "ohlcv",
            "partial_candles": partial_candles(
                data,
                interval,
                window_start=relative_window_start(period),
            ),
            # Cette branche est yfinance-SEUL, sans repli : la source est donc
            # connue sans la lire, et c'est celle dont la règle est mesurée.
            "adjustment_rule": adjustment_rule_block(interval, "yfinance"),
            **fx_closes_block(symbol_u, interval, "yfinance"),
        }

    if timeframe == "1day":
        twelvedata = getattr(request.app.state, "twelvedata", None)

        async def _td_series(s: str) -> Any:
            """Troisième source de prix, et la PREMIÈRE vraie redondance.

            Elle ne lève pas (le client rend `None` + warning) : un `None` ne
            ferait pas avancer `try_sources`, qui n'avance que sur une
            exception. On traduit donc l'absence en `DataIncompleteError`,
            l'espèce que la chaîne comprend et qui dit la vérité — la source a
            répondu, sans donnée.
            """
            if twelvedata is None:
                raise SourceUnavailableError("twelvedata", "source non câblée")
            payload = await twelvedata.get_time_series(s, interval="1day")
            records = normalize.twelvedata_time_series_to_ohlcv(payload)
            if not records:
                raise DataIncompleteError()
            return records

        reponse = await _route(
            symbol,
            "ohlcv",
            fmp_func=lambda s: fmp.get_historical_prices(s),
            edgar_func=None,
            yf_func=lambda s: yfsvc.get_history(s, period=period),
            extra_funcs={"twelvedata": _td_series},
        )
        # La bougie du jour est servie comme une période PLEINE par la source, et
        # ce timeframe est le DÉFAUT de la route : c'est donc ici que l'absence
        # de bloc coûtait le plus. Mesuré le 2026-10-14, amplitude intra-séance
        # de la barre du jour : 1,80 % (KEX) à 5,83 % (ARDX) de sa clôture.
        # Le seau calendaire ne sait pas répondre sur un seau d'un jour — la
        # règle de SÉANCE le fait, sans table d'heures de clôture
        # (`DAILY_SESSION_RULE`). Pas de `window_start` : une bougie quotidienne
        # est une séance, la fenêtre la garde ou non mais ne la coupe jamais.
        return {
            **reponse,
            "partial_candles": partial_candles(
                reponse.get("data") or [], "1d", window_start=None
            ),
            # Ce timeframe est le DÉFAUT de la route, et c'est ici que
            # l'absence du bloc coûtait le plus : le front ne demande jamais
            # autre chose (`useTickerOHLCV` n'envoie aucun `timeframe`), donc
            # 100 % de ce qu'il affiche sort de cette branche. Le bloc y est
            # JUSTE depuis toujours — il manquait, il ne mentait pas.
            # LA SOURCE EST LE SECOND AXE, et elle est passée. Cette branche a
            # TROIS jambes, et elles ne servent pas la même grandeur :
            # TwelveData sert les splits sans les dividendes (mesuré), et
            # l'ajustement de FMP n'a jamais été mesuré. Affirmer la règle de
            # yfinance parce que le timeframe vaut `1day` serait un mensonge
            # sur le chemin dégradé.
            "adjustment_rule": adjustment_rule_block("1d", reponse.get("source")),
            # D106 : sur une paire de change, `Close` n'est pas une clôture.
            **fx_closes_block(symbol_u, "1d", reponse.get("source")),
        }

    # --- `1hour` / `4hour` : chaîne ORDONNÉE yfinance puis FMP ----------------
    #
    # Par `_route_chain`, et pas par une branche écrite à la main : il rend
    # exactement `{"source":"none","data":[],"symbol","family"}` à l'échec
    # total, c'est-à-dire le contrat servi aujourd'hui, INCHANGÉ — un 404/503
    # de `_route` l'aurait cassé.
    #
    # **Chaque jambe lève `DataIncompleteError` sur une liste VIDE**, sur le
    # modèle de `_td_series` ci-dessus. `try_sources_chain` tient
    # `result is not None` pour un succès : sans ces deux gardes, une liste vide
    # serait servie sous un nom de source — le défaut exact que
    # `tests/test_source_never_lies.py` verrouille, et dont `/ohlcv` intraday
    # était l'un des deux cas d'origine.
    #
    # **AUCUNE entrée n'est ajoutée à `ROUTING_POLICY`** (`app/config_routing.py`),
    # et c'est délibéré : `_route_chain` prend une liste explicite, donc
    # déclarer une famille intraday que `try_sources_chain` ne lirait pas
    # reproduirait le défaut d'`AUDIT_DATA.md` §4.6 — « une politique que la
    # route ne suit pas ». L'ordre servi est en revanche celui que la famille
    # `ohlcv` déclare déjà (`_US_ROUTING["ohlcv"] = ["yfinance","fmp",...]`).
    #
    # FMP reste en SECOND et n'est pas retiré : c'est le seul 4 h **coté** du
    # dépôt, et il ne coûte rien tant que yfinance répond. Il reçoit le
    # vocabulaire de la ROUTE (`1hour`/`4hour`), jamais celui de yfinance —
    # `get_historical_chart` refuse tout le reste.
    interval = TIMEFRAME_TO_INTERVAL[timeframe]

    async def _yf_intraday(_: str) -> Any:
        rows = await yfsvc.get_history(symbol_u, period=period, interval=interval)
        if not rows:
            raise DataIncompleteError()
        return rows

    async def _fmp_intraday(_: str) -> Any:
        candles = await fmp.get_historical_chart(symbol_u, timeframe)
        if not candles:
            raise DataIncompleteError()
        return candles

    reponse = await _route_chain(
        symbol_u,
        "ohlcv",
        [
            ("yfinance", lambda: _yf_intraday(symbol_u)),
            ("fmp", lambda: _fmp_intraday(symbol_u)),
        ],
    )
    # La barre en cours est servie comme un seau plein par la source, ici aussi.
    # Pas de `window_start` : la grille intraday est ancrée sur l'ouverture de
    # séance et la fenêtre demandée est une date, donc elle ne coupe jamais un
    # seau — le bloc le DIT au lieu de laisser `first` nul sans raison.
    return {
        **reponse,
        "partial_candles": partial_candles(
            reponse.get("data") or [], interval, window_start=None
        ),
        # La granularité où servir le bloc hebdomadaire TEL QUEL aurait
        # remplacé une absence par un MENSONGE : il affirme l'`Adj Close` de la
        # source et son exception sous-unité, quand la série horaire ne porte
        # aucun ajustement de DIVIDENDE, pour aucune devise — elle porte en
        # revanche celui des SPLITS, mesuré. `adjustment_rule_block` le dérive
        # de `REBUILT_INTERVALS` et sert `dividend_unadjusted_close`.
        "adjustment_rule": adjustment_rule_block(interval, reponse.get("source")),
    }


# ---------------------------------------------------------------------------
# D251 — LISTES FERMÉES POUR `period`, ET LA COLLISION EST MESURÉE
#
# F15 de l'audit du 2026-12-19. `period` était un `str` libre, et la clé de
# cache le recevait comme une PART : `Cache.build_key` met les parts en
# majuscules. Mesuré le 2026-12-25 :
#
#     period=annual  ->  fmp:INCOME_ANNUAL_10:RIO
#     period=Annual  ->  fmp:INCOME_ANNUAL_10:RIO     <- LA MÊME
#     period=aNnUaL  ->  fmp:INCOME_ANNUAL_10:RIO
#
# Or le service yfinance écrit `ticker.financials if period == "annual" else
# ticker.quarterly_financials` : `Annual` fait servir du **TRIMESTRIEL**, qui
# s'écrit dans la clé ANNUELLE, cachée sept jours sous `fundamentals`. Un seul
# appel suffit, et il n'exige aucun privilège.
#
# **Deux défauts en un, et ils se renforcent** : la casse libre fait entrer la
# mauvaise donnée, et l'absence de liste fermée fait entrer des valeurs qui ne
# veulent rien dire. La liste ferme les deux — et elle ne fait qu'ÉCRIRE le
# contrat que la description MCP annonçait déjà : « `period` : `annual`
# (défaut) ou `quarter` ».
#
# **Refuser, et pas normaliser en silence.** Accepter `Annual` en le ramenant à
# `annual` servirait de l'annuel à quelqu'un qui a peut-être demandé autre
# chose ; refuser nomme l'erreur à l'appelant.
#
# **LE STATUT N'EST PAS LE MÊME SUR LES DEUX ROUTES, ET C'EST MESURÉ, PAS UN
# OUBLI.** La doctrine macro impose 422 pour une énumération inconnue en query
# (« `groups` inconnu → 422 avant tout appel »), et `/fundamentals` la suit.
# Mais `/ohlcv` refuse DÉJÀ un `timeframe` hors liste, en **400**, et deux
# tests épinglent ce statut (`test_ohlcv_intervals.py:689`,
# `test_ohlcv_intraday_hourly.py:1353`). Servir 422 pour `period` à côté d'un
# 400 pour `timeframe` DANS LA MÊME FONCTION serait exactement le défaut que
# `CLAUDE.md` nomme sur la saisie de transaction : « même classe d'erreur, deux
# codes selon le champ touché ». Chaque route reste donc cohérente avec
# elle-même ; aligner les deux est un changement de contrat qui mérite son
# propre lot, pas un passager clandestin dans celui-ci.
_PERIODES_FONDAMENTAUX = ("annual", "quarter")

# yfinance n'accepte que ces périodes ; au-delà c'est elle qui refuse, et la
# clé de cache `history_{period}_{interval}` accueillerait une entrée par
# valeur inventée (F46). Le front n'en emploie qu'une, `3mo`, et elle est là.
_PERIODES_OHLCV = (
    "1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max",
)


def _periode_ou_refus(
    valeur: str, permises: tuple[str, ...], champ: str, statut: int
) -> str:
    """Refuse une période hors liste AVANT tout appel et toute clé de cache."""
    if valeur not in permises:
        raise HTTPException(
            status_code=statut,
            detail={
                "error": "unknown_period",
                "field": champ,
                # Ce qu'on renvoie à l'appelant est BORNÉ et nettoyé : la
                # valeur vient de lui, et une réponse d'API n'est pas un
                # endroit où recopier une entrée telle quelle. D248 fait le
                # même geste pour les JOURNAUX (`symbol_guard.pour_journal`) ;
                # les deux seront unifiés une fois les deux lots fusionnés —
                # un lot ne dépend pas d'une branche non fusionnée.
                "received": "".join(
                    c if c.isprintable() else "?" for c in str(valeur)[:32]
                ),
                "allowed": list(permises),
            },
        )
    return valeur


@router.get("/{symbol}/fundamentals")
async def get_fundamentals(
    symbol: str,
    period: str = Query("annual"),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Composite {income, balance_sheet, cashflow} depuis une seule source."""
    # D251 — doctrine macro : 422 pour une énumération inconnue en query.
    period = _periode_ou_refus(period, _PERIODES_FONDAMENTAUX, "period", 422)
    fmp, _, yfsvc = services

    async def _fmp_composite(s: str) -> dict[str, Any]:
        income, balance, cashflow = await asyncio.gather(
            fmp.get_income_statement(s, period=period),
            fmp.get_balance_sheet(s, period=period),
            fmp.get_cash_flow(s, period=period),
            return_exceptions=False,
        )
        return {"income": income, "balance_sheet": balance, "cashflow": cashflow}

    async def _yf_composite(s: str) -> dict[str, Any]:
        income, balance, cashflow = await asyncio.gather(
            yfsvc.get_financials(s, period=period),
            yfsvc.get_balance_sheet(s, period=period),
            yfsvc.get_cashflow(s, period=period),
            return_exceptions=False,
        )
        return {"income": income, "balance_sheet": balance, "cashflow": cashflow}

    payload = await _route(
        symbol,
        "fundamentals",
        fmp_func=_fmp_composite,
        edgar_func=None,
        yf_func=_yf_composite,
    )
    # D236-3 : Yahoo rend vides le chiffre d'affaires, l'EBITDA, les BPA et les
    # moyennes d'actions sur tous les titres relus le 2026-12-20. Les états
    # restent servis tels quels ; le bloc NOMME ce qui manque, rien n'est mis à
    # la place. Les libellés de FMP sont autres : pas jugés.
    data = payload.get("data")
    if payload.get("source") == "yfinance" and isinstance(data, dict):
        payload["absent_lines"] = {
            "income": yf_fundamentals.absent_income_lines(data.get("income")),
            "reason": "not_in_source_response",
            "note": yf_fundamentals.ABSENT_LINES_NOTE,
        }
        payload["absent_lines_unavailable_reason"] = None
    else:
        payload["absent_lines"] = None
        payload["absent_lines_unavailable_reason"] = "source_is_not_yahoo"
    return payload


@router.get("/{symbol}/fundamentals/long")
async def get_fundamentals_long(
    symbol: str,
    request: Request,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Séries annuelles de fondamentaux, 37 concepts, dans la devise de publication.

    **Deux univers, deux profondeurs, et la réponse dit laquelle.** Un ticker
    US passe par les companyfacts XBRL de la SEC : ~20 exercices, taxonomie
    `us-gaap` ou `ifrs-full`, chaque point daté de son dépôt et de son
    formulaire. Une cotation hors US (`ASML.AS`, `7203.T`, `RIO.L`…) n'a aucun
    dépôt SEC et passe par les états normalisés de Yahoo : **4 à 5 exercices**,
    `taxonomy: "yfinance-normalised"`, `filed` et `form` à `null`.

    `source` nomme laquelle a répondu, `coverage.depth` dit la profondeur, et
    `currency_basis` dit comment la devise de cotation se rapporte à la devise
    de publication. **Aucune conversion, jamais** : voir
    `app/services/yf_fundamentals.py` pour la mesure et les pièges (le signe
    des sorties de trésorerie, le zéro ambigu des rachats).

    `eur_equivalent` est servi À CÔTÉ de `data` (R8-1, arbitrage `#266`) : un
    taux daté, euro pour une unité de `data.currency`, indicatif. Il ne
    remplace aucun montant ; `null` avec `eur_equivalent_unavailable_reason`
    (`amount_in_eur`, `amount_currency_unknown`, `fx_unavailable`) sinon, et
    les comptes restent servis. Décision : `docs/phase0/equivalent-euro.md` §6.4.
    """
    fmp, edgar, yfsvc = services
    payload = await _route(
        symbol,
        "fundamentals_long",
        fmp_func=lambda s: fmp.get_income_statement(s, limit=20),
        edgar_func=lambda s: edgar.get_fundamentals_long(s),
        yf_func=(
            (lambda s: yfsvc.get_fundamentals_long(s)) if yfsvc is not None else None
        ),
    )
    data = payload.get("data")
    # Le repli FMP sert une liste sans devise de payload : pas de taux deviné.
    amount_currency = data.get("currency") if isinstance(data, dict) else None
    block, reason = await eur_equivalent.read_eur_equivalent(
        amount_currency,
        getattr(request.app.state, "fx", None),
        getattr(request.app.state, "ecb", None),
    )
    payload["eur_equivalent"] = block
    payload["eur_equivalent_unavailable_reason"] = reason
    return payload


@router.get("/{symbol}/quality")
async def get_quality_scores(
    symbol: str,
    years: int | None = Query(
        None, ge=1, le=40,
        description="Nombre d'exercices servis, les plus récents (défaut : tous).",
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Scores de qualité fondamentale par exercice, depuis les séries XBRL.

    DuPont 3/5, ROIC, Piotroski, Altman Z et Z″, Beneish, accruals de Sloan.
    Scores de la littérature, jamais des verdicts. Formules et choix :
    `docs/quality-scores.md`.

    **Même couverture que `/fundamentals/long`, dont il lit le payload.** Un
    ticker US est servi depuis la SEC sur ~20 exercices, les neuf familles de
    scores comprises. Une cotation hors US est servie depuis les états
    normalisés de Yahoo sur 4 à 5 exercices, et **huit familles sur neuf** :
    seul l'Altman Z d'ORIGINE sort `null`, avec la raison
    `altman_z_requires_a_sec_sic_code` — sa population d'estimation de 1968 est
    définie par un code SIC, qui est une classification de la SEC.

    `shelf_registration` est servi À CÔTÉ de `data`, comme `sec_entity` sur
    `/profile` : les étagères d'émission en vigueur, lues sur l'index des
    dépôts (`docs/phase0/dilution.md` §5.4). `null` avec
    `shelf_registration_unavailable_reason` hors couverture ou index muet —
    les scores, eux, restent servis.

    `auditor` est servi à côté, de la même façon (R12-1) : le ou les
    auditeurs (`name`, `firm_id` PCAOB, `location`) et l'attestation du
    contrôle interne, lus dans les faits `dei` du dernier rapport annuel tels
    que déposés — un fait non déposé sort `null` avec sa raison, jamais
    `false` (`docs/phase0/auditeur.md`). `null` avec
    `auditor_unavailable_reason` hors couverture, sans rapport annuel ou
    XBRL illisible.

    `atm_program` est servi à côté (R13-1b) : les mentions d'un programme de
    vente au fil du marché au plein texte borné de la SEC, sur DEUX lignes
    jamais additionnées (`#502`) — les suppléments `424B5` qui la portent,
    puis les enregistrements qui la portent. Une mention, jamais une émission
    ni un nombre d'actions. `count` est `null` avec sa raison si une requête
    n'est pas complète (`docs/phase0/dilution-atm.md` §7-§8).
    """
    _, edgar, yfsvc = services
    payload = await _route(
        symbol,
        "quality",
        fmp_func=None,
        edgar_func=lambda s: quality.get_quality(s, edgar, yfsvc, years),
        # Dégradation gracieuse : sans service yfinance câblé, la source n'est
        # pas branchée du tout plutôt que branchée et fautive.
        yf_func=(
            (lambda s: quality.get_quality_without_sec(s, yfsvc, years))
            if yfsvc is not None
            else None
        ),
    )
    (shelf, shelf_reason), (audit, audit_reason), (atm, atm_reason) = await asyncio.gather(
        shelf_registration.read_shelf_registration(symbol.upper(), edgar),
        auditor.read_auditor(symbol.upper(), edgar),
        atm_program.read_atm_program(symbol.upper(), edgar),
    )
    payload["shelf_registration"] = shelf
    payload["shelf_registration_unavailable_reason"] = shelf_reason
    payload["auditor"] = audit
    payload["auditor_unavailable_reason"] = audit_reason
    payload["atm_program"] = atm
    payload["atm_program_unavailable_reason"] = atm_reason
    return payload


@router.get("/{symbol}/ratios")
async def get_ratios(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Ratios financiers."""
    fmp, edgar, yfsvc = services

    async def _yf_ratios(s: str) -> dict[str, Any]:
        # Cotation et non profil : la moitié de ces ratios se calcule à partir
        # du prix (`trailingPE`, `priceToBook`, `priceToSalesTrailing12Months`,
        # `dividendYield`). Sous le TTL `profile` ils vieillissaient avec lui —
        # un PER d'il y a une semaine sur un titre qui a bougé de 10 % est faux,
        # pas approximatif. Les ratios purement comptables du même blob ne
        # perdent rien à être relus plus souvent.
        info = await yfsvc.get_quote_snapshot(s)
        keys = [
            "trailingPE",
            "forwardPE",
            "priceToBook",
            "priceToSalesTrailing12Months",
            "pegRatio",
            "enterpriseToRevenue",
            "enterpriseToEbitda",
            "profitMargins",
            "operatingMargins",
            "grossMargins",
            "returnOnAssets",
            "returnOnEquity",
            "debtToEquity",
            "currentRatio",
            "quickRatio",
            "dividendYield",
            "payoutRatio",
            "beta",
        ]
        # D13 : sur une cotation dont la devise diffère de celle des comptes,
        # Yahoo mêle les deux (NVO : EV/EBITDA 1,496 pour 7,248 à Copenhague).
        out = withhold_mixed_currency_ratios(info, {k: info.get(k) for k in keys if k in info})
        # R9-1 : les montants d'où ces ratios dérivent, dans la devise des
        # comptes ; l'EV seulement là où une seule devise le compose.
        out["amounts"] = info_amounts(info)
        # D229 : le flux libre vient des comptes déposés, pas de `.info`.
        out["amounts"] |= await read_free_cash_flow(
            s.upper(), info.get("financialCurrency"), edgar
        )
        # D264 : l'UNITÉ de chaque ratio servi. Un même dictionnaire porte des
        # fractions (`profitMargins` 0.28654), des pourcentages
        # (`debtToEquity` 107.449, `dividendYield` 2.25) et des nombres sans
        # unité, et le suffixe ne dit rien — `payoutRatio` est une fraction,
        # `dividendYield` n'en est pas une. Mesuré, jamais déduit du nom ; rien
        # n'est converti. Servi SEULEMENT ici, sur la voie yfinance : les
        # unités de FMP n'ont jamais été mesurées, `/stable/ratios` étant muet
        # depuis le 2026-09-14.
        out["units"] = ratio_units(out)
        return out

    return await _route(
        symbol,
        "ratios",
        fmp_func=lambda s: fmp.get_ratios(s),
        edgar_func=None,
        yf_func=_yf_ratios,
    )


@router.get("/{symbol}/analyst-estimates")
async def get_analyst_estimates(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> Any:
    """Estimations d'analystes : PRÉVISIONS DE CHIFFRES, forme FMP, FMP puis yfinance.

    `revenueLow/Avg/High`, `epsLow/Avg/High`, `numAnalystsRevenue`,
    `numAnalystsEps` par exercice, `date` = fin d'exercice.

    **Deux profondeurs, un contrat.** FMP sert jusqu'à 10 exercices avec
    EBITDA, EBIT, résultat net et SG&A prévisionnels. yfinance sert DEUX
    exercices (`0y`, `+1y`) et met ces quatre familles à `null` — absence de
    concept, pas de donnée. Le chemin yfinance ajoute sept clés
    (`normalize.YF_ESTIMATE_EXTRA_KEYS`), dont `earningsCurrency` et
    `revenueCurrency`, la devise du CONSENSUS (`reportedCurrency` = celle du
    BPA) : RIO.L cote en pence et prévoit en dollars, VALE3.SA a des comptes
    en BRL et un consensus en USD. `null` quand Yahoo se tait.

    **Ce repli n'est pas celui qui a été retiré.** L'ancien servait
    `.recommendations`, un COMPTAGE D'AVIS, sous cette famille ; il vit
    désormais dans `/recommendations`. Celui-ci sert `earnings_estimate` et
    `revenue_estimate`, la même donnée que FMP, traduite
    (`normalize.yfinance_estimates_to_fmp`).

    Aucune source ne couvre le titre -> **404 `data_unavailable`**, même
    étiquette machine que `/peers`. Au moins une source en PANNE et aucune
    réponse -> **503** : une coupure passagère n'est pas annoncée comme une
    absence définitive. Les deux causes ne sont jamais agrégées — c'est pour
    ça que cette route n'utilise ni `_route` ni `_route_chain`.
    """
    symbol_u = symbol.upper()
    fmp, _, yfsvc = services
    plan = get_data_sources(symbol_u).get("analyst_estimates", [])

    async def _fmp() -> Any:
        return await fmp.get_analyst_estimates(symbol_u)

    async def _yf() -> Any:
        # Lu sur le module à l'appel : les tests figent la date des fixtures.
        today = analysts.today_utc()
        payload = await yfsvc.get_analyst_estimates(symbol_u)
        rows = normalize.yfinance_estimates_to_fmp(payload, symbol_u, today)
        if not rows and (payload or {}).get("info"):
            # La source sert des estimations, mais on refuse de les dater :
            # c'est une donnée écartée, et ça doit se lire dans les logs.
            _, reason = normalize.yfinance_estimates_anchor(payload, today)
            logger.warning(
                "analyst-estimates %s : yfinance écarté (%s)", symbol_u, reason
            )
        return rows or None

    fetchers = {"fmp": _fmp, "yfinance": _yf}
    failed: list[str] = []
    for name in plan:
        fetch = fetchers.get(name)
        if fetch is None:
            continue
        try:
            data = await fetch()
        except (TickerNotFoundError, DataIncompleteError):
            continue
        except (SourceUnavailableError, RateLimitError) as e:
            logger.warning(
                "analyst-estimates %s : %s indisponible (%s)", symbol_u, name, e
            )
            failed.append(name)
            continue
        if data:
            return {
                "source": name,
                "data": data,
                "symbol": symbol_u,
                "family": "analyst_estimates",
            }

    if failed:
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)

    tried = ", ".join(plan) if plan else "aucune"
    return JSONResponse(
        status_code=404,
        content=ErrorResponse(
            error="data_unavailable",
            detail=(
                f"Aucune estimation d'analystes pour {symbol_u} "
                f"(sources : {tried}). Les recommandations d'analystes, elles, "
                f"sont servies par /api/v1/ticker/{symbol_u}/recommendations."
            ),
            symbol=symbol_u,
        ).model_dump(),
    )


@router.get("/{symbol}/growth-estimates")
async def get_growth_estimates(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Croissance attendue du BPA : le titre contre sa référence, par période.

    Forme propre (aucun équivalent FMP), documentée dans
    `app/services/analysts.growth_payload` : `periods` (`0q`, `+1q`, `0y`,
    `+1y`, `LTG`), chacune avec `stock_trend`, `index_trend`,
    `industry_trend`, `sector_trend` en FRACTION, plus `index_symbol`, et la
    base du BPA (`stock_base_eps`, `base_not_positive`).

    **La référence n'est pas celle qu'on croit.** Mesuré le 2026-09-16 : Yahoo
    compare AAPL et EOG, mais aussi RIO.L et AIXA.DE, au même `SP5`
    (S&P 500), et ne publie ni secteur ni industrie. `index_symbol` le dit.

    Aucune source -> 200, `periods: []`, `source: "none"`.
    """
    symbol_u = symbol.upper()
    _, _, yfsvc = services

    async def _yf() -> Any:
        return analysts.growth_payload(await yfsvc.get_growth_estimates(symbol_u))

    builders = {"yfinance": _yf}
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY[analysts.FAMILY_GROWTH]
        if name in builders
    ]
    return await _route_chain(
        symbol_u,
        analysts.FAMILY_GROWTH,
        sources,
        empty=analysts.empty_growth_payload(),
    )


@router.get("/{symbol}/analyst-actions")
async def get_analyst_actions(
    symbol: str,
    months: int = Query(
        analysts.ACTIONS_DEFAULT_MONTHS,
        ge=1,
        le=analysts.ACTIONS_MAX_MONTHS,
        description="Profondeur de l'historique, en mois",
    ),
    limit: int = Query(
        analysts.ACTIONS_DEFAULT_LIMIT,
        ge=1,
        le=analysts.ACTIONS_MAX_LIMIT,
        description="Nombre maximal de lignes servies, les plus récentes d'abord",
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Relèvements, abaissements et objectifs de cours, NOTE PAR NOTE et datés.

    Famille NOUVELLE, à côté de `/analyst-grades` et non à sa place : l'une
    sert un comptage d'avis sans date (FMP `grades-consensus`), celle-ci un
    historique d'événements. Deux données, deux familles — même raison que la
    séparation `analyst-estimates` / `recommendations`. `/analyst-grades`
    reste intact : son contrat est lu par le front.

    `data` = `{"items": [...], "window": {...}}`. `window` dit la fenêtre
    appliquée, combien de lignes elle contient, combien sont servies et si la
    liste est tronquée par `limit` : un extrait ne doit jamais se lire comme
    un historique complet.

    Aucune source -> 200, `items: []`, `source: "none"`. Mesuré : Yahoo
    refuse RIO.L et AIXA.DE ; l'ADR RIO est servi (115 lignes depuis 2012).
    """
    symbol_u = symbol.upper()
    _, _, yfsvc = services
    now = analysts.now_utc()

    async def _yf() -> Any:
        records = await yfsvc.get_upgrades_downgrades(symbol_u)
        items = normalize.yfinance_upgrades_downgrades_to_actions(records)
        return analysts.window_actions(items, months=months, limit=limit, now=now)

    builders = {"yfinance": _yf}
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY[analysts.FAMILY_ACTIONS]
        if name in builders
    ]
    return await _route_chain(
        symbol_u,
        analysts.FAMILY_ACTIONS,
        sources,
        empty=analysts.empty_actions_payload(months=months, limit=limit, now=now),
    )


@router.get("/{symbol}/recommendations")
async def get_recommendations(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Comptage d'avis d'analystes par période.

    Contrat : liste de `{period, strongBuy, buy, hold, sell, strongSell}`.

    **Famille nouvelle, et elle existe parce qu'elle n'est PAS
    `analyst_estimates`.** Ce comptage était jusqu'ici servi en fallback de
    l'endpoint des estimations, qui promet des prévisions de chiffres. Deux
    données différentes sous un même nom : le front devait renifler la forme
    pour savoir laquelle il tenait. Un normalizer était hors de question —
    traduire un vote en chiffre d'affaires prévisionnel reviendrait à
    l'inventer. On sépare, donc.

    **yfinance est primaire, contre l'ordre habituel du dépôt, et c'est
    mesuré.** Il couvre AAPL, EOG et RIO avec ses 4 périodes natives
    (`0m`, `-1m`, `-2m`, `-3m`) ; FMP `grades-consensus` ne couvre qu'AAPL —
    EOG et RIO rendent `[]` — et n'a qu'une seule période, sans date. La
    source la plus riche et la mieux couverte passe devant.

    Conséquence à connaître : la PROFONDEUR dépend de la source. 4 périodes
    par yfinance, 1 par FMP. Elle ne se fabrique pas — recopier `0m` sur
    `-1m`/`-2m`/`-3m` inventerait une stabilité que FMP n'a jamais mesurée.
    `source` dit lequel des deux régimes l'appelant tient.

    Aucune source ne répond -> **200 avec `data: []`**, jamais 503 : une
    absence de couverture analyste est un fait, pas une panne.
    """
    symbol_u = symbol.upper()
    fmp, _, yfsvc = services

    async def _yf() -> Any:
        # Normalisation APRÈS le cache, comme pour le quote FMP (#36) et le
        # price target (#37) : `get_recommendations` est caché sous le TTL
        # `fundamentals` (7 jours) et stocke les enregistrements bruts, `index`
        # compris. Normaliser en amont changerait la forme stockée et exigerait
        # une version de clé ; en aval, les entrées déjà chaudes sortent au
        # contrat dès le déploiement.
        records = await yfsvc.get_recommendations(symbol_u)
        return normalize.yfinance_recommendations_to_contract(records) or None

    async def _fmp() -> Any:
        payload = await fmp.get_grades_consensus(symbol_u)
        return normalize.fmp_grades_to_recommendations(payload) or None

    builders = {"yfinance": _yf, "fmp": _fmp}
    plan = get_data_sources(symbol_u).get("recommendations", [])
    sources = [(name, builders[name]) for name in plan if name in builders]
    return await _route_chain(symbol_u, "recommendations", sources)


@router.get("/{symbol}/earnings-surprises")
async def get_earnings_surprises(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Earnings surprises historiques.

    Les fournisseurs viennent de `app.services.earnings_routes`, partagés avec
    le panneau calendrier de la watchlist : il confronte cette route à
    `/earnings-calendar` et doit voir exactement ce qu'elle sert.
    """
    fmp, _, yfsvc = services
    fetchers = surprises_route_fetchers(fmp, yfsvc)
    return await _route(
        symbol,
        "earnings_calendar",
        fmp_func=fetchers["fmp"],
        edgar_func=None,
        yf_func=fetchers["yfinance"],
    )


@router.get("/{symbol}/insiders")
async def get_insiders(
    symbol: str,
    window_days: int = Query(180, ge=1, le=730),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Transactions d'initiés. Edgar/Form 4 Smart Money est primaire (signal calculé
    en interne sur la fenêtre `window_days`, défaut 180j). FMP/yfinance restent en
    fallback si edgar échoue (identité absente, parsing total fail).

    Le cap de filings peut réduire la fenêtre réellement couverte : lire
    `signal.window_days_effective`, pas le `window_days` demandé.

    **Plans de cession 10b5-1.** Chaque transaction porte
    `filing_10b5_1_plan` et `signal.rule_10b5_1` répartit les cessions entre
    programmées, discrétionnaires et inconnues. Le drapeau est la case
    officielle du Form 4 (`aff10b5One`), connue au niveau du DÉPÔT et recopiée
    sur ses transactions — à ne pas confondre avec les préavis Form 144 de
    `/ownership-filings`. `null` ≠ `false`. **Il n'entre pas dans le
    verdict** : mesuré, l'y faire entrer déplacerait 8 verdicts sur 16
    (cf. `docs/smart-money-10b5-1.md`).

    **La capitalisation dit d'où elle vient.** `signal.market_cap_source`
    (`fmp_profile` ou `yfinance_info`) et `signal.market_cap_as_of`, `null`
    avec `market_cap_as_of_unavailable_reason` quand la source ne date pas.
    Ce n'est pas la capitalisation de la cotation : elle est cachée jusqu'à
    7 jours (`docs/phase0/inities-capitalisation.md`).

    Non-US → 404 `out_of_coverage`."""
    _require_us_coverage(symbol, "Signal insiders (Form 4)")
    fmp, edgar, yfsvc = services
    market_cap, provenance = await _resolve_market_cap(symbol.upper(), fmp, yfsvc)
    return await _route(
        symbol,
        "insiders",
        fmp_func=lambda s: fmp.get_insider_trading(s),
        edgar_func=lambda s: edgar.get_smart_money(
            s,
            window_days=window_days,
            market_cap=market_cap,
            market_cap_provenance=provenance,
        ),
        yf_func=lambda s: yfsvc.get_insider_transactions(s),
    )


@router.get("/{symbol}/holders")
async def get_holders(
    symbol: str,
    request: Request,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Holders v2 : breadth institutionnelle 13F pré-calculée depuis les jeux
    structurés SEC (`source: sec_bulk`) + top détenteurs et % institutionnel
    yfinance. Cache Redis 7j.
    Format ExpandableCalc-friendly : source par champ dans `aggregate.sources`.

    Aucun appel SEC à la requête — la breadth vient de la table
    `thirteenf_breadth`, alimentée par `python -m scripts.refresh_13f`.
    Base absente ou trimestre non ingéré → verdict null et source honnête,
    jamais une erreur.

    **SERT L'ÉTRANGER depuis le lot 7b, et la grille est tombée sur une
    MESURE.** Les trois jambes yfinance de cet endpoint répondent hors US —
    `institutional_holders` et `mutualfund_holders` 27 fois sur 30 à 40 jours
    d'âge médian, `heldPercentInstitutions` 7 fois sur 7
    (`docs/phase0/inities-hors-us.md` §5). C'est le précédent de
    `/fundamentals/long` et `/quality` : la fermeture se justifie par la
    donnée, pas par la provenance du payload.

    Ce que la breadth ne peut pas dire est NOMMÉ plutôt que laissé en `null` :
    `data.breadth_unavailable_reason` vaut `out_of_us_coverage` hors US — un
    13F est déposé par un gérant américain, donc l'émetteur étranger n'y est
    jamais compté, et c'est définitif — contre `no_breadth_row` pour un
    émetteur US dont le trimestre n'est pas ingéré, qui se répare par
    `refresh_13f`, et `breadth_read_failed` quand la base a levé (payload non
    gardé).
    """
    _, _, yfsvc = services
    cache = request.app.state.cache
    # Lu sur le module à la requête, pas importé par valeur : `AsyncSessionLocal`
    # est construit à l'import de `app.db.database`, donc figé à None si ce
    # module est chargé avant que `.env` ne soit lu. `get_db` fait déjà pareil.
    return await fetch_holders(
        symbol, cache, yfsvc, session_factory=db_module.AsyncSessionLocal
    )


@router.get("/{symbol}/ownership-filings")
async def get_ownership_filings(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Dépôts de propriété SEC : blocs >5 % (13D/13G) et préavis de vente (144).

    Donnée structurée et datée, telle que déposée — **aucun signal, aucun
    verdict**. `intent` distingue le 13D (participation avec intention active,
    activisme) du 13G (détention passive).

    Les dépôts antérieurs à novembre 2024 portent l'ancien nom `SC 13D/G` et ne
    sont pas structurés : leurs lignes sortent avec `era: "legacy"`,
    `degraded: true` et des chiffres à `null` — jamais à 0.

    `planned_sales` liste des **préavis** de vente (Form 144), pas des
    transactions exécutées : ne pas confondre avec le signal insiders.

    Non-US → 404 `out_of_coverage` ; une classe à tiret de la table SEC
    (`BRK-B`) est servie.
    """
    _, edgar, _ = services
    plan = await _require_sec_cik_coverage(
        symbol,
        "Dépôts de propriété SEC (13D/13G, Form 144)",
        "ownership_filings",
        edgar,
    )
    return await _route(
        symbol,
        "ownership_filings",
        fmp_func=None,
        edgar_func=lambda s: edgar.get_ownership_filings(s),
        yf_func=None,
        plan=plan,
    )


@router.get("/{symbol}/governance")
async def get_governance(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Gouvernance : pay ratio, pay-vs-performance, rémunérations, votes.

    Extrait du dernier proxy annuel (DEF 14A) déposé à la SEC — donnée
    publiée telle quelle, **aucun retraitement, aucun classement, aucun avis**.

    Chaque bloc porte sa propre profondeur : `pay_vs_performance` couvre 2 à 5
    exercices selon ce que le dépôt contient, `pay_ratio` un seul, et la
    rémunération nominative n'existe pas chez tous les émetteurs. Un bloc
    absent sort à `null`, jamais à 0.

    Le pay ratio est **recoupé avant d'être servi** : `ceo_compensation` sort à
    `null` avec sa raison quand il contredit `peo_total_comp`, et `consistent`
    dit si le ratio publié recoupe ses propres composantes. La médiane des
    salariés est celle que le passage publie et que le ratio vérifie (D213) ;
    sinon elle sort à `null` avec `median_unavailable_reason` quand le ratio et
    le total du dirigeant la contredisent ensemble (D173), ou `not_read` quand
    un ratio est servi sans que nous ayons su la lire.

    La même circulaire sert aussi (R42-1a) la politique de trading des
    initiés, les drapeaux du calendrier des attributions (règle 402(x)), les
    attributions proches d'une information privilégiée **telles que
    balisées** (aucune date d'attribution déduite) et la composition des
    pairs en texte. Non balisé = `null`, jamais « non ».

    Les résultats de vote en assemblée (R43-1) sortent dans `meeting_votes`,
    lus dans le dernier 8-K item 5.07, chiffres tels que publiés, tableaux
    seulement (`tables_only`) : une résolution écrite en phrases n'est pas
    servie, aucune issue n'est déduite ni recopiée. Cachés par numéro d'accès,
    à part de la circulaire ; une panne SEC coûte le bloc, pas la réponse.

    Les courses aux procurations (R42-1c) sont servies à côté de `data`, dans
    `proxy_contests`, lues dans le jeu du jeudi — jamais à la SEC : les
    formulaires de contestation qui visent l'émetteur (formulaire, date,
    déposants, `by_issuer`) sur trois ans glissants. Un titre relu sans dépôt
    sort `total: 0` AVEC son jour de vérification (zéro cité) ; un titre absent
    du jeu sort `null` et `proxy_contests_unavailable_reason: "not_in_dataset"`,
    jamais zéro. Aucune issue, aucun jugement.

    Un émetteur sans proxy — une holding fraîchement créée, une IPO récente —
    répond **200** avec des blocs vides et `unavailable_reason`, pas une
    erreur : ne pas avoir déposé est un fait, pas une panne.

    Non-US → 404 `out_of_coverage` ; une classe à tiret de la table SEC
    (`BRK-B`) est servie.
    """
    _, edgar, _ = services
    plan = await _require_sec_cik_coverage(
        symbol, "Gouvernance (proxy annuel DEF 14A)", "governance", edgar
    )
    payload = await _route(
        symbol,
        "governance",
        fmp_func=None,
        edgar_func=lambda s: edgar.get_governance(s),
        yf_func=None,
        plan=plan,
    )
    # R42-1c : les courses aux procurations sont lues dans NOTRE jeu, à CÔTÉ de
    # `data` (même arbitrage que `sec_entity` du profil) et jamais dans le
    # payload caché 7 jours : un jeu relu le jeudi ne doit pas attendre
    # l'expiration d'un cache de proxy. Copie : le dict rendu peut venir du cache.
    payload = dict(payload)
    block, reason = await proxy_contests.read_block(symbol.upper())
    payload["proxy_contests"] = block
    payload["proxy_contests_unavailable_reason"] = reason
    if reason == "not_in_dataset":
        payload["proxy_contests_detail"] = proxy_contests.NOT_IN_DATASET_DETAIL
    return payload



@router.get("/{symbol}/short-interest")
async def get_short_interest(
    request: Request,
    symbol: str,
    years: int = Query(2, ge=1, le=10, description="Profondeur de la série, en années"),
) -> dict[str, Any]:
    """Short interest FINRA : qui parie contre ce titre, et depuis quand.

    Positions courtes déclarées sous **FINRA Rule 4560**, publiées deux fois
    par mois (settlement au 15 et au dernier jour ouvré du mois), diffusées au
    7ᵉ jour ouvré suivant. **La donnée affichée a entre 11 et 25 jours** :
    `settlement_date`, `published_date` et `data_age_days` sont dans le
    payload pour que le front puisse le dire, jamais le masquer.

    Trois retraitements, tous documentés dans `app/services/short_interest.py` :

    - `days_to_cover` est **recalculé** `SI / ADV`. Celui de FINRA est un
      `clamp(·, 1, 999.99)` qui écrase 40 % des lignes de marchés listés ;
      `days_to_cover_finra` et `days_to_cover_is_clamped` gardent l'écart
      auditable.
    - `change_percent` sort à `null` avec sa raison quand il ne veut rien dire
      — cycle précédent absent, split dans le cycle, rupture de série.
    - `series_break` signale un changement d'émetteur ou une contradiction de
      chaînage : un ticker peut être réattribué à une autre société.

    Un ticker sans position déclarée répond **200** avec `latest: null` et
    `series: []` — ne rien avoir à déclarer est un fait, pas une panne.

    Le `% du flottant` n'est **pas** servi : FINRA ne le fournit pas, et la
    seule source de substitution disponible rend 1 009 % sur BRK-B. Reporté.

    Non-US → 404 `out_of_coverage`.
    """
    # FINRA couvre les classes d'actions (`BRK-B` y vit sous `BRKB`) : le 404
    # vient de NOTRE gate, pas d'un trou de la source. On le dit tel quel.
    _require_us_coverage(
        symbol,
        "Short interest FINRA",
        reason=(
            f"tickers US sans séparateur uniquement. {symbol.upper()} porte une "
            "classe d'actions ou un suffixe de place, non résolu par cette version."
        ),
    )
    finra: FinraService | None = getattr(request.app.state, "finra", None)

    sources: list[tuple[str, Callable[[], Awaitable[Any]]]] = []
    if finra is not None:
        sources.append(
            ("finra", lambda: finra.get_short_interest(symbol, years=years))
        )

    # `empty` porte la forme complète : un échec de source ne doit pas changer
    # la FORME du payload, seulement son contenu. Le front lit toujours
    # `data.latest` et `data.series`, jamais une liste nue.
    return await _route_chain(
        symbol,
        "short_interest",
        sources,
        empty={
            "latest": None,
            "series": [],
            "coverage": {
                "points": 0,
                "range": None,
                "finra_symbol": short_interest.to_finra_symbol(symbol),
                "expected_points": 0,
                "gaps": [],
                "series_breaks": [],
            },
        },
    )


@router.get("/{symbol}/off-exchange")
async def get_off_exchange(
    request: Request,
    symbol: str,
    weeks: int = Query(
        off_exchange.DEFAULT_WEEKS,
        ge=1,
        le=off_exchange.MAX_WEEKS,
        description="Nombre de semaines publiées servies (18 par défaut)",
    ),
    detail: bool = Query(
        False,
        description="Ajoute le détail par participant de la dernière semaine servie",
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Volume échangé hors bourse, déclaré à FINRA, semaine par semaine.

    Deux totaux publiés par FINRA (programme OTC Transparency) : le volume
    traité sur les **ATS** (plateformes alternatives) et celui traité **de gré
    à gré hors ATS**, chacun en actions, transactions et montant, avec sa date
    de publication et de dernière mise à jour (4,1 % des lignes sont révisées).
    **Ni achat ni vente** : FINRA ne publie pas le sens des échanges.

    `tier` dit le palier du titre et son délai de publication mesuré (17 j
    après le vendredi en Tier 1, 31 j en Tier 2) : la dernière semaine servie
    a donc trois à cinq semaines, par calendrier.

    `share_of_consolidated` rapporte chaque total au volume consolidé
    hebdomadaire de yfinance — deux sources, nommées dans `sources`. Il sort
    `null` avec sa raison : `split_in_window` (FINRA ne rétro-ajuste pas un
    fractionnement, Yahoo si), `consolidated_missing_for_week`,
    `consolidated_unavailable`, `splits_unavailable`, `exceeds_consolidated`.

    Aucune ligne sur la fenêtre → 200, `status: "no_rows"`, jamais un zéro :
    FINRA répond 204 aussi bien sur un symbole qu'il ne connaît pas que sur un
    titre sans déclaration. FINRA muet → 200, `source: "none"`.

    Non-US → 404 `out_of_coverage`. Mesures : `docs/phase0/volumes-hors-bourse.md`.
    """
    _require_us_coverage(
        symbol,
        "Volumes hors bourse FINRA",
        reason=(
            f"tickers US sans séparateur uniquement. {symbol.upper()} porte une "
            "classe d'actions ou un suffixe de place, non résolu par cette version."
        ),
    )
    finra: FinraService | None = getattr(request.app.state, "finra", None)
    _, _, yfsvc = services
    today = date.today()

    async def _finra() -> dict[str, Any] | None:
        raw = await finra.get_off_exchange_rows(
            symbol, weeks=weeks, detail=detail, today=today
        )
        if raw is None:
            return None
        history, splits = await asyncio.gather(
            yfsvc.get_history(symbol.upper(), period="1y", interval="1wk"),
            yfsvc.get_splits(symbol.upper()),
            return_exceptions=True,
        )
        # Yahoo muet ne retire pas les volumes FINRA : seule la part tombe,
        # nommée. Jamais un dénominateur ni un « aucun fractionnement » deviné.
        if isinstance(history, BaseException):
            logger.warning("off-exchange : volume consolidé indisponible sur %s : %s", symbol, history)
            consolidated = None
        else:
            consolidated = off_exchange.weekly_volumes(history)
        if isinstance(splits, BaseException):
            logger.warning("off-exchange : fractionnements indisponibles sur %s : %s", symbol, splits)
            split_list = None
        else:
            split_list = off_exchange.split_dates(splits)
        return off_exchange.build_off_exchange(
            raw["rows"],
            weeks=weeks,
            window=raw["window"],
            consolidated=consolidated,
            splits=split_list,
            participant_rows=raw["participants"],
            today=today,
        )

    sources: list[tuple[str, Callable[[], Awaitable[Any]]]] = []
    if finra is not None:
        sources.append(("finra", _finra))
    return await _route_chain(
        symbol,
        "off_exchange",
        sources,
        empty={
            "label": off_exchange.LABEL,
            "status": None,
            "tier": None,
            "latest": None,
            "series": [],
            "participants": None,
        },
    )


@router.get("/{symbol}/short-volume")
async def get_short_volume(
    request: Request,
    symbol: str,
    sessions: int = Query(
        reg_sho_daily.DEFAULT_SESSIONS,
        ge=1,
        le=reg_sho_daily.MAX_SESSIONS,
        description=(
            "Nombre de SÉANCES servies, 30 par défaut, 252 au maximum. Des "
            "séances, pas des jours civils : 30 séances couvrent ~42 jours."
        ),
    ),
) -> dict[str, Any]:
    """Volume short QUOTIDIEN déclaré à FINRA (Reg SHO), séance par séance.

    La troisième famille hors bourse du dépôt, et **la seule qui ne soit pas en
    retard** : les volumes ATS sont hebdomadaires et publiés 17 à 31 jours
    après leur semaine, le short interest est bimensuel et vieux de 11 à 25
    jours, celui-ci est publié **le jour de la séance** — mesuré à 22:18 UTC
    sur trois séances consécutives, soit environ 17 h 18 à New York.

    Chaque point porte `short_volume`, `short_exempt_volume`, `total_volume`,
    le `short_ratio` (la simple division, à six décimales) et les places de
    déclaration sommées (`facilities`, trois pour un titre listé) pour que la
    somme se vérifie sans refaire l'appel.

    **Les volumes sont fractionnaires** et servis tels quels : 61,8 % des
    lignes du consolidé ne sont pas entières. **La cause est mesurée (R101)** :
    depuis le **2026-02-23**, FINRA publie les quantités **fractionnaires** à
    six décimales, et sa notice de déclaration impose de les porter « without
    rounding up ». Les fichiers du 2026-02-20 — comme ceux de 2019 et de 2024 —
    sont entiers à 0,0 % : la bascule tient en une séance.

    **Une série longue peut enjamber cette frontière**, la fenêtre de FINRA
    étant une année glissante : jusqu'en février 2027 elle mêle des entiers
    arrondis et des quantités fractionnaires.
    `coverage.crosses_fractional_boundary` et
    `coverage.sessions_before_fractional` le disent, et rien ne les réconcilie.

    **Aucun verdict.** Un volume short déclaré n'est ni un pari baissier ni une
    vente — FINRA ne publie pas le sens des échanges, et cette famille serait
    un cinquième vocabulaire après les initiés, la largeur 13F, la position
    courte bimensuelle et le positionnement CFTC.

    `coverage` dit la profondeur **parce qu'elle est tronquée** : l'API ne
    gardant qu'une année glissante (252 séances mesurées), demander plus rend
    un an sans rien dire. `window_truncated` et `oldest_available` le portent,
    et `archive_beyond_api` nomme la seule voie plus profonde (les fichiers
    quotidiens du CDN FINRA, depuis août 2018, sans filtre par titre).
    `gaps` liste les jours ouvrés sans ligne, pour que la courbe s'interrompe —
    jamais d'interpolation, jamais de report.

    Aucune ligne → 200, `status: "no_rows"`, jamais un zéro. FINRA muet → 200,
    `source: "none"`. Non-US → 404 `out_of_coverage`. Une classe d'actions à
    tiret d'une lettre (`BRK-B`, `BF-B`) est servie (D155).

    Mesures : `docs/phase0/parallele-regsho-daily.md`.
    """
    if not is_sec_class_ticker(symbol):
        _require_us_coverage(
            symbol,
            "Volume short quotidien FINRA",
            reason=(
                "tickers US de 1 à 5 lettres, ou classe d'actions à tiret d'une "
                f"lettre (`BRK-B`). {symbol.upper()} ne prend pas cette forme : "
                "suffixe de place, autre séparateur ou longueur hors bornes."
            ),
        )
    finra: FinraService | None = getattr(request.app.state, "finra", None)
    today = date.today()

    async def _finra() -> dict[str, Any] | None:
        return await finra.get_reg_sho_daily(symbol, sessions=sessions, today=today)

    sources: list[tuple[str, Callable[[], Awaitable[Any]]]] = []
    if finra is not None:
        sources.append(("finra", _finra))
    return await _route_chain(
        symbol,
        "reg_sho_daily",
        sources,
        empty={
            "label": reg_sho_daily.LABEL,
            "status": None,
            "latest": None,
            "series": [],
            "coverage": None,
        },
    )


@router.get("/{symbol}/volatility")
async def get_volatility(request: Request, symbol: str) -> dict[str, Any]:
    """Volatilité GARCH(1,1) du titre, horizon H+1, **dans sa devise de cotation**.

    Même moteur que `/api/v1/portfolio/risk` (`app/services/risk.py`) : mêmes
    gardes post-fit sur les paramètres, même refus de faire confiance au
    `convergence_flag`, même doctrine `null`. Une seule chose change, et elle
    change tout au niveau du sens :

    **Aucune conversion de change ici.** `/portfolio/risk` convertit toutes les
    lignes en USD parce qu'elles doivent être comparables entre elles et
    combinables en une covariance ; la volatilité qu'il sert pour une ligne EUR
    contient donc aussi celle de l'EUR/USD. Hors portefeuille, cette part est
    du bruit importé : la mesure juste est la volatilité **intrinsèque** du
    titre, dans la devise où il cote. Le champ `currency` dit laquelle, et les
    deux endpoints peuvent légitimement servir deux chiffres différents pour le
    même ticker — mesuré sur AIXA.DE, l'écart est réel et documenté dans
    `etape0_fx.md`.

    `as_of` est la dernière séance close **du marché du ticker** : une ligne
    XETRA n'attend pas la clôture de New York.

    Historique insuffisant → 404 `out_of_coverage` : moins de 1 000 séances, la
    persistance du modèle n'est pas estimée mais bruitée (mesuré, Phase 0 §4.5),
    et servir un chiffre quand même serait servir du bruit avec un intervalle de
    confiance implicite. Une garde de paramètre qui tombe → 200, bloc `garch`
    entièrement `null` avec `degraded_reason`.
    """
    service = request.app.state.risk
    try:
        data = await service.compute_ticker_volatility(symbol)
    except HistoryTruncatedError:
        raise  # D134 : nommée par son handler, dans `main`
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol.upper()} introuvable")
    except SourceUnavailableError as e:
        logger.warning("volatility : source indisponible sur %s : %s", symbol, e.reason)
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    return {
        "source": "yfinance",
        "data": data,
        "symbol": symbol.upper(),
        "family": "volatility",
    }


@router.get("/{symbol}/implied-volatility")
async def get_implied_volatility(
    request: Request,
    symbol: str,
    expiration: str | None = Query(
        None,
        min_length=10,
        max_length=10,
        description=(
            "Échéance (ISO `AAAA-MM-JJ`) dont le skew est servi. Sans elle, "
            "l'échéance la plus proche. Une échéance non listée rend 404 "
            "`out_of_coverage` AVEC la liste de celles que la source sert : le "
            "calendrier d'options n'est pas régulier, et les écarts entre deux "
            "échéances consécutives vont de 2 à 364 jours sur le panel mesuré."
        ),
    ),
) -> dict[str, Any]:
    """Volatilité implicite à la monnaie, structure par terme et skew.

    **MESURE DE RISQUE SEULEMENT. Aucune option n'est détenue, aucune position
    n'est suggérée, aucun verdict n'est servi** — aucun ordre de préférence,
    aucun qualificatif, aucune lecture de l'écart. Un test grep une liste de mots
    interdits dans les textes réellement servis par cette route et par son
    outil MCP.

    **La volatilité implicite est un PRIX, pas une mesure du passé.** Elle est
    extraite du prix auquel un contrat se négocie aujourd'hui ; la volatilité
    réalisée et le GARCH(1,1) de `/volatility` sont calculés sur des clôtures
    déjà observées. Les deux s'expriment en pourcentage annualisé et ne
    mesurent pas la même chose : le bloc `comparison` les sert côte à côte avec
    **chaque base étiquetée** et l'écart en POINTS, comme `/cost-of-capital`
    sert les deux bases de l'écart ROIC − WACC. `comparable` y est toujours
    faux, sur `horizon_mismatch` : la jambe implicite court jusqu'à l'échéance,
    la jambe modèle prévoit la séance suivante.

    **`impliedVolatility == 0.0` n'existe pas chez la source** — 0 ligne sur
    4 907 mesurées. Sa sentinelle d'absence vaut `1.0000000000000003e-05`,
    servie **288 fois sur 4 907 (5,87 %)**, dont **288 sur 288 dans la
    monnaie** : le solveur de Yahoo ne sait pas inverser une option cotée sous
    sa valeur intrinsèque. Toute valeur sous `params.sentinel_ceiling` sort en
    `null` avec `source_sentinel_not_a_volatility`, et la valeur brute reste
    dans `implied_volatility_source` pour que le refus soit auditable.

    **L'âge de la donnée est le vrai défaut de cette source, et il est dans le
    payload.** `lastTradeDate` date le dernier échange du contrat, pas la
    lecture : **43,73 %** des lignes mesurées n'avaient pas traité depuis plus
    de 7 jours, **18,61 %** depuis plus de 30, jusqu'à **689,9 jours**. Chaque
    point porte `age_days`, `as_of` et `stale` ; aucun n'est remplacé par
    `null` — un échange qui a eu lieu est un fait. `term_structure
    .points_all_fresh` dit si la courbe entière est datée du même marché.

    **Trois sorties, trois codes, et les deux premières ne se confondent pas
    chez la source.** Une cotation connue SANS options listées et un symbole
    qui n'existe pas rendent tous deux un tuple d'échéances VIDE, et aucun des
    deux ne lève (mesuré en yfinance 0.2.66, pas seulement dans la 1.7.0
    refusée) :

    - cotation connue sans options listées → **200**, tout à `null`,
      `unavailable_reason: "no_listed_options_on_this_quotation"`. Le texte ne
      dit jamais que le titre n'a pas de volatilité implicite : `SAP` sert 15
      échéances sur sa cotation de New York quand `SAP.DE` n'en sert aucune ;
    - symbole inconnu → **404 nu**, sur le bloc de cotation de la MÊME lecture
      (0 clé contre 62 à 84 pour une cotation hors US sans options) ;
    - échéance demandée non listée → **404 `out_of_coverage`** avec la liste.

    Le symbole est **résolu** avant toute lecture (`AIXA` → `AIXA.DE`) :
    mesuré, `AIXA` est inconnu de Yahoo et sortirait en 404 sur une ligne
    réellement détenue.

    Décision : `docs/implied-volatility-options.md`. Mesures :
    `docs/phase0/implied-volatility-options.md`, rejouables par
    `python -m scripts.measure_option_chain all --out <fichier>`.
    """
    service = request.app.state.risk
    try:
        data = await service.compute_implied_volatility(symbol, expiration)
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol.upper()} introuvable")
    except SourceUnavailableError as e:
        logger.warning(
            "implied-volatility : source indisponible sur %s : %s", symbol, e.reason
        )
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    return {
        "source": "yfinance",
        "data": data,
        "symbol": symbol.upper(),
        "family": "implied_volatility",
    }


@router.get("/{symbol}/volatility-cones")
async def get_volatility_cones(request: Request, symbol: str) -> dict[str, Any]:
    """Cônes de volatilité réalisée : SITUER la volatilité du moment, pas la prévoir.

    Pour huit longueurs de fenêtre (10 à 252 séances), la distribution de la
    volatilité réalisée glissante sur **tout l'historique disponible** — min,
    p25, médiane, p75, max — la valeur **courante** de cette même fenêtre, et
    son **percentile** dans sa propre distribution. Un percentile est une
    coordonnée : il ne dit ni ce que la volatilité va faire, ni si son niveau
    est souhaitable.

    **Ce n'est pas le GARCH de `/volatility`**, qui vit sur le même onglet. Là,
    un modèle ajusté et une variance à H+1 ; ici, aucun paramètre estimé,
    aucune hypothèse de loi, et `params.is_forecast: false`. Les deux ne se
    remplacent pas.

    **Dans la devise de COTATION, sans conversion**, comme `/volatility` : hors
    contexte portefeuille, la part EUR/USD d'une ligne en euros est du bruit
    importé. Le chiffre n'est donc pas comparable à
    `volatility_annualized_pct.eur` de `/portfolio/risk`.

    **Le seuil de 1 000 séances de `/volatility` n'est pas hérité.** Il protège
    l'estimation d'une persistance GARCH, et un cône n'estime rien. Le cône
    porte **son propre seuil, par fenêtre** : au moins cinq fenêtres NON
    CHEVAUCHANTES, de sorte qu'au plus 25 % du jeu de comparaison recouvre la
    fenêtre courante. Sous le seuil, la fenêtre sort à `null` avec sa raison et
    **ses deux comptes** (`observations`, `observations_required`) — jamais un
    chiffre bâti sur des fenêtres quasi identiques. Mesuré sur TTAN, 457
    séances : cinq fenêtres servies, trois refusées, là où son GARCH est
    entièrement `null`.

    **Le QUOTIDIEN seul**, et c'est mesuré : 61 seaux hebdomadaires sur 1 998
    de RIO.L — **3,05 %** — portent une ouverture qu'aucune séance du quotidien
    ne porte, contre 0 sur 2 392 pour AAPL. L'estimateur est le close-to-close
    et il est seul, parce que les estimateurs à fourchette liraient des colonnes
    dont **20,07 %** des séances de RIO.L portent `High == Low`.

    Aucune fenêtre servable → 404 `out_of_coverage`. Symbole introuvable → 404
    nu. Source de prix en panne → 503. Décision :
    `docs/volatility-cones.md`, mesures : `docs/phase0/volatility-cones.md`.
    """
    service = request.app.state.risk
    try:
        data = await service.compute_ticker_volatility_cones(symbol)
    except HistoryTruncatedError:
        raise  # D134 : nommée par son handler, dans `main`
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol.upper()} introuvable")
    except SourceUnavailableError as e:
        logger.warning(
            "volatility-cones : source indisponible sur %s : %s", symbol, e.reason
        )
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    return {
        "source": "yfinance",
        "data": data,
        "symbol": symbol.upper(),
        "family": "volatility_cones",
    }


@router.get("/{symbol}/intraday-volatility")
async def get_intraday_volatility(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Profil de volatilité intrajournalier : l'amplitude moyenne d'une heure de
    séance, case par case, en heure LOCALE de la place (R48-1).

    Calculé sur la série `1hour` que `/ohlcv` sert déjà (yfinance, 5 mois) :
    aucune source neuve, aucune table, aucun cache propre — la série l'est.
    Par case : l'heure de début, `n`, la moyenne de |r| en % par barre.

    **Une AMPLITUDE, jamais un sens.** La Phase 0 (`docs/phase0/volatilite-
    horaire.md`, protocole poussé avant lecture) a mesuré sur dix cotations
    que l'ordre des cases tient hors échantillon (corrélation de rang entre
    moitiés ≥ 0,6 sur 10/10, médiane 0,845) et que la direction moyenne par
    case ne tient pas (1/10, médiane 0,018) : aucune moyenne signée n'est
    servie, et rien ici ne désigne une heure pour acheter ou vendre.

    Le saut entre deux séances est servi à part (`overnight_gap`) ; la dernière
    case de la séance est nommée sans être renormalisée ; la barre en cours
    (règle de `partial_candles`) et la première séance coupée par la fenêtre
    sont écartées et comptées ; une case sous 40 observations est retirée et
    nommée. FMP n'est pas en repli : il est muet en intraday (mesuré, `/ohlcv`).

    Aucune case servable → 404 `out_of_coverage`. Symbole introuvable → 404
    nu. Source en panne → 503.
    """
    _, _, yfsvc = services
    symbol_u = symbol.upper()
    try:
        rows = await yfsvc.get_history(
            symbol_u,
            period=intraday_volatility.PERIOD,
            interval=intraday_volatility.INTERVAL,
        )
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol_u} introuvable")
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning(
            "intraday-volatility : yfinance indisponible pour %s : %s", symbol_u, e
        )
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    rows = rows or []
    partial = partial_candles(rows, intraday_volatility.INTERVAL, window_start=None)
    data = intraday_volatility.intraday_volatility_profile(
        rows, last_in_progress=partial.get("last") is not None
    )
    if not data["buckets"]:
        raise OutOfCoverageError(
            symbol_u,
            f"{len(rows)} barres horaires servies sur {data['window']['sessions']} "
            f"séances : aucune case n'atteint {data['min_observations']} "
            "observations",
        )
    return {
        "source": "yfinance",
        "data": data,
        "symbol": symbol_u,
        "family": "intraday_volatility",
    }


@router.get("/{symbol}/risk-metrics")
async def get_risk_metrics(
    request: Request,
    symbol: str,
    benchmark: str | None = Query(
        None,
        min_length=1,
        max_length=20,
        description=(
            "Indice de référence imposé (symbole yfinance, ex. `^GSPC`). Sans "
            "lui, la règle servie dans `benchmark.selection` tranche."
        ),
    ),
) -> dict[str, Any]:
    """Drawdown, VaR/CVaR historiques, bêta et rendements glissants du titre.

    Calcul interne sur les séries yfinance déjà servies par `/volatility`, sur
    10 ans (le rendement glissant 5 ans exige plus que 5 ans chargés). Aucune
    conversion de change : titre et indice sont lus chacun dans sa devise, et
    `benchmark.currency_mismatch` dit s'ils diffèrent.

    **L'indice est TOUJOURS servi**, avec la règle qui l'a choisi
    (`benchmark.selection`) : l'appelant, puis le mapping du portefeuille,
    puis le marché du titre (`MARKET_INDEX_RULE`). Aucune heuristique
    silencieuse — un marché non tabulé rend la régression `null` avec
    `no_benchmark_rule`, et le reste du payload vit.

    **Chaque estimateur a son seuil d'observations, mesuré** : sous le seuil,
    `value: null` et `unavailable_reason: insufficient_history`, jamais un
    chiffre bruité. Pas de VaR 10 jours (`var.ten_day_note`).

    Symbole introuvable → 404 nu. Moins de deux séances → 404
    `out_of_coverage`. Source de prix en panne → 503. Indice muet → 200, bloc
    `regression` à `null` avec `benchmark_unavailable`.
    """
    service = request.app.state.risk
    try:
        data = await service.compute_ticker_risk_metrics(symbol, benchmark)
    except HistoryTruncatedError:
        raise  # D134 : nommée par son handler, dans `main`
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol.upper()} introuvable")
    except SourceUnavailableError as e:
        logger.warning("risk-metrics : source indisponible sur %s : %s", symbol, e.reason)
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    return {
        "source": "yfinance",
        "data": data,
        "symbol": symbol.upper(),
        "family": "risk_metrics",
    }


@router.get("/{symbol}/event-study")
async def get_event_study(
    request: Request,
    symbol: str,
    type: Literal["earnings", "dividends", "fed", "filings"] = Query(
        "earnings",
        description=(
            "Type d'événement : résultats, détachements de dividende, réunions "
            "de la Fed, ou dépôts SEC 8-K portant une rubrique d'alerte"
        ),
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Ce que le titre a fait autour de ses événements, l'indice retranché.

    Méthode mesurée : `docs/phase0/etudes-evenements.md`. Un événement par ligne
    (jour 0, rendement anormal de -1 à +1, cumul, bêta, séances d'estimation
    retenues et exclues), puis la moyenne signée, son erreur-type et l'ampleur
    moyenne, à lire contre celle des jours ordinaires (`ordinary`).

    L'indice est celui du marché de cotation (`MARKET_INDEX_RULE`), **sans** le
    mapping du portefeuille que `/risk-metrics` consulte d'abord : il range RIO,
    coté à New York, sous le FTSE, clos au milieu de la séance étudiée.

    Moins de quatre événements → moyennes `null` et `fewer_than_four_events`,
    les événements restent servis. Dates de résultats illisibles → 200 dégradé
    et nommé, sauf pour `type=earnings` (503). Aucun résultat mis en cache : les
    lectures le sont déjà. Marché sans indice, ou dépôts d'un émetteur absent de
    la SEC → 404 `out_of_coverage`. Source en panne → 503.
    """
    symbol = symbol.upper()
    _, edgar, yfsvc = services
    if type == "filings":
        await _require_sec_cik_coverage(symbol, "Étude des dépôts SEC", "filing_alerts", edgar)

    def _history(sym: str) -> Awaitable[list[dict[str, Any]]]:
        # La même lecture que `/risk-metrics` : une seule entrée de cache.
        return yfsvc.get_history(sym, period="10y", interval="1d", auto_adjust=False)

    async def _events(
        closes: dict[date, float],
    ) -> tuple[str, list[dict[str, Any]], str | None]:
        if type == "fed":
            data, reason = await request.app.state.fomc.get_meetings(date.today())
            if data is None:
                raise SourceUnavailableError("federal_reserve", str(reason))
            instants = event_study.fed_instants(data["meetings"])
            return "federal_reserve", [{"at": i} for i in instants], min(instants, default="")[:10]
        submissions, _ = await edgar.get_submissions_resolved(symbol)
        rows = rows_from_index(symbol, submissions, event_study.since(closes))
        filed = submissions["filings"]["recent"]["filingDate"]
        return "edgar", event_study.filing_events(rows), min(filed, default=None)

    earnings: list[str] | None
    events_from: str | None = None
    try:
        info, rows = await asyncio.gather(yfsvc.get_info(symbol), _history(symbol))
        zone = info.get("exchangeTimezoneName")
        cutoff = last_closed_session_date(None, zone)
        closes = parse_closes(rows, cutoff)
        dividends = parse_dividends(rows, cutoff)
        market = info.get("market")
        benchmark = MARKET_INDEX_RULE.get(market or "")
        if benchmark is None or not closes:
            raise OutOfCoverageError(
                symbol,
                f"étude d'événements — aucun indice tabulé pour le marché {market!r}"
                if benchmark is None
                else "étude d'événements — aucune séance close lisible",
            )
        try:
            earnings = event_study.earnings_instants(await yfsvc.get_earnings_dates(symbol))
        except (RateLimitError, SourceUnavailableError, TickerNotFoundError) as e:
            if type == "earnings":
                raise
            logger.warning("event-study : dates de résultats illisibles sur %s : %s", symbol, e)
            earnings = None
        if type == "earnings":
            source, events = "yfinance", [{"at": i} for i in earnings or []]
        elif type == "dividends":
            source = "yfinance"
            events = [{"at": d.isoformat(), "amount": a} for d, a in dividends.items()]
        else:
            source, events, events_from = await _events(closes)
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol} introuvable")
    except (RateLimitError, SourceUnavailableError) as e:
        logger.warning("event-study : source indisponible sur %s : %s", symbol, e)
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    try:
        index = parse_closes(await _history(benchmark), cutoff)
    except (RateLimitError, SourceUnavailableError, TickerNotFoundError) as e:
        # Un indice introuvable est notre panne, pas un titre inconnu.
        logger.warning("event-study : indice %s indisponible : %s", benchmark, e)
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)

    data = await asyncio.to_thread(
        event_study.build, type, events, earnings,
        closes=closes, dividends=dividends, index=index, timezone_name=zone,
    )
    data["benchmark"] = {
        "symbol": benchmark,
        "name": index_display_name(benchmark),
        "selection": "market_rule",
        "rule_key": market,
    }
    data["sources"] = {
        "prices": "yfinance",
        "events": source,
        "earnings_dates": "yfinance",
        # La liste peut commencer bien après les cours : l'index SEC de JPM ne
        # couvre qu'un an. `null` pour les types lus avec les cours.
        "events_from": events_from or None,
    }
    return {"source": "computed", "data": data, "symbol": symbol, "family": "event_study"}


@router.get("/{symbol}/calendar-dates")
async def get_calendar_dates(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Dates ex-dividende, de paiement et de résultats, depuis `Ticker.calendar`.

    Décision : `docs/yahoo-calendar-dates.md`. Mesures :
    `docs/phase0/yahoo-calendar-dates.md`.

    **UNE SEULE SOURCE, et aucune chaîne de repli** : ni FMP ni Finnhub ne
    servent de date de paiement de dividende dans ce dépôt, donc il n'y a rien
    à mettre derrière. Pas de `try_sources` pour une source unique — il
    donnerait l'illusion d'un repli qui n'existe pas.

    **LA DATE DE RÉSULTATS N'EST PAS UNE TROISIÈME SOURCE**, et le payload le
    dit lui-même dans `earnings_date_independence` : mesuré sur 32 titres, elle
    est identique à celle de la jambe yfinance de `/earnings-surprises` 26 fois
    sur 26 comparables, et différente 0 fois. Même fournisseur, autre point
    d'entrée. Le recoupement des dates de publication reste celui de
    `/portfolio/watchlist/calendar`, qui confronte deux routes et ne compte pas
    celle-ci pour un témoin.

    **Deux tiers des dates mesurées sont dans le PASSÉ** (jusqu'à 1989 sur un
    titre) : chaque date est servie avec `is_upcoming` et un `days_until`
    signé, calculés. La date de paiement est absente sur la majorité des titres
    et reste `null` — jamais dérivée du détachement.

    Symbole introuvable, ou titre sur lequel `calendar` lève (4 mesurés) → 404
    nu. Panne Yahoo → 503. Source qui répond sans rien porter → **200**, champs
    `null` et `unavailable_reason: not_served_by_source` : une réponse vide
    n'est pas une panne.
    """
    _, _, yfsvc = services
    try:
        raw = await yfsvc.get_calendar(symbol.upper())
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol.upper()} introuvable")
    except (RateLimitError, SourceUnavailableError) as e:
        logger.warning("calendar-dates : source indisponible sur %s : %s", symbol, e)
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    return {
        "source": "yfinance",
        "data": calendar_dates.build_dates(raw, today=date.today()),
        "symbol": symbol.upper(),
        "family": calendar_dates.FAMILY,
    }


@router.get("/{symbol}/dividends-splits")
async def get_dividends_splits(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Composite {dividends, splits}.

    **Deux échecs sur deux sont un échec de source, pas une réponse vide.**
    Le `_ok()` qui précédait transformait chaque exception en `None` : la
    coroutine ne levait jamais, donc `try_sources` couronnait `fmp` au
    premier tour et le payload sortait en `{"source":"fmp","data":
    {"dividends":null,"splits":null}}`. Mesuré en prod le 20/08 sur un
    ticker inexistant, pendant que `/health?deep=true` rendait
    `fmp {"ok": false}`. Ce `null` sous un nom de source se lit « FMP a
    répondu que ce titre ne verse pas de dividende ».

    Un échec PARTIEL, lui, reste un succès de la source : FMP a répondu pour
    une des deux jambes, et renier ce succès jetterait de la vraie donnée.
    Limite connue et non traitée ici : `FMPService._get` lève
    `DataIncompleteError` sur une liste vide, donc « pas de split » et
    « l'appel splits a échoué » arrivent sous la même forme. Les séparer
    demande de changer `_get`, pas cette route.
    """
    fmp, _, yfsvc = services

    async def _fmp_ds(s: str) -> dict[str, Any]:
        div, splits = await asyncio.gather(
            fmp.get_dividends_history(s),
            fmp.get_splits_history(s),
            return_exceptions=True,
        )
        failures = [x for x in (div, splits) if isinstance(x, BaseException)]
        if len(failures) == 2:
            # On relève `TickerNotFoundError` en priorité : c'est la seule des
            # quatre qui porte un 404, et `try_sources` ne le rend que s'il en
            # a vu passer une.
            raise next(
                (e for e in failures if isinstance(e, TickerNotFoundError)),
                failures[0],
            )

        def _ok(x: Any) -> Any:
            return None if isinstance(x, BaseException) else x

        return {"dividends": _ok(div), "splits": _ok(splits)}

    async def _yf_ds(s: str) -> dict[str, Any]:
        div, splits = await asyncio.gather(
            yfsvc.get_dividends(s),
            yfsvc.get_splits(s),
            return_exceptions=False,
        )
        return {"dividends": div, "splits": splits}

    return await _route(
        symbol,
        "dividends_splits",
        fmp_func=_fmp_ds,
        edgar_func=None,
        yf_func=_yf_ds,
    )


@router.get("/{symbol}/analyst-grades")
async def get_analyst_grades(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Breakdown des recommandations analystes (Strong Buy / Buy / Hold / Sell / Strong Sell).

    Source : FMP /stable/grades-consensus. Pas de fallback yfinance.

    **Laissé intact à dessein** (chantier analysts-yfinance, 2026-09-16) : le
    front lit ce contrat (`extractAnalystGrades`) pour son seul libellé de
    consensus. L'historique daté des notes vit dans `/analyst-actions`, le
    comptage d'avis par période dans `/recommendations`.
    Pour les tickers non couverts par FMP (typiquement les internationaux),
    retourne `data: []` avec un statut 200 plutôt qu'une erreur.

    Le 200 + `data: []` est conservé : c'est le contrat annoncé et le front
    s'en sert. Ce qui change, c'est l'étiquette — `source` valait `"fmp"`
    parce que `base_response` était construit AVANT le `try` et survivait à
    tous les `except`. Une source qui a échoué ne peut pas être annoncée
    comme ayant répondu : le vocabulaire d'échec est `"none"`, celui de
    `_route_chain`, de `markets` et de `macro`.
    """
    symbol = symbol.upper()
    fmp, _, _ = services
    base_response = {
        "symbol": symbol,
        "family": "analyst_grades",
    }
    try:
        data = await fmp.get_grades_consensus(symbol)
    except (TickerNotFoundError, DataIncompleteError):
        logger.warning("FMP grades-consensus : ticker %s non couvert", symbol)
        return {**base_response, "source": "none", "data": []}
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning("FMP grades-consensus indisponible pour %s : %s", symbol, e)
        return {**base_response, "source": "none", "data": []}
    return {**base_response, "source": "fmp", "data": data}


@router.get("/{symbol}/price-target")
async def get_price_target(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Consensus des price targets analystes.

    Format FMP quelle que soit la source. Le fallback yfinance rendait un
    `dict` aux noms de champs yfinance là où FMP rend une `list` aux siens :
    le front devait renifler la source pour savoir quoi lire.

    Le repli lit `analyst_price_targets` (payload v2, TTL `price_target` de
    12 h) et sert désormais `targetMedian` — la v1 lisait `.info` sans la
    médiane. Le cours que la source joint n'est PAS servi : caché 12 h, ce
    serait un prix périmé.
    """
    fmp, _, yfsvc = services

    async def _yf(s: str) -> Any:
        # `s` arrive déjà en majuscules : `_route` normalise le symbole avant
        # de le passer aux fetchers.
        # Normalisation APRÈS la lecture du cache, comme pour le quote FMP en
        # #36 — et l'enjeu est ici bien plus grand : `get_price_target` est
        # caché sous le TTL `fundamentals`, soit 7 JOURS. Normaliser en amont
        # changerait la forme stockée et exigerait une version de clé ; sans
        # elle, tout ticker déjà chaud servirait l'ancien dict pendant une
        # semaine. En aval, la traduction est une fonction pure du cache et
        # s'applique aux entrées existantes dès le déploiement.
        info = await yfsvc.get_price_target(s)
        return normalize.yfinance_price_target_to_fmp(info, s)

    answer = await _route(
        symbol,
        "price_target",
        fmp_func=lambda s: fmp.get_price_target(s),
        edgar_func=None,
        yf_func=_yf,
    )
    # D158 : la tête yfinance ne lève pas sur un vide, `try_sources` s'arrête
    # donc là. FMP (US seul) est demandé quand même : un raté muet de Yahoo ne
    # doit pas effacer un objectif qu'il publie.
    wanted = answer["source"] == "yfinance" and not answer["data"]
    if wanted and "fmp" in get_data_sources(answer["symbol"]).get("price_target", []):
        try:
            data = await fmp.get_price_target(answer["symbol"])
        except (TickerNotFoundError, RateLimitError, SourceUnavailableError) as e:
            logger.info("price target %s : repli FMP sans réponse (%s)", symbol, e)
        else:
            if data:
                return {**answer, "source": "fmp", "data": data}
    return answer


@router.get("/{symbol}/earnings-calendar")
async def get_earnings_calendar(
    symbol: str,
    request: Request,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Calendrier des résultats. Finnhub prioritaire (normalisé FMP), FMP en fallback.

    La chaîne vient de `app.services.earnings_routes`, partagée avec le panneau
    calendrier de la watchlist, qui la confronte à `/earnings-surprises`.
    """
    symbol = symbol.upper()
    fmp, _, _ = services
    finnhub = getattr(request.app.state, "finnhub", None)
    sources, _skipped = calendar_route_sources(symbol, finnhub, fmp, date.today())
    return await _route_chain(symbol, "earnings_calendar", sources)


@router.get("/{symbol}/news")
async def get_news(
    symbol: str,
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """News financières. Finnhub prioritaire (normalisé FMP), puis FMP.

    **TwelveData a quitté cette chaîne** (cf. `ROUTING_POLICY["news"]`) : sa
    méthode interrogeait `/quote`, brûlait un crédit et rendait toujours `[]`.
    Une cotation non US sort donc maintenant en `source: "none"` plutôt qu'en
    `source: "twelvedata"` avec une liste vide.

    **Hors US, quand rien n'a répondu : la recherche Yahoo par le nom** (R46-1,
    `app/services/news_name_search.py`), `source: "yahoo_search"`. Le bloc
    `name_search` est servi À CÔTÉ de `data` : nom envoyé, champ lu, articles
    lus, rattachés, écartés, et `status` — `empty_read` quand Yahoo rend une
    liste vide en 200, qu'on ne lit jamais comme « aucun article » (R46-0b
    §5.2 : 0 puis 50, 50, 50 sur la même requête). Chaque article dit par
    `attached_by` s'il est étiqueté à la cotation, titré au nom, ou les deux.
    Repli non tenté (titre US, ou une source a répondu) ou impossible :
    `name_search: null` et `name_search_unavailable_reason`.
    """
    symbol = symbol.upper()
    fmp, _, yfsvc = services
    finnhub = getattr(request.app.state, "finnhub", None)

    to_date = date.today()
    from_date = to_date - timedelta(days=30)

    async def _finnhub() -> Any:
        if finnhub is None:
            return None
        items = await finnhub.get_company_news(
            symbol, from_date.isoformat(), to_date.isoformat()
        )
        if items is None:
            return None
        return normalize.finnhub_news_to_fmp(items, symbol)[:limit] or None

    async def _fmp() -> Any:
        return await fmp.get_news(symbol, limit=limit)

    builders = {"finnhub": _finnhub, "fmp": _fmp}
    us_listed = is_us_listed(symbol)
    if not us_listed:
        logger.info("routing %s : finnhub skipped (non-US ticker)", symbol)
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY["news"]
        if name in builders and (name != "finnhub" or us_listed)
    ]
    payload = await _route_chain(symbol, "news", sources)
    if us_listed or payload["source"] != "none":
        payload["name_search"] = None
        payload["name_search_unavailable_reason"] = "not_attempted"
        return payload
    return await _news_by_name(symbol, limit, yfsvc, payload)


async def _news_by_name(
    symbol: str, limit: int, yfsvc: YFinanceService, payload: dict[str, Any]
) -> dict[str, Any]:
    """Repli hors US de `/news` : recherche Yahoo par le nom (R46-1)."""
    reason: str | None = None
    try:
        raw, field = news_name_search.pick_name(await yfsvc.get_info(symbol))
        if raw is None:
            reason = "name_unavailable"
        else:
            query = news_name_search.reduce_name(raw)
            articles = await yfsvc.search_news(query)
    except TickerNotFoundError:
        reason = "not_found_by_source"
    except (SourceUnavailableError, RateLimitError) as e:
        logger.info("recherche d'actualites par nom %s indisponible : %s", symbol, e)
        reason = "source_unavailable"
    if reason is not None:
        payload["name_search"] = None
        payload["name_search_unavailable_reason"] = reason
        return payload
    kept, discarded = news_name_search.attach(symbol, query, articles)
    payload["source"] = "yahoo_search"
    payload["data"] = kept[:limit]
    payload["name_search"] = {
        "query": query,
        "name_field": field,
        "status": "read" if articles else "empty_read",
        "read": len(articles),
        "attached": len(kept),
        "discarded": discarded,
    }
    payload["name_search_unavailable_reason"] = None
    return payload


@router.get("/{symbol}/filings")
async def get_filings(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Filings SEC (US uniquement). Non-US → 404 `out_of_coverage`.

    L'index servi est l'**union** des dépôts du CIK de `company_tickers.json` et,
    quand la table pointe une entité qui ne dépose aucun rapport annuel, de ceux
    du CIK déclarant. Chaque ligne de `filings.recent` porte son `cik` et son
    `entityName` ; `cik_source` dit si une fusion a eu lieu, ce qu'elle a
    apporté, et **d'où vient la preuve** — cette famille ne lit aucun fait XBRL
    et n'a donc rien recoupé elle-même. Décision : `docs/cik-cinq-familles.md`.
    """
    _, edgar, _ = services
    plan = await _require_sec_cik_coverage(symbol, "Filings SEC", "filings", edgar)
    return await _route(
        symbol,
        "filings",
        fmp_func=None,
        edgar_func=lambda s: edgar.get_filings_payload(s),
        yf_func=None,
        plan=plan,
    )


@router.get("/{symbol}/filings/search")
async def search_filings(
    symbol: str,
    q: str | None = Query(None),
    forms: str | None = Query(None, description="Formulaires, séparés par des virgules (8-K,10-Q)"),
    items: str | None = Query(None, description="Items de 8-K, séparés par des virgules (5.02,2.02)"),
    start: str | None = Query(None, description="Début de fenêtre, AAAA-MM-JJ"),
    end: str | None = Query(None, description="Fin de fenêtre, AAAA-MM-JJ"),
    offset: int = Query(0, ge=0, le=9900),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Recherche dans les filings SEC. Non-US → 404 `out_of_coverage`.

    Interroge les DEUX CIK quand la table pointe une entité vide : `efts.sec.gov`
    accepte une liste de CIK, donc l'union tient dans le même appel qu'avant.

    R19-1 : `q` devient facultatif dès qu'une borne est posée (`forms`, ou
    `start` et `end`). `items` exige la fenêtre : la SEC ignore ce filtre
    (`docs/phase0/recherche-filtree.md` §5), la route lit toutes les pages de
    la fenêtre (plafond nommé dans `filter`) et ne garde que les dépôts qui
    portent au moins un des items demandés. Paramètres illisibles → 422 avec
    son étiquette, avant tout appel à la SEC.
    """
    try:
        bounds = filings_search.parse_bounds(q, forms, items, start, end)
    except filings_search.InvalidSearch as e:
        raise HTTPException(422, {"error": e.error, "detail": e.detail})
    _, edgar, _ = services
    plan = await _require_sec_cik_coverage(
        symbol, "Recherche plein-texte dans les filings SEC", "filings", edgar
    )
    return await _route(
        symbol,
        "filings",
        fmp_func=None,
        edgar_func=lambda s: filings_search.search(edgar, s, bounds, offset),
        yf_func=None,
        plan=plan,
    )


@router.get("/{symbol}/technicals")
async def get_technicals(
    symbol: str,
    series: bool = Query(
        False,
        description=(
            "Sert aussi les neuf séries alignées sur les dernières séances "
            "(`series.columns` / `series.rows`). 47 Ko au pire pour 252 "
            "séances, mesuré en Phase 0 R32-0 (seuil 102 400)."
        ),
    ),
    sessions: int = Query(252, ge=1, le=504, description="Séances de `series`."),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Indicateurs techniques calculés sur la série `1day` ENTIÈRE (R32-1).

    SMA 50 et 200, Bollinger (20, 2), RSI 14, MACD (12, 26, 9) et ATR 14, aux
    définitions de ChartSchool (`app/services/technicals.py`). **Jamais sur une
    fenêtre d'affichage** : le front les calculait sur 1M, 3M ou 1A et la même
    séance changeait de RSI (Phase 0 R32-0, six titres sur six). yfinance seul,
    sans repli : FMP rend des lignes en minuscules et dans l'ordre inverse, et
    sa règle d'ajustement n'a jamais été mesurée — un `close_basis` affirmé sur
    ce chemin serait faux. La série est lue en `max`, la même que celle de
    `/ohlcv` (cache du service).
    """
    _, _, yfsvc = services
    symbol_u = symbol.upper()
    try:
        data = await yfsvc.get_history(symbol_u, period="max")
    except HistoryTruncatedError:
        raise  # D134 : nommée par son handler, dans `main`
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol_u} introuvable")
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning("yfinance 1d indisponible pour %s : %s", symbol_u, e)
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    partial = partial_candles(data, "1d", window_start=None)
    rule = adjustment_rule_block("1d", "yfinance")
    return {
        "source": "yfinance",
        "data": technicals.build(
            symbol_u,
            data,
            partial.get("last"),
            (rule or {}).get("default"),
            with_series=series,
            sessions=sessions,
        ),
        "symbol": symbol_u,
        "family": "technicals",
        "partial_candles": partial,
    }


@router.get("/{symbol}/tear-sheet")
async def get_tear_sheet(request: Request, symbol: str) -> dict[str, Any]:
    """Fiche synthèse d'une page : 26 chiffres déjà servis par huit routes.

    **Aucun recalcul** (R31-0, décision A) : la route rappelle dans le
    processus, par le transport ASGI de `relay_get`, les huit routes que les
    outils MCP relaient, et `tear_sheet.compose` en choisit les champs. Chaque
    valeur porte l'outil, la source et le chemin qui la servent. Rappeler les
    routes plutôt que leurs services garde leurs chaînes de sources, leurs
    gardes de devise et leurs caches — l'ancienne `/all` a montré ce que coûte une copie (R77).

    Les huit lectures partent en parallèle. Un outil muet ne fait tomber que
    ses concepts, nommés dans `tools_unavailable` avec le statut relayé. Un
    404 étiqueté (`out_of_coverage`) est une réponse : l'étiquette devient la
    raison des concepts, hors de `tools_unavailable`.
    Symbole introuvable (404 nu du profil) → 404.
    """
    symbol = symbol.upper()
    # D248 : les huit chemins de relais ci-dessous sont bâtis par interpolation
    # du symbole, et `relay_get` les passe à httpx, qui les lit comme des URL.
    # Un `?` y ouvrirait une query string, un `#` tronquerait : la route
    # pourrait être amenée à s'appeler elle-même, et l'appel de boucle
    # PORTE LA CLÉ PARTAGÉE — l'amplification serait authentifiée. On
    # refuse donc avant de bâtir, plutôt que d'encoder après coup.
    #
    # 404 et non 422, pour la raison que porte déjà la gate de couverture :
    # la requête est bien formée, c'est la ressource qui n'existe pas.
    if not est_un_symbole_sur(symbol):
        raise HTTPException(404, f"Ticker {pour_journal(symbol)} introuvable")
    names = list(tear_sheet.TOOLS)
    results = await asyncio.gather(*(
        relay_get(
            f"/api/v1/ticker/{symbol}/{tear_sheet.TOOLS[name][0]}",
            tear_sheet.TOOLS[name][1],
            app=request.app,
        )
        for name in names
    ))
    relayed = dict(zip(names, results))
    profile = relayed["ticker_profile"]
    if profile.get("http_status") == 404 and not profile.get("error"):
        raise HTTPException(404, f"Ticker {symbol} introuvable")
    return {
        "source": "composition",
        "data": tear_sheet.compose(symbol, relayed),
        "symbol": symbol,
        "family": "tear_sheet",
    }


@router.get(
    "/{symbol}/peers",
    response_model=PeersResponse,
    responses={404: {"model": ErrorResponse}},
)
async def get_peers(
    symbol: str,
    session: AsyncSession = Depends(get_db),
) -> Any:
    """Pairs d'un ticker, choisis par PROXIMITÉ DE CAPITALISATION.

    Découverte uniquement : la classification GICS du dataset est approximée par
    la communauté et n'alimente aucun signal. Zéro appel réseau externe.

    Pool : même pays, non délisté, symbole cible exclu, et un AXE de
    classement en cascade (D30-1, `docs/phase0/pairs-sic.md`) : même SIC à 4
    chiffres, sinon même groupe SIC à 3 chiffres, sinon même industrie — le
    premier niveau qui garde trois pairs dans la bande, servi dans
    `selection.peer_axis`. L'industrie seule servait à EOG neuf pipelines et
    raffineurs sur dix pairs. Deux durcissements imposés par les données réelles :

    - **périmètre de cotation.** Le pool est restreint aux places US quand la
      cible y cote, à la place de la cible sinon. Sans ça, `peers/EOG` remonte
      dix lignes londoniennes et francfortoises.
    - **déduplication par raison sociale.** 303 des 578 lignes du pool d'EOG
      sont des multi-cotations des mêmes sociétés ; la cible elle-même y figure
      sous d'autres symboles (`0IDR.L`, `EO5.F`…). Une seule ligne par société
      est retenue, la première par ordre de symbole.

    **La TAILLE tranche ensuite, et c'est le correctif de ce chantier.** Le pool
    était servi par ordre alphabétique derrière la catégorie textuelle
    `universe.market_cap` : mesuré en production le 2026-09-19, `peers/AAPL`
    servait `ATER` (2,6e-06 fois la cible) et `BCHT` (9,4e-06). Les candidats
    sont maintenant classés par proximité de capitalisation en MONTANT
    (`discovery_metrics.market_cap`, PR #113) et bornés à un ordre de grandeur ;
    `selection` dit le critère, l'effectif avant et après filtrage, et combien
    de candidats ont été écartés faute de capitalisation connue. Maximum 10.

    **Une liste courte ou vide est une mesure, pas une panne** : 6,9 % des
    sujets n'ont pas trois candidats dans la bande et 3,5 % n'en ont aucun —
    une mega-cap n'a pas de comparable de sa taille dans son industrie.
    `selection.nearest_candidate_ratio` dit alors à quelle distance est le plus
    proche. Et quand la capitalisation de la CIBLE est inconnue (`RIO` : ADR,
    `share_basis_unverified`), aucun classement par taille n'est possible :
    l'ordre historique est servi et `selection.criterion` le NOMME, au lieu de
    laisser un tri par défaut passer pour un choix.

    Symbole absent de l'univers -> 404 + corps `ErrorResponse` (jamais une liste
    vide silencieuse). Symbole présent mais industrie ou pays absent du dataset
    -> liste vide accompagnée d'un `reason` explicite.
    """
    symbol_u = symbol.upper()
    target = (
        await session.execute(select(Universe).where(Universe.symbol == symbol_u))
    ).scalar_one_or_none()

    snapshot_date, snapshot_source = await read_snapshot(session)

    if target is None:
        return JSONResponse(
            status_code=404,
            content=ErrorResponse(
                error="data_unavailable",
                detail=(
                    f"Symbole {symbol_u} absent de l'univers FinanceDatabase "
                    "(source financedatabase)"
                ),
                symbol=symbol_u,
            ).model_dump(),
        )

    if target.industry is None or target.country is None:
        return PeersResponse(
            symbol=symbol_u,
            source=UNIVERSE_SOURCE,
            data=[],
            snapshot_date=snapshot_date,
            snapshot_date_source=snapshot_source,
            reason=(
                "Industrie ou pays absent du dataset pour ce symbole : "
                "aucun pair calculable"
            ),
        )

    subject_cap, subject_cap_status, subject_sic = (
        await session.execute(
            select(
                DiscoveryMetrics.market_cap,
                DiscoveryMetrics.market_cap_status,
                DiscoveryMetrics.sic,
            ).where(DiscoveryMetrics.symbol == symbol_u)
        )
    ).first() or (None, None, None)

    # D30-1 : cascade SIC 4 → SIC 3 → industrie, un pool lu par niveau et
    # seulement tant que le précédent ne suffit pas (`peer_selection`).
    axes, axis_reason = peer_selection.axis_order(subject_cap, subject_sic)
    tried: list[dict[str, Any]] = []
    for axis in axes:
        if axis == peer_selection.AXIS_SIC4:
            classification = DiscoveryMetrics.sic == subject_sic
        elif axis == peer_selection.AXIS_SIC3:
            classification = DiscoveryMetrics.sic.between(
                *peer_selection.sic_group_bounds(subject_sic)
            )
        else:
            classification = Universe.industry == target.industry
        candidates = await _peer_candidates(session, target, classification)
        served, selection = peer_selection.select_peers(
            subject_cap, subject_cap_status, candidates, PEERS_MAX
        )
        tried.append(
            {
                "axis": axis,
                "candidates": selection["candidates"],
                "candidates_within_band": selection["candidates_within_band"],
            }
        )
        if peer_selection.axis_is_enough(selection):
            break

    selection.update(
        peer_axis=axis,
        subject_sic=subject_sic,
        axes_tried=tried,
        peer_axis_reason=axis_reason,
    )
    return PeersResponse(
        symbol=symbol_u,
        source=UNIVERSE_SOURCE,
        data=served,
        snapshot_date=snapshot_date,
        snapshot_date_source=snapshot_source,
        selection=selection,
    )


async def _peer_candidates(
    session: AsyncSession, target: Universe, classification: Any
) -> list[dict[str, Any]]:
    """Le pool de `/peers` sur UN axe de classement, dans l'ordre historique.

    Seul `classification` change d'un niveau de la cascade à l'autre : pays,
    périmètre de places, déduplication et jointure du montant sont communs.
    """
    scope = (
        sorted(WHITELIST_MIC_US)
        if target.mic in WHITELIST_MIC_US
        else [target.mic]
    )
    filters = [
        Universe.delisted.is_(False),
        Universe.symbol != target.symbol,
        classification,
        Universe.country == target.country,
        Universe.mic.in_(scope) if target.mic is not None else Universe.mic.is_(None),
    ]
    if target.name is not None:
        filters.append(
            (Universe.name.is_(None)) | (Universe.name != target.name)
        )

    # Une ligne par société : les sociétés multi-cotées apparaissent autant de
    # fois qu'elles ont de places. Les raisons sociales nulles retombent sur le
    # symbole pour ne pas être fusionnées entre elles.
    rank_in_company = (
        func.row_number()
        .over(
            partition_by=func.coalesce(Universe.name, Universe.symbol),
            order_by=SYMBOL_ORDER,
        )
        .label("rn")
    )
    # Le MONTANT de capitalisation vient de `discovery_metrics`, joint en LEFT :
    # un candidat sans ligne de découverte reste dans le pool et sera compté
    # dans `candidates_without_market_cap`, jamais retiré en silence.
    pool = (
        select(
            *LIST_COLUMNS,
            DiscoveryMetrics.market_cap.label("market_cap_usd"),
            DiscoveryMetrics.market_cap_status,
            rank_in_company,
        )
        .outerjoin(DiscoveryMetrics, DiscoveryMetrics.symbol == Universe.symbol)
        .where(*filters)
        .subquery()
    )

    same_cap = (
        case((pool.c.market_cap == target.market_cap, 0), else_=1)
        if target.market_cap is not None
        else literal(0)
    )
    # PAS de `LIMIT 10` ici, et c'est le prix assumé du classement par taille :
    # les dix plus proches ne sont pas les dix premiers, donc le pool entier est
    # rapporté. Mesuré en production le 2026-09-19 sur le plus gros pool du
    # dépôt (PANW, 1 006 candidats) : 30,9 ms avant, 85,8 ms après ; AAPL passe
    # de 24,6 à 31,2 ms. L'ordre demandé reste l'ordre HISTORIQUE, parce que
    # c'est lui que `select_peers` sert en repli quand la taille de la cible est
    # inconnue.
    rows = (
        (
            await session.execute(
                select(pool)
                .where(pool.c.rn == 1)
                .order_by(same_cap.asc(), pool.c.symbol.collate("C").asc())
            )
        )
        .mappings()
        .all()
    )
    return [{k: v for k, v in row.items() if k != "rn"} for row in rows]


@router.get(
    "/{symbol}/also-viewed",
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def get_also_viewed(
    symbol: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Any:
    """Titres « consultés aussi par les lecteurs de Yahoo » — PAS des pairs.

    Lecture à la requête de l'API interne `recommendationsbysymbol`, cache
    d'une heure, `read_at` servi. Le RANG est relayé, jamais le score (non
    documenté). Chaque symbole est rapproché de `universe` (nom, secteur,
    industrie, pays) ; hors de `universe` : champs `null`, `in_universe: false`.
    Mesures : `docs/phase0/pairs-alternatifs.md` §5, décision §4.

    Symbole inconnu de Yahoo (`result: []`) -> 404, jamais une liste vide.
    Titre connu sans recommandation -> 200, `data: []`,
    `reason: "no_recommendation"` (jamais observé sur le panel de 18).
    Yahoo muet ou forme inattendue -> 503.
    """
    symbol_u = symbol.upper()
    svc = getattr(request.app.state, "yahoo_discovery", None)
    read = await svc.also_viewed(symbol_u) if svc is not None else None
    if read is None:
        return JSONResponse(
            status_code=503,
            content=ErrorResponse(
                error="source_unavailable",
                detail="Yahoo (recommendationsbysymbol) n'a pas répondu ou a changé de forme",
                symbol=symbol_u,
            ).model_dump(),
        )
    if read["kind"] == also_viewed.KIND_UNKNOWN:
        return JSONResponse(
            status_code=404,
            content=ErrorResponse(
                error="data_unavailable",
                detail=f"Symbole {symbol_u} inconnu de Yahoo (recommendationsbysymbol)",
                symbol=symbol_u,
            ).model_dump(),
        )

    symbols = read["symbols"]
    found: dict[str, dict[str, Any]] = {}
    if symbols:
        rows = (
            await session.execute(
                select(
                    Universe.symbol, Universe.name, Universe.sector,
                    Universe.industry, Universe.country,
                ).where(Universe.symbol.in_(symbols))
            )
        ).mappings().all()
        found = {r["symbol"]: dict(r) for r in rows}
    snapshot_date, snapshot_source = await read_snapshot(session)

    return {
        "symbol": symbol_u,
        "source": "yahoo",
        "source_kind": yahoo_discovery.SOURCE_KIND,
        "label": also_viewed.LABEL,
        "read_at": read["read_at"],
        "ranking": "yahoo_order_rank_only",
        "data": also_viewed.shape(symbols, found),
        "reason": None if symbols else "no_recommendation",
        "universe_source": UNIVERSE_SOURCE,
        "universe_snapshot_date": snapshot_date,
        "universe_snapshot_date_source": snapshot_source,
    }


# ---------------------------------------------------------------------------
# « Cher ou pas cher », sans aucune hypothèse — trois routes, trois blocs
#
# Aucune prime de risque, aucun taux d'actualisation, aucune prévision : tout
# se calcule sur des chiffres publiés. Logique pure dans
# `app/services/relative_valuation.py`, orchestration et caches dans
# `app/services/valuation.py`. Décision : `docs/relative-valuation.md`.
#
# Les trois passent par `_require_us_coverage` et NON par `_route` : leur
# source unique est EDGAR + yfinance, il n'y a aucune chaîne de repli à
# arbitrer, et `app/routing.py` n'a pas à porter une famille qui n'a qu'une
# source. Même choix que `/risk-metrics` et `/short-interest`.
# ---------------------------------------------------------------------------


@router.get("/{symbol}/shareholder-returns")
async def get_shareholder_returns(
    symbol: str,
    years: int | None = Query(
        None, ge=1, le=40,
        description="Nombre d'exercices servis, les plus récents (défaut : tous).",
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Rendement pour l'actionnaire et dilution, par exercice, depuis les séries XBRL.

    Dividendes versés, rachats NETS d'actions (rachats bruts − produit
    d'émission quand l'émetteur le tague ; `net_buybacks.basis` dit lequel des
    deux est servi), rendement actionnaire, taux de distribution, couverture du
    dividende par le flux de trésorerie libre, et variation du nombre d'actions
    d'un exercice à l'autre.

    **Le nombre d'actions est servi sur deux concepts distincts, et le payload
    le dit** : la DILUTION sur la moyenne pondérée diluée
    (`shares_outstanding_diluted`, repli sur la base au niveau de la série
    entière), la CAPITALISATION sur les actions à la clôture
    (`shares_outstanding_end`). Une moyenne d'exercice multipliée par un cours
    de fin d'exercice n'est pas une capitalisation.

    **Tout est dans la devise de présentation, jamais converti.** Les trois
    rendements exigent une capitalisation, donc une devise de cotation égale à
    celle des comptes et un déposant 10-K : un 20-F cote en ADR, dont le ratio
    n'est pas dans les companyfacts. Sinon `null` + `price_basis.reason`.

    **Jamais un ratio sur base négative** : taux de distribution sur une perte,
    couverture d'un dividende nul, rendement sur une capitalisation nulle
    sortent `undefined` avec leur raison — jamais un chiffre voisin.

    Non-US → 404 `out_of_coverage`, comme `/fundamentals/long`.
    """
    _require_us_coverage(
        symbol, "Rendement pour l'actionnaire", reason=_SEC_DEPTH_REASON
    )
    _, edgar, yfsvc = services
    data = await relative_value.get_shareholder_returns(symbol, edgar, yfsvc, years)
    return {
        "source": "edgar",
        "data": data,
        "symbol": symbol.upper(),
        "family": "shareholder_returns",
    }


@router.get("/{symbol}/valuation-bands")
async def get_valuation_bands(
    symbol: str,
    years: int | None = Query(
        None, ge=1, le=40,
        description=(
            "Nombre d'exercices d'HISTORIQUE servis, les plus récents. Les "
            "quartiles et le percentile courant restent calculés sur l'histoire "
            "complète (défaut : tous)."
        ),
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Bandes historiques de P/E, P/FCF, EV/EBITDA et P/B, et position actuelle.

    Un multiple par exercice, calculé sur la clôture yfinance
    (`auto_adjust=False`, ajustée des splits et pas des dividendes) la plus
    proche de la fin d'exercice, le nombre d'actions étant remis dans la base
    de son dépôt. Puis médiane, quartiles, extrêmes, et le percentile du
    multiple COURANT — dernier exercice publié au dernier cours connu — dans sa
    propre distribution.

    **Aucune conversion de change.** Un multiple croise un prix (devise de
    cotation) et un montant (devise de présentation) : quand les deux diffèrent
    — ASML cote en USD et publie en EUR — le multiple n'est pas servi, et
    `price_basis` nomme les deux devises et la raison. Même refus pour un
    déposant 20-F/40-F, dont le ratio d'ADR est inconnu.

    **Jamais un multiple sur base négative** : résultat, flux libre, fonds
    propres ou EBITDA négatif sortent `undefined` avec leur raison. Un P/E de
    −4 n'est pas « bon marché ».

    `distribution.n` dit sur combien d'exercices la bande est faite et
    `long_history` si elle en compte au moins dix ; la profondeur XBRL plafonne
    à 2006-2025, jamais trente ans.

    Non-US → 404 `out_of_coverage`, comme `/fundamentals/long`.
    """
    _require_us_coverage(
        symbol, "Bandes historiques de multiples", reason=_SEC_DEPTH_REASON
    )
    _, edgar, yfsvc = services
    data = await relative_value.get_valuation_bands(symbol, edgar, yfsvc, years)
    return {
        "source": "edgar",
        "data": data,
        "symbol": symbol.upper(),
        "family": "valuation_bands",
    }


@router.get("/{symbol}/relative-valuation")
async def get_relative_valuation(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Prime ou décote face aux pairs, et percentiles sectoriels SEC `frames`.

    Deux blocs indépendants, chacun avec son `status` :

    - `peers` — les pairs de `/peers` (table `universe` + le montant de
      capitalisation de `discovery_metrics`, aucun appel externe pour les
      choisir), leurs quatre multiples courants, leur médiane, et la prime ou
      décote de la cible en pourcentage. Un multiple dont moins de trois pairs
      sont calculables n'est pas servi : une médiane de deux points est une
      moyenne déguisée.

      **`peers.selection` SE LIT AVANT la prime**, et c'est la correction du
      2026-09-19 : la liste était alphabétique, donc la « prime » d'AAPL se
      mesurait contre des nano-capitalisations (P/B **+3 769,7 %**). Les pairs
      sont désormais classés par proximité de capitalisation et bornés à un
      ordre de grandeur — le même P/B sort à **+702,9 %**, et ce chiffre-là est
      réel. **Rien n'est écrêté** : on corrige la sélection, jamais le résultat.
      Conséquence assumée : quand aucun candidat n'entre dans la bande (AAPL,
      AMZN, TSLA — 3,5 % des sujets mesurés), la prime sort `null` avec
      `fewer_than_three_comparable_peers` plutôt qu'un nombre illisible.
    - `sector` — percentiles sectoriels des trois métriques SANS PRIX (taux de
      distribution, couverture du dividende, variation du nombre d'actions),
      tirés de l'API SEC `frames`. **`frames` ne connaît QUE `us-gaap`** —
      mesuré, `ifrs-full` y rend 404 dans toutes les unités — et ne porte ni
      cours, ni code SIC : un percentile sectoriel de P/E demanderait une
      capitalisation par société. Le secteur vient de `universe` par le CIK.

    `issuers_in_frames` et `n` par métrique sont servis : un cadre annuel se
    remplit pendant un an, et un percentile sur un cadre encore creux doit se
    voir.

    Non-US → 404 `out_of_coverage`, comme `/fundamentals/long`.
    """
    _require_us_coverage(
        symbol, "Comparaison aux pairs et au secteur", reason=_SEC_FRAMES_REASON
    )
    _, edgar, yfsvc = services
    symbol_u = symbol.upper()

    # `/peers` est APPELÉE, pas réimplémentée : une seconde requête locale
    # divergerait de la première sans qu'aucun test ne casse, exactement comme
    # les chaînes de sources d'`earnings_routes`.
    peers_response = await get_peers(symbol, session)
    if isinstance(peers_response, JSONResponse):
        peer_symbols: list[str] = []
        peer_selection_block: dict[str, Any] | None = None
    else:
        peer_symbols = [row.symbol for row in peers_response.data]
        # Le bloc de sélection est RECOPIÉ, jamais recalculé : c'est la même
        # raison qui fait appeler `/peers` plutôt que réécrire sa requête.
        peer_selection_block = (
            peers_response.selection.model_dump()
            if peers_response.selection is not None
            else None
        )

    sector = (
        await session.execute(
            select(Universe.sector).where(Universe.symbol == symbol_u)
        )
    ).scalar_one_or_none()
    # D291 : les pairs et le secteur sont lus, la connexion est RENDUE avant le
    # cœur EDGAR, les pairs et les cadres SEC. Mesuré : 11 appels réseau sur 11
    # partaient avec elle, 39,17 s de bout en bout à froid en production (D290).
    await release_session(session)

    data = await relative_value.get_relative_valuation(
        symbol, peer_symbols, sector, edgar, yfsvc, session, peer_selection_block
    )
    return {
        "source": "edgar",
        "data": data,
        "symbol": symbol_u,
        "family": "relative_valuation",
    }
@router.get("/{symbol}/filing-alerts")
async def get_filing_alerts(
    symbol: str,
    months: int = Query(
        filing_alerts.DEFAULT_MONTHS,
        ge=filing_alerts.MIN_MONTHS,
        le=filing_alerts.MAX_MONTHS,
        description="Profondeur de la fenêtre, en mois (24 par défaut)",
    ),
    limit: int = Query(
        filing_alerts.DEFAULT_LIMIT,
        ge=1,
        le=filing_alerts.MAX_LIMIT,
        description="Nombre maximal d'alertes servies, appliqué après la fenêtre",
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Les dépôts SEC qui signalent quelque chose — sans jamais rien juger.

    Lit l'index `submissions` déjà téléchargé et caché par `/filings` : dans le
    cas nominal, **aucun appel réseau supplémentaire**. Des types fermés, tous
    adossés à un champ de l'index et à rien d'autre :

    - **NT 10-K / NT 10-Q** — l'émetteur prévient qu'il ne tiendra pas le délai
      de dépôt de ses comptes ;
    - **8-K item 4.02** — des comptes déjà publiés ne doivent plus être
      utilisés ;
    - **10-K/A, 10-Q/A** — un rapport déjà publié a été modifié ;
    - **les autres rubriques d'événement du 8-K** (auditeur, dirigeants,
      cybersécurité, accords, restructuration, cotation…), 22 en tout avec la
      4.02 ; les onze restantes sont dans `excluded_items` avec leur motif.

    **Aucun item n'est deviné.** Mesuré sur 3 631 8-K de 33 émetteurs, la
    colonne `items` de l'index est renseignée à 100 % ; un 8-K sans item
    identifiable n'est jamais servi comme alerte et sort dans
    `coverage.eight_k_without_items`. Le motif d'un `10-K/A` n'est en revanche
    porté par aucun champ de l'index — l'étiquette dit « rapport annuel modifié
    après publication », jamais « retraitement ».

    **Aucun verdict, aucun adjectif.** Chaque alerte porte son type, sa date,
    son lien EDGAR et une étiquette factuelle. `definitions` donne l'ordre de
    lecture des types, fixé à l'avance et identique pour tous les émetteurs.

    **L'absence d'alerte n'est pas une absence de risque**, et le payload dit
    pourquoi : `coverage.index_covers_from` et `window_fully_covered` donnent
    la profondeur RÉELLEMENT examinée — chez un gros déposant, `recent` est une
    fenêtre glissante de 12 mois (JPM : 26 173 dépôts, 70 pages non
    téléchargées derrière). `window.alerts_hidden` dit ce que le plafond cache.

    `months` : 1 à 120, 24 par défaut. `limit` : 1 à 400, 200 par défaut.

    Non-US → 404 `out_of_coverage`.
    """
    _, edgar, _ = services
    plan = await _require_sec_cik_coverage(
        symbol, "Alertes de dépôt SEC", "filing_alerts", edgar
    )

    async def _fetch(s: str) -> dict[str, Any]:
        extracted = await edgar.get_filing_alerts(s)
        # La fenêtre s'applique APRÈS le cache : `months` et `limit` n'entrent
        # pas dans la clé, donc en changer ne relit ni ne recalcule rien.
        payload = filing_alerts.build_payload(
            extracted,
            today=datetime.now(timezone.utc).date(),
            months=months,
            limit=limit,
        )
        # `build_payload` rend un dict neuf : la provenance, portée par le jeu
        # caché, est recopiée à la sortie. Sur tous les émetteurs — « pas de
        # fusion » est une information, pas une absence.
        payload["cik_source"] = extracted.get("cik_source")
        return payload

    return await _route(
        symbol,
        "filing_alerts",
        fmp_func=None,
        edgar_func=_fetch,
        yf_func=None,
        plan=plan,
    )


@router.get("/{symbol}/comment-letters")
async def get_comment_letters(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Lettres de commentaires de la SEC : chaque `UPLOAD` et `CORRESP`, seul.

    Lit l'index `submissions` RÉSOLU, déjà caché 24 h par `/filings` : aucun
    appel sortant de plus, aucun cache par-dessus (le parcours est pur). Chaque
    ligne porte sa forme, sa date, son numéro d'accession, sa taille et son
    lien EDGAR ; `counts`, la date de la dernière ligne et son âge, puis la
    **fenêtre lue** (`window.covers_from`, `complete`) — chez MPWR, aucune ligne
    veut dire « aucune depuis le 2019-12-17 », pas « aucune depuis toujours ».

    Pas de regroupement en échanges ni de qualification : la Phase 0 l'a
    refusé sur mesure (`docs/phase0/lettres-commentaires.md`). Pas de `limit` :
    RIO, le plus chargé du panel, tient sous 20 Ko.

    Non-US → 404 `out_of_coverage` ; classe à tiret de la table SEC servie.
    """
    _, edgar, _ = services
    plan = await _require_sec_cik_coverage(
        symbol, "Lettres de commentaires SEC", "comment_letters", edgar
    )

    async def _fetch(s: str) -> dict[str, Any]:
        index, cik_source = await edgar.get_submissions_resolved(s)
        payload = comment_letters.build_payload(
            index, today=datetime.now(timezone.utc).date()
        )
        payload["cik_source"] = cik_source
        return payload

    return await _route(
        symbol,
        "comment_letters",
        fmp_func=None,
        edgar_func=_fetch,
        yf_func=None,
        plan=plan,
    )


@router.get("/{symbol}/earnings-documents")
async def get_earnings_documents(
    symbol: str,
    accession: str | None = Query(None, description="Accession d'un rapport servi"),
    document: str | None = Query(None, pattern="^(release|mdna)$"),
    part: int | None = Query(None, ge=1, description="Partie du document, 1 par défaut"),
    foreign_limit: int | None = Query(
        None, ge=1, le=foreign_reports.MAX_LIMIT,
        description=f"6-K servis, {foreign_reports.DEFAULT_LIMIT} par défaut",
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Documents de résultats : chaque rapport, son communiqué, et leur texte.

    **Sans paramètre** : les 8 derniers `10-Q`/`10-K` d'origine, chacun apparié
    au 8-K 2.02 qui porte son communiqué (`earnings_documents.pair_reports`,
    56 sur 56 rejoués sur la Phase 0) ; lu dans l'index RÉSOLU déjà caché par
    `/filings`, aucun appel de plus. Un déposant étranger sort `profile:
    "foreign"` et une raison nommée, jamais un `6-K` pris au hasard. Les 2.02
    déposés après le rapport le plus récent sortent à part
    (`item_202_after_last_report`, D88) ; leur accession se lit avec
    `document=release` (`report: null`), `mdna` → 422.

    **Avec `accession` (un rapport de la liste) et `document`** : le texte
    d'un seul document — `release`, la pièce de communiqué du 8-K apparié, ou
    `mdna`, la Partie I rubrique 2 du 10-Q / la rubrique 7 du 10-K. Un par
    appel, pour tenir sous le plafond du relais MCP. Un texte trop lourd se
    sert EN PARTIES (13-2c) : `parts` dit combien, `part` (1 par défaut)
    choisit laquelle, et les parties mises bout à bout redonnent le texte au
    caractère près — les communiqués d'EOG (210 à 370 Ko) en 2 ou 3, tout le
    reste en 1. Sinon `text: null` et `unavailable_reason` :
    `mdna_not_extracted` (EOG, TTAN, MPWR en 13-1, jamais remplacé par
    « Item 2 »), `no_press_release_exhibit`, `document_unreadable` avec
    `error_class`. Une soumission que la SEC n'a pas servie, deux fois de
    suite, sort en 503 sans rien cacher (D92).

    **Les communiqués 6-K (R45-1b)**, sans paramètre seulement, à côté de
    `data` dans `foreign_reports` : lus dans le jeu du mardi, jamais à la SEC
    — date, forme, page d'index, document principal et pièces tels que
    publiés, nombre d'images ; `subject: null` avec `subject_not_extracted`
    (Phase 0 R45-0c). Les `foreign_limit` plus récents (20 par défaut),
    `total` et `by_form` sur tous. Un titre relu sans 6-K sort `total: 0`
    avec son jour de vérification (zéro lu) ; un titre absent du jeu sort
    `null` et `foreign_reports_unavailable_reason`, jamais zéro.

    `accession` sans `document`, l'inverse, ou `part` / `foreign_limit` avec
    le mauvais mode → 422 ; une accession hors des rapports servis, ou une
    partie au-delà de `parts` → 404. Non-US → 404 `out_of_coverage`.
    """
    if (accession is None) != (document is None):
        raise HTTPException(422, "`accession` et `document` vont ensemble")
    if part is not None and accession is None:
        raise HTTPException(422, "`part` se demande avec `accession` et `document`")
    if foreign_limit is not None and accession is not None:
        raise HTTPException(422, "`foreign_limit` se demande sans `accession` : il borne la liste")
    _, edgar, _ = services
    plan = await _require_sec_cik_coverage(
        symbol, "Documents de résultats SEC", "earnings_documents", edgar
    )

    async def _fetch(s: str) -> dict[str, Any]:
        index, cik_source = await edgar.get_submissions_resolved(s)
        filings = index.get("filings") if isinstance(index, dict) else None
        recent = filings.get("recent") if isinstance(filings, dict) else None
        pairs = earnings_documents.pair_reports(recent or {})
        if accession is None:
            pairs["cik_source"] = cik_source
            return pairs
        report = earnings_documents.find_report(pairs, accession)
        if report is None:
            report = earnings_documents.find_pending_release(pairs, accession)
            if report is not None and document == "mdna":
                raise HTTPException(
                    422, f"{accession} n'a pas encore de rapport : seul `release` se lit"
                )
        if report is None:
            raise HTTPException(
                404,
                f"{accession} n'est ni un rapport ni un 2.02 d'après le dernier "
                f"rapport servis par /ticker/{s}/earnings-documents",
            )
        payload = await edgar.get_earnings_document(
            s, report, document, index.get("cik"), part or 1
        )
        if payload["unavailable_reason"] == earnings_documents.REASON_PART_OUT_OF_RANGE:
            raise HTTPException(
                404, f"partie {part} demandée, ce document en a {payload['parts']}"
            )
        payload["cik_source"] = cik_source
        return payload

    payload = await _route(
        symbol,
        "earnings_documents",
        fmp_func=None,
        edgar_func=_fetch,
        yf_func=None,
        plan=plan,
    )
    if accession is not None:
        return payload
    # R45-1b : les 6-K sont lus dans NOTRE jeu, à CÔTÉ de `data` (même
    # arbitrage que `proxy_contests` de la gouvernance) et jamais dans le
    # payload caché : un jeu relu le mardi ne doit pas attendre l'expiration
    # d'un cache. Copie : le dict rendu peut venir du cache.
    payload = dict(payload)
    block, reason = await foreign_reports.read_block(
        symbol.upper(), limit=foreign_limit or foreign_reports.DEFAULT_LIMIT
    )
    payload["foreign_reports"] = block
    payload["foreign_reports_unavailable_reason"] = reason
    if reason == "not_in_dataset":
        payload["foreign_reports_detail"] = foreign_reports.NOT_IN_DATASET_DETAIL
    return payload

# ---------------------------------------------------------------------------
# Coût du capital et DCF — chantier `feat/reverse-dcf-and-wacc`
#
# Deux routes et pas une : le WACC se lit seul (c'est lui qu'on conteste en
# premier dans une valorisation), et c'est la partie chère à calculer. Le
# payload de `/dcf` embarque le bloc complet de `/cost-of-capital`, donc
# personne n'a à faire deux appels pour lire un chiffre et son taux
# d'actualisation.
#
# Toutes deux passent par `_require_us_coverage` : elles ne lisent rien
# d'autre que le payload de `/fundamentals/long`, donc hériter de sa gate est
# la seule façon de ne pas avoir deux réponses différentes pour la même
# couverture. Même arbitrage que `/quality`.
# ---------------------------------------------------------------------------


async def _valuation_envelope(
    symbol: str, family: str, build: Callable[[str], Awaitable[Any]]
) -> dict[str, Any]:
    """Enveloppe `{source, data, symbol, family}` d'un payload CALCULÉ.

    Ces deux routes ne passent PAS par `try_sources` / `ROUTING_POLICY`, et
    c'est délibéré : il n'y a pas de chaîne de sources à essayer. Le payload
    est un assemblage de quatre entrées qui jouent des rôles différents et ne
    se remplacent pas — les séries XBRL, le bêta, le cours et les taux. Un plan
    de routing dirait « essaie edgar, sinon fmp », ce qui n'a aucun sens ici.
    C'est le même choix que `/volatility` et `/risk-metrics`, qui construisent
    leur enveloppe à la main pour la même raison.

    `source: "edgar"` : les séries comptables commandent tout le reste, et
    **l'origine de chaque terme est dans le payload**, ce qu'un champ unique ne
    saurait de toute façon pas porter.

    `OutOfCoverageError` n'est pas attrapée : elle a son handler applicatif
    (404 `out_of_coverage`), et l'attraper ici la ferait sortir en 500 — la
    faute exacte que `_route` documente.
    """
    symbol = symbol.upper()
    try:
        data = await build(symbol)
    except CIKWithoutXBRLFactsError:
        raise  # D309 : même refus nommé que `_route`, par le handler de `main`
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol} introuvable")
    except SourceUnavailableError as e:
        logger.warning("%s : source indisponible sur %s : %s", family, symbol, e.reason)
        raise HTTPException(503, SOURCES_UNAVAILABLE_DETAIL)
    except (OutOfCoverageError, HTTPException):
        raise
    except Exception:
        logger.exception("Erreur inattendue sur %s/%s", symbol, family)
        raise HTTPException(500, "Erreur interne")
    return {"source": "edgar", "data": data, "symbol": symbol, "family": family}


def _valuation_services(request: Request) -> tuple[Any, Any, Any, Any]:
    """(edgar, yfinance, risk, fred) depuis `app.state`, `None` si non câblé.

    `getattr` et non un accès direct : la règle de dégradation gracieuse veut
    que l'app démarre sans aucune variable d'environnement, donc `fred` peut
    ne pas être configuré. Un terme absent rend `null` avec sa raison ; il ne
    fait pas tomber la réponse.
    """
    state = request.app.state
    return (
        state.edgar,
        getattr(state, "yfinance", None),
        getattr(state, "risk", None),
        getattr(state, "fred", None),
    )


def _refuse_an_ambiguous_fraction(**valeurs: float | None) -> None:
    """D269 — refuse une saisie où « 1 » peut vouloir dire 1 % ou 100 %.

    Les quatre paramètres visés sont en FRACTION et bornés à 1,0 par la route :
    la bande douteuse est donc [0,5 ; 1,0], et elle est refusée en **422** avec
    LES DEUX lectures nommées. Un refus qui dirait seulement « hors bornes »
    laisserait l'appelant retaper la même valeur.

    Mesuré en production le 2026-12-25, et c'est ce qui justifie le refus plutôt
    qu'un drapeau : `revenue_growth=1` — la saisie de quelqu'un qui voulait 1 %
    — sert EOG à **94 424,36 $ par action contre un cours de 147,72 $**, soit
    une `margin_of_safety_pct` de **63 821 %**, en HTTP 200. Le payload porte
    bien `overridden_by_caller`, mais il dit que l'appelant a imposé la valeur,
    pas qu'elle est absurde. Doctrine du dépôt : on ne sert jamais un chiffre
    qu'on sait probablement faux, MÊME flanqué d'un avertissement.

    **`terminal_growth` n'est PAS gardé, et c'est mesuré.** Sa bande légitime
    (jusqu'à `ERP_MAX` = 0,20) est tout entière sous le seuil, et surtout une
    valeur trop haute y est déjà **plafonnée par le taux sans risque servi**,
    plafonnement qui est un champ de la réponse (`capped_by_risk_free`,
    `risk_free_cap`). L'ambiguïté y est donc visible sans garde ; en ajouter une
    refuserait des valeurs que la route traite correctement.

    **Le coût de cette garde sur `capex_pct_of_revenue` n'est PAS mesuré** : un
    capex supérieur à 50 % du chiffre d'affaires existe (année de construction,
    biotechnologie), et la distribution de ce ratio au-dessus de 0,5 sur
    l'univers n'a pas été relevée. Le cas est NOMMÉ plutôt que supposé
    inoffensif. Le jour où il gêne, le levier est la borne, pas la garde.
    """
    for nom, valeur in valeurs.items():
        if valeur is None:
            continue
        if fraction_inputs.check_fraction(valeur) == fraction_inputs.AMBIGUOUS:
            raise HTTPException(
                status_code=422,
                detail=fraction_inputs.fraction_message(nom, valeur),
            )


def _check_horizon(horizon_years: int) -> None:
    """422 AVANT tout appel sur un horizon hors liste.

    Deux valeurs et pas un intervalle : 5 et 10 ans sont les deux conventions
    de la littérature, et le choix est servi dans `params.horizon_years`. Un
    7 ans accepté en silence produirait un chiffre qui ne se compare à rien.
    """
    if horizon_years not in dcf.HORIZONS_ALLOWED:
        raise HTTPException(
            422,
            "horizon_years doit valoir "
            + " ou ".join(str(h) for h in dcf.HORIZONS_ALLOWED),
        )


@router.get("/{symbol}/cost-of-capital")
async def get_cost_of_capital(
    request: Request,
    symbol: str,
    equity_risk_premium: float | None = Query(
        None, ge=dcf.ERP_MIN, le=dcf.ERP_MAX,
        description=(
            "Prime de risque actions imposée, en FRACTION (0.045 = 4,5 %). Sans "
            "elle, la prime servie est la constante datée et sourcée du dépôt "
            "(Damodaran, prime implicite mensuelle) — sa provenance complète est "
            "toujours dans la réponse."
        ),
    ),
    cost_of_debt: float | None = Query(
        None, ge=0.0, le=0.5,
        description=(
            "Coût de la dette imposé, **en FRACTION** : 0.037 vaut 3,7 %. Utile "
            "pour un émetteur dont la "
            "charge d'intérêts n'est pas dans nos concepts (RIO) : le taux mesuré "
            "reste servi à côté."
        ),
    ),
) -> dict[str, Any]:
    """WACC d'un titre, **chaque terme servi avec son origine**.

    Coût des fonds propres par le MEDAF : taux sans risque NOMMÉ et daté (le
    souverain 10 ans de la devise des COMPTES — Trésor US en USD, Bund
    allemand en EUR (rendement quotidien des titres fédéraux cotés à 9-10 ans,
    Bundesbank), parce que la zone euro n'a pas d'émetteur unique et que
    son agrégat de taux longs est une moyenne d'émetteurs de crédits
    différents), bêta CALCULÉ par régression (`/risk-metrics`, ajusté de
    Blume), prime de risque SOURCÉE.

    **La prime de risque est une hypothèse, jamais une mesure.** Elle est
    servie avec sa valeur, sa date, son auteur et sa méthode, et
    `equity_risk_premium` la surcharge.

    Coût de la dette : charges d'intérêts / dette MOYENNE, mesuré dans les
    comptes, servi à côté des rendements Moody's Baa/Aaa qui le recoupent et
    ne le remplacent jamais. Poids des fonds propres à la valeur de marché,
    dette à la valeur comptable, taux d'impôt effectif borné à [0 ; 50 %]
    exactement comme `/quality`.

    **`null` + raison quand un terme manque**, jamais un repli silencieux :
    RIO n'a pas de charge d'intérêts dans nos concepts (l'IFRS `FinanceCosts`
    est écarté à la source, plus large que la charge d'intérêts), donc son
    coût de la dette est `null`.

    Banques et assureurs (bilan non classé) : `not_applicable` avec sa raison,
    jamais un chiffre — même règle et même constante que `/quality`.

    **`value_creation_spread` : l'écart ROIC − WACC, en POINTS DE
    POURCENTAGE.** Le ROIC n'est pas recopié de `/quality`, il est appelé, donc
    les deux endpoints servent le même chiffre au dernier bit. Les deux bases
    sont NOMMÉES dans le champ `bases` plutôt que supposées connues : capital
    investi comptable de clôture d'un côté, fonds propres à la valeur de marché
    de l'autre ; exercice écoulé d'un côté, coût spot de l'autre. L'écart sort
    avec sa sensibilité à ±1 point de prime de risque, dont la totalité vit
    dans la jambe WACC. Trois refus nommés et disjoints — `roic_unavailable`,
    `wacc_unavailable`, `fiscal_year_mismatch` — et leur précédence est un
    champ. Sa couverture est plafonnée et structurellement nulle hors US :
    28,6 % du panel de référence la portent, contre 64,3 % pour le ROIC seul,
    parce que `/quality` est sorti de la gate US et que cette route ne l'est
    pas. Mesure : docs/phase0/roic-wacc-spread.md.

    US uniquement → 404 `out_of_coverage`, comme `/fundamentals/long`.
    """
    _require_us_coverage(symbol, "Coût du capital", reason=_SEC_DEPTH_REASON)
    edgar, yfsvc, risk, fred = _valuation_services(request)
    return await _valuation_envelope(
        symbol,
        "cost_of_capital",
        lambda s: valuation.get_cost_of_capital(
            s, edgar, yfsvc, risk, fred,
            equity_risk_premium=equity_risk_premium,
            cost_of_debt=cost_of_debt,
            bundesbank=getattr(request.app.state, "bundesbank", None),
        ),
    )


@router.get("/{symbol}/industry-reference")
async def get_industry_reference(symbol: str) -> dict[str, Any]:
    """Coût du capital et marges du secteur, prime de risque du pays (Damodaran).

    Recopié des classeurs d'Aswath Damodaran (NYU Stern), figés dans le dépôt :
    aucun appel réseau, rien de recalculé. Chaque bloc porte son auteur, son
    millésime, son fichier, son lien et son âge. Le secteur et le pays sont ceux
    que l'auteur donne à la société, et le tableau est celui de sa région
    (`us`, `europe`, `global`).

    Titre absent de sa liste, ou symbole passé à une autre société depuis → 200,
    blocs `null` et `unavailable_reason`, jamais un secteur deviné. Banques et
    courtiers : marges sans objet à `null`.

    `personal_only` est un marqueur, pas un verrou (`personal_only_enforced`).
    Mesures : `docs/phase0/references-damodaran.md`.
    """
    today = datetime.now(timezone.utc).date()
    return {
        "source": industry_reference.SOURCE,
        "data": industry_reference.build(symbol, today),
        "symbol": symbol.upper(),
        "family": "industry_reference",
    }


@router.get("/{symbol}/dcf")
async def get_discounted_cash_flow(
    request: Request,
    symbol: str,
    horizon_years: int = Query(
        dcf.HORIZON_DEFAULT,
        description="Période explicite : 5 ou 10 ans. Le choix est servi dans `params`.",
    ),
    terminal_growth: float | None = Query(
        None, ge=dcf.TERMINAL_GROWTH_MIN, le=dcf.ERP_MAX,
        description=(
            "Croissance perpétuelle **en FRACTION** (0.02 = 2 %). Plafonnée par le "
            "taux sans risque servi, et le plafonnement SE VOIT dans la réponse "
            "(`capped_by_risk_free`, `risk_free_cap`) — c'est pourquoi ce "
            "paramètre-ci n'a pas la garde d'ambiguïté de D269 : une valeur trop "
            "haute y est déjà écrêtée visiblement, et une garde refuserait des "
            "valeurs que la route traite correctement."
        ),
    ),
    equity_risk_premium: float | None = Query(
        None, ge=dcf.ERP_MIN, le=dcf.ERP_MAX,
        description=(
            "Prime de risque actions imposée, **en FRACTION** : 0.0379 vaut 3,79 %. "
            "Bornée à [0 ; 0.20], donc sans ambiguïté possible."
        ),
    ),
    cost_of_debt: float | None = Query(
        None, ge=0.0, le=0.5,
        description=(
            "Coût de la dette imposé, **en FRACTION** : 0.037 vaut 3,7 %. Borné à "
            "[0 ; 0.50] — la borne haute est elle-même la limite de lisibilité."
        ),
    ),
    revenue_growth: float | None = Query(
        None, ge=-0.5, le=1.0,
        description=(
            "Croissance du chiffre d'affaires du scénario CENTRAL, **en FRACTION "
            "par an** : 0.02 vaut 2 %. Une valeur de |v| ≥ 0.5 est refusée en 422 "
            "comme ambiguë (D269) — saisie telle quelle, « 1 » vaudrait 100 % par "
            "an sur toute la période. Les scénarios bas et haut restent à ∓3 "
            "points de celui-ci."
        ),
    ),
    operating_margin: float | None = Query(
        None, ge=-1.0, le=1.0,
        description=(
            "Marge opérationnelle du scénario central, **en FRACTION** : 0.28 vaut "
            "28 %. Une valeur de |v| ≥ 0.5 est refusée en 422 comme ambiguë (D269)."
        ),
    ),
    capex_pct_of_revenue: float | None = Query(
        None, ge=0.0, le=1.0,
        description=(
            "Capex / chiffre d'affaires du scénario central, **en FRACTION** : 0.22 "
            "vaut 22 %. Une valeur de |v| ≥ 0.5 est refusée en 422 comme ambiguë "
            "(D269) — et le coût de ce refus sur ce paramètre-ci n'est PAS mesuré, "
            "un capex au-dessus de 50 % du chiffre d'affaires existant réellement."
        ),
    ),
    include_working_capital: bool = Query(
        False,
        description=(
            "Fait entrer la variation du besoin en fonds de roulement DANS le flux "
            "libre : `FCFF = EBIT×(1−t) + D&A − capex − ΔBFR`. Défaut `false`, et "
            "ce défaut est mesuré, pas frileux "
            "(`docs/phase0/working-capital-univers.md`) — le terme déplace le flux "
            "de −10,5 % en médiane mais n'est calculable que pour 49,8 % des "
            "émetteurs dont le FCFF l'est, donc en faire le défaut ferait porter au "
            "même champ deux définitions selon la couverture. Le ΔBFR est servi et "
            "chiffré dans les DEUX cas (`free_cash_flow.working_capital`), et "
            "`params.flow_definition` dit laquelle des deux définitions a servi. "
            "Chez un émetteur SANS ΔBFR calculable, la raison servie est "
            "`working_capital_change_unavailable_for_fiscal_year` même ici en "
            "`false` : la donnée absente gagne sur la décision."
        ),
    ),
    working_capital_pct_of_revenue: float | None = Query(
        None, ge=-1.0, le=1.0,
        description=(
            "ΔBFR / chiffre d'affaires du scénario central, **en FRACTION** : 0.01 "
            "vaut 1 %. Une valeur de |v| ≥ 0.5 est refusée en 422 (D269). N'a d'effet "
            "que si `include_working_capital=true`. Sans lui, la moyenne des cinq "
            "derniers exercices est utilisée — un ΔBFR d'un seul exercice est un "
            "événement, pas un régime."
        ),
    ),
) -> dict[str, Any]:
    """DCF **INVERSÉ d'abord**, DCF direct FCFF ensuite. Jamais un objectif de cours.

    **Le DCF inversé passe devant parce qu'il n'affirme aucune valeur** : à
    partir du cours, de la structure de capital et du WACC, il rend la
    croissance du flux de trésorerie disponible que le cours actuel suppose sur
    la période explicite, et la compare à la croissance RÉELLEMENT observée du
    chiffre d'affaires et du flux libre (`history_comparison`). C'est la
    lecture par défaut.

    Le **DCF direct FCFF** vient en second, avec trois scénarios (bas /
    central / haut) dont les hypothèses sont SERVIES (`assumption_rules`) et
    modifiables par paramètre : croissance, marge, capex. Il rend la valeur par
    action et la marge de sécurité, c'est-à-dire l'écart arithmétique entre la
    valeur du modèle et le cours — un écart, pas un conseil.

    **Toute valeur est servie avec sa sensibilité** (`sensitivity`) : la grille
    3×3 dit ce que deviennent le WACC, la croissance implicite et la valeur par
    action à ±1 point de prime de risque et ±1 point de croissance perpétuelle.
    Un résultat qui change de sens d'une cellule à l'autre dépend de
    l'hypothèse, pas de la société.

    **Le besoin en fonds de roulement est MESURÉ, servi, et hors du flux par
    défaut** — `include_working_capital=true` le fait entrer. Les deux moitiés
    de cette règle sont mesurées sur l'univers
    (`docs/phase0/working-capital-univers.md`) : inclure le ΔBFR déplace le flux
    de **−10,5 %** en médiane (Q1 −34,8 %, Q3 1,9 %) et **67,9 %** des émetteurs
    bougent de plus de 10 %, donc le terme est servi et chiffré
    (`free_cash_flow.working_capital` : la valeur, son sens, les deux flux, le
    déplacement en %) ; mais il n'est calculable que pour **49,8 %** des
    émetteurs dont le FCFF l'est, donc il n'est pas le défaut.
    `params.flow_definition` nomme toujours la définition qui a servi, et la
    couverture est donnée exercice par exercice
    (`fiscal_years_with_working_capital_change`, qui ne porte PAS le nom
    `years_available` du niveau du dessus : celui-là compte les exercices avec
    un chiffre d'affaires).

    Banques et assureurs : `not_applicable` + raison, jamais un chiffre. US
    uniquement → 404 `out_of_coverage`. `horizon_years` hors {5, 10} → 422
    avant tout appel.
    """
    _refuse_an_ambiguous_fraction(
        revenue_growth=revenue_growth,
        operating_margin=operating_margin,
        capex_pct_of_revenue=capex_pct_of_revenue,
        working_capital_pct_of_revenue=working_capital_pct_of_revenue,
    )
    _check_horizon(horizon_years)
    _require_us_coverage(symbol, "DCF", reason=_SEC_DEPTH_REASON)
    edgar, yfsvc, risk, fred = _valuation_services(request)
    return await _valuation_envelope(
        symbol,
        "dcf",
        lambda s: valuation.get_dcf(
            s, edgar, yfsvc, risk, fred,
            horizon_years=horizon_years,
            terminal_growth=terminal_growth,
            equity_risk_premium=equity_risk_premium,
            cost_of_debt=cost_of_debt,
            revenue_growth=revenue_growth,
            operating_margin=operating_margin,
            capex_pct_of_revenue=capex_pct_of_revenue,
            working_capital_pct_of_revenue=working_capital_pct_of_revenue,
            include_working_capital=include_working_capital,
            bundesbank=getattr(request.app.state, "bundesbank", None),
        ),
    )


@router.get("/{symbol}/equity-valuation")
async def get_equity_valuation(
    request: Request,
    symbol: str,
    d0_basis: str = Query(
        "ttm", pattern="^(ttm|regular)$",
        description=(
            "Base du dividende de référence D₀ : `ttm` (somme des versements "
            "détachés sur un an) ou `regular` (dernier versement × fréquence). "
            "Les deux valeurs sont toujours servies dans `dividends`."
        ),
    ),
    stage_one_growth: float | None = Query(
        None, ge=-0.5, le=1.0,
        description=(
            "Croissance du dividende de l'étape 1 du modèle à deux étapes, en "
            "fraction. Défaut : la croissance du dividende sur 5 ans servie."
        ),
    ),
    stage_one_years: int = Query(
        5, description="Durée de l'étape 1 : 5 ou 10 ans."
    ),
    terminal_growth: float | None = Query(
        None, ge=dcf.TERMINAL_GROWTH_MIN, le=dcf.ERP_MAX,
        description="Croissance perpétuelle (étape 2), plafonnée par le taux sans risque.",
    ),
    equity_risk_premium: float | None = Query(
        None, ge=dcf.ERP_MIN, le=dcf.ERP_MAX,
        description=(
            "Prime de risque actions imposée, **en FRACTION** : 0.0379 vaut 3,79 %. "
            "Bornée à [0 ; 0.20], donc sans ambiguïté possible."
        ),
    ),
) -> dict[str, Any]:
    """DDM (Gordon inversé d'abord, Gordon, deux étapes) et residual income.

    Mesures et règles : `docs/phase0/ddm-residual-income.md` §5. **Le Gordon
    inversé passe devant** : ±1 point de croissance déplace la valeur de
    Gordon de 34,6 % en médiane, donc la valeur directe n'est servie qu'avec
    sa grille à 1, 2 et 3 %. **Le coût des fonds propres (MEDAF) est servi
    aussi sur un bilan non classé** — banques, assureurs —, que
    `/cost-of-capital` refuse en bloc parce que le WACC y est sans objet.

    Residual income à croissance nulle : `B₀ + (BPA₁ − r·B₀) / r`, BPA₁ daté
    de son exercice, valeur servie avec son signe. Déposant 20-F ou 40-F :
    `foreign_private_issuer_adr_ratio_unknown`, comme `/dcf`.

    Multiples justifiés (`justified_multiples`, forme v2, R38-1) : mesures
    dans `docs/phase0/multiples-justifies.md` §5. Croissances implicites
    d'abord, puis les grilles du P/B (0 à 3 %) et du P/E en avant (1 à
    3 %) ; aucune croissance par défaut (la croissance durable dépassait r
    sur 6 distributeurs sur 6).

    US uniquement → 404 `out_of_coverage`. `stage_one_years` hors {5, 10} →
    422 avant tout appel.
    """
    if stage_one_years not in equity_models.STAGE_ONE_YEARS_ALLOWED:
        raise HTTPException(
            422,
            "stage_one_years doit valoir "
            + " ou ".join(str(n) for n in equity_models.STAGE_ONE_YEARS_ALLOWED),
        )
    _require_us_coverage(
        symbol, "DDM et residual income",
        reason=(
            "le coût des fonds propres et les fonds propres par action sont lus "
            "sur le même chemin SEC que `/cost-of-capital`."
        ),
    )
    edgar, yfsvc, risk, fred = _valuation_services(request)
    return await _valuation_envelope(
        symbol,
        "equity_valuation",
        lambda s: valuation.get_equity_valuation(
            s, edgar, yfsvc, risk, fred, getattr(request.app.state, "fmp", None),
            d0_basis=d0_basis,
            stage_one_growth=stage_one_growth,
            stage_one_years=stage_one_years,
            terminal_growth=terminal_growth,
            equity_risk_premium=equity_risk_premium,
            bundesbank=getattr(request.app.state, "bundesbank", None),
        ),
    )


# ---------------------------------------------------------------------------
# Agrégat glissant (TTM) — ajouté en FIN de fichier, cf. `docs/ttm-non-us.md`.


@router.get("/{symbol}/fundamentals/ttm")
async def get_fundamentals_ttm(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Agrégat glissant (TTM) des 19 concepts de FLUX, **avec la preuve de sa fenêtre**.

    DIX-NEUF CONCEPTS, PAS TRENTE-SEPT. Les 37 concepts de `/fundamentals/long`
    se partagent en 19 de flux (`period_type: "duration"`) et 18 d'instant
    (bilan). Un agrégat glissant n'existe que pour les premiers : la source
    n'expose aucun bilan TTM, et en inventer un exigerait de choisir une date
    d'arrêté. Les concepts de bilan restent servis par `/fundamentals/long`.

    UNE SEULE PÉRIODE, JAMAIS UNE SÉRIE. `period_end` porte l'arrêté servi par
    la source. Il n'y a aucune profondeur ici, donc rien à comparer dans le
    temps depuis ce payload.

    **LA SOURCE NE DÉCLARE PAS LA DURÉE QU'ELLE COUVRE, ET LE DÉPÔT LA VÉRIFIE
    LUI-MÊME.** Chaque concept porte un bloc `window` : le rythme de publication
    lu dans les états intermédiaires (`cadence_months`), les périodes réellement
    sommées (`periods_used`), celles qui manquent (`periods_missing`), la somme
    (`interim_aggregate`), l'écart relatif, et surtout `window.status`. NEUF statuts,
    nommés et DISJOINTS : `verified_against_interim_periods`,
    `interim_aggregate_diverges_from_ttm`, `no_interim_statement_available` (émetteur
    semestriel, aucun cadre intermédiaire), `concept_absent_from_interim_statement`
    (cadre présent, POSTE absent — ce n'est pas le même refus),
    `interims_older_than_ttm_cutoff`, `interim_period_missing_from_window`,
    `interim_cadence_unreadable`,
    `concept_not_verifiable_by_period_aggregation` (poste PAR ACTION : le BPA
    glissant est le quotient de deux agrégats, pas l'agrégat d'une période, et
    le nombre d'actions bouge pendant la fenêtre — la somme des BPA
    trimestriels manque de 0,95 % sur `INTC` à 3,12 % sur `6758.T`, donc cette
    fenêtre n'est PAS démontrée et ne peut pas l'être par agrégation),
    `no_ttm_value_served`.
    **`months_covered` ne vaut 12 que quand la fenêtre est PROUVÉE** — ailleurs
    il est `null`, parce qu'une durée supposée vaut un chiffre inventé.

    LIRE `window.status` AVANT LE CHIFFRE. Mesuré le 2026-10-04, sur 43 cotations
    et 4 postes (`docs/phase0/ttm-non-us.md`) : la fenêtre est prouvée sur 103
    cellules sur 172, invérifiable faute de période intermédiaire sur 37 sur
    172, trouée sur 11 sur 172, en retard sur 10 sur 172, et divergente sur 1
    sur 172. **La cotation qui justifiait ce chantier est la plus faible du
    panel** : `RIO.L` publie par semestre, Yahoo n'en sert aucun cadre
    trimestriel, et aucune de ses fenêtres n'est vérifiable.

    DEVISE DE PUBLICATION, JAMAIS CONVERTIE. `reporting_currency`,
    `quote_currency` et `currency_basis` comme sur `/fundamentals/long` ; chaque
    concept porte son `unit`. La sous-unité (GBp face à GBP, facteur 100) n'est
    **pas** un taux de change. Limite qu'on ne peut pas lever : la devise vient
    d'un champ unique par émetteur, sans dimension par période.

    `equals_last_annual` dit quand le TTM ne vaut rien de plus que l'exercice
    clos — ce qui est arithmétiquement normal quand l'exercice vient de clore,
    et vrai sur 27 cellules sur 172 du panel mesuré.

    DEUX REFUS, ET ILS NE SE CONFONDENT PAS. Une cotation dont la source ne sert
    aucune valeur sort en 404 « ticker introuvable », comme `/fundamentals/long`
    — jamais un 200 avec 19 concepts vides. Un cadre de flux vide alors que le
    compte de résultat répond sort en 200, avec les concepts de flux à `null` et
    la raison `ttm_cashflow_frame_empty` : mesuré sur 2 cotations sur 31 hors US.

    Aucun ratio, aucune croissance, aucun verdict : la route relaie et vérifie.
    """
    _, _, yfsvc = services
    return await _route(
        symbol,
        "fundamentals_ttm",
        fmp_func=None,
        edgar_func=None,
        yf_func=(
            (lambda s: yfsvc.get_fundamentals_ttm(s)) if yfsvc is not None else None
        ),
    )


# ---------------------------------------------------------------------------
# Témoin trimestriel 10-Q (R2-2) — `docs/phase0/trimestriels-10q-apparies.md`.

#: Profondeur : 12 fins de trimestre par défaut, 80 au plus. Mesuré sur les
#: vingt émetteurs de R2-0 et R2-0b au format servi : 17 Ko à 12 au pire
#: (MSFT), 100 Ko à 80, qui couvre l'historique entier de chacun (74 fins au
#: plus) sous le plafond MCP de 200 Ko.
#: `python -m scripts.measure_trimestriels_10q_taille`.
QUARTERS_10Q_DEFAULT = 12
QUARTERS_10Q_MAX = 80


@router.get("/{symbol}/fundamentals/quarters")
async def get_fundamentals_quarters(
    symbol: str,
    quarters: int = Query(
        QUARTERS_10Q_DEFAULT, ge=1, le=QUARTERS_10Q_MAX,
        description="Fins de trimestre servies par concept, les plus récentes.",
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Trimestres lus dans les 10-Q de la SEC : un TÉMOIN, servi à côté de Yahoo.

    Cinq postes, ceux que R2-0b a appariés à une ligne Yahoo : chiffre
    d'affaires, résultat net, résultat d'exploitation, résultat avant impôt,
    flux de trésorerie d'exploitation. Chaque point porte sa fin, son tag
    us-gaap, son formulaire, sa date de dépôt et son accession.

    **Déclaré seulement.** Un trimestre 10-Q déposé est servi (`mode:
    "reported"`), recoupé par son neuf-mois (`nine_month_check`). Trois cas
    sont nommés à `null` avec leur raison, jamais comblés :
    `fourth_quarter_not_computed` (aucun 10-Q ne porte le quatrième trimestre,
    et « année − neuf mois » ne concorde qu'à 89,28 %), `derived_ytd_not_validated`
    (différence de cumuls, non validée), `scale_refused` (triplet saisi en
    milliers, la valeur déposée est servie dans `value_filed`). **Donc aucun
    TTM ne se somme ici.**

    `days` est la durée du trimestre, bornes comprises. `long_quarter: true` :
    premier trimestre de 16 semaines (Kroger, Albertsons, CAVA), à ne pas
    comparer aux trois autres, de 12.

    Le chiffre d'affaires 10-Q d'une pétrolière, d'une banque ou d'un service
    public n'est pas celui de Yahoo (autres revenus compris) : le tag le dit.

    `cik_source` dit de quelle entité viennent les points. Un ticker dont le
    CIK de la table ne porte aucun rapport annuel (`XOM` depuis sa holding) est
    FUSIONNÉ avec l'entité qui dépose les comptes : chaque point porte alors
    son `cik`, et `cik_source.overlap` compte les trimestres communs aux deux
    (un seul en désaccord, et rien n'est fusionné).

    `quarters` : 1 à 80 fins par concept, 12 par défaut ;
    `quarter_ends_available` dit ce que la coupe laisse derrière. Un émetteur
    hors us-gaap ou hors dollar : 200, `available: false`,
    `reason: "not_us_gaap_usd"`. Non-US → 404 `out_of_coverage`.
    """
    _require_us_coverage(symbol, "Trimestres 10-Q")
    _, edgar, _ = services

    async def _fetch(s: str) -> dict[str, Any]:
        # La coupe s'applique APRÈS le cache : `quarters` n'entre pas dans la clé.
        return xbrl_quarters.limit_depth(await edgar.get_quarters_10q(s), quarters)

    return await _route(
        symbol,
        "fundamentals_quarters_10q",
        fmp_func=None,
        edgar_func=_fetch,
        yf_func=None,
    )


# ---------------------------------------------------------------------------
# Fondamentaux tels que connus à une date (R121-1) —
# `docs/phase0/r121-pit-companyfacts.md`.


@router.get("/{symbol}/fundamentals/as-of")
async def get_fundamentals_as_of(
    symbol: str,
    as_of: date = Query(
        ..., alias="date",
        description="Date passée (AAAA-MM-JJ) : seuls les dépôts faits ce jour-là ou avant comptent.",
    ),
    years: int = Query(
        xbrl_pit.DEFAULT_YEARS, ge=1, le=xbrl_pit.MAX_YEARS,
        description="Exercices servis par concept, les plus récents connus à la date.",
    ),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Les fondamentaux annuels TELS QU'ON LES CONNAISSAIT à une date passée.

    Un fait compte si son dépôt est daté au plus tard de `date` (`rule:
    "filed <= as_of"`). Mêmes 37 concepts que `/fundamentals/long`, même
    extracteur, donc la balise se choisit exercice par exercice. Chaque point
    porte sa valeur, son exercice, sa fin, son dépôt, son accession, son
    formulaire et sa balise, puis `today_status` : `same`, `revised` (le
    chiffre servi aujourd'hui pour le même exercice est dans `today`) ou
    `absent_today`.

    Mesuré à R121-0 : RIO, résultat part du groupe 2021 = 21 094 M$ connu le
    2022-03-15, 21 115 M$ servi aujourd'hui (20-F de 2024).

    Rien de connu à la date : 200 avec `annual_reports_known: 0` et une
    `reason` — `not_yet_public` (aucun rapport annuel encore déposé),
    `before_xbrl` (un rapport existait, hors XBRL), `index_does_not_reach_date`,
    `index_unavailable`. Un concept vide alors que des rapports étaient connus :
    `reason: "not_reported_by_date"`. `next_annual_report` dit le premier dépôt
    après la date. Date future : 422. Non-US : 404 `out_of_coverage`.
    """
    _require_us_coverage(symbol, "Fondamentaux à une date")
    if as_of > date.today():
        raise HTTPException(422, "`date` doit être passée : la règle point-in-time ne voit pas l'avenir")
    _, edgar, _ = services

    async def _fetch(s: str) -> dict[str, Any]:
        return await edgar.get_fundamentals_as_of(s, as_of.isoformat(), years)

    return await _route(
        symbol,
        "fundamentals_as_of",
        fmp_func=None,
        edgar_func=_fetch,
        yf_func=None,
    )

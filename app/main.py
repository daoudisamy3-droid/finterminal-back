"""Point d'entrée FastAPI de FinTerminal Backend."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import config
from app.cache import Cache
from app.db import database as db_module
from app.db.database import close_db, init_db
from app.exceptions import (
    CIKWithoutXBRLFactsError,
    EntityWithoutXBRLFactsError,
    HistoryTruncatedError,
    OutOfCoverageError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.mcp_server import attach as attach_mcp
from app.oauth_wiring import attach_oauth
from app.mcp_server import running as mcp_running
from app.middleware import (
    ImportBodyLimitMiddleware,
    OAuthBodyLimitMiddleware,
    SharedKeyMiddleware,
)
from app.models.responses import ErrorResponse
from app.quote_symbol import QuoteSymbolMiddleware
from app.routes.discovery import router as discovery_router
from app.routes.macro_bis import router as macro_bis_router
from app.routes.estimate_revisions import router as estimate_revisions_router
from app.routes.exclusions import router as exclusions_router
from app.routes.fails_to_deliver import router as fails_to_deliver_router
from app.routes.fund import router as fund_router
from app.routes.goal import router as goal_router
from app.routes.halal import router as halal_router
from app.routes.halal_etf_costs import router as halal_etf_costs_router
from app.routes.islamic_funds import router as islamic_funds_router
from app.routes.shariah_ratios import router as shariah_ratios_router
from app.routes.research import router as research_router
from app.routes.short_positions import router as short_positions_router
from app.routes.auth import router as auth_router
from app.routes.health import router as health_router
from app.routes.macro import router as macro_router
from app.routes.treasury import router as treasury_router
from app.routes.imf_fiscal import router as imf_fiscal_router
from app.routes.eia_coal import router as eia_coal_router
from app.routes.climat_oni import router as climat_oni_router
from app.routes.fao_food_prices import router as fao_food_prices_router
from app.routes.faostat_production import router as faostat_production_router
from app.routes.usgs_minerals import router as usgs_minerals_router
from app.routes.futures_curve import router as futures_curve_router
from app.routes.etats_petrole_gaz import router as etats_petrole_gaz_router
from app.routes.markets import router as markets_router
from app.routes.offexchange_short_share import router as offexchange_short_share_router
from app.routes.agenda import router as agenda_router
from app.routes.morning import router as morning_router
from app.routes.oauth_consent import router as oauth_consent_router
from app.routes.portfolio import router as portfolio_router
from app.routes.presented_statements import router as presented_statements_router
from app.routes.revenue_segments import router as revenue_segments_router
from app.routes.screener import router as screener_router
from app.routes.screener_global import router as screener_global_router
from app.routes.tenk_sections import router as tenk_sections_router
# `SOURCES_UNAVAILABLE_DETAIL` est PARTAGÉ avec `_route`, pas recopié : deux
# définitions du même message finiraient par diverger, et deux routes qui
# répondent différemment à la même panne est précisément le défaut que les
# handlers ci-dessous corrigent. Il était privé (`_SOURCES_UNAVAILABLE_DETAIL`)
# jusqu'à ce qu'un second lecteur en ait besoin.
from app.routes.ticker import SOURCES_UNAVAILABLE_DETAIL
from app.routes.ticker import router as ticker_router
from app.routes.watchlist import router as watchlist_router
from app.services import sec_entity, truncated_history, yahoo_splits
from app.services.atlantafed import AtlantaFedClient
from app.services.worldbank import WorldBankClient
from app.services.gpr import GprClient
from app.services.industry_recessions import FrenchClient
from app.services.cboe import CboeClient
from app.services.cftc import CftcClient
from app.services.eia import EiaClient
from app.services.bundesbank import BundesbankClient
from app.services.research_signals import ResearchSignalsClient
from app.services.short_positions_intl import ShortPositionsIntlClient
from app.services.ecb import EcbClient
from app.services.edgar import EDGARService
from app.services.finnhub import FinnhubClient
from app.services.finra import FinraService
from app.services.fmp import FMPService
from app.services.fred import FredClient
from app.services.fx import FXService
from app.services.macro_prewarm import prewarm_loop, should_prewarm
from app.services import source_call_hours
from app.services.source_calls import REGISTRY as SOURCE_CALLS
from app.services.multpl import MultplClient
from app.services.nyfed import NyFedClient
from app.services.fomc import FomcClient
from app.services.portwatch import PortWatchClient
from app.services.portfolio_service import PortfolioService
from app.services.portfolio_stress import PortfolioStressService
from app.services.risk import RiskService
from app.services.twelvedata import TwelveDataClient
from app.log_redaction import install_secret_redaction
from app.services.esef_client import EsefClient
from app.services.yahoo_discovery import YahooDiscoveryService
from app.services.yahoo_splits import YahooSplitsClient
from app.services.yahoo_global_screener import YahooGlobalScreener
from app.services.yfinance_service import YFinanceService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
# Juste après `basicConfig`, et avant tout appel sortant : `httpx` journalise
# l'URL complète, et FMP prend sa clé en query string. Cf. `app/log_redaction`.
install_secret_redaction()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise cache et services au démarrage, les ferme à l'arrêt."""
    cache = Cache()
    await cache.connect()
    app.state.cache = cache

    app.state.fmp = FMPService(api_key=config.FMP_API_KEY, cache=cache)
    app.state.edgar = EDGARService(
        user_agent=config.SEC_EDGAR_USER_AGENT, cache=cache
    )
    app.state.yfinance = YFinanceService(cache=cache)

    app.state.finnhub = FinnhubClient(api_key=config.FINNHUB_API_KEY, cache=cache)
    app.state.fred = FredClient(api_key=config.FRED_API_KEY, cache=cache)
    app.state.twelvedata = TwelveDataClient(
        api_key=config.TWELVEDATA_API_KEY, cache=cache
    )
    app.state.ecb = EcbClient(cache=cache)
    # Bundesbank : le Bund 10 ans quotidien, second objet de la feuille courbe.
    # Autre hôte que la BCE, autre forme SDMX (JSON 1.0), budget de débit
    # propre — cf. `app/services/bundesbank.py`.
    app.state.bundesbank = BundesbankClient(cache=cache)
    # Catalogue des signaux de la litterature (P18). Hote tiers, budget de
    # debit propre, et la licence CC BY-4.0 part dans chaque reponse.
    app.state.research_signals = ResearchSignalsClient(cache=cache)
    # Positions vendeuses agrégées hors US : deux autorités, deux budgets
    # propres, et un seul registre muet n'emporte pas l'autre.
    app.state.short_positions_intl = ShortPositionsIntlClient(cache=cache)
    app.state.finra = FinraService(cache=cache)
    # CFTC : sans clé, jeton d'application optionnel (`CFTC_APP_TOKEN`).
    app.state.cftc = CftcClient(cache=cache)
    # NY Fed : positions des primary dealers, sans clé (R55-0).
    app.state.nyfed = NyFedClient(cache=cache)
    # FMI PortWatch : détroits et ports, sans clé (R60-0).
    app.state.portwatch = PortWatchClient(cache=cache)
    # Federal Reserve Board : documents du FOMC, sans clé (R63-0).
    app.state.fomc = FomcClient(cache=cache)
    # EIA : les rapports hebdomadaires de `ir.eia.gov` ne demandent aucune
    # clé ; `EIA_API_KEY` n'ouvre que l'API v2, donc l'historique, donc la
    # moyenne 5 ans côté pétrole. Absente, le client est construit quand même.
    app.state.eia = EiaClient(cache=cache)
    # Cboe : courbe des futures VIX, indices de volatilité, SKEW. Aucune clé,
    # session `curl_cffi` paresseuse (`app/services/cboe.py`).
    app.state.cboe = CboeClient(cache=cache)
    # Atlanta Fed : classeur GDPNow (palmarès, évolution). Aucune clé, session
    # `curl_cffi` paresseuse (`app/services/atlantafed.py`).
    app.state.atlantafed = AtlantaFedClient(cache=cache)

    # Pink Sheet de la Banque mondiale (Parallèle P14). L'URL du classeur
    # n'est pas configurée : elle est DÉCOUVERTE sur la page, parce que trois
    # identifiants de document répondent 200 et deux sont périmés d'un an ou
    # deux (`docs/phase0/parallele-pink-sheet.md` §1).
    app.state.worldbank = WorldBankClient(cache=cache)
    # Risque géopolitique, fichiers publics des auteurs (R69-1).
    app.state.gpr = GprClient(cache=cache)
    # Douze industries de Kenneth French, sans clé (R82-3).
    app.state.french = FrenchClient(cache=cache)

    # Découverte par le haut (secteurs, industries, recherche, écrans Yahoo).
    # Aucune clé : l'API interne de Yahoo n'en demande pas. Sa session
    # `curl_cffi` est construite paresseusement — le boot ne paie rien pour un
    # service que la plupart des requêtes n'appellent pas.
    app.state.yahoo_discovery = YahooDiscoveryService(cache=cache)
    # Screener MONDIAL (`/api/v1/screener/global`). Même API interne que
    # `yahoo_discovery` et même doctrine : session paresseuse, aucune clé,
    # ne lève jamais. Un service SÉPARÉ et non une méthode de plus sur le
    # précédent : `yahoo_discovery` part d'un secteur et arrive à des
    # titres US, celui-ci part d'une place hors US et arrive à une
    # présélection (cf. `docs/global-screener.md`).
    app.state.yahoo_global_screener = YahooGlobalScreener(cache=cache)
    # Splits à venir (R57-1) : calendrier interne de Yahoo, cookie + `crumb`,
    # session `curl_cffi` paresseuse, ne lève jamais.
    app.state.yahoo_splits = YahooSplitsClient(cache=cache)
    # ESEF (R91) : rapports annuels européens balisés, aucune clé. DEUX
    # fournisseurs dans un seul service — filings.xbrl.org et GLEIF —, donc
    # DEUX limiteurs, jamais celui d'un régulateur. Session paresseuse, ne
    # lève jamais, en-tête générique sans aucune coordonnée.
    app.state.esef = EsefClient(cache=cache)
    # multpl : HTML scrapé, aucune clé, budget de débit propre.
    app.state.multpl = MultplClient(cache=cache)

    app.state.fx = FXService(cache=cache, ecb=app.state.ecb)
    app.state.portfolio = PortfolioService(
        cache=cache, fx=app.state.fx, yfinance=app.state.yfinance
    )
    # RiskService ne possède aucun client réseau propre (il emprunte yfinance
    # et ecb) : rien à fermer au shutdown.
    app.state.risk = RiskService(
        cache=cache, yfinance=app.state.yfinance, ecb=app.state.ecb
    )
    # Même composition, même absence de client propre : `PortfolioStressService`
    # emprunte yfinance et ecb, donc rien à fermer au shutdown. Un service
    # composé n'appelle pas `close()` sur ses dépendances, sinon elles seraient
    # fermées deux fois.
    app.state.portfolio_stress = PortfolioStressService(
        cache=cache, yfinance=app.state.yfinance, ecb=app.state.ecb
    )
    await init_db()

    for name, present in (
        ("finnhub", config.FINNHUB_API_KEY is not None),
        ("fred", config.FRED_API_KEY is not None),
        ("twelvedata", config.TWELVEDATA_API_KEY is not None),
    ):
        if not present:
            logger.warning("%s désactivé : clé API absente", name)

    logger.info(
        "FinTerminal Backend démarré (fmp=%s, yfinance=%s, edgar=%s, cache=%s, "
        "finnhub=%s, fred=%s, twelvedata=%s, finra=%s, cftc=%s, eia=%s)",
        config.FMP_API_KEY is not None,
        True,
        config.SEC_EDGAR_USER_AGENT is not None,
        cache.enabled,
        config.FINNHUB_API_KEY is not None,
        config.FRED_API_KEY is not None,
        config.TWELVEDATA_API_KEY is not None,
        # FINRA fonctionne sans credentials : on logge le MODE, pas la
        # présence d'une clé, pour ne pas laisser croire à une source
        # désactivée là où l'accès anonyme suffit.
        "authentifié" if app.state.finra.authenticated else "anonyme",
        # Même logique pour la CFTC : le jeton ne conditionne pas l'accès.
        "jeton" if app.state.cftc.authenticated else "anonyme",
        # EIA : les rapports sont servis dans les deux cas. On logge donc ce
        # que la clé change RÉELLEMENT — l'API v2 — et non « EIA désactivée »,
        # qui serait faux.
        "rapports+api_v2" if app.state.eia.api_v2_enabled else "rapports",
    )

    # Préchauffage de la macro étendue. La tâche est CRÉÉE, jamais attendue :
    # les 7 groupes à froid coûtent 28,7 s et le healthcheck Railway n'a pas
    # 28,7 s. Elle ne part pas du tout sans Redis ni sans clé FRED — cf.
    # `app/services/macro_prewarm.py` pour les quatre gardes.
    prewarm_task: asyncio.Task[None] | None = None
    prewarm_on, prewarm_reason = should_prewarm(
        app.state.fred, cache, enabled=config.MACRO_PREWARM_ENABLED
    )
    logger.info("Préchauffage macro : %s", prewarm_reason)
    if prewarm_on:
        prewarm_task = asyncio.create_task(
            prewarm_loop(
                app.state.fred,
                first_delay=config.MACRO_PREWARM_FIRST_DELAY_SECONDS,
                spacing=config.MACRO_PREWARM_GROUP_SPACING_SECONDS,
                cycle=config.MACRO_PREWARM_CYCLE_SECONDS,
            ),
            name="macro-prewarm",
        )

    # D310-2a : les compteurs des sources, gardés à chaque heure pleine. Même
    # forme que le préchauffage — créée, jamais attendue. Sans base, elle ne
    # part pas : elle n'aurait nulle part où écrire.
    source_hours_task: asyncio.Task[None] | None = None
    source_hours = source_call_hours.HourlyPersister(
        SOURCE_CALLS, started_at=datetime.now(timezone.utc)
    )
    if db_module.AsyncSessionLocal is not None:
        source_hours_task = asyncio.create_task(
            source_call_hours.persist_loop(
                source_hours, lambda: db_module.AsyncSessionLocal
            ),
            name="source-call-hours",
        )

    # Un serveur MCP NEUF par cycle de vie, jamais un singleton de module :
    # son gestionnaire de session refuse d'être relancé deux fois sur la même
    # instance. Cf. `app/mcp_server.py`.
    async with mcp_running():
        yield

    # Annulation AVANT la fermeture des clients : la tâche appelle FRED, et
    # fermer le client httpx sous elle lui ferait lever au lieu de s'arrêter.
    # On attend qu'elle soit réellement finie — `cancel()` ne fait que poser la
    # demande, et un `close()` émis dans la foulée courrait contre elle.
    if prewarm_task is not None:
        prewarm_task.cancel()
        try:
            await prewarm_task
        except asyncio.CancelledError:
            pass

    # La dernière fenêtre AVANT `close_db` : une fusion redémarre le service,
    # et sans elle l'heure entamée serait perdue à chaque déploiement.
    if source_hours_task is not None:
        source_hours_task.cancel()
        try:
            await source_hours_task
        except asyncio.CancelledError:
            pass
        await source_call_hours.shutdown_flush(
            source_hours, db_module.AsyncSessionLocal
        )

    await app.state.fmp.close()
    await app.state.edgar.close()
    await app.state.yfinance.close()
    await app.state.finnhub.close()
    await app.state.fred.close()
    await app.state.twelvedata.close()
    await app.state.ecb.close()
    await app.state.bundesbank.close()
    await app.state.research_signals.close()
    await app.state.short_positions_intl.close()
    await app.state.finra.close()
    await app.state.cftc.close()
    await app.state.nyfed.close()
    await app.state.portwatch.close()
    await app.state.fomc.close()
    await app.state.eia.close()
    await app.state.cboe.close()
    await app.state.atlantafed.close()
    await app.state.worldbank.close()
    await app.state.gpr.close()
    await app.state.french.close()
    await app.state.yahoo_discovery.close()
    await app.state.yahoo_global_screener.close()
    await app.state.yahoo_splits.close()
    await app.state.esef.close()
    await app.state.multpl.close()
    await app.state.fx.close()
    await close_db()
    await app.state.cache.close()


app = FastAPI(
    title="FinTerminal Backend",
    version="0.1.0",
    description="API d'analyse financière multi-source (FMP, SEC EDGAR, yfinance).",
    lifespan=lifespan,
    # D311-2 : DÉCLARÉE, et pas laissée par défaut. Depuis FastAPI 0.130, une
    # route au type de retour déclaré (`-> dict[str, Any]`, presque toutes)
    # avec la classe PAR DÉFAUT est écrite par Pydantic, plus par
    # `JSONResponse.render`. Mesuré (`python -m scripts.measure_d311_2_octets_servis`) :
    # 21 gels de `docs/phase0/` sur 770 changent d'octets (`1e-07` -> `1e-7`),
    # ce qui casse l'empreinte du journal MCP que le lecteur recalcule (lot 24).
    # Une classe explicite garde l'ancien chemin, octet pour octet.
    default_response_class=JSONResponse,
)

# L'ORDRE DES DEUX APPELS COMPTE, et il est l'inverse de l'intuition :
# Starlette empile les middlewares en sens inverse de leur déclaration, donc
# le DERNIER ajouté est le plus EXTERNE. `CORSMiddleware` est donc ajouté en
# second pour envelopper `SharedKeyMiddleware`.
#
# Pourquoi cet ordre : à l'étape 2 de ce chantier, le contrôle de clé rendra
# un 401. S'il était le plus externe, ce 401 sortirait sans en-tête CORS et un
# navigateur l'afficherait comme une erreur CORS — c'est-à-dire en masquant la
# vraie cause derrière un message qui envoie chercher au mauvais endroit.
# Ajouté en PREMIER, donc le plus interne : la clé est contrôlée avant que le
# chemin d'une fiche ne soit traduit vers son symbole de cotation (D51).
app.add_middleware(QuoteSymbolMiddleware)
app.add_middleware(
    SharedKeyMiddleware,
    expected_key=config.API_SHARED_KEY,
    header_name=config.API_KEY_HEADER,
)
# D245 (F61) : hors de `SharedKeyMiddleware`, qui laisse passer ces chemins
# sans les lire ; sous CORS, pour que le 413 porte ses en-têtes.
app.add_middleware(OAuthBodyLimitMiddleware)
# D311-2 : même place, même raison ; le refus part avant que la route ne lise
# le fichier, et avant la clé (publique, `doctrine` règle 5) qui ne borne rien.
app.add_middleware(ImportBodyLimitMiddleware)

# CORS restreint aux origines connues.
#
# L'ancien couple `allow_origins=["*"]` + `allow_credentials=True` n'était PAS
# « refusé par les navigateurs », contrairement à ce qu'on pourrait croire :
# mesuré le 20/08, le préflight renvoyait `access-control-allow-origin:
# https://evil.example.com` — Starlette renvoie l'origine DEMANDÉE dès lors
# qu'elle les accepte toutes. N'importe quelle page web pouvait donc lire
# l'API, portefeuille compris, depuis le navigateur de son visiteur.
#
# `allow_credentials=False` : le front n'envoie aucun cookie (aucun
# `withCredentials` dans son `src/`, vérifié), donc l'autoriser n'apportait
# rien et élargissait la surface. Méthodes et en-têtes sont énumérés pour la
# même raison — et `X-FinTerminal-Key`, absent de la liste blanche CORS, doit
# être annoncé explicitement sans quoi le préflight du front échouerait.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", config.API_KEY_HEADER],
)


@app.exception_handler(OutOfCoverageError)
async def out_of_coverage_handler(
    request: Request, exc: OutOfCoverageError
) -> JSONResponse:
    """Rend un corps plat identique à celui de `/peers` : {error, detail, symbol}."""
    return JSONResponse(
        status_code=404,
        content=ErrorResponse(
            error="out_of_coverage", detail=exc.detail, symbol=exc.symbol
        ).model_dump(),
    )


@app.exception_handler(EntityWithoutXBRLFactsError)
async def entity_without_xbrl_facts_handler(
    request: Request, exc: EntityWithoutXBRLFactsError
) -> JSONResponse:
    """Même statut que la gate de couverture, autre étiquette — et c'est le fond.

    `out_of_coverage` affirme que la SEC ne couvre pas ce titre. Sur `XOM`
    c'est FAUX : la SEC le couvre, et vingt exercices existent sous un autre
    CIK. C'est notre résolution ticker → CIK qui tombe sur une entité muette.
    Servir la mauvaise raison dans une réponse d'API envoie chercher la panne
    au mauvais endroit — la leçon du `reason` de FINRA, appliquée une seconde
    fois. Le statut reste 404 (la ressource n'existe pas telle que demandée),
    seule la justification change, et elle nomme le CIK pour que le lecteur
    voie exactement sur quoi le ticker est tombé.

    Déclaré APRÈS le handler générique et pour une sous-classe : Starlette
    remonte la MRO de l'exception et retient le handler le plus spécifique.
    """
    return JSONResponse(
        status_code=404,
        content=ErrorResponse(
            error="entity_without_xbrl_facts", detail=exc.detail, symbol=exc.symbol
        ).model_dump(),
    )


@app.exception_handler(TickerNotFoundError)
async def ticker_not_found_handler(
    request: Request, exc: TickerNotFoundError
) -> JSONResponse:
    """Le filet des routes qui n'appellent PAS `_route`, et il y en avait trois.

    Mesuré en production le 2026-09-19 : `/shareholder-returns`,
    `/valuation-bands` et `/relative-valuation` rendaient **HTTP 500
    `Internal Server Error`** en texte brut sur `OZK`, `SJT` et `IBN`, quand
    les quatre autres familles du même payload rendaient un 404 propre. Ces
    trois routes appellent `relative_value` directement au lieu de passer par
    `_route`, qui est le seul endroit où `TickerNotFoundError` était traduite —
    donc l'exception remontait nue jusqu'à Starlette.

    Le défaut portait sur les **1 251 tickers à regex US** dont le CIK est
    absent de l'archive bulk (mesure : `docs/phase0/tickers-sans-donnee.md`),
    et il viole deux règles du dépôt à la fois : « jamais de 500 » et
    « corps plat ».

    **Ce handler ne crée AUCUN contrat nouveau, et c'est la moitié de la
    décision.** Il reproduit au caractère près ce que `_route` sert déjà :
    statut 404, `detail` nu, **aucun champ `error`** — le contrat que la
    doctrine documente pour « ticker introuvable chez toutes les sources », et
    qui le distingue de `out_of_coverage` et de `entity_without_xbrl_facts`.
    Ajouter une étiquette ici ferait répondre deux routes différemment sur le
    même ticker, ce qui est exactement le défaut qu'on corrige. (D309 : le cas
    « ticker de la table, CIK sans aucun fait » a son étiquette, mais par une
    sous-classe que `_route` laisse passer aussi — handler du dessus.)

    Global plutôt que trois `try/except` : une route future qui appellerait un
    service sans passer par `_route` serait couverte sans que personne ait à y
    penser. `_route` continue de lever sa propre `HTTPException`, donc les
    familles routées ne passent pas ici et ne changent pas d'un octet.

    Le symbole est lu dans le chemin : `TickerNotFoundError` ne le porte pas,
    et l'inventer à partir du message serait moins fiable que de le lire là où
    FastAPI l'a déjà décodé.
    """
    raw = request.path_params.get("symbol")
    symbol = str(raw).upper() if raw else ""
    detail = f"Ticker {symbol} introuvable" if symbol else "Ticker introuvable"
    return JSONResponse(status_code=404, content={"detail": detail})


@app.exception_handler(CIKWithoutXBRLFactsError)
async def cik_without_xbrl_facts_handler(
    request: Request, exc: CIKWithoutXBRLFactsError
) -> JSONResponse:
    """D309 : le ticker est dans la table SEC, son CIK n'a aucun fait XBRL.

    Mesuré au MCP le 2026-12-31 : `OZK` (Bank OZK) répondait `Ticker OZK
    introuvable`, au caractère près la réponse d'un symbole qui n'existe pas,
    pendant que `/filings` servait ses 88 dépôts. Le handler du dessous ne
    pouvait pas mieux dire : `TickerNotFoundError` ne savait pas que le ticker
    était dans la table. Cette sous-classe le sait, et porte le CIK.

    Même statut, corps plat `{error, detail, symbol}` comme
    `entity_without_xbrl_facts` — et c'en est la sœur : là le CIK porte des
    faits mais aucun d'annuel, ici il n'en porte AUCUN. Le `detail` nomme les
    formes déposées, lues dans l'index des dépôts (cache de 24 h partagé avec
    `/filings`) : `F-6EF` dit un ADR, `N-CSR` un fonds, `13F-HR` seul une
    banque sans holding. Lu ici et pas dans le service : les pairs de
    `relative_value` chargent ces comptes en boucle et n'ont rien à nommer.

    `_route` et `_valuation_envelope` laissent passer cette exception, donc
    une famille routée et une famille calculée répondent la même chose ; le
    symbole inconnu reste le 404 nu du handler suivant.
    """
    summary, unread = await sec_entity.read_filed_forms(
        exc.symbol, getattr(request.app.state, "edgar", None)
    )
    return JSONResponse(
        status_code=404,
        content=ErrorResponse(
            error="no_xbrl_facts_for_cik",
            detail=sec_entity.no_xbrl_facts_detail(exc.symbol, exc.cik, summary, unread),
            symbol=exc.symbol,
        ).model_dump(),
    )


@app.exception_handler(SourceUnavailableError)
async def source_unavailable_handler(
    request: Request, exc: SourceUnavailableError
) -> JSONResponse:
    """Même filet, même raison, autre statut — et le motif reste au serveur.

    Le trou structurel qui laissait fuir `TickerNotFoundError` laisse fuir
    celle-ci par le même chemin : une route qui n'appelle pas `_route` n'a
    personne pour la traduire. 503 et pas 404, comme `_route` : une source en
    panne est passagère, et le front a raison de retenter.

    `exc.reason` agrège les messages bruts des sources — noms de classes,
    conseils d'edgartools, fragments de traceback. Il part au **log serveur**
    et s'arrête là ; le client reçoit le message stable que servent déjà les
    familles routées. C'est la règle de la clé partagée appliquée aux erreurs :
    ce qui aide à diagnostiquer n'a pas à être publié.
    """
    symbol = request.path_params.get("symbol") or "?"
    logger.warning(
        "Source indisponible hors _route sur %s (%s) : %s",
        symbol,
        request.url.path,
        exc.reason,
    )
    return JSONResponse(
        status_code=503, content={"detail": SOURCES_UNAVAILABLE_DETAIL}
    )


@app.exception_handler(HistoryTruncatedError)
async def history_truncated_handler(
    request: Request, exc: HistoryTruncatedError
) -> JSONResponse:
    """D134 : 503 nommé, avec la division du calendrier quand il la porte.

    Servi « introuvable » (404) ou en une ligne sans réserve jusque-là. 503 et
    non 404 : le titre existe et l'état passe. Le calendrier est lu ICI, donc
    seulement au cas d'amputation ; illisible, le message le dit.
    """
    today = yahoo_splits.today_new_york()
    client = getattr(request.app.state, "yahoo_splits", None)
    calendar = None
    if client is not None:
        calendar, _ = await client.get_splits(
            today - timedelta(days=truncated_history.SPLIT_DAYS_BEFORE),
            today + timedelta(days=truncated_history.SPLIT_DAYS_AFTER),
        )
    split = truncated_history.split_near((calendar or {}).get("splits") or [], exc.symbol, today)
    logger.warning("%s (%s)", exc.reason, request.url.path)
    return JSONResponse(
        status_code=503,
        content=ErrorResponse(
            error="history_truncated",
            detail=truncated_history.describe(
                exc.symbol, exc.received, exc.expected_from, split, calendar is not None
            ),
            symbol=exc.symbol,
        ).model_dump(),
    )


app.include_router(ticker_router)
# Monté APRÈS `ticker_router` et avec le même préfixe : les chemins sont
# distincts (`/{symbol}/halal` n'existe pas ailleurs), donc l'ordre ne
# décide de rien — il garde seulement les deux familles lisibles séparément.
app.include_router(halal_router)
# Même préfixe, chemin distinct (`/{symbol}/islamic-funds`) : la présence dans
# les fonds islamiques US, lue sur leur N-PORT (R14-1). Module à part de
# `/halal`, qui est une saisie manuelle : celui-ci relève une source publiée.
app.include_router(islamic_funds_router)
# Les ratios financiers MSCI et S&P côte à côte (lot 3-1b), sans statut
# d'ensemble : chaque seuil est une citation de méthodologie publiée.
app.include_router(shariah_ratios_router)
# Catalogue des signaux de la litterature academique (P18). Aucun symbole,
# donc aucune gate de couverture : c'est de la litterature, pas de la donnee
# de titre. Prefixe propre `/api/v1/research`.
app.include_router(research_router)
# Positions vendeuses déclarées hors États-Unis, clés par ISIN : aucune gate
# de couverture US, la famille ne couvre que des titres hors US. Préfixe
# propre `/api/v1/short-positions`.
app.include_router(short_positions_router)
# Même préfixe, chemin distinct (`/{symbol}/estimate-revisions`) : lecture
# seule du snapshot d'estimations, dans son propre module comme `/halal`.
app.include_router(estimate_revisions_router)
# Même préfixe, chemin distinct (`/{symbol}/presented-statements`) : lecture
# seule du jeu reconstruit chaque dimanche (R34-1b), jamais la SEC à la requête.
app.include_router(presented_statements_router)
# Même préfixe, chemin distinct (`/{symbol}/revenue-segments`) : lecture seule
# du jeu reconstruit chaque lundi (R35-1b), jamais la SEC à la requête.
app.include_router(revenue_segments_router)
# Même préfixe, chemin distinct (`/{symbol}/tenk-sections`) : lecture seule du
# jeu reconstruit chaque samedi (R47-1b), jamais la SEC à la requête.
app.include_router(tenk_sections_router)
# Même préfixe, chemin distinct (`/{symbol}/fails-to-deliver`) : lecture seule
# du jeu reconstruit chaque mercredi (R40-1b), jamais la SEC à la requête.
app.include_router(fails_to_deliver_router)
# Monté AVANT `portfolio_router`, dont il partage le préfixe. Aucune route
# portefeuille ne capte aujourd'hui `/watchlist` — elles sont toutes
# littérales — mais l'ordre rend l'invariant vrai par construction plutôt
# que par inventaire : le jour où quelqu'un ajoutera un
# `/api/v1/portfolio/{something}`, il ne mangera pas la watchlist en
# silence. Starlette résout dans l'ordre d'enregistrement.
app.include_router(watchlist_router)
# Même préfixe, chemin littéral (`/halal-etf-costs`) : les frais publiés des
# fonds halal US (R52-1), qui ne lisent rien du portefeuille réel. Monté avant
# `portfolio_router` pour la même raison que la watchlist.
app.include_router(halal_etf_costs_router)
app.include_router(portfolio_router)
# Portefeuille FICTIF de l'équipe du fonds. Préfixe propre (`/api/v1/fund`)
# et non un sous-chemin de `/api/v1/portfolio` : ce livre n'a jamais porté
# d'ordre, et le ranger sous le portefeuille réel finirait par faire
# additionner les deux. Trois routes, toutes en lecture — l'écriture passe
# par deux scripts locaux (`app/routes/fund.py` dit pourquoi).
app.include_router(fund_router)
app.include_router(goal_router)
# Liste d'exclusion éthique. Préfixe propre (`/api/v1/exclusions`) et non un
# sous-chemin de `/halal` : une exclusion est l'appartenance littérale d'un nom
# à une liste publiée, là où le statut charia est un verdict que ce dépôt ne
# rend pas. Trois routes, toutes en lecture — les listes sont rechargées par
# `scripts/refresh_exclusions.py` (`app/routes/exclusions.py` dit pourquoi).
app.include_router(exclusions_router)
app.include_router(macro_router)
# Trésor américain, Fiscal Data (P25/R127) : lecture seule de la table
# `treasury_fiscal_values`, écrite par le job quotidien `treasury_fiscal`.
app.include_router(treasury_router)
# FMI, budget et dette des États (R149-1, lot P25) : lecture seule des tables
# `imf_fiscal_*`, écrites par le job hebdomadaire `imf_fiscal`.
app.include_router(imf_fiscal_router)
# EIA, réserves de charbon des États (R149-5b, lot P25) : lecture seule des
# tables `eia_coal_*`, écrites par la seconde étape du job `worldbank_wdi`.
app.include_router(eia_coal_router)
# NOAA, indices El Niño RONI et ONI (R151, lot P22) : lecture seule des tables
# `climat_oni*`, écrites par la seconde étape du job `bis`.
app.include_router(climat_oni_router)
# FAO, indice des prix alimentaires (R152, lot P22) : lecture seule des tables
# `fao_food_price*`, écrites par la troisième étape du job `bis`.
app.include_router(fao_food_prices_router)
# FAOSTAT, production des huit cultures (R154, lot P22) : lecture seule des
# tables `faostat_production*`, écrites par la quatrième étape du job `bis`.
app.include_router(faostat_production_router)
# USGS, production et réserves des métaux par pays (R162, lot P22) : lecture
# seule des tables `usgs_mcs_*`, écrites par la troisième étape du job `worldbank_wdi`.
app.include_router(usgs_minerals_router)
# La courbe des échéances (R171, lot P22) : lecture seule de `futures_curve_closes`,
# écrite par la seconde étape du job `valuation_multiples`.
app.include_router(futures_curve_router)
# Factbook de la CIA, réserves de pétrole et de gaz (R149-5d, lot P25) : un fichier
# versionné, photo de 2021 ; ni table, ni job, ni entrée dans /health.
app.include_router(etats_petrole_gaz_router)
# BRI (R129) : lecture seule du jeu reconstruit chaque jour, jamais la BRI à la requête.
app.include_router(macro_bis_router)
app.include_router(markets_router)
# Même préfixe, chemin littéral (`/offexchange-short-share`) : lecture seule du
# jeu calculé chaque soir de semaine (R72-2b), jamais FINRA à la requête.
app.include_router(offexchange_short_share_router)
app.include_router(screener_router)
# Screener MONDIAL, monté APRÈS le screener de base et sous un préfixe plus
# long (`/api/v1/screener/global`). Les chemins sont littéraux des deux
# côtés, donc l'ordre ne décide de rien ; il garde seulement lisible le
# fait que les deux routes ne servent PAS le même référentiel — l'une part
# de Postgres et du pays du siège, l'autre de Yahoo et de la région de
# cotation (cf. `docs/global-screener.md`).
app.include_router(screener_global_router)
app.include_router(discovery_router)
app.include_router(morning_router)
app.include_router(agenda_router)
app.include_router(health_router)

# D244, étape 1 : la porte d'entrée du navigateur. Hors des routes
# personnelles — se connecter ne peut pas exiger d'être connecté.
app.include_router(auth_router)

# Écran de consentement OAuth. Il est monté SEUL : `/authorize`, `/token` et
# les métadonnées sont des routes du SDK, câblées à la PR suivante. Rien ne
# peut donc encore créer de demande en attente — l'écran est joignable et n'a
# rien à consentir, ce qui est exactement l'état vérifiable qu'on veut livrer.
app.include_router(oauth_consent_router)


# Serveur MCP, branché sur une route exacte plutôt que monté : cf.
# `app/mcp_server.py` pour le pourquoi de chaque choix.
#
# `/mcp` n'est PAS exempté de `SharedKeyMiddleware` : même clé, même contrôle
# que le reste de l'API. Décision explicite — un chemin d'appel qui échappe au
# contrôle est un chemin dont le contrat d'erreur n'est plus le même.
attach_mcp(app)

# Routes du serveur d'autorisation OAuth : métadonnées, `/authorize`, `/token`.
# Montées seulement si les quatre variables sont là — sinon rien n'est monté et
# l'API se comporte exactement comme avant. Le CLI, qui passe par l'en-tête
# partagé, n'est concerné dans aucun des deux cas.
#
# L'ordre vis-à-vis des middlewares déclarés plus haut n'a aucune importance :
# un middleware enveloppe l'application entière, pas une liste de routes figée
# au moment de sa déclaration. Ce qui protège ces chemins-ci n'est pas leur
# position dans ce fichier mais leur présence dans `OAUTH_FLOW_PATHS`.
attach_oauth(app)


@app.get("/")
async def root() -> dict:
    """Statut global du service et flags des sources actives."""
    cache_enabled = getattr(getattr(app.state, "cache", None), "enabled", False)
    return {
        "service": "FinTerminal Backend",
        "version": "0.1.0",
        "status": "ok",
        "sources": {
            "fmp": config.FMP_API_KEY is not None,
            "edgar": config.SEC_EDGAR_USER_AGENT is not None,
            "yfinance": True,
        },
        "cache_enabled": cache_enabled,
    }


@app.get("/health")
async def health() -> dict:
    """Healthcheck pour Railway."""
    return {"status": "healthy"}

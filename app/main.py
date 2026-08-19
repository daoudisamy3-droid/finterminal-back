"""Point d'entrée FastAPI de FinTerminal Backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import config
from app.cache import Cache
from app.db.database import close_db, init_db
from app.exceptions import OutOfCoverageError
from app.models.responses import ErrorResponse
from app.routes.health import router as health_router
from app.routes.macro import router as macro_router
from app.routes.markets import router as markets_router
from app.routes.portfolio import router as portfolio_router
from app.routes.screener import router as screener_router
from app.routes.ticker import router as ticker_router
from app.services.ecb import EcbClient
from app.services.edgar import EDGARService
from app.services.finnhub import FinnhubClient
from app.services.finra import FinraService
from app.services.fmp import FMPService
from app.services.fred import FredClient
from app.services.fx import FXService
from app.services.portfolio_service import PortfolioService
from app.services.risk import RiskService
from app.services.twelvedata import TwelveDataClient
from app.services.yfinance_service import YFinanceService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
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
    app.state.finra = FinraService(cache=cache)

    app.state.fx = FXService(cache=cache)
    app.state.portfolio = PortfolioService(
        cache=cache, fx=app.state.fx, yfinance=app.state.yfinance
    )
    # RiskService ne possède aucun client réseau propre (il emprunte yfinance
    # et ecb) : rien à fermer au shutdown.
    app.state.risk = RiskService(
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
        "finnhub=%s, fred=%s, twelvedata=%s, finra=%s)",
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
    )
    yield

    await app.state.fmp.close()
    await app.state.edgar.close()
    await app.state.yfinance.close()
    await app.state.finnhub.close()
    await app.state.fred.close()
    await app.state.twelvedata.close()
    await app.state.ecb.close()
    await app.state.finra.close()
    await app.state.fx.close()
    await close_db()
    await app.state.cache.close()


app = FastAPI(
    title="FinTerminal Backend",
    version="0.1.0",
    description="API d'analyse financière multi-source (FMP, SEC EDGAR, yfinance).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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


app.include_router(ticker_router)
app.include_router(portfolio_router)
app.include_router(macro_router)
app.include_router(markets_router)
app.include_router(screener_router)
app.include_router(health_router)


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

"""Point d'entrée FastAPI de FinTerminal Backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config
from app.cache import Cache
from app.db.database import close_db, init_db
from app.routes.portfolio import router as portfolio_router
from app.routes.ticker import router as ticker_router
from app.services.edgar import EDGARService
from app.services.fmp import FMPService
from app.services.fx import FXService
from app.services.portfolio_service import PortfolioService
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

    app.state.fx = FXService(cache=cache)
    app.state.portfolio = PortfolioService(
        cache=cache, fx=app.state.fx, yfinance=app.state.yfinance
    )
    await init_db()

    logger.info(
        "FinTerminal Backend démarré (fmp=%s, edgar=%s, cache=%s)",
        config.FMP_API_KEY is not None,
        config.SEC_EDGAR_USER_AGENT is not None,
        cache.enabled,
    )
    yield

    await app.state.fmp.close()
    await app.state.edgar.close()
    await app.state.yfinance.close()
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

app.include_router(ticker_router)
app.include_router(portfolio_router)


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

"""Point d'entrée FastAPI de FinTerminal Backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config
from app.cache import Cache

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise les services au démarrage et les ferme à l'arrêt."""
    cache = Cache()
    await cache.connect()
    app.state.cache = cache

    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = None

    logger.info("FinTerminal Backend démarré")
    yield

    if app.state.fmp is not None:
        await app.state.fmp.close()
    if app.state.edgar is not None:
        await app.state.edgar.close()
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

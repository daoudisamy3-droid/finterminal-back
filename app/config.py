"""Configuration centrale de FinTerminal Backend.

Charge les variables d'environnement et expose des constantes globales.
L'application doit pouvoir démarrer même si certaines variables sont absentes ;
les sources concernées sont alors simplement désactivées.
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

FMP_API_KEY: str | None = os.getenv("FMP_API_KEY") or None
FMP_BASE_URL: str = "https://financialmodelingprep.com"

SEC_EDGAR_USER_AGENT: str | None = os.getenv("SEC_EDGAR_USER_AGENT") or None
SEC_EDGAR_DATA_URL: str = "https://data.sec.gov"
SEC_EDGAR_SEARCH_URL: str = "https://efts.sec.gov/LATEST/search-index"
SEC_TICKERS_URL: str = "https://www.sec.gov/files/company_tickers.json"

REDIS_URL: str | None = os.getenv("REDIS_URL") or None

FMP_RATE_LIMIT_PER_SEC: int = 5
SEC_RATE_LIMIT_PER_SEC: int = 8

CACHE_TTL: dict[str, int] = {
    "quote": 60,
    "ohlcv_daily": 86400,
    "ohlcv_intraday": 300,
    "fundamentals": 604800,
    "filings": 86400,
    "profile": 604800,
    "news": 3600,
    "cik_mapping": 86400,
    "analyst_grades": 43200,
}

if FMP_API_KEY is None:
    logger.warning("FMP désactivé : FMP_API_KEY absente")
if SEC_EDGAR_USER_AGENT is None:
    logger.warning("SEC EDGAR désactivé : SEC_EDGAR_USER_AGENT absent")
if REDIS_URL is None:
    logger.warning("Cache désactivé : REDIS_URL absente")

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

FINNHUB_API_KEY: str | None = os.getenv("FINNHUB_API_KEY") or None
FINNHUB_BASE_URL: str = "https://finnhub.io/api/v1"

FRED_API_KEY: str | None = os.getenv("FRED_API_KEY") or None
FRED_BASE_URL: str = "https://api.stlouisfed.org/fred"

TWELVEDATA_API_KEY: str | None = os.getenv("TWELVEDATA_API_KEY") or None
TWELVEDATA_BASE_URL: str = "https://api.twelvedata.com"

FMP_RATE_LIMIT_PER_SEC: int = 5

# Budget de requêtes SEC, en req/s, PARTAGÉ entre le client httpx d'EDGARService
# et les appels edgartools (cf. app/services/rate_limiter.py).
#
# Pourquoi 6 et pas 10 (le plafond annoncé par la SEC) :
#
# 1. Le budget ne couvre que les requêtes que NOUS émettons. edgartools ajoute
#    par-dessus ses propres retries (jusqu'à 6 tentatives avec backoff sur
#    erreur réseau) et ses redirections, que nous ne comptabilisons pas.
# 2. Le limiteur est process-wide, pas cluster-wide. Passer à deux workers
#    uvicorn doublerait le débit réel ; 6 laisse cette marge sans replonger
#    au-dessus de 10.
# 3. Le coût d'un dépassement est asymétrique : la SEC bannit par IP et le
#    déblocage est manuel. 40 % de marge est bon marché face à ça.
SEC_RATE_LIMIT_PER_SEC: int = 6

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
    "smart_money": 21600,
    "holders": 604800,
    # 13D/13G et Form 144 : dépôts événementiels. 24 h aligne le TTL sur
    # `filings`, qui sert le même `submissions`.
    "ownership": 86400,
    # Proxy annuel (DEF 14A). 7 jours, PAS 90 : le TTL se cale sur la
    # fréquence de CHANGEMENT, pas sur celle de publication. Le document est
    # annuel mais sa transition est saisonnière — les proxies paraissent de
    # janvier à mai. 90 jours serviraient le proxy de l'an dernier pendant
    # deux mois précisément dans la fenêtre où il est remplacé.
    "governance": 604800,
    "macro": 21600,
    "markets": 300,
    "ipo_calendar": 3600,
    "earnings_calendar": 3600,
}

if FMP_API_KEY is None:
    logger.warning("FMP désactivé : FMP_API_KEY absente")
if SEC_EDGAR_USER_AGENT is None:
    logger.warning("SEC EDGAR désactivé : SEC_EDGAR_USER_AGENT absent")
if REDIS_URL is None:
    logger.warning("Cache désactivé : REDIS_URL absente")
if FINNHUB_API_KEY is None:
    logger.warning("Finnhub désactivé : clé API absente")
if FRED_API_KEY is None:
    logger.warning("FRED désactivé : clé API absente")
if TWELVEDATA_API_KEY is None:
    logger.warning("TwelveData désactivé : clé API absente")

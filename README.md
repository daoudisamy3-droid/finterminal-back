# FinTerminal — Backend

API FastAPI multi-source pour l'analyse financière de tickers US et internationaux.

## Sources de données

- **FMP** (Financial Modeling Prep) — tickers US, données complètes
- **SEC EDGAR** — filings et historique long pour tickers US
- **yfinance** — fallback universel (US + international)
- **Jeux structurés 13F SEC** — breadth institutionnelle, pré-calculée en base par `scripts/refresh_13f.py`

Routing automatique selon le format du ticker, fallback gracieux si une source est indisponible.

## Architecture

```
app/
├── main.py          # Point d'entrée FastAPI + lifespan
├── config.py        # Variables d'env, TTL, URLs
├── cache.py         # Wrapper Redis async (dégradation gracieuse)
├── exceptions.py    # TickerNotFound, RateLimit, SourceUnavailable, DataIncomplete
├── routing.py       # is_us_ticker, get_data_sources, try_sources
├── services/        # fmp.py, edgar.py, yfinance_service.py
├── routes/          # ticker.py (endpoints /api/v1/ticker/{symbol}/*)
└── models/          # responses.py (Pydantic)
```

## Variables d'environnement

| Variable | Description | Requis |
|---|---|---|
| `FMP_API_KEY` | Clé API Financial Modeling Prep | non (FMP désactivé si absent) |
| `SEC_EDGAR_USER_AGENT` | User-Agent SEC (format `"Nom email@domain"`) | non (EDGAR désactivé si absent) |
| `EDGAR_IDENTITY` | Identité edgartools, même format | non (Smart Money / Form 4 désactivé si absent) |
| `REDIS_URL` | URL Redis pour le cache | non (cache désactivé si absent) |
| `FINNHUB_API_KEY` | Clé Finnhub (news, earnings — US only) | non (source désactivée si absente) |
| `FRED_API_KEY` | Clé FRED (macro US) | non (source désactivée si absente) |
| `TWELVEDATA_API_KEY` | Clé TwelveData (quotes de repli) | non (source désactivée si absente) |
| `DATABASE_URL` | Postgres, module portfolio + univers | non (seuls les endpoints portfolio tombent) |

L'application démarre même si toutes les variables sont absentes.

## Lancer en local

```bash
pip install -r requirements.txt
cp .env.example .env
# remplir .env
uvicorn app.main:app --reload
```

## Déploiement

Railway EU West, auto-deploy sur push `main`. Voir `Procfile`.

Documentation OpenAPI : `/docs`

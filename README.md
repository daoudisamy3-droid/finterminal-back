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
| `FINTERMINAL_API_KEY` | Clé partagée d'accès, en-tête `X-FinTerminal-Key` | non (contrôle désactivé si absente) |
| `CORS_ALLOWED_ORIGINS` | Origines autorisées, séparées par des virgules | non (défauts d'`app/config.py`) |

L'application démarre même si toutes les variables sont absentes.

### Ce que la clé partagée protège — et ce qu'elle ne protège pas

`FINTERMINAL_API_KEY` est comparée à l'en-tête `X-FinTerminal-Key` de chaque
requête. **Absente ou fausse → 401.** Le même en-tête sert au serveur MCP
(`claude mcp add --header`).

Trois exceptions, chacune porteuse :

| Exception | Pourquoi |
|---|---|
| `/health` | Healthcheck Railway, qui ne peut pas joindre d'en-tête. Un healthcheck qui échoue redémarre le service en boucle |
| `/api/v1/health` | Rend la fermeture **vérifiable de l'extérieur** (cf. ci-dessous). Sa sonde `?deep=true` exige en revanche une clé valide : l'état est public, la sonde ne l'est pas |
| `OPTIONS` | Le préflight CORS vient du navigateur, sans en-tête applicatif. Le contrôler refuserait tout appel navigateur porteur d'un en-tête personnalisé |

Clé non configurée ⇒ contrôle inerte, rien n'est rejeté. C'est la règle de
dégradation gracieuse du dépôt, et c'est aussi ce qui empêche un oubli de
variable de mettre l'API par terre — au prix d'une ambiguïté que le bloc
suivant lève.

### Vérifier de l'extérieur que la porte est bien fermée

Sans clé configurée le contrôle ne fait rien, et de l'extérieur « clé posée,
tout le monde l'envoie » et « clé jamais posée » servent tous deux 200.
`GET /api/v1/health` tranche, avec deux booléens et **jamais la valeur** :

```bash
curl -s "$API/api/v1/health" | jq .access_control
# {"configured": true, "request_authenticated": false}

curl -s -H "X-FinTerminal-Key: $KEY" "$API/api/v1/health" | jq .access_control
# {"configured": true, "request_authenticated": true}
```

`configured: false` signifie que la variable n'est pas posée et que l'API est
ouverte. `request_authenticated` permet de valider une clé sans provoquer un
401 sur un vrai endpoint.

**Ce n'est pas un secret fort, et il ne faut pas la présenter comme tel.** Le
front est un SPA statique : la clé part dans le bundle JavaScript servi au
navigateur. La barre passe donc de « connaître l'URL » à « ouvrir les
devtools ». Elle arrête le balayage opportuniste et l'indexation ; elle
n'arrête pas quelqu'un qui veut entrer. Fermer réellement le portefeuille
demande une authentification côté front, qui est un autre chantier.

Le point de départ, mesuré le 2026-08-20 : `curl` sans aucun en-tête servait
`/api/v1/portfolio/transactions`, c'est-à-dire le portefeuille nominatif, et
le préflight CORS validait n'importe quelle origine
(`access-control-allow-origin: https://evil.example.com`).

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

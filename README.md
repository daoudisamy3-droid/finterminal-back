# FinTerminal — Backend

API FastAPI multi-source pour l'analyse financière de tickers US et internationaux.

## Sources de données

- **FMP** (Financial Modeling Prep) — tickers US, données complètes
- **SEC EDGAR** — filings et historique long pour tickers US
- **yfinance** — fallback universel (US + international)
- **Jeux structurés 13F SEC** — breadth institutionnelle, pré-calculée en base par `scripts/refresh_13f.py`
- **CVM (Brésil)** — open data, sans clé ni compte : ratios financiers des émetteurs brésiliens sur **dix-sept exercices**, pré-calculés en base par `scripts/refresh_cvm_bresil.py`. Décision : `docs/cvm-bresil.md`
- **B3 (Brésil)** — annuaire des sociétés cotées, sans clé ni compte : nombre d'actions **par catégorie** (ordinaires / préférentielles), d'où la capitalisation **par ligne de cotation**, convertie en dollars au fixing BCE du jour. `scripts/refresh_b3_market_cap.py`. Décision : `docs/b3-market-cap.md`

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
| `TEST_DATABASE_URL` | Postgres **jetable** pour les tests qui écrivent | non (les tests concernés se skippent) |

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

## Serveur MCP (`/mcp`)

Permet à une session Claude d'interroger les endpoints en direct, au lieu
qu'on lui copie-colle des chiffres. Transport Streamable HTTP, sans état.
Étude de faisabilité et mesures : `docs/phase0/phase0_mcp.md`.

```bash
claude mcp add --transport http finterminal   https://finterminal-back-production.up.railway.app/mcp   --header "X-FinTerminal-Key: $FINTERMINAL_API_KEY"
```

**`/mcp` n'est pas exempté du contrôle d'accès** : même clé partagée que le
reste de l'API, d'où l'en-tête. Sans lui, 401 avant même que le protocole ne
soit lu — et ce 401 porte désormais un `WWW-Authenticate` pointant vers les
métadonnées de ressource, comme la spec MCP l'exige.

Les chemins du flux OAuth (`/.well-known/*`, `/authorize`, `/token`) sont
**exemptés** du contrôle : aucun client ne peut les atteindre autrement. Ils ne
servent encore rien — le connecteur web de claude.ai arrive par étapes, étude
dans `docs/phase0/phase0_mcp_oauth.md`. `/register` reste sous contrôle et
n'existera pas : l'enregistrement dynamique est désactivé.

Le serveur est un **transport** : un outil construit une URL, appelle
l'application par son propre transport ASGI, et rend le couple (statut HTTP,
corps) tel quel. Il ne calcule rien, n'interprète rien, ne résume rien. Le
statut et l'étiquette machine d'une erreur (`out_of_coverage`,
`data_unavailable`) sont relayés bruts : un agent ne doit jamais pouvoir
confondre une absence de couverture définitive avec une panne passagère.

Périmètre v1 : **lecture seule**. Les quatre routes mutantes du portefeuille
sont hors périmètre — `transactions` est la seule table non reconstructible du
dépôt, sans migration ni sauvegarde automatique.

**Plafond de 200 Ko par réponse, qui REFUSE au lieu de tronquer.** Au-delà,
l'outil rend `{"error": "payload_too_large", "bytes": …, "limit": 204800}` et
**rien du corps** — un extrait ressemblerait trait pour trait à une réponse
complète. `http_status` reste `200` : l'API a bien répondu, c'est le transport
qui refuse.

Le plafond borne une **réponse**, pas un endpoint. Mesuré, `/filings` va de
6 Ko (XOM) à 4,5 Mo (JPM) selon le déposant : AAPL et WFC passent, JPM et BAC
sont refusés.

**Un outil par route**, jamais un outil paramétré par famille : le dépôt sert
six enveloppes différentes et trois familles changent de forme selon la source
qui répond, donc une description commune serait soit fausse, soit plus longue
que les vingt réunies. Les descriptions sont écrites à la main — l'OpenAPI
donne les entrées, pas les sorties (44 opérations sur 47 y déclarent
`{"type": "object"}` nu) ni les contrats d'erreur.

### Les 39 outils

| groupe | n | notes |
|---|---:|---|
| `health` | 1 | `deep=true` sonde réellement les six sources |
| `ticker_*` | 23 | les 24 familles moins `/all` |
| `portfolio_*` | 5 | transactions, summary, risk, fx, macro-context |
| `macro_*` | 4 | les clés de séries sont dans le schéma, en `Literal` |
| `markets_*` | 4 | indices, forex, commodities, ipo-calendar |
| `screener*` | 2 | `screener` et ses 22 filtres, `screener_options` |

Exclus du périmètre v1 : les **quatre routes mutantes** du portefeuille, `/`,
`/health`, `/ticker/{symbol}/all` et `/portfolio/transactions/{tx_id}`. Un test
balaie tous les noms d'outils pour `create` / `update` / `delete` / `import` :
la lecture seule ne dépend pas de la vigilance.

### Ce qu'un agent doit savoir avant d'utiliser ces outils

**Quatre familles changent de forme selon la source qui répond.** L'invariant
« format FMP quelle que soit la source » n'est pas tenu en production, et le
champ `source` est la seule chose qui dise laquelle on tient :

| famille | `source: "fmp"` | `source: "yfinance"` |
|---|---|---|
| `profile` | 36 champs FMP | les **170** clés brutes de `.info` |
| `ohlcv` | `date`, `open`… 5 ans | `Date`, `Open`… **37 ans** |
| `earnings-surprises` | `epsActual`, `epsEstimated` | `'Reported EPS'`, `'EPS Estimate'` — **aucune clé commune** |
| `dividends-splits` | liste de dicts | dict horodaté `{date: montant}` |

**Dix familles rendent 200 avec `data` vide sur un ticker inexistant.** C'est
le contrat assumé du routeur à repli, correct pour un front, trompeur pour un
agent : `{"source": "fmp", "data": {"dividends": null}}` se lit « FMP a répondu
que ce titre ne verse pas de dividende ». Le MCP ne peut rien y faire sans
inférer — « `data` vide ⇒ le ticker n'existe pas » serait faux pour un titre
réel sans dividende. Les descriptions le disent ; `ticker_profile` et
`ticker_peers` sont les seuls à rendre un 404 franc.

**Les erreurs sont relayées brutes.** `http_status` et, quand le back en pose
une, l'étiquette `error` (`out_of_coverage`, `data_unavailable`,
`unauthorized`, `payload_too_large`). Un 404 `out_of_coverage` est PERMANENT —
la SEC ne couvrira jamais un émetteur non-US — là où un 503 se retente.
Traduire les deux en « pas de données » ferait retenter l'un et abandonner
l'autre, exactement à l'envers.

### Dette connue

- **`/filings` n'a ni `form` ni `limit`** : chez un gros déposant, il dépasse
  le plafond (JPM 4,5 Mo, BAC 1,8 Mo) et l'outil devient une impasse.
  `ticker_filings_search` couvre le besoin, le paramètre manquera un jour.
- **`period` est ignoré sur le chemin FMP de `/ohlcv`** — dormant tant que FMP
  ne sert plus cette famille, latent ensuite.
- **Le schéma des séries macro est plus strict que la route**, qui met les clés
  en majuscules elle-même. Seule divergence d'entrée du MCP, assumée.

Les trois familles lourdes entrent sous le plafond avec un conseil de
réduction. Mesuré : `ohlcv` passe à `period=1y` (~48 Ko) et est refusé dès
`5y` (~240 Ko) ; `filings` passe sur AAPL (164 Ko) et est refusé sur JPM
(4,5 Mo), où `filings/search` prend le relais (55-65 Ko).

## Lancer en local

```bash
pip install -r requirements.txt
cp .env.example .env
# remplir .env
uvicorn app.main:app --reload
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -m "not network"
```

### `TEST_DATABASE_URL` — obligatoire pour les tests qui ÉCRIVENT

`tests/test_universe_endpoints.py` charge une fixture réelle dans un schéma
Postgres dédié : il exécute `CREATE SCHEMA` puis `DROP SCHEMA ... CASCADE`. Le
schéma isole le contenu — **il n'isole pas le serveur**. Sans variable dédiée,
ce DDL partait sur la base que `DATABASE_URL` désigne, c'est-à-dire la
production, celle qui porte `transactions`, la seule table non reconstructible
du dépôt.

Le module n'accepte donc que `TEST_DATABASE_URL`, ou un `DATABASE_URL` dont
l'hôte est **local**. Sur tout autre hôte il se **skippe** avec sa raison
plutôt que d'écrire.

```bash
docker run --rm -d -p 5433:5432 -e POSTGRES_PASSWORD=test \
    --name ft-test postgres:16
export TEST_DATABASE_URL="postgresql://postgres:test@localhost:5433/postgres"
python -m pytest tests/test_universe_endpoints.py
```

Poser `TEST_DATABASE_URL` sur un hôte Railway **lève** au lieu de skipper : une
variable remplie à la main est une intention, et l'intention la plus fréquente
y serait un copier-coller de l'URL de production.

## Déploiement

Railway EU West, auto-deploy sur push `main`. Voir `Procfile`.

Documentation OpenAPI : `/docs`

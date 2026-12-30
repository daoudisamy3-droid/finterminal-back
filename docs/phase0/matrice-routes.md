# La matrice des routes (R136)

Lue sur le dépôt au commit `4ac36db5` ; rejouable par `scripts/measure_matrice_routes.py` (gel, mesure du front, matrice). Une route est **servie** quand un outil MCP la relaie, **affichée** quand une page du front la peut atteindre (mesure exacte F0 du front), **orpheline** quand ni l'un ni l'autre.

| classe | routes |
|---|---|
| `mcp_et_front` | 155 |
| `mcp_seul` | 9 |
| `front_seul` | 16 |
| `orpheline` | 2 |
| **total** | **182** |

Outils MCP lus par `list_tools()` : 163. Sans chemin propre dans leur corps : 1 (`tickers_batch`).

## Les routes sans écran

11 routes n'ont aucun écran du front ; 4 ont une décision écrite (`EXCLUDED_ROUTES`, `navigation/manifest.js` du front), **7 n'en ont pas**. Aucune ne se supprime dans ce lot : une suppression ou un nouvel écran est une décision de Daoudi.

| méthode | chemin | outil MCP | décision écrite du front |
|---|---|---|---|
| GET | `/api/v1/macro/portwatch/ports/{port_id}` | `macro_port_traffic` | Aucune liste de ports n'est servie pour en choisir un (api.js, au-dessus de fetchMacroChokepoints). |
| GET | `/api/v1/markets/esef-coverage` | `markets_esef_coverage` | **à trancher** |
| GET | `/api/v1/markets/esef-filings/{lei}` | `markets_esef_filings` | **à trancher** |
| GET | `/api/v1/markets/french-industries/{division}` | `markets_french_industries` | **à trancher** |
| GET | `/api/v1/markets/indices/{symbol}` | `markets_index_detail` | **à trancher** |
| GET | `/api/v1/markets/universe/returns` | `universe_returns` | **à trancher** |
| POST | `/api/v1/portfolio/transactions/bulk` | aucun (orpheline) | Restauration complète, qui peut écraser l'historique. |
| GET | `/api/v1/portfolio/transactions/{tx_id}` | aucun (orpheline) | Lecture unitaire : le formulaire de correction part de la ligne déjà chargée par la liste, une seconde lecture n'apporterait rien. |
| GET | `/api/v1/ticker/{symbol}/cost-of-capital` | `ticker_cost_of_capital` | /dcf en embarque le payload complet : deux appels pourraient afficher un WACC et une valeur par action calculés sur deux cours (api.js, commentaire de COST_OF_CAPITAL). |
| GET | `/api/v1/ticker/{symbol}/esef-filings` | `ticker_esef_filings` | **à trancher** |
| GET | `/api/v1/ticker/{symbol}/shariah-ratios` | `ticker_shariah_ratios` | **à trancher** |

## Les routes que le front lit et que le MCP ne relaie pas

16 routes, dont les écritures (jamais d'outil MCP d'écriture, règle 6 de la doctrine). Une lecture ici est un choix à documenter, pas une erreur.

| méthode | chemin | pages |
|---|---|---|
| POST | `/api/v1/auth/login` | 22 pages (la coquille, montée sur chaque adresse) |
| POST | `/api/v1/auth/logout` | 22 pages (la coquille, montée sur chaque adresse) |
| GET | `/api/v1/fund/attribution` | `/fonds` |
| GET | `/api/v1/markets/news` | `/news` |
| GET | `/api/v1/morning-note` | `/news` |
| GET | `/api/v1/portfolio/benchmark/composition` | `/portfolio` |
| GET | `/api/v1/portfolio/benchmark/sector-gaps` | `/portfolio` |
| PUT | `/api/v1/portfolio/dca/target` | `/portfolio` |
| POST | `/api/v1/portfolio/import` | `/portfolio` |
| GET | `/api/v1/portfolio/isin/{isin}` | `/portfolio` |
| POST | `/api/v1/portfolio/transactions` | `/portfolio` |
| DELETE | `/api/v1/portfolio/transactions/{tx_id}` | `/portfolio` |
| PUT | `/api/v1/portfolio/transactions/{tx_id}` | `/portfolio` |
| POST | `/api/v1/portfolio/watchlist` | `/portfolio` |
| GET | `/api/v1/portfolio/watchlist/chart` | `/portfolio` |
| DELETE | `/api/v1/portfolio/watchlist/{symbol}` | `/portfolio` |

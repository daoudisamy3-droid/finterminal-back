# La matrice des routes (R136)

Lue sur le dépôt au commit `9cdd6078` ; rejouable par `scripts/measure_matrice_routes.py` (gel, mesure du front, matrice). Une route est **servie** quand un outil MCP la relaie, **affichée** quand une page du front la peut atteindre (mesure exacte F0 du front), **orpheline** quand ni l'un ni l'autre.

| classe | routes |
|---|---|
| `mcp_et_front` | 155 |
| `mcp_seul` | 9 |
| `front_seul` | 16 |
| `orpheline` | 2 |
| **total** | **182** |

Outils MCP lus par `list_tools()` : 163. Sans chemin propre dans leur corps : 1 (`tickers_batch`).

## Les routes sans écran

11 routes n'ont aucun écran du front ; 11 ont une décision écrite (`EXCLUDED_ROUTES`, `navigation/manifest.js` du front), **0 n'en ont pas**. Aucune ne se supprime dans ce lot : une suppression ou un nouvel écran est une décision de Daoudi.

| méthode | chemin | outil MCP | décision écrite du front |
|---|---|---|---|
| GET | `/api/v1/macro/portwatch/ports/{port_id}` | `macro_port_traffic` | Aucune liste de ports n'est servie pour en choisir un (api.js, au-dessus de fetchMacroChokepoints). |
| GET | `/api/v1/markets/esef-coverage` | `markets_esef_coverage` | Claude seul : décision de Daoudi, ticket #1557 du 2026-12-31. La couverture ESEF dit quels émetteurs publient des rapports lisibles par machine : aucune décision d'investissement ne se prend à l'écran avec ce décompte. |
| GET | `/api/v1/markets/esef-filings/{lei}` | `markets_esef_filings` | Claude seul : décision de Daoudi, ticket #1557 du 2026-12-31. Cette lecture se fait par code LEI, et un LEI ne se connaît pas de tête ; la lecture par ticker (`ticker/{symbol}/esef-filings`) couvre le besoin. |
| GET | `/api/v1/markets/french-industries/{division}` | `markets_french_industries` | Claude seul : décision de Daoudi, ticket #1557 du 2026-12-31. Les industries de Kenneth French sont une référence de classement pour l'analyse ; aucune décision ne s'y prend à l'écran. |
| GET | `/api/v1/markets/indices/{symbol}` | `markets_index_detail` | Écran décidé par Daoudi (ticket #1557, 2026-12-31), ligne de file F192 : la fiche d'un indice sur tout son historique, depuis Marchés › Indices. |
| GET | `/api/v1/markets/universe/returns` | `universe_returns` | Écran décidé par Daoudi (ticket #1557, 2026-12-31), ligne de file F193, priorité basse : attend l'opération Railway R119-3 (entrepôt de cours), biais du survivant affiché à l'écran. |
| POST | `/api/v1/portfolio/transactions/bulk` | aucun (orpheline) | Restauration complète, qui peut écraser l'historique. |
| GET | `/api/v1/portfolio/transactions/{tx_id}` | aucun (orpheline) | Lecture unitaire : le formulaire de correction part de la ligne déjà chargée par la liste, une seconde lecture n'apporterait rien. |
| GET | `/api/v1/ticker/{symbol}/cost-of-capital` | `ticker_cost_of_capital` | /dcf en embarque le payload complet : deux appels pourraient afficher un WACC et une valeur par action calculés sur deux cours (api.js, commentaire de COST_OF_CAPITAL). |
| GET | `/api/v1/ticker/{symbol}/esef-filings` | `ticker_esef_filings` | Claude seul : décision de Daoudi, ticket #1557 du 2026-12-31. Les rapports ESEF d'une société se demandent à l'outil MCP quand une question l'exige ; aucun écran de fiche n'en a besoin pour décider. |
| GET | `/api/v1/ticker/{symbol}/shariah-ratios` | `ticker_shariah_ratios` | Écran décidé par Daoudi (ticket #1557, 2026-12-31), ligne de file F191 : les ratios MSCI et S&P sous la carte halal de Fiche ticker › Synthèse, sans verdict. |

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

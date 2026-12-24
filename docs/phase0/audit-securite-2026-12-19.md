# Audit sécurité du back — 2026-12-19 (fini le 2026-12-25)

Outil : plugin claude-security 0.13.1 (Anthropic), niveau medium, tout le dépôt, commit `70fc5bd`.
Chaque faille a été confirmée par au moins deux vérificateurs indépendants, **par lecture du code** :
rien n'a été exécuté, et les correctifs proposés ne sont pas vérifiés. Les numéros de ligne datent du
commit scanné : les relire sur `main` avant de corriger.

**69 failles : 0 CRITICAL, 9 HIGH, 47 MEDIUM, 13 LOW**, plus 29 variantes rangées sous une faille mère.

Hors périmètre : `tests/`, `tests/fixtures/`, `docs/`, `README.md`, `AUDIT_DATA.md`, et tout le front.

## La cause n° 1

La clé `X-FinTerminal-Key` est la seule barrière du portefeuille, et le code dit lui-même qu'elle est
dans le bundle public du front. Elle porte 7 des 9 HIGH. Correction : D244, qui attend le go P1.

## Correspondance faille → ligne de la file

| Faille | Gravité | Fichier | Constat (texte du rapport) | Ligne |
|---|---|---|---|---|
| F1 | HIGH | `app/routes/portfolio.py:775` | Anyone holding the publicly shipped shared key can purge, rewrite or delete the owner's real transactions | D244 |
| F2 | HIGH | `app/routes/oauth_consent.py:214` | Unauthenticated multipart POST to /authorize/consent exhausts server memory (pinned FastAPI 0.115.0 holds Starlette at 0.38.6, CVE-2024-47874) | D245 |
| F3 | HIGH | `app/routes/portfolio.py:898` | The owner's full transaction history is readable by anyone holding the publicly shipped shared key | D244 |
| F4 | HIGH | `app/middleware.py:126` | The only credential protecting the portfolio API is a static key shipped in the public front-end bundle | D244 |
| F5 | HIGH | `app/routes/portfolio.py:1374` | The route that can purge and replace the whole ledger is protected only by a shared key that the project says ships in the public front-end bundle | D244 |
| F6 | HIGH | `app/routes/portfolio.py:1448` | Holdings, risk, tax and dividend routes are protected only by a key that ships in the public JavaScript bundle | D244 |
| F7 | HIGH | `app/routes/ticker.py:2584` | /tear-sheet builds its eight internal relay paths from an unencoded symbol, so the route can be made to call itself and multiply requests | D248 |
| F8 | HIGH | `app/routes/portfolio.py:976` | Portfolio routes have no user authentication: the only gate is a shared key that the code says is shipped in the public front-end bundle | D244 |
| F9 | HIGH | `app/main.py:317` | The only credential protecting the portfolio, including writes, is a shared key that the code says is shipped in the public front-end bundle | D244 |
| F10 (+ F108) | MEDIUM | `app/routes/health.py:790` | Anonymous concurrent GET /api/v1/health requests deadlock the shared Postgres pool through a nested connection checkout | D249 |
| F11 | MEDIUM | `app/log_redaction.py:70` | The log redaction filter skips the httpx URL object, so FRED and other provider API keys are written to the logs in clear | D246 |
| F12 (+ F70, F78, F99, F176, F177, F191, F74, F165) | MEDIUM | `app/services/rate_limiter.py:107` | The process-wide SEC limiter accepts unlimited reservations, so a flood of unique searches blocks all SEC data | D252 |
| F13 | MEDIUM | `app/routes/oauth_consent.py:169` | The `resource` parameter of /authorize is written unescaped into the consent page that asks for the access key | D247 |
| F14 (+ F77, F91) | MEDIUM | `app/services/governance.py:5349` | Exponential and cubic regexes on director names in the fallback director-table reader freeze the API process | D250 |
| F15 (+ F89, F220) | MEDIUM | `app/services/yfinance_service.py:983` | Case-variant `period=Annual` writes quarterly statements into the shared annual cache entry for 7 days | D251 |
| F16 | MEDIUM | `app/services/governance.py:5231` | Quadratic `paid in (\w+)` regex on director table headers of a DEF 14A freezes the API process | D250 |
| F17 | MEDIUM | `app/services/governance.py:6054` | Each `recommends ... to approve` sentence rescans the proxy from the last proposal heading, so parse time grows with the square of the text | D250 |
| F18 | MEDIUM | `app/routes/watchlist.py:176` | The owner's watchlist and private notes are readable by anyone holding the key published in the front bundle | D244 |
| F19 (+ F94, F159, F93) | MEDIUM | `app/services/edgar.py:1961` | A few /insiders or /governance requests can occupy the shared thread pool and stall every thread-based route | D252 |
| F20 | MEDIUM | `app/routes/health.py:1454` | Unauthenticated /api/v1/health runs about 30 uncached SQL queries per call, including several full scans of the universe table | D249 |
| F21 | MEDIUM | `app/routes/morning.py:366` | Repeated names in /morning-note?blocks= multiply upstream work without limit, so one GET can starve the single web process | D251 |
| F22 | MEDIUM | `app/services/governance.py:6670` | Exponential regex on director names of a DEF 14A freezes the API process | D250 |
| F23 | MEDIUM | `app/services/governance.py:1355` | Each tagged company-selected measure re-walks its whole table, so parse time grows with the square of the table | D250 |
| F24 | MEDIUM | `app/routes/ticker.py:3071` | /ticker/{symbol}/relative-valuation holds a database connection while it loads up to eleven issuers from the SEC and Yahoo | D252 |
| F25 | MEDIUM | `app/routes/portfolio.py:1535` | Every GET /portfolio/dca/projection runs a 100,000-path simulation with no cache, limiter or concurrency cap | D252 |
| F26 | MEDIUM | `app/services/mcp_call_log.py:102` | Any MCP caller can fill the production Postgres: every tool call stores up to 200 KB in a log with no quota and no purge | D254 |
| F27 (+ F124) | MEDIUM | `scripts/report_dossier.py:112` | The report dossier builder opens any file or UNC path named inside a tool response | D255 |
| F28 | MEDIUM | `app/services/governance.py:6051` | board_advice walks every proposal heading again for each board sentence, so parse time grows with the square of the proxy | D250 |
| F29 | MEDIUM | `app/routes/discovery.py:569` | Repeated names in `series` make /markets/valuation-history recompute a full distribution thousands of times on the event loop | D251 |
| F30 | MEDIUM | `app/services/governance.py:6130` | Quadratic whitespace regex after a proposal heading of a DEF 14A freezes the API process | D250 |
| F31 | MEDIUM | `app/services/governance.py:5298` | Quadratic surname regex on a one-word director name of a DEF 14A freezes the API process | D250 |
| F32 | MEDIUM | `app/services/governance.py:5123` | Quadratic `other\W*(\(\$\)\W*)?` regex on director table headers of a DEF 14A freezes the API process | D250 |
| F33 | MEDIUM | `app/services/governance.py:6202` | Quadratic parenthesis regex on titles written before `(Proposal N)` freezes the API process | D250 |
| F34 (+ F138) | MEDIUM | `app/services/portfolio_history.py:259` | One back-dated transaction makes every portfolio history rebuild run a quadratic scan on the event loop and freeze the whole API | D253 |
| F35 | MEDIUM | `app/mcp_tools_data.py:966` | Attacker-written watchlist notes are relayed verbatim to the owner's LLM assistant as the owner's own data | D244 |
| F36 | MEDIUM | `app/services/yfinance_service.py:516` | Yahoo calls have no rate or concurrency bound, so one caller can saturate the shared thread pool and get the server IP throttled | D252 |
| F37 | MEDIUM | `app/routes/screener.py:1521` | Uncached /api/v1/screener/options runs 14 table-wide queries per call and can exhaust the shared database pool | D252 |
| F38 | MEDIUM | `app/services/ecb.py:290` | Caller-controlled `limit` and `start_period` create unlimited Redis entries of about 1.5 MB each on /macro/eu/series | D251 |
| F39 | MEDIUM | `scripts/snapshot_estimates.py:333` | Uncapped watchlist feeds one unbatched INSERT, so a few thousand junk symbols lose every daily estimates snapshot | D253 |
| F40 | MEDIUM | `app/services/portfolio_import.py:258` | Excel import makes one ECB lookup per distinct USD date with no row cap, inside an open database transaction | D253 |
| F41 | MEDIUM | `app/services/governance.py:1366` | Unbounded total of colspan x cells in a DEF 14A table builds a dictionary of tens of millions of entries | D250 |
| F42 (+ F172) | MEDIUM | `app/services/governance.py:2467` | Quadratic footnote regex `_CELL_NOTES` on year cells of a DEF 14A compensation table freezes the API process | D250 |
| F43 | MEDIUM | `app/services/governance.py:4917` | Quadratic note-stripping regex on header cells of a DEF 14A pay table freezes the API process | D250 |
| F44 | MEDIUM | `app/routes/portfolio.py:716` | ISIN lookup reveals the owner's recorded holdings with no user authentication, only a key shipped in the public front end | D244 |
| F45 (+ F145) | MEDIUM | `app/services/fred.py:264` | Every combination of caller-chosen dates and limit stores a full FRED history in Redis for six hours, so a client can fill the cache memory | D251 |
| F46 | MEDIUM | `app/services/yfinance_service.py:759` | Unvalidated `period` on /ohlcv lets a caller store unlimited near-identical price histories of up to about 2 MB each in Redis | D251 |
| F47 | MEDIUM | `app/services/xirr.py:138` | XIRR runs 400 passes over every stored cash flow on the event loop, so a large ledger makes each summary or benchmark request freeze the API | D253 |
| F48 | MEDIUM | `app/services/portfolio_service.py:1631` | Dividend reconciliation in /portfolio/summary runs a detachments x transactions loop on the event loop, so one bulk write can freeze the API on every read | D253 |
| F49 | MEDIUM | `app/routes/fund.py:106` | The fund journal, book and scorecard are served without user authentication; the only gate is a key published in the front-end bundle | D244 |
| F50 | MEDIUM | `app/services/portfolio_stress.py:945` | GET /portfolio/stress/historical loads and keeps the full price history of every open position, with no cap on positions | D253 |
| F51 | MEDIUM | `app/services/risk.py:752` | GET /portfolio/risk compares every pair of positions, so its CPU cost grows with the square of an uncapped position count | D253 |
| F52 | MEDIUM | `app/mcp_server.py:318` | MCP endpoint accepts any Host and Origin, so a web page can read the portfolio from a keyless local instance by DNS rebinding | D254 |
| F53 | MEDIUM | `app/routes/portfolio.py:1501` | Portfolio GET routes keep their pooled database connection during Yahoo, ECB, FMP and SEC calls and a Monte Carlo run, so parallel calls exhaust the pool | D252 |
| F54 | MEDIUM | `app/services/governance.py:3206` | Quadratic regex `\(\s*\$?\s*` on every table cell of a DEF 14A when a parenthesis is followed by a long run of spaces | D250 |
| F55 | MEDIUM | `app/services/governance.py:2639` | Quadratic regex `\s*\$?\s*` on amount cells of a DEF 14A pay table that start with a note mark | D250 |
| F56 | MEDIUM | `app/routes/halal.py:70` | GET /ticker/{symbol}/halal serves the owner's hand-entered religious-compliance verdicts and free-text notes with no user authentication | D244 |
| F57 | LOW | `app/services/fmp.py:211` | No outbound budget on FMP: caller-chosen parameters defeat the cache and drain the shared 250-calls-per-day quota | D251 |
| F58 | LOW | `app/routes/watchlist.py:484` | Watchlist add and delete routes have no authentication beyond a key published in the front's JavaScript bundle | D244 |
| F59 | LOW | `app/services/edgar.py:954` | Literal value none in forms or q shares the cache key of an absent filter and poisons filing searches for 24 hours | D251 |
| F60 (+ F192, F195, F200, F206, F208, F210, F221, F223, F224) | LOW | `app/routing.py:437` | Line breaks in the ticker symbol are written raw to the logs, allowing forged log entries | D248 |
| F61 | LOW | `app/services/oauth_provider.py:203` | Anonymous /authorize calls store unlimited, unbounded-size rows in the production Postgres | D245 |
| F62 | LOW | `app/routes/portfolio.py:867` | Unbounded `id` in bulk restore can push the transactions sequence to its maximum, so every later transaction create or import fails | D253 |
| F63 | LOW | `app/mcp_server.py:262` | Unhandled application exceptions reach MCP clients as raw text, exposing SQL, table structure and database host details | D254 |
| F64 | LOW | `app/services/ecb.py:164` | ECB client has no throttle: each /macro/eu/curve date fires 22 outbound calls through the client that portfolio currency conversion uses | D252 |
| F65 | LOW | `scripts/propose_exclusion_matches.py:139` | Third-party list names and universe symbols are printed unescaped inside a shell command the operator is told to paste | D255 |
| F66 | LOW | `app/services/edgar.py:278` | Raw multi-megabyte companyfacts documents are cached whole in Redis for 7 days per symbol, so enumerating tickers can fill the cache with about 12 GB | D251 |
| F67 | LOW | `app/services/yfinance_service.py:981` | A failed Yahoo statement read is stored as an empty result for 7 days | D251 |
| F248 | LOW | `app/mcp_tools_data.py:156` | Free text stored in transactions (notes, company) is relayed unmarked to the owner's LLM assistant | D244 |
| F249 | LOW | `app/services/edgar.py:2070` | Earnings-document reads download full SGML submissions into edgartools' disk cache, up to about 16 filings per ticker and with no cap | D254 |

Le rapport complet reste hors dépôt, sur le poste de Daoudi (`dev/finterminal-audit/CLAUDE-SECURITY-20261219-173024/`).

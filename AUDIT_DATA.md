# AUDIT_DATA — couverture données de FinTerminal

Audit en lecture seule, réalisé le **2026-09-14** sur la branche
`feat/watchlist-calendar` (HEAD `8532ea4`). **Aucun code modifié, aucun appel
réseau émis** (ni SEC, ni FMP, ni yfinance) : tout ce qui suit vient du code des
deux dépôts, des sources installées d'`edgartools` 5.49.0 et de `yfinance`
0.2.66, et des mesures déjà consignées dans `docs/phase0/`.

---

## État au 2026-09-17 — ce que huit PR ont changé, et ce qu'elles n'ont pas changé

> **Ce document reste l'audit du 2026-09-14 et n'est pas réécrit.** Sa valeur est
> d'avoir été juste à cette date ; effacer ses mesures d'origine effacerait la
> trace de ce qui a décidé les trois lots de travail qui ont suivi. Les
> corrections portées dans le corps sont **datées** et posées **à côté** de la
> mesure du 14/09, jamais à sa place.
>
> **Base de cette relecture** : `main` à `fe27053` (PR #105), le 2026-09-17.
> Tous les compteurs ci-dessous sont **relus dans le code**, jamais recopiés
> d'un document de branche — chacun des documents de décision de septembre
> annonce un compteur d'outils MCP juste à sa propre date et faux ensuite
> (`analysts-yfinance.md` dit 49, `risk-performance.md` 51, `quality-scores.md`
> 50, `macro-extended.md` 57).
>
> **Ce qui a bougé** (PR back #99 à #105, front #54 à #56) :
>
> - **Outils MCP : 46 au 14/09 → 57 au 17/09** [code] — `grep -c "@server.tool()"`
>   rend 1 (`mcp_server.py`) + 29 (`mcp_tools_ticker.py`) + 27 (`mcp_tools_data.py`).
>   Cinq outils ticker neufs (`ticker_risk_metrics`, `ticker_quality`,
>   `ticker_estimate_revisions`, `ticker_growth_estimates`, `ticker_analyst_actions`)
>   et six outils data (`portfolio_performance`, `macro_us_extended`,
>   `macro_us_curve`, `macro_us_net_liquidity`, `macro_calendar`, `cftc_positioning`).
> - **Concepts XBRL : 14 → 35** [code, `len(CONCEPTS)`] — dont les seize postes du
>   DCF et des ratios de solidité (#101) et cinq pour `/quality` (#103).
>   `fundamentals_long` passe du cache `v3` au **`v5`**.
> - **Séries macro : 14 FRED → 72 clés** (`len(FredClient.SERIES)`), le tableau de
>   bord itérant toujours sur `CORE_SERIES` = **14** ; **6 séries BCE → 7**
>   (`EcbClient.SERIES`), la DFR sous `ECB_MAIN_RATE` et la MRR sous `ECB_MRR` [code].
> - **`RIO` est servi** : la gate de `/fundamentals/long` ne porte plus sur
>   `ifrs-full` mais sur l'absence des **deux** taxonomies (#101), et la série de
>   rendement total des cotations en sous-unité (RIO.L en GBp) est reconstruite
>   depuis `Close` + `Dividends` (#104).
> - **Les révisions d'estimations sont servies** : `/ticker/{s}/estimate-revisions`
>   lit la table `analyst_estimates_snapshot`, qui n'avait aucune route au 14/09 (#100).
> - **Familles neuves** : `/analyst-actions`, `/growth-estimates`, médiane du price
>   target (#100) ; `/risk-metrics` et `/portfolio/performance` en TWR (#102) ;
>   `/quality` (#103) ; `/macro/us/extended|curve|net-liquidity|calendar` et
>   `/macro/cftc/positioning` (#105).
> - **Côté front**, onze routes qui n'étaient consommées par personne le sont :
>   `halal`, `watchlist/calendar`, `filings`, `ownership-filings`,
>   `markets/ipo-calendar`, `analyst-actions`, `growth-estimates`,
>   `estimate-revisions`, `risk-metrics`, `quality`, `performance` [code, `grep`
>   sur `finterminal-front/src/`]. `macro/us/extended` et le positionnement CFTC ne
>   le sont **pas encore** (chantier front macro hors `main`).
>
> **Ce qui n'a pas bougé, et qu'il ne faut pas croire bouché** :
>
> - **aucun moteur DCF** — les seize postes existent, le calcul n'existe pas, et le
>   **WACC reste hors périmètre** (`grep -ri wacc app/` → 0 fichier [code]) :
>   prime de risque actions, primes pays et notation synthétique sont des
>   hypothèses non arbitrées ;
> - **ratios AAOIFI toujours non calculés** — les numérateurs sont désormais tous
>   extraits, les quatre occurrences d'« AAOIFI » dans `app/` sont des docstrings
>   de doctrine [code] ; la purification reste sans source ;
> - **segments et géographie toujours absents** (`grep "by_dimension\|segment"` sur
>   `app/**.py` → 0 occurrence [code]) ;
> - **transcripts toujours sans source** (`grep -ril transcript app/` → 0 [code]) ;
> - **aucun cache négatif FMP** (`FMPService._get` ne met en cache que le succès) ;
> - **aucun taux d'échec mesuré en continu**, `health?deep` pingue toujours AAPL en
>   dur, et CFTC n'y est même pas listée ;
> - **tous les refreshes restent manuels**, cron d'estimations toujours non confirmé ici ;
> - **AIXA.DE reste 404 `out_of_coverage`** sur les neuf endpoints à source US ;
> - **aucun trimestriel ni TTM**, `get_shares_full` toujours jamais appelé [code].
>
> **Un échec réel de la suite complète, trouvé et corrigé le 17/09** :
> `tests/test_risk_network.py` épinglait `shape_version == "v1"` alors que #104
> avait porté `TICKER_VOLATILITY_SHAPE_VERSION` à `v2`, et **`-m "not network"`
> le cachait** — précisément la commande recommandée. Le test lit désormais la
> constante : **PR #106, mergée, `main` à `101b9c2`** ; les 4 tests de
> `test_risk_network.py` passent (mesuré le 17/09, réseau réel). Ce document
> l'avait d'abord annoncé comme non mergé, sur la foi d'une copie locale non
> rafraîchie : **une relecture d'état se fait après `git fetch`, sinon elle
> mesure le passé.**
>
> **Non revérifié dans cet addendum** (et donc non corrigé) : les latences, les
> taux d'échec par source, la fraîcheur du trimestre 13F, l'état du cron Railway.
> Aucun appel réseau n'a été émis ici non plus.

---

## 0. Méthode, légende, hypothèses

### Légende des niveaux de preuve

| étiquette | signification |
|---|---|
| **[code]** | lu dans le code de `finterminal-back` ou `finterminal-front`, avec fichier:ligne |
| **[lib]** | lu dans les sources installées de la bibliothèque |
| **[mesure]** | mesure datée déjà consignée dans `docs/phase0/` (le document est cité) |
| **[connaissance]** | connaissance de l'offre amont, **non vérifiée ici** — à sonder avant tout câblage |

### Hypothèses explicites

1. **« Taux d'échec observé » : il n'existe aucun compteur.** Aucune métrique,
   aucun Prometheus/Sentry/statsd (`grep` vide sur `app/`). Les échecs ne vivent
   que dans les logs Railway, que cet audit n'a pas lus (pas d'accès). Les taux
   cités sont donc des **mesures ponctuelles** : balayage de 125 appels du
   2026-08-21 (`phase0_mcp.md` §2), sondage FMP de 65 titres du 2026-08-20
   (`phase0_fmp_eog_rio.md`), sondages estimations du 2026-09-06
   (`estimates_snapshot_phase0.md` §7). Ils peuvent avoir bougé.
2. **Les quotas** sont ceux écrits dans le code (`fmp.py:75` « 250 appels/jour »,
   docstrings Finnhub/TwelveData) ou mesurés en Phase 0. Le plan FMP réellement
   souscrit n'a jamais pu être lu depuis le dépôt ; on le nomme « FMP Basic »
   comme le fait `estimates_snapshot_phase0.md`.
3. **Le nombre d'outils MCP est 46**, pas « ~45 » ni les « 43 » de `CLAUDE.md` :
   `grep -c "@server.tool()"` rend 1 (`mcp_server.py`) + 24
   (`mcp_tools_ticker.py`) + 21 (`mcp_tools_data.py`). `CLAUDE.md` est en retard
   de trois outils (watchlist, watchlist_metrics, watchlist_calendar).
   **Correction au 2026-09-17** : **46 au 14/09 → 57 au 17/09** (1 + 29 + 27), et
   `CLAUDE.md` est désormais à jour. La méthode reste la bonne — et la doctrine du
   dépôt l'a depuis érigée en règle : un compteur global annoncé par un document de
   branche est périmé à la seconde où une autre branche part. Toujours le relire
   par `grep`, jamais de mémoire.
4. **« Utile au process cible »** est jugé pour un **agent d'analyse long terme
   (3-10 ans) d'actions halal**, pas pour un trader. Là où la doctrine du dépôt a
   écarté une donnée sur mesure (texte 10-K, USAspending, indicateurs TA,
   optimiseurs d'allocation), c'est rappelé et **le désaccord éventuel est dit,
   pas tranché en silence**.
5. Le portefeuille de référence est celui des documents récents : RIO, EOG,
   AIXA(.DE), VOXR, TMDX, CRWD — dont **au moins trois lignes hors couverture
   EDGAR complète** (AIXA non-US, RIO/VOXR émetteurs étrangers).

---

## 1. Inventaire réel

### 1.0 Deux faits qui conditionnent tout le reste

**(i) FMP est, en pratique, une source quasi morte sur ce plan.** [mesure]
`/stable/quote` ne répond que pour une **liste fixe** de symboles (34 sur 65 titres
notoires, 0 sur 37 tirés au hasard), `/stable/ratios` et les trois états financiers
**ne répondent plus pour aucun titre, AAPL compris** (`phase0_fmp_eog_rio.md` §5),
`/analyst-estimates` est refusé sur les 4 lignes du portefeuille, et
`institutional-ownership` est « Restricted Endpoint » (`holders.py:6-9`). Seul
`/stable/profile` répond partout. **Les chaînes de routing affichent FMP en tête ;
c'est yfinance qui répond.** Toute lecture « source = FMP » du tableau ci-dessous
est donc théorique hors d'une poignée de mega caps.

> **2026-09-17** — le constat tient, et la PR #100 en a tiré la conséquence plutôt
> que de le contourner : `/analyst-estimates` a désormais un **repli yfinance**, et
> les familles analystes neuves (`/analyst-actions`, `/growth-estimates`) n'ont
> aucune voie FMP. Le déséquilibre du §4.4 **s'aggrave** donc côté analystes, et
> il se réduit ailleurs : la macro (#99, #105) est servie par FRED, la BCE et la
> CFTC, et les fondamentaux longs comme `/quality` (#101, #103) par la SEC — trois
> sources officielles. **Aucune redondance nouvelle sur les prix**, qui restent le
> point de rupture unique.

**(ii) yfinance est la source primaire de fait** pour les prix, les ratios, les
états financiers courts, les estimations, les top holders, les dividendes, le FX
live, les marchés et toute la volatilité. C'est un scraper sans contrat ni quota
publié (§4.4).

### 1.1 Outils MCP de la famille ticker (24 au 14/09 → 29 au 17/09)

Tous relaient `GET /api/v1/ticker/{symbol}/…` via `relay_get`, en retraversant la
pile ASGI complète (clé partagée comprise), avec **plafond de 200 Ko par réponse
qui refuse sans tronquer** (`mcp_server.py`).

> **2026-09-17** — cinq outils ticker s'ajoutent au tableau ci-dessous, non
> décrits ligne par ligne ici (leurs contrats vivent dans les documents de
> décision cités) : `ticker_risk_metrics` → `/risk-metrics` (#102, cache
> `risk_metrics` 7 j, `TICKER_RISK_METRICS_SHAPE_VERSION` `v1`),
> `ticker_quality` → `/quality` (#103, `QUALITY_CACHE_VERSION` `v1`, TTL 24 h,
> **US-only, neuvième endpoint derrière `_require_us_coverage`**),
> `ticker_estimate_revisions` → `/estimate-revisions` (#100, Postgres, **sans
> Redis**), `ticker_growth_estimates` et `ticker_analyst_actions` (#100, TTL 12 h
> et 6 h, forme propre et non FMP). Les deux derniers rejoignent la liste
> épinglée des familles qui rendent **200 avec `data` vide** sur un ticker
> inexistant, portée de 10 à **12** (`EMPTY_ON_UNKNOWN_TOOLS`, [code]).

| Outil MCP → route | Source réelle (chaîne → observée) | Champs effectivement servis | Profondeur | Rafraîchissement (TTL) | Quota / limite | Échecs observés |
|---|---|---|---|---|---|---|
| `ticker_profile` → `/profile` | FMP `/stable/profile` → yfinance `.info` | FMP : 36 clés ; yfinance : `.info` **brut, ~170 clés, non normalisé** [code `ticker.py:209`] | instantané | 7 j (`profile`) | FMP 250/j partagé | FMP répond sur 100 % des tickers testés [mesure] ; `ZZZZ` → 404 |
| `ticker_quote` → `/quote` | FMP `/stable/quote` → yfinance `.info` (60 s) → TwelveData `/quote` | forme FMP : prix, variation, jour/52s haut-bas, cap., volume, `priceAvg50/200`, `timestamp` + `priced_at`/`market_state` ajoutés | instantané | 60 s | FMP liste fixe ; TD 800/j, 8/min | FMP échoue sur 31/65 notoires, 37/37 aléatoires [mesure] ; `ZZZZ` → **200 vide** |
| `ticker_ohlcv` → `/ohlcv` | `1day` : FMP `historical-price-eod/full` → yfinance `history(period, "1d", auto_adjust=True)` ; `1hour/4hour` : FMP seul | Date, Open, High, Low, Close, Volume (+Dividends, Stock Splits côté yfinance) — **[MAJ 17/09]** sur une cotation en sous-unité (GBp, GBX, ZAc, ILA) `Close` est désormais le **rendement total reconstruit** depuis `Close` + `Dividends`, `Adj Close` n'est plus jamais lu (#104) | quotidien : `max` (yfinance) ; FMP ignore `period` ; intraday : FMP seul. **[MAJ 17/09]** `timeframe` reste ∈ {`1day`, `1hour`, `4hour`} : **toujours ni hebdomadaire ni mensuel** [code `ticker.py:264`] | 24 h (daily), 300 s (intraday) ; **namespace `history_v2_…` au 17/09** | **MCP : `period=5y` (~240 Ko) déjà refusé** (inchangé) | FMP ne sert plus la famille [code `mcp_tools_ticker.py:437`] ; intraday rendait `data: []` sur AAPL/EOG [code `ticker.py:274-279`] — **[MAJ 17/09]** l'intraday FMP est toujours appelé avec le symbole **dans le chemin** (`/stable/historical-chart/{interval}/{symbol}`), donc probablement toujours vide |
| `ticker_fundamentals` → `/fundamentals` | FMP income/balance/cashflow → yfinance `.financials/.balance_sheet/.cashflow` (annuel ou trimestriel) | composite `{income, balance_sheet, cashflow}`, lignes yfinance brutes | yfinance : ~4 exercices / ~5 trimestres [connaissance] | 7 j | — | **FMP 0 % (tous tickers)** [mesure] ; `ZZZZ` → 200 |
| `ticker_fundamentals_long` → `/fundamentals/long` | SEC `companyfacts` (httpx) → FMP income (limit 20) | 14 concepts annuels : revenues, net_income, operating_income, gross_profit, assets, liabilities, equity, cash, shares basic (moyenne pondérée), OCF, capex, long_term_debt, assets/liabilities_current ; `tag_used`, `filed`, `coverage` — **14 au 14/09 → 35 au 17/09** (#101, #103), plus `taxonomy` par point, `taxonomies_used`, `currency` (devise de **présentation**, aucune conversion) | **2006-2025, annuel seulement** (inchangé : les 10-Q restent filtrés par `ANNUAL_REPORT_FORMS`) | 7 j (parsé), clé `v3` → **`v5` au 17/09** | SEC 6 req/s (`SEC_LIMITER`) | RIO → **404** (ifrs-full) ; tout non-US → 404. **[MAJ 17/09]** RIO est **servi** : la gate porte désormais sur l'absence des DEUX taxonomies (#101) ; `AIXA.DE` reste 404 `out_of_coverage` (regex `is_us_ticker` inchangée) |
| `ticker_ratios` → `/ratios` | FMP `/stable/ratios` → yfinance `.info` (18 clés) | yfinance : trailingPE, forwardPE, P/B, P/S, PEG, EV/Rev, EV/EBITDA, marges brute/op/nette, ROA, ROE, D/E, current, quick, dividendYield, payoutRatio, **beta** | instantané TTM, **aucun historique** | 60 s | — | **FMP 0 %** [mesure] |
| `ticker_analyst_estimates` → `/analyst-estimates` | FMP seul → **+ repli yfinance au 17/09** (#100, forme FMP conservée) | revenue/EPS/EBITDA/netIncome Low/Avg/High par exercice — au repli : **EBITDA/EBIT/résultat net/SG&A à `null`** (absence de concept), cinq clés additives dont `reportedCurrency` | 10 exercices (annuel) ; **repli yfinance : 2 exercices seulement** | 7 j → **`analyst_estimates` 12 h au 17/09** | FMP liste | **503** sur EOG, RIO (refus de plan levé en `SourceUnavailableError`) ; non-US → 404. **[MAJ 17/09]** le 503 par refus de plan ne sort plus : le repli répond, y compris hors US |
| `ticker_recommendations` → `/recommendations` | yfinance `.recommendations` → FMP `grades-consensus` | `{period, strongBuy, buy, hold, sell, strongSell}` | yfinance 4 mois ; FMP 1 période | 7 j | — | `ZZZZ` → 200 vide |
| `ticker_analyst_grades` → `/analyst-grades` | FMP `grades-consensus` seul | consensus agrégé | 1 période, non datée | 12 h | FMP | EOG/RIO rendent `[]` [mesure] → 200 `source:none` |
| `ticker_price_target` → `/price-target` | FMP `price-target-consensus` → yfinance `.info` (normalisé forme FMP) → **`analyst_price_targets` au 17/09** | targetHigh/Low/Consensus/Median — **[MAJ 17/09]** le repli sert bien `targetMedian` (la v1 affirmait à tort que yfinance ne le publiait pas) ; le cours `current` est volontairement **jeté** | instantané | 7 j → **12 h au 17/09** (clé `price_target_v2`) | — | — |
| `ticker_earnings_surprises` → `/earnings-surprises` | FMP `/stable/earnings` → yfinance `earnings_dates` | **forme dépend de la source** (`epsActual` vs `'Reported EPS'`, aucune clé commune) | yfinance : 12 lignes ; FMP : historique | 24 h | FMP 250/j | — |
| `ticker_earnings_calendar` → `/earnings-calendar` | Finnhub `/calendar/earnings` (±180 j, US seulement) → FMP | date, heure, EPS/CA estimés (forme FMP) | prochaines publications | 1 h | Finnhub 60/min | **désaccord avec `/earnings-surprises` sur 34/63 paires** [mesure] |
| `ticker_insiders` → `/insiders` | SEC Form 4 via edgartools → FMP insider-trading → yfinance | transactions P/S open-market + signal `ACCUMULATION/DISTRIBUTION/NEUTRE`, `window_days_effective` | 180 j défaut, 730 max, **cap 50 Form 4** | 6 h | SEC 6 req/s | **10,63 s** à froid (EOG) [mesure] ; non-US → 404 |
| `ticker_holders` → `/holders` | table `thirteenf_breadth` (ZIP 13F SEC) + yfinance `.institutional_holders` (15) / `.mutualfund_holders` (10) | breadth, variation QoQ, excès vs médiane, verdict `BREADTH_*`, top holders, % institutionnel | 2 trimestres de breadth | 7 j ; breadth = refresh manuel trimestriel | — | FMP 13F : 100 % d'échec historique (retiré) |
| `ticker_ownership_filings` → `/ownership-filings` | SEC submissions + edgartools 13D/13G + Form 144 | blocs >5 % (déposant, %, pouvoirs de vote, `intent`), préavis 144 (quantité, valeur, 10b5-1) | plafonné (`MAX_BLOCKS`, `MAX_PLANNED_SALES`) ; legacy `SC 13*` sans chiffres | 24 h, clé `v3` | SEC ; **hard timeout 18 s** | 5,86 s (RIO) ; 34,3 s → 503 propre à 18 s (KO) [mesure] |
| `ticker_governance` → `/governance` | SEC submissions + edgartools `ProxyStatement` (DEF 14A) | pay ratio recoupé, pay-vs-performance joint, rémunération nominative, administrateurs, résolutions | dernier proxy ; PvP 2-5 ans | 7 j | SEC ; hard timeout 18 s | prod 2,5-14,7 s à froid, **~3 s de marge**, un 503 en rafale [code/CLAUDE.md] ; recoupement faux sur 4/20 émetteurs |
| `ticker_short_interest` → `/short-interest` | FINRA Query API (anonyme) | SI, ADV FINRA, `days_to_cover` recalculé, variation neutralisée, ruptures de série, trous | 2 ans défaut, 10 max ; historique 2017→ | 24 h | FINRA 1 200 req/min/IP (limiteur 5 req/s) | couverture 82,5 % des US vivants [mesure] ; `BRK-B` refusé par notre gate |
| `ticker_volatility` → `/volatility` | yfinance `history(5y, 1d, auto_adjust=True)` + GARCH(1,1) `arch` | vol annualisée H+1, ω/α/β, gardes, `as_of`, devise locale | **5 ans**, ≥1 000 séances | 7 j (clé porte `as_of`) | — | FB → 404 (287 séances) ; `ZZZZ` → **503** (bug yfinance `AttributeError`) |
| `ticker_dividends_splits` → `/dividends-splits` | FMP dividends+splits → yfinance `.dividends/.splits` | **forme dépend de la source** (liste FMP vs dict date→montant yfinance) | historique complet | 7 j (div. via FMP), 24 h (splits yfinance) | FMP | `ZZZZ` → 200 ; « pas de split » = « appel échoué » côté FMP (`DataIncompleteError`) |
| `ticker_news` → `/news` | Finnhub `/company-news` (30 j, US) → FMP `news/stock` → TwelveData (**rend toujours `[]`**) | titre, URL, source, date, résumé (forme FMP) | 30 j (Finnhub) | 1 h | Finnhub 60/min | non-US : Finnhub sauté, FMP restreint → souvent vide |
| `ticker_filings` → `/filings` | SEC `submissions/CIK*.json` brut | index `recent` (forme, date, accession, document, items 8-K…) | ~1 000 derniers / 12 mois glissants chez les gros déposants | 24 h | SEC ; **4,5 Mo sur JPM → refusé par le plafond MCP** | non-US → 404 |
| `ticker_filings_search` → `/filings/search` | SEC EFTS `search-index?q=&ciks=` brut | hits EFTS bruts | 2001→ [connaissance] | 24 h | SEC (hôte `efts` distinct) | non-US → 404 |
| `ticker_peers` → `/peers` | table `universe` (FinanceDatabase, CSV GitHub) | 10 pairs max : même industrie + pays + périmètre de place, dédupliqués | instantané du 2026-09-06 | refresh manuel | aucun appel externe | symbole hors univers → 404 `data_unavailable` |
| `ticker_halal_status` → `/halal` | table `halal_status`, **saisie manuelle** (`scripts/set_halal_status.py`) | verdict `COMPLIANT/NON_COMPLIANT/QUESTIONABLE`, état `never_verified/verified/expired`, source, durée de validité | une ligne par symbole | 90 j par défaut, surchargeable | aucun | — |

**Routes ticker non exposées en MCP** : `/all` (profil+quote+ratios+news+reco,
avec une branche quote yfinance **non normalisée**, `ticker.py:1083-1088`).

### 1.2 Outils MCP portefeuille, watchlist, macro, marchés, screener (21 + `health` au 14/09 → 27 + `health` au 17/09)

> **2026-09-17** — six outils data s'ajoutent, non décrits ligne par ligne :
> `portfolio_performance` → `/portfolio/performance` (#102, **TWR**, jamais caché,
> toujours 200), `macro_us_extended` (#105, **1 à 3 groupes EXIGÉS** sur les 7 —
> les sept coûtent 63 appels et 28,7 s d'attente imposée par `FRED_LIMITER`),
> `macro_us_curve`, `macro_us_net_liquidity`, `macro_calendar` et
> `cftc_positioning` (9 contrats, 2 requêtes, TTL 6 h). **`FRED_LIMITER` existe
> désormais** (1,5 req/s, rafale 20) là où le client annonçait « ~10 req/s » en
> docstring pour une vraie limite de 120 req/min [code `fred.py:49`].

| Outil MCP → route | Source réelle | Champs servis | Profondeur | Rafraîchissement | Limite | Échecs / latence |
|---|---|---|---|---|---|---|
| `portfolio_transactions` → `GET /portfolio/transactions` | Postgres `transactions` (saisie manuelle / import Excel) | 16 champs par ligne (date, type BUY/SELL/DIVIDEND/DEPOSIT/WITHDRAWAL, ticker, ISIN, quantité, prix, devise, frais, `net_cash_flow`, `fx_rate_to_eur`, `fx_rate_source`…) | intégrale | temps réel | — | 0,10 s |
| `portfolio_summary` → `/portfolio/summary` | transactions + yfinance `.info` (prix 60 s) + `.splits` (24 h) + `.dividends` + FX yfinance spot `EURUSD=X` | positions (PMP), P&L natif et EUR, effet change, poids live, XIRR, dividendes rapprochés, frais, concentration, cash EUR/USD | depuis la 1re transaction | **aucun cache** (voulu) | — | 1,5-1,9 s [mesure] |
| `portfolio_history` → `/portfolio/history` | transactions + yfinance `history(auto_adjust=False)` + FX yfinance quotidien | valeur EUR par séance, union de calendriers, `unpriced_lines` | depuis la 1re transaction | 24 h (séries) | — | — |
| `portfolio_benchmark` → `/portfolio/benchmark` | transactions + yfinance `ISDW.L` (MSCI World Islamic, `auto_adjust=True`) + FX | XIRR portefeuille vs mêmes flux dans l'ETF, écart en points annualisés, `caveats` | depuis la 1re transaction | 24 h | — | — |
| `portfolio_risk` → `/portfolio/risk` | yfinance 5y quotidien + BCE `EXR.D.USD.EUR.SP00.A` + `arch` | vol portefeuille (covariance), matrice de corrélation, GARCH par ligne, poids à la clôture `as_of` | 5 ans, intersection ≥250 séances | 7 j (clé = `as_of` + empreinte) | — | 0,10 s à chaud |
| `portfolio_dca` → `/portfolio/dca` | transactions + `portfolio_settings` | versements par mois vs cible min/max, statut | depuis le 1er dépôt | temps réel | — | — |
| `portfolio_fx_eurusd` → `/portfolio/fx/eurusd` | yfinance `EURUSD=X` `.info` | taux + `fx_as_of` | instantané | 1 h (TTL en dur `fx.py:33`) | — | 0,07 s |
| `portfolio_macro_context` → `/portfolio/macro-context` | transactions + yfinance `history(5d)` sur mapping manuel `config_portfolio.py` | par position : indice de référence et commodities liées (prix, variation du jour) | 5 jours | 300 s | — | 0,60 s |
| `watchlist` → `/portfolio/watchlist` | table watchlist + `universe.sector` + yfinance `history(1y, raw)` | 6 colonnes : variations 1j/1m/1a, 52 s haut/bas, secteur GICS niv. 1 | 1 an | 24 h | plafond `WATCHLIST_MAX_SYMBOLS` | 12/60 symboles d'univers sans séance [mesure] |
| `watchlist_metrics` → `/watchlist/metrics` | yfinance `.info` (trailingPE, dividendYield, currency) + GARCH | PER, rendement, volatilité | instantané / 5 ans | 60 s / 7 j | — | **4,51 s à froid pour 25 titres** |
| `watchlist_calendar` → `/watchlist/calendar` | `/earnings-calendar` × `/earnings-surprises` | statut `confirmed/estimated/single_source` + dates par route | prochaine publication | 1 h / 24 h (délégué) | — | 34/63 désaccords [mesure] |
| `macro_us_dashboard` → `/macro/us/dashboard` | FRED, 14 séries — **[MAJ 17/09]** le registre passe à **72 clés** (`len(FredClient.SERIES)` = 72) mais le tableau de bord itère toujours sur `CORE_SERIES` = **14** : les confondre coûterait 58 appels par chargement, forme inchangée donc `DASHBOARD_CACHE_VERSION` reste `v2` | valeur, date, valeur et delta à 3m/6m/1a, historique 12 mois ; **+ `series_id` et `label` SERVIS au 17/09** | 400 observations/série | 6 h ; **+ `macro_weekly` 12 h et `macro_monthly` 24 h selon la fréquence mesurée** | FRED ~120 req/min [connaissance] — **mesurée à 120/min et bornée par `FRED_LIMITER` au 17/09** [code] | FRED `ok:false` (5 001 ms) à la sonde du 2026-08-21 (**non revérifié**) |
| `macro_us_series` → `/macro/us/series/{key}` | FRED | observations brutes | **120 observations** : 10 ans en mensuel, **~6 mois en quotidien** (DGS10, T10Y2Y, HY OAS) — **[MAJ 17/09] le plafond tombe** : `observation_start`, `observation_end`, `units`, `frequency`, `aggregation_method` et `limit` (1 → 100 000) sont acceptés, et **sans paramètre la requête émise est octet pour octet celle d'avant** (#99). Restent tronquées à 3 ans par la licence ICE : les 6 séries BofA, qui portent une `note` | 6 h | — | clé hors liste → 400 ; **[MAJ 17/09]** paramètre invalide → **422 avant tout appel**, plus jamais un `source: "none"` qui faisait lire « FRED indisponible » pour une faute de frappe |
| `macro_eu_dashboard` / `macro_eu_series` | BCE SDMX, 6 séries — **[MAJ 17/09] 7** (`len(EcbClient.SERIES)` = 7) : `ECB_MAIN_RATE` pointe désormais sur la **DFR** (le taux pilote depuis 2024) et la MRR est ajoutée sous `ECB_MRR` ; le flux HICP a changé (`ICP` arrêté à 2025-12 → `HICP.M.U2.N.000000.4D0.ANR`) | idem FRED ; **+ `series_id` et `label` servis** | 400 / 120 observations ; **+ `start_period` et `limit` au 17/09** | 6 h | aucune clé | 1,02 s (**non revérifié**) ; `DASHBOARD_CACHE_VERSION` de `ecb.py` passe **`v2` → `v3`** |
| `markets_indices` / `_forex` / `_commodities` | yfinance `history(1y)` → TwelveData `/quote` | 13 indices, 10 paires, 9 futures : prix, var., perf 5j/1m/YTD, 52 s, sparkline 30 j | 1 an | 300 s | TD free sans indices | 0,37-0,52 s |
| `markets_ipo_calendar` → `/markets/ipo-calendar` | Finnhub `/calendar/ipo` | IPO à 30 j | 30 j | 1 h | 60/min | — |
| `screener_options` / `screener` → `/screener` | `universe` (112 671 lignes FinanceDatabase) LEFT JOIN `financial_metrics` (bulk `companyfacts.zip`, ~6 909 émetteurs US) | nom, secteur, industrie, pays, place, **catégorie** de cap., 9 ratios (ROE, ROA, marges nette/op, LTD/E, current ratio, CAGR CA 3/5 ans, CAGR RN 3 ans), `fiscal_period_end` | dernier exercice annuel | refresh manuel (univers 1 min 47 ; bulk ~280 s) | aucun appel à la requête | 0,12-0,15 s |
| `health` → `/api/v1/health` | présence de clés, Redis, Postgres ; `?deep` pingue 6 sources sur **AAPL en dur** | `{ok, latency_ms}` par source, `access_control` | — | — | deep exige la clé | 6,10 s en deep |

**Routes non exposées en MCP** : écriture portefeuille (POST/PUT/DELETE,
`/bulk`, `/import`, `/dca/target`), `/watchlist/chart` (courbe base 100 vs
`^GSPC`), `/transactions/{id}`.

### 1.3 Données stockées en base, et ce qui les alimente

| Table | Source | Alimentation | Servie par | Remarque |
|---|---|---|---|---|
| `transactions` | saisie | API / import Excel | portefeuille | **seule table non reconstructible**, sauvegarde manuelle |
| `universe` | FinanceDatabase (CSV GitHub) | `refresh_universe` manuel | `/peers`, `/screener`, watchlist | secteur 91,8 %, industrie 64,5 %, **cap. = catégorie texte** |
| `thirteenf_breadth` | ZIP 13F SEC | `refresh_13f` manuel trimestriel | `/holders` | le trimestre Q2-2026 était en attente au 2026-09-07 — état actuel **à vérifier** |
| `financial_metrics` | `companyfacts.zip` | `refresh_bulk_facts` manuel | `/screener` | 9 ratios, 4 montants bruts |
| `analyst_estimates_snapshot` + `_capture` | yfinance (`earnings_estimate`, `revenue_estimate`, **`eps_trend`, `eps_revisions`**) + FMP | `scripts/snapshot_estimates` (cron Railway **non confirmé** ; **toujours non confirmé au 17/09**) | **AUCUNE route** au 14/09 [code : `grep` vide hors `models.py`] → **`GET /ticker/{s}/estimate-revisions` + outil `ticker_estimate_revisions` au 17/09** (#100) | historique de révisions **capturé mais invisible** pour l'agent — **[MAJ 17/09] bouché** : servi depuis Postgres **sans Redis** (un cache rendrait invisible la capture de 22:00 UTC), forme colonnaire, `days=30` par défaut, une série par `(symbole stocké, source, type de période, fin de période)` — jamais deux sources dans une courbe |
| `halal_status` | saisie | `set_halal_status` manuel | `/halal` | — |
| `portfolio_settings` | saisie | `PUT /dca/target` | `/dca` | — |

### 1.4 Méthodes client écrites mais jamais appelées [code]

FMP `get_key_metrics`, `get_institutional_positions_summary` ; Finnhub
`get_news_sentiment`, `get_recommendation_trends`, `get_insider_transactions` ;
TwelveData `get_time_series`, `get_statistics` ; yfinance `get_major_holders`.
`ROUTING_POLICY` n'est pas respecté sur trois familles : `ohlcv_daily` liste
TwelveData (jamais appelé), `holders` place FMP en tête (jamais appelé), `quote`
n'utilise pas le client Finnhub câblé.

> **2026-09-17 — revérifié une par une : les huit méthodes sont TOUJOURS mortes**,
> et `ROUTING_POLICY` est toujours non suivi sur les trois mêmes familles [code].
> Un seul faux positif à connaître : `get_insider_transactions` a un appelant
> (`ticker.py:739`) mais c'est celui de **yfinance**, pas celui de Finnhub.
>
> **Ce qui a en revanche cessé d'être « écrit jamais appelé »** : les quatre API
> d'estimations yfinance qui ne vivaient que dans `scripts/snapshot_estimates`
> (`earnings_estimate`, `revenue_estimate`, `eps_trend`, `eps_revisions`) ont
> maintenant un chemin d'API — via `/analyst-estimates` (repli) et
> `/estimate-revisions` (la table qu'elles alimentent) — auxquelles s'ajoutent
> `growth_estimates`, `upgrades_downgrades` et `analyst_price_targets`, appelées
> depuis `app/` et non plus depuis un script (#100). **Deux attributs PRIVÉS de
> yfinance sont désormais dans le chemin** (`Ticker._analysis._earnings_trend` et
> son `_fetch`) : à revérifier à chaque montée de version. Restent non appelées :
> `get_shares_full`, `ttm_income_stmt`/`ttm_cash_flow`, `calendar` (ex-dividende),
> `funds_data`, `option_chain`, `yf.Sector`/`yf.Industry`, `yf.screen`,
> `history(repair=True)` [code].

---

## 2. Gisements non exploités, par source

### 2.1 SEC EDGAR / edgartools — l'écart le plus large

**Usage actuel** : trois chemins edgartools (Form 4 → `insider_name`,
`market_trades` ; 13D/13G + Form 144 ; DEF 14A → `ProxyStatement`) plus
`cusip_ticker_mapping` hors ligne, et quatre endpoints httpx bruts
(`company_tickers.json`, `submissions`, `companyfacts`, EFTS) plus deux bulks
(`companyfacts.zip`, ZIP 13F). **Estimation : moins d'un dixième de la surface
utile de la lib.** Détail des API disponibles [lib], toutes **non utilisées** :

| Domaine | API edgartools (module) | Ce que ça débloque | Modules cibles |
|---|---|---|---|
| **Segments et géographie** | `Filing.xbrl().facts.query().by_dimension()`, `pivot_by_dimension()`, `get_unique_dimensions()` (`xbrl/facts.py`) ; `Statement.to_dataframe(view="detailed")` | CA / résultat opérationnel par segment, produit, zone. **`companyfacts` n'a aucune dimension** : c'est par dépôt uniquement | secteur, qualité, DCF |
| **États multi-périodes standardisés** | `XBRLS.from_filings()` → `StitchedStatements` ; `MultiFinancials` ; `StandardConcept` (~60 concepts), `get_synonym_groups()` | séries trimestrielles et annuelles **par présentation**, libellés comparables entre émetteurs (le dépôt a réécrit ses propres chaînes de tags) | qualité, pairs |
| **TTM et trimestrialisation** | `Company.get_ttm()`, `TTMCalculator.quarterize()` (déduit Q4 = FY − 9M), `income_statement(period="ttm")`, `ttm/splits.py` | multiples TTM, momentum fondamental, EPS trimestriels ajustés des splits | valorisation, earnings |
| **Point-in-time** | `EntityFacts.query().as_of(date)`, `.by_period_length()`, `.latest_periods()` | séries sans biais de look-ahead | patterns quant |
| **Notes annexes** | `XBRL.notes`, `Note.tables`, `get_notes_for_concept()`, `XBRL.footnotes` | dette (échéancier, taux), leases, SBC, pensions, litiges, impôts | DCF (coût de la dette), qualité |
| **Sections 10-K / 10-Q** | `TenK.business` (Item 1), `.risk_factors` (1A), `.cybersecurity` (1C), `.management_discussion` (7), `.market_risk` (7A), `.subsidiaries` (EX-21) ; `TenQ.get_item_with_part()` | moat, concurrents nommés, risques N vs N−1, sensibilités taux/change/matières, exposition géographique | secteur, risque, qualité |
| **Émetteurs étrangers** | `TwentyF` (key_information, operating_review, major_shareholders), `FortyF`, `SixK` (press releases, financials), `CurrencyConverter.to_usd()` | **RIO, VOXR et consorts** : aujourd'hui exclus par la regex et par le filtre us-gaap | toutes, pour le portefeuille réel |
| **8-K et résultats** | `EightK.items`, `.content_type`, `.has_earnings`, `.press_releases` ; **`EarningsRelease.from_filing()`** : `.income_statement`, `.segment_data`, **`.eps_reconciliation`** (GAAP vs non-GAAP), **`.guidance`** | chiffres du trimestre **avant** le 10-Q, guidance, ajustements non-GAAP, événements matériels (5.02 dirigeants, 1.05 cyber, 2.01 M&A) | earnings |
| **Insiders enrichis** | `Ownership.get_ownership_summary()` → `.has_10b5_1_plan`, `.net_value` ; `detect_10b5_1_plan()` ; `get_insider_transaction_filings` (flux transversal) | le **TODO « 10b5-1 dans insiders v2 »** est déjà implémenté dans la lib | earnings, qualité |
| **Blocs et activisme** | `compare_to_previous()` sur 13D/G (`is_accumulating`) ; `ProxySeason.is_contested` ; `proxy_contests()` ; `Form144.anomaly_flags`, `.recent_sales`, `.cooling_off_compliant` | accumulation d'un activiste, batailles de proxy | gouvernance, risque |
| **13F manager-centric** | `ThirteenF.compare_holdings()`, `.holding_history(periods=3)` | suivre des gérants nommés (ne remplace pas la breadth) | patterns |
| **Fonds / ETF look-through** | `FundReport` (N-PORT) : positions, dérivés ; `FundShareholderReport` (N-CSR) : frais, perf | décomposer `ISDW.L`… **mais c'est un UCITS non déposé à la SEC** ; utile pour SPUS/HLAL | allocation, risque |
| **Dilution et levées** | `RegistrationS3`, `Prospectus424B`, `Deal.dilution_pct`, `.is_atm`, `ShelfLifecycle` | dilution à venir, ATM en cours | qualité, risque |
| **Qualité comptable** | `Correspondence` (lettres de commentaires SEC) ; `AuditorInfo` (auditeur, ICFR) | red flags comptables, changement d'auditeur | qualité |
| **Classification** | `Company.sic`, `.filer_category`, `.public_float`, `.shares_outstanding` ; `sic_to_fama_french()` ; `CompanySubset.from_industry()` | pairs par SIC (plus fiable que le GICS approximé de FinanceDatabase), float, univers FF48 | secteur, quant |
| **Recherche** | `search_filings(query, forms, items="2.02", …)` → `EFTSSearch` (filtres serveur, agrégations) | le dépôt appelle EFTS en brut, sans filtre d'items ni de formulaire | earnings, veille |
| **Flux temps réel** | `get_current_filings()` | détecter un 8-K/10-Q du jour sans attendre le TTL de 24 h | earnings |

**Gisements SEC sans edgartools** (httpx, déjà dans le budget `SEC_LIMITER`) :

- **`companyfacts` déjà téléchargé et caché contient les faits 10-Q** : ils sont
  jetés par `ANNUAL_REPORT_FORMS` (`xbrl_facts.py`). Trimestriel et TTM US sont
  donc **dérivables à coût réseau nul** — avec le même filtre anti-DEF 14A.
- **Concepts us-gaap non extraits** alors qu'ils sont dans le même payload [code
  `xbrl_facts.CONCEPTS`, 14 entrées] : `InterestExpense`, `IncomeTaxExpenseBenefit`,
  `IncomeLossFromContinuingOperationsBeforeIncomeTaxes…`,
  `DepreciationDepletionAndAmortization`, `ShareBasedCompensation`,
  `LongTermDebtCurrent` / `DebtCurrent` / `ShortTermBorrowings`,
  `WeightedAverageNumberOfDilutedSharesOutstanding`, `EarningsPerShareDiluted`,
  `PaymentsOfDividends`, `PaymentsForRepurchaseOfCommonStock`,
  `ResearchAndDevelopmentExpense`, `Goodwill`, `InventoryNet`,
  `AccountsReceivableNetCurrent`, `dei:EntityCommonStockSharesOutstanding`,
  `dei:EntityPublicFloat`.
- **API `frames`** (`/api/xbrl/frames/{taxonomy}/{concept}/{unit}/CY2025.json`)
  [connaissance ; utilisée en mesure dans `phase0_10k_text.md`] : un concept pour
  **tous les émetteurs** en un appel → médianes sectorielles, parts de CA d'une
  industrie, sans ZIP.
- **« Financial Statement and Notes » data sets** [connaissance] : contrairement à
  `companyfacts`, **ils portent les dimensions** (segments) en bulk trimestriel.
- **Transcripts d'earnings calls : inexistants à la SEC.** `grep "transcript"` sur
  tout le paquet edgartools : zéro occurrence [lib].

### 2.2 yfinance

**Usage actuel** [code] : `.info` (deux clés de cache), `history` (quotidien
uniquement), états annuels/trimestriels, `.dividends`, `.splits`,
`.institutional_holders`, `.mutualfund_holders`, `.insider_transactions`,
`.recommendations`, `.earnings_dates`, `.news`, `fast_info.currency` ; en script
seulement : `earnings_estimate`, `revenue_estimate`, `eps_trend`, `eps_revisions`.

**Offert et non utilisé** [lib, `ticker.py`, `base.py`, `scrapers/`] :

| Capacité | API | Intérêt pour l'agent |
|---|---|---|
| Actions en circulation historiques | `get_shares_full(start, end)` | dilution / rachats → **nécessaire à tout multiple historique et au DCF par action** |
| États TTM | `ttm_income_stmt`, `ttm_cash_flow` | multiples TTM hors US (AIXA, RIO) |
| Estimations et révisions (API) | `earnings_estimate`, `revenue_estimate`, `eps_trend`, `eps_revisions` hors script ; `growth_estimates` (titre vs industrie/secteur/indice) ; `earnings_history` (surprises) ; `analyst_price_targets` (médiane incluse) | module earnings, **croissance consensus pour le DCF**, y compris hors US |
| Historique des notes | `upgrades_downgrades` (par broker, daté), `recommendations_summary` | révisions de sentiment |
| Événements à venir | `calendar` (prochaine date + fourchettes EPS/CA, **ex-dividende, date de paiement**) | dividendes, earnings |
| Options | `options`, `option_chain(date)` | volatilité implicite, skew — **hors halal pour la détention, mais la vol implicite est une mesure de risque** |
| Détention | `major_holders`, `insider_purchases`, `insider_roster_holders` | % initiés hors US |
| ESG | `sustainability` | peu utile au screening charia |
| Fonds / ETF | `funds_data` : `top_holdings`, `sector_weightings`, `asset_classes`, `fund_operations` (frais) | **décomposer `ISDW.L`** (UCITS, pas de N-PORT) → exposition sectorielle du benchmark |
| Secteurs et industries | `yf.Sector(key)` / `yf.Industry(key)` : `overview`, `top_companies`, `top_performing_companies`, `top_growth_companies`, `research_reports` | poids et leaders sectoriels — **la seule approximation gratuite de « parts de marché »** repérée |
| Screener | `yf.screen(EquityQuery)` + 15 écrans prédéfinis | univers mondial avec cap. en montant |
| Recherche / identité | `Search`, `Lookup`, `isin` | résolution de symboles (piège AIXA/AIXA.DE) |
| Marché | `Market(name).status/summary` | calendrier d'ouverture sans table de fériés maison |
| Temps réel | `WebSocket` / `AsyncWebSocket` | hors besoin long terme |
| Téléchargement groupé | `yf.download(tickers, threads=True)` | watchlist/univers en un appel au lieu d'un `Ticker` par titre |
| Qualité des séries | `history(repair=True)` (erreurs ×100, zéros, mauvais splits/dividendes) ; `actions=True` ; `history_metadata` | **aucun appel n'active `repair`** |
| Clés `.info` lues nulle part | `sharesOutstanding`, `floatShares`, `shortPercentOfFloat`, `enterpriseValue`, `ebitda`, `freeCashflow`, `totalDebt`, `totalCash`, `revenueGrowth`, `earningsGrowth`, `fiftyDayAverage`, `twoHundredDayAverage`, `52WeekChange`, `exDividendDate`, `fiveYearAvgDividendYield`, `heldPercentInsiders/Institutions`, `recommendationMean` | passent **brutes** dans `/profile` (fallback) sans être nommées ni garanties [connaissance sur la liste exacte] |

### 2.3 OHLCV — granularité, profondeur, ajustement, dérivations

**État réel** [code] :

| Dimension | Constat |
|---|---|
| Granularité | **quotidienne uniquement** en pratique. Intraday = FMP seul, sans repli, `data: []` mesuré ; symbole mis **dans le chemin** (`fmp.py:177`) contre la convention `/stable/` → probablement cassé. yfinance offre `1h` sur 730 j, `5m-90m` sur 60 j, `1m` sur 8 j, et `1wk/1mo/3mo` [lib] — rien n'est appelé |
| Profondeur | `/ohlcv` : `max` (souvent 1980-1990→) ; **via MCP, plafond 200 Ko ⇒ ~4 ans max en quotidien** (`5y` ≈ 240 Ko refusé). `/risk` et `/volatility` : 5 ans. Watchlist, marchés : 1 an. `macro-context` : 5 jours |
| Ajustement | `/ohlcv`, `/risk`, `/volatility`, `/benchmark`, `/markets` : **ajusté splits ET dividendes** (`auto_adjust=True`) ; `/history`, watchlist, chart : **ajusté splits seulement** (`auto_adjust=False`). Voulu et documenté, mais **`/ohlcv` ne dit pas dans son payload quelle série il sert**, et si FMP revenait, `historical-price-eod/full` n'est pas ajusté des dividendes [connaissance] → même famille, deux sémantiques selon la source |
| Stockage | aucun panel de prix en base : chaque analyse transversale (univers, secteur) coûterait un appel yfinance par titre |

**Ce qui est dérivé** :
- back [code] : rendements simples, vol empirique, covariance/corrélation (portefeuille
  seulement, intersection 5 ans), GARCH(1,1), perf 1j/5j/1m/YTD/1a, 52 s haut/bas,
  base 100 ;
- **front** [code `finterminal-front/src/utils/technicalIndicators.js`] : SMA 50/200,
  Bollinger 20/2σ, RSI 14 (Wilder), MACD 12/26/9 (EMA amorcée sur la 1re clôture,
  biaisée au début), ATR 14, perf par période. **Invisible pour le MCP**, et calculé
  sur la série ajustée des dividendes.

**Non dérivé nulle part, calculable avec les données déjà reçues** :
drawdown maximal et courant, durée de récupération ; rendements glissants
(1/3/5 ans) et leur distribution ; **bêta et corrélation glissants vs benchmark**
(`ISDW.L`, `^GSPC`, indice local) ; volatilité réalisée glissante et régimes ;
force relative vs secteur/indice ; saisonnalité mensuelle ; ratio de Sharpe/Sortino
(avec un taux sans risque FRED déjà servi) ; VaR/CVaR historiques ; distance aux
moyennes 50/200 ; volume relatif ; gaps et réaction aux publications (prix J−1/J+1
autour des dates d'`earnings_dates`) ; corrélations entre titres suivis hors
portefeuille ; corrélation titre ↔ commodity du mapping (`CL=F`, `HG=F`, `GC=F`).

### 2.4 FMP (`/stable/`)

**Utilisé** : 16 endpoints (§1.1). **Réalité du plan** : voir §1.0. Offre non
utilisée [connaissance, et **tout est à sonder titre par titre**, la restriction
étant par couple endpoint × symbole] :

| Famille | Endpoints | Probabilité d'accès sur le plan actuel |
|---|---|---|
| Valorisation | `discounted-cash-flow`, `levered-discounted-cash-flow`, `enterprise-values`, `owner-earnings`, `key-metrics-ttm`, `ratios-ttm` | faible |
| Scores | `financial-scores` (Piotroski, Altman Z) | faible |
| **Segmentation** | `revenue-product-segmentation`, `revenue-geographic-segmentation` | payant |
| **Transcripts** | `earning-call-transcript` | payant |
| Macro / WACC | `treasury-rates`, `market-risk-premium`, `economic-indicators` | parfois gratuit — **prime de risque pays** utile au WACC |
| Secteur | `sector-pe-snapshot`, `industry-pe-snapshot`, `sector-performance-snapshot` | partiel |
| Prix | `historical-price-eod/dividend-adjusted`, `/non-split-adjusted`, `batch-quote` | EOD partiel |
| Détention / ETF / ESG | `etf/holdings`, `institutional-ownership/*`, `esg-ratings` | payant |
| Entreprise | `shares-float`, `historical-market-capitalization`, `employee-count`, `stock-peers` | partiel |

Conclusion : **FMP n'est pas un gisement sur ce plan**, c'est une dépendance à
réévaluer (§4.4). Les deux seules pistes à sonder sont `treasury-rates` et
`market-risk-premium`.

### 2.5 Finnhub (gratuit, 60 req/min)

**Utilisé** : `company-news`, `calendar/earnings`, `calendar/ipo` (+ `quote` en
health). **Mesuré** : estimations EPS/CA → 403 ; `recommendation` 200 en US mais
**répond `RIO.L` pour `RIO`** ; hors US, rien (`estimates_snapshot_phase0.md`
§7.5-7.6). Gratuit non utilisé [connaissance] : `/stock/metric?metric=all`
(**bêta, séries de ratios annuelles/trimestrielles**, 52 s), `/stock/earnings`
(4 trimestres de surprises), `/stock/insider-sentiment` (MSPR),
`/stock/financials-reported`, `/stock/peers`, `/stock/market-holiday`, et des
données alternatives US (`usa-spending`, `uspto-patent`, `lobbying`). Premium :
transcripts, sentiment, candles, price target, ownership, ETF holdings.

### 2.6 TwelveData (gratuit, 800 crédits/j, 8/min)

**Utilisé** : `/quote` (3e repli quote, repli marchés). `get_news` **consomme un
crédit `/quote` et rend toujours `[]`** (`twelvedata.py:125-131`). Gratuit non
utilisé [connaissance] : **indicateurs techniques côté serveur** (`/rsi`, `/macd`,
`/bbands`, `/sma`, `/ema`, `/atr`, `/adx`, `/stoch`, `/obv`), `/time_series`
jusqu'à 5 000 points et de `1min` à `1month`, `/exchange_rate`, `/market_state`.
`/statistics` (client écrit) est vraisemblablement payant. Au vu du budget (800/j),
calculer les indicateurs en interne reste préférable.

### 2.7 FRED

**Utilisé** : 14 séries (§1.2), un seul endpoint (`series/observations`, tri
descendant, `limit`), sans paramètres `units`/`frequency`/`observation_start`.
**`DXY` pointe sur `DTWEXBGS`**, l'indice dollar large de la Fed, pas le DXY
d'ICE (`fred.py:39`). **Profondeur servie tronquée à 120 observations**, soit
~6 mois sur les séries quotidiennes.

> **2026-09-17 — ce paragraphe est le plus périmé du document.** **14 séries au
> 14/09 → 72 clés au 17/09** [code], dont la totalité de la colonne « coût de la
> dette / WACC » du tableau ci-dessous (`MOODYS_BAA`, `MOODYS_AAA`,
> `BAA_SPREAD_10Y`, `AAA_SPREAD_10Y`, `IG_OAS`, `BBB_OAS`, `CCC_OAS`,
> `EM_CORP_OAS`, `EURO_HY_OAS`), les taux réels et points morts (`TIPS_5Y/10Y/30Y`,
> `BREAKEVEN_5Y/10Y`, `FORWARD_INFLATION_5Y5Y`), la courbe complète
> (`TREASURY_1M` → `TREASURY_30Y`, `SPREAD_10Y_3M`, `SOFR`, `EFFR`, `IORB`), le
> cycle (`SAHM_RULE`, `RECESSION_PROBABILITY`, `NBER_RECESSION`, `INITIAL_CLAIMS`,
> `NONFARM_PAYROLLS`, `INDUSTRIAL_PRODUCTION`, `CONSUMER_SENTIMENT`,
> `OECD_LEADING_INDICATOR`), les conditions financières (`NFCI`, `ANFCI`,
> `STLFSI`, `VIX`), la liquidité (`FED_BALANCE_SHEET`, `TGA_WEDNESDAY`, `RRP_ON`,
> `RESERVES`) et les commodities (`WTI_SPOT`, `BRENT_SPOT`, `HENRY_HUB_SPOT`,
> `COPPER_PRICE`, `IRON_ORE_PRICE`). Les **fonctions d'API** listées en bas du
> tableau sont câblées (`units`, `frequency`, `aggregation_method`,
> `observation_start/end`, `/releases/dates` via `/macro/us/calendar`) — **sauf les
> vintages ALFRED**, toujours absents. Le libellé `DXY` dit désormais ce que la
> clé est ; la clé, elle, **reste** `DTWEXBGS` (front et schéma MCP). Trois séries
> ont été **refusées sur mesure** et il faut connaître les motifs : `USSLIND`
> (arrêtée), `GDPNOW` (prévision, hors doctrine), `DFF` (doublon d'`EFFR` avec
> week-ends remplis par report).

**Non utilisé et utile** [connaissance ; identifiants à confirmer] :

| Besoin | Séries |
|---|---|
| **Coût de la dette / WACC** | `DBAA`, `DAAA` (rendements Moody's), `BAA10Y`, `AAA10Y`, `BAMLC0A0CM` (OAS IG), `BAMLC0A4CBBB` (OAS BBB) — **seul l'OAS high yield est servi** |
| Taux réels et inflation anticipée | `DFII10` (TIPS 10 ans), `T10YIE`, `T5YIFR` |
| Courbe | `T10Y3M` (meilleur prédicteur de récession que 10-2), `DGS3MO`, `DGS5`, `SOFR` |
| Cycle / récession | `SAHMREALTIME`, `USREC`, `RECPROUSM156N`, `INDPRO`, `PAYEMS`, `ICSA`, `UMCSENT`, `HOUST`, `NAPM` absent (ISM retiré de FRED) |
| Conditions financières | `NFCI`, `STLFSI4`, `VIXCLS` |
| Liquidité | `WALCL`, `RRPONTSYD` |
| Commodities | `DCOILWTICO`, `DHHNGSP` (Henry Hub) — pour 75,8 % d'un portefeuille adossé aux matières [mesure `debrief_roadmap.md` cat. 5] |
| Fonctions d'API | `units=pc1` (glissement annuel calculé par FRED), `frequency`+`aggregation_method`, **ALFRED `realtime_start/vintage_dates`** (données non révisées, anti look-ahead), `/releases/dates` (calendrier de publication) |

### 2.8 BCE (SDMX, sans clé)

**Utilisé** : MRR, HICP global, PIB, chômage, Euribor 3M (mensuel), €STR, et
`EXR.D.USD.EUR.SP00.A` pour `/risk`. **Le taux suivi (MRR) n'est plus le taux
pilote** : c'est la facilité de dépôt (DFR) depuis 2024 [connaissance].

> **2026-09-17** — **`FM.D.U2.EUR.4F.KR.DFR.LEV` est câblée** : `ECB_MAIN_RATE`
> sert la DFR (2,50 % contre 2,65 % de MRR, mesurés le 2026-09-16) et `ECB_MRR`
> est ajoutée pour la MRR, clé additive. **Corriger la donnée sous une clé stable
> rend le consommateur juste sans le toucher** — d'où le refus de créer
> `ECB_DEPOSIT_RATE` à côté d'une clé fausse. `€STR` sert désormais de **taux sans
> risque** à `/portfolio/performance` (ACT/360, dernier taux publié à la date ou
> avant, jamais un taux inventé). **6 séries au 14/09 → 7 au 17/09** [code].
> Restent absents de la liste ci-dessous : **la courbe `YC`** (donc pas de taux
> sans risque EUR long pour actualiser un émetteur européen), le **CISS**, `IRS`,
> `BSI`, `MIR`, le HICP sous-jacent et les autres paires `EXR`.

**Non utilisé** [connaissance ; clés à confirmer] : `FM.D.U2.EUR.4F.KR.DFR.LEV`
(DFR) ; HICP sous-jacent ; **courbe des taux zone euro (`YC`)** — taux sans risque
EUR pour actualiser un émetteur européen ; rendements souverains par pays (`IRS`) ;
M3 et crédit (`BSI`) ; coût du crédit aux entreprises (`MIR`) ; indice de stress
**CISS** ; autres paires `EXR` (GBP, CHF, JPY) — utiles dès qu'une ligne cote en
GBp (`ISWD.L`, refusé faute de change GBP) ; taux de change effectif de l'euro.

### 2.9 Autres sources déjà branchées ou screenées

- **FINRA** : seul le short interest bimensuel est servi. Non utilisé
  [connaissance] : volumes de ventes à découvert quotidiens (Reg SHO), données
  OTC/ATS. Faible priorité long terme.
- **FinanceDatabase** : `summary` (description d'activité) est stocké mais servi
  seulement via le screener ; aucune capitalisation en montant.
- **Screené PRENDRE et jamais fait** (`debrief_roadmap.md` §3.1) : **API EIA**
  (stocks et production énergie) et **CFTC COT** (positionnement sur CL, NG, HG,
  GC, SI), tous deux branchables sur `PORTFOLIO_COMMODITY_MAPPING`.
- **Absentes et non screenées**, pertinentes pour le DCF : jeux annuels gratuits
  de **Damodaran** (prime de risque actions, primes pays, bêtas et coûts du
  capital sectoriels, spreads par notation synthétique) [connaissance].

---

## 3. Couverture par module analytique

### 3.1 Tableau de couverture

| # | Module | Couverture | Ce qui existe | Données manquantes, nommées |
|---|---|---|---|---|
| 1 | **Macro** | **PARTIELLE** | 14 séries FRED + 6 BCE (niveau, deltas 3m/6m/1a) ; indices, FX, 9 futures (1 an) ; mapping positions ↔ commodities | spreads IG/BBB, rendements Baa/Aaa, taux réels et points morts, `T10Y3M`, DFR BCE, courbe EUR, CISS, PMI ; **profondeur servie ~6 mois en quotidien** ; fondamentaux commodities (EIA) et positionnement (COT) ; vintages ALFRED ; calendrier de publications macro |
| 2 | **Secteur / concurrence** | **PARTIELLE (faible)** | GICS niv. 1 approximé (91,8 %), industrie (64,5 %), 10 pairs, exposition sectorielle du portefeuille, screener sur 9 ratios US | **CA par segment et par zone** ; parts de marché ; agrégats sectoriels (médianes ROE/marge/multiples par industrie) ; SIC SEC ; capitalisation en montant ; pairs hors US ; comparaison pair à pair des séries (pas d'outil multi-tickers) ; concurrents nommés (Item 1 du 10-K) |
| 3 | **Qualité / valorisation** | **PARTIELLE** | Qualité US : 14 concepts annuels sur 20 ans + 9 ratios bulk ; multiples courants yfinance (P/E, P/B, EV/EBITDA, PEG) ; recoupements anti-faux positifs | **aucun historique de multiples** (P/E, EV/EBITDA, FCF yield dans le temps) ; EV calculée ; FCF, ROIC, marge FCF ; SBC ; qualité des bénéfices (accruals) ; Piotroski/Altman/O-score ; dilution historique (`shares_full`) ; trimestriel et TTM US ; **tout le bloc pour les émetteurs IFRS/20-F** (RIO → 404) |
| 4 | **DCF** | **ABSENTE** | ingrédients épars : OCF, capex, dette LT, cash, actions de base (moyennes pondérées), `DGS10`, estimations FMP (refusées sur le portefeuille), `beta` yfinance brut | **charges d'intérêts, impôt et résultat avant impôt, D&A, SBC, dette CT, actions diluées, variation du BFR** ; prime de risque actions ; spread de crédit / notation synthétique ; bêta calculé et contrôlable ; croissance consensus exposée (le snapshot existe mais n'est pas servi) ; taux sans risque EUR ; aucun moteur ni hypothèse versionnée |
| 5 | **Earnings** | **PARTIELLE** | calendrier (2 routes + qualification d'accord), surprises, recommandations, objectifs de cours, estimations FMP (liste fixe), insiders | **transcripts** ; **guidance et communiqués EX-99.1** ; réconciliation non-GAAP ; **historique des révisions** (capturé en base, non servi) ; `upgrades_downgrades` ; MD&A 10-Q ; données trimestrielles longues ; réaction du cours aux publications ; estimations hors US exposées |
| 6 | **Technique** | **PARTIELLE côté front / ABSENTE côté agent** | OHLCV quotidien ; SMA 50/200, Bollinger, RSI, MACD, ATR, perf **dans le front** ; perf et 52 s côté back | indicateurs servis par l'API/MCP ; séries hebdomadaires et mensuelles ; drawdowns ; force relative vs indice/secteur ; volume relatif ; **plus de ~4 ans via MCP (plafond 200 Ko)** ; série brute explicitement nommée dans `/ohlcv` |
| 7 | **Patterns quantitatifs** | **ABSENTE** | GARCH(1,1) ; covariance 5 ans du portefeuille ; breadth 13F et short interest comme séries | saisonnalité ; rendements glissants ; momentum et réversion ; corrélations glissantes ; facteurs (taille/valeur/qualité) ; panel de prix stocké de l'univers ; séries point-in-time ; réaction post-publication ; séries longues de révisions d'estimations servies |
| 8 | **Risque de portefeuille** | **PARTIELLE (la plus avancée)** | vol empirique, corrélations, GARCH par ligne, concentration, effet change, exposition sectorielle, benchmark flux pour flux, cash | drawdown max/courant du portefeuille ; VaR/CVaR ; **bêta vs benchmark** ; contributions marginales au risque ; stress tests et scénarios (taux, dollar, pétrole) ; exposition géographique par CA ; liquidité (ADV/position) ; risque de crédit émetteur ; exposition factorielle |
| 9 | **Allocation** | **ABSENTE (volontairement)** | suivi DCA vs cible, poids live | tout outil d'allocation. **La doctrine l'exclut** (« mesure seulement ») sur mesure : 4-6 lignes, Markowitz instable. Pour un agent, le manque réel n'est pas un optimiseur mais **les entrées d'une décision** : écart pondéré par conviction, valorisation relative, budget de risque par ligne |
| 10 | **Dividendes** | **PARTIELLE** | historique complet (FMP/yfinance), rapprochement encaissé/annoncé, rendement et payout courants, XIRR incluant les dividendes | croissance historique du dividende (CAGR 5/10 ans) ; couverture par le FCF ; **calendrier ex-dividende à venir** (`calendar` yfinance inutilisé) ; historique du payout ; rachats (`PaymentsForRepurchaseOfCommonStock`) ; retenues à la source par pays ; **ratio de purification** (part de revenus non conformes) — spécifique halal et absent partout |

**Transverse, spécifique à un terminal halal** : les ratios financiers AAOIFI
(dette/capitalisation, trésorerie et placements portant intérêt/capitalisation,
créances/actif, part de revenus non conformes) **ne sont pas calculés**, alors que
`CLAUDE.md` montre qu'ils ont été calculés à la main pour dater la péremption du
statut (TMDX à 27,85 % de dette/cap, marge de prix de 7,7 %). La doctrine interdit
un **verdict** maison, pas une **mesure** : servir les ratios chiffrés, sourcés et
datés, sans verdict, reste compatible. Le numérateur « revenus non conformes » n'a
en revanche **aucune source gratuite**.

### 3.2 Hypothèse de départ, point par point

**(a) « Analyse technique : OHLCV brut sans aucun indicateur calculé » —
INFIRMÉE à moitié, CONFIRMÉE pour l'agent.**
Le front calcule SMA 50/200, Bollinger, RSI, MACD et ATR
(`technicalIndicators.js`, utilisé par `PricesChart`, `TechnicalStats`,
`PerformanceTable`). Mais **rien n'est exposé par l'API ni le MCP** : un agent ne
voit que l'OHLCV brut, et ne peut en lire que ~4 ans par appel. Trois compléments :
les indicateurs du front tournent sur une série ajustée des dividendes (moyenne
mobile non comparable au prix coté) ; le MACD est biaisé en début de série ; et
pour un horizon 3-10 ans, le vrai manque n'est pas RSI/MACD mais **drawdown, bêta,
rendements glissants et force relative** — que ni le back ni le front ne calculent.
Criticité réelle : **moyenne**, pas majeure.

**(b) « Absence de transcripts d'earnings calls » — CONFIRMÉE, mais mal
priorisée.**
Aucune source gratuite ne les porte : la SEC ne les publie pas (zéro occurrence
dans edgartools), FMP et Finnhub les réservent au payant. **Mais le trou majeur du
module earnings n'est pas là** : les communiqués de résultats (EX-99.1 des 8-K
item 2.02), avec guidance et réconciliation non-GAAP, sont **gratuits, officiels et
parsables** (`EarningsRelease.from_filing`), tout comme la MD&A des 10-Q. Ils ne
sont pas exploités. De même, l'historique des révisions d'estimations est déjà
capturé en base et n'est servi par aucune route. Les transcripts sont un
complément qualitatif ; la guidance et les révisions sont l'ossature.

**(c) « Analyse sectorielle : ni parts de marché ni CA par segment » —
CONFIRMÉE, et le trou est plus large.**
- CA par segment : **absent et structurellement invisible** par la voie choisie,
  puisque `companyfacts` n'a pas de dimensions. Accessible gratuitement par dépôt
  (edgartools `by_dimension`) ou en bulk (Financial Statement and Notes data sets),
  avec un coût de normalisation élevé : les axes et membres sont propres à chaque
  émetteur.
- Parts de marché : **aucune source gratuite** ne les publie. On peut au mieux les
  approximer par le CA relatif entre pairs (API `frames` + `universe`) ou par les
  poids `yf.Industry().top_companies`. C'est une approximation, et elle doit être
  nommée comme telle.
- **Compléments** : pas d'agrégats sectoriels (médianes par industrie, pourtant
  calculables par une simple jointure `financial_metrics` × `universe`) ; taxonomie
  GICS approximée par la communauté plutôt que SIC officiel ; capitalisation stockée
  en catégorie et non en montant ; pairs et métriques limités aux émetteurs US.

**(d) « Pas de bêta ni de coût de la dette pour un WACC propre » — bêta PARTIEL,
coût de la dette CONFIRMÉ absent, et le WACC manque de bien plus.**
- **Bêta** : il existe, relayé brut depuis `yfinance .info["beta"]` dans `/ratios`,
  c'est-à-dire sur la voie qui répond réellement. Mais sa méthode est opaque
  (vraisemblablement 5 ans mensuel contre le S&P 500 [connaissance]), l'indice est
  inadapté pour AIXA ou RIO, il n'y a aucun historique et il ne peut pas être
  recalculé contre le benchmark `ISDW.L`. Or tout est déjà là pour le calculer :
  séries 5 ans et moteur numpy de `risk.py`.
- **Coût de la dette** : absent. Il manque `InterestExpense` (non extrait), la dette
  à court terme (non extraite), les spreads IG/BBB et les rendements Baa (non servis
  par FRED), et toute notation, synthétique ou réelle.
- **Au-delà de l'hypothèse**, un WACC propre manque aussi du taux d'impôt effectif,
  de la prime de risque actions et des primes pays, d'un taux sans risque EUR (courbe
  `YC` de la BCE) pour les lignes européennes, et de la valeur de marché de la dette.
  Le DCF lui-même manque de D&A, de SBC, du BFR et des actions diluées.

**Trous majeurs absents de l'hypothèse de départ**

1. **FMP est quasi mort sur le plan actuel, donc tout repose sur yfinance**, un
   scraper sans contrat. C'est le risque systémique de la couverture (§4.4), plus
   grave que n'importe quel champ manquant.
2. **Le portefeuille réel est le moins bien couvert.** Les briques les plus riches
   (fondamentaux longs, insiders, 13F, gouvernance, blocs, short interest) sont US
   uniquement. RIO rend 404 sur `/fundamentals/long` (IFRS) et AIXA est exclu
   partout. Les gisements existent pourtant : 20-F/6-K dans edgartools, TTM et
   estimations yfinance hors US.
3. **Aucune donnée trimestrielle ou TTM longue.** Les 10-Q sont dans `companyfacts`
   mais filtrés.
4. **Aucune série historique de valorisation.** Pas de multiples dans le temps, pas
   d'actions en circulation dans le temps : impossible de dire « cher par rapport à
   son histoire ».
5. **Des données capturées mais non servies** : révisions d'estimations en base,
   clés `.info` non nommées.
6. **Ratios de conformité AAOIFI non mesurés**, sur un terminal dont c'est la
   raison d'être (§3.1).
7. **Aucun outil multi-tickers dans le MCP.** Comparer 10 pairs coûte 10 appels par
   famille de données. Seul `/screener` est transversal, et sur 9 ratios.

---

## 4. Dette technique et fiabilité

### 4.1 Sources en conflit sur un même champ

| Champ | Conflit | Ampleur | Traitement actuel |
|---|---|---|---|
| EUR/USD | BCE (fixing, `/risk`) vs yfinance spot (`/summary`, `/history`, `/benchmark`) | **1,01 %** le 2026-08-20 [mesure] | assumé et nommé (`fx_source`, `fx_as_of`) |
| Prochaine date de résultats | `/earnings-calendar` (Finnhub) vs `/earnings-surprises` (FMP/yfinance) | **34 désaccords sur 63** [mesure] | qualifié par le panneau watchlist, pas par les routes ticker |
| Série de prix | ajustée dividendes (`/ohlcv`, `/risk`, `/benchmark`) vs splits seuls (`/history`, watchlist) | jusqu'à **−4,77 %** sur 117 points sur 123 [mesure] | voulu ; **`/ohlcv` ne nomme pas sa série** |
| Volatilité d'une ligne EUR | `/risk` (convertie en USD) vs `/volatility` (devise locale) | AIXA 67,73 % vs 67,36 % | assumé et nommé |
| Poids d'une ligne | `/summary` (prix live) vs `/risk` (clôture `as_of`) | jusqu'à 0,90 point | assumé et nommé |
| Consensus analystes RIO | Finnhub rend `RIO.L` (35 analystes) vs yfinance ADR (10) | distribution sans rapport [mesure] | Finnhub non câblé sur cette famille (piège dormant) |
| Forme de `profile`, `earnings-surprises`, `dividends-splits` | selon la source qui répond | aucune clé commune sur surprises | déclaré dans les descriptions MCP, **non normalisé** |
| `/all` quote vs `/quote` | branche yfinance brute vs normalisée | forme différente | TODO en commentaire (`ticker.py:1083`) |
| XBRL inter-tags | tags différents d'une même chaîne, même dépôt | 676 cas sur 12 émetteurs [mesure] | priorité sémantique, `tag_used` exposé |

### 4.2 Faux positifs et pièges documentés

Neutralisés, à ne pas réintroduire :

- DEF 14A ×1000 sur `NetIncomeLoss` (ROE à 19 933 %, 1,04 % des points) ;
- pay ratio incohérent sur 4 émetteurs sur 20 ;
- plancher à 1 de `daysToCoverQuantity` (40,1 % des lignes) ;
- `changePercent = 100` par convention ;
- rupture d'émetteur sur un même ticker (GORO) ;
- ROE positif sur fonds propres négatifs (760 émetteurs) ;
- CAGR complexe en Python ;
- dérive +3,37 % de la breadth 13F ;
- zéros du legacy 13D/G ;
- 0,50 artefactuel de `beneficial_ownership` ;
- dette/capex REIT ×3,2 ;
- repli trompeur sur le résultat avant impôt ;
- `source` qui mentait sur `/ohlcv` intraday et `/analyst-grades` ;
- quote périmée d'une semaine sous le TTL `profile`.

Encore ouverts :

| Piège | Où | Effet |
|---|---|---|
| **10 familles sur 23 rendent 200 avec `data` vide sur un ticker inexistant** | `try_sources_chain` | un agent peut lire « pas de dividende » là où il faut lire « symbole inconnu » ; seule la description MCP prévient |
| Refus de plan FMP → **503** au lieu de 404 | `/analyst-estimates` sur EOG, RIO | invite à retenter une réponse figée |
| `ZZZZ` → **503** sur `/volatility` et les familles yfinance | `AttributeError` interne à yfinance | même confusion panne/absence |
| « Pas de split » indiscernable de « appel échoué » | `FMPService._get` lève `DataIncompleteError` sur une liste vide | ambiguïté documentée, non corrigée |
| `DXY` = `DTWEXBGS` | `fred.py:39` | mauvais libellé : indice dollar large, pas l'ICE DXY |
| Taux BCE suivi = MRR, pas DFR | `ecb.py:45` | le « taux directeur » affiché n'est pas le taux pilote |
| `twelvedata.get_news` brûle un crédit et rend `[]` | `twelvedata.py:125` | quota consommé pour rien |
| Intraday FMP : symbole dans le chemin | `fmp.py:177` | probablement toujours vide |
| `period` ignoré sur la voie FMP de `/ohlcv` | `ticker.py:294` | dormant tant que FMP ne sert pas cette famille |
| `market_cap` de l'univers est une catégorie texte | `models.py:115` | aucune pondération possible par capitalisation |

**2026-09-17 — trois lignes de ce tableau sont refermées, les autres tiennent** :
le **refus de plan FMP en 503** sur `/analyst-estimates` ne sort plus (le repli
yfinance répond, #100), **`DXY` porte un libellé juste** et **le taux BCE suivi
est la DFR** (#99, clés conservées). **Toujours ouverts, revérifiés [code]** :
200 vide sur ticker inexistant (**12** familles épinglées désormais, contre 10),
`ZZZZ` → 503 sur les familles yfinance, « pas de split » indiscernable d'un appel
échoué, `twelvedata.get_news` qui brûle un crédit, intraday FMP symbole-dans-le-chemin,
`period` ignoré côté FMP, `market_cap` en catégorie texte.

### 4.3 Endpoints lents ou instables

| Endpoint | Latence mesurée | Garde-fou | Risque |
|---|---|---|---|
| `/insiders` | **10,63 s** à froid | cap à 50 Form 4 | fenêtre effective réduite en silence si le cap mord (`window_days_effective`) |
| `/governance` | 2,5-14,7 s en prod | hard timeout 18 s | **~3 s de marge** ; 503 constaté en rafale |
| `/ownership-filings` | 5,86 s ; 34,3 s sans garde | hard timeout 18 s | edgartools non bornable (retries figés à l'import) |
| `/watchlist/metrics` | 4,51 s à froid pour 25 titres | endpoint séparé | croît linéairement avec la watchlist |
| `/health?deep` | 6,10 s | clé requise | FRED à 5 001 ms observé |
| `/portfolio/summary` | 1,5-1,9 s | non caché | une série d'appels yfinance par chargement |
| Breadth 13F à la requête | ~25 s | pré-calcul en base | impossible en synchrone |
| Pay ratio pluriannuel | 18-22 s pour 3 proxies | non livré | hors de portée synchrone |
| Réponses volumineuses | `/filings` JPM 4,5 Mo ; `/ohlcv` 5 ans ~240 Ko | **plafond MCP 200 Ko, refus sans troncature** | l'agent ne voit pas l'historique long |

### 4.4 Fragilités de source et de dépendances

- **Monoculture yfinance.** Prix live, ratios, états hors FMP, estimations,
  dividendes, splits, FX live, marchés, volatilité et top holders en dépendent. Ce
  n'est ni une API officielle ni un contrat : un changement côté Yahoo casse la
  majorité du terminal d'un coup. Aggravants : aucun `repair=True`, et une session
  `curl_cffi` qui imite Chrome (contournement anti-bot).
- **FMP payé en complexité, pas en données.** Il reste en tête de 12 chaînes pour
  une liste fixe de symboles, et chaque refus reconsomme le budget de 250/j (voir
  4.5).
- **edgartools** : `~=5.36` autorise une dérive jusqu'à 5.49 installé. Le dépôt
  s'appuie sur des comportements non contractuels (`HTTPStatusError` nu, `TIMEOUT`
  inutilisé, zéros du legacy), et **les tests qui les verrouillent sont marqués
  `network`, donc désélectionnés par défaut**. Tout nouvel usage (segments, 10-K,
  8-K) déclenche des téléchargements paresseux qui doivent passer par
  `_run_metered`. Le serveur MCP intégré d'edgartools (`python -m edgar.ai`)
  contournerait `SEC_LIMITER` : **ne pas le brancher tel quel**.
- **FINRA** : l'accès anonyme fonctionne alors que la documentation exige une clé.
  Un porteur OAuth est prêt.
- **FinanceDatabase** : fraîcheur communautaire, GICS approximé. Facteur limitant
  de la couverture FINRA (82,5 %) et des pairs.

### 4.5 Cache : absences et asymétries

- **Aucun cache négatif, nulle part.** `_get` ne met en cache que les succès (FMP,
  Finnhub, TwelveData, SEC). Un symbole refusé par FMP reconsomme donc un appel du
  budget de 250/j **à chaque requête et sur chaque famille**. Or FMP est en tête de
  la chaîne pour la plupart des tickers, qu'il refuse.
- **Non caché par conception** : `/portfolio/summary`, les panneaux watchlist
  (délégués), `/peers` et `/screener` (base locale), `get_yahoo_quote` (couvert par
  le cache de route de 5 min).
- **TTL en dur** dans `fx.py:33-34` (3 600 s et 604 800 s), contre la convention
  `CACHE_TTL`.
- **Redis absent ⇒ aucun cache**, et tous les quotas sont consommés au rythme des
  requêtes. La dégradation gracieuse est voulue, mais sans alerte.
- Les séries FRED et BCE sont cachées 6 h sous une clé qui porte `limit`, ce qui
  est correct. Le vrai défaut est ailleurs : la profondeur servie est trop courte.

### 4.6 Observabilité et exploitation

- **Aucun taux d'échec mesuré en continu.** Aucune métrique ; `health?deep` ne
  pingue qu'**AAPL en dur**, symbole que FMP sert. Il ne peut donc pas voir la
  restriction par symbole qui touche le portefeuille. Tous les taux de ce document
  sont des sondages ponctuels.
- **Rafraîchissements tous manuels** : univers, 13F (trimestriel), bulk XBRL
  (trimestriel), statut halal. Le cron du snapshot d'estimations n'a jamais été
  confirmé disponible sur le plan Railway. Aucun signal ne prévient d'un jeu
  périmé, hormis les `snapshot_date` servies.
- **Dérive documentation ↔ code** : `CLAUDE.md` annonce 43 outils MCP pour 46
  réels. `ROUTING_POLICY` décrit trois chaînes que les routes ne suivent pas. Neuf
  méthodes client ne sont jamais appelées.

  > **2026-09-17** — le compteur de `CLAUDE.md` est **à jour (57, vérifié par
  > grep)** et la dérive est devenue une **règle écrite** plutôt qu'un constat :
  > cinq documents de branche de septembre annoncent cinq compteurs différents
  > (49, 50, 51, 52 → 57), chacun juste depuis sa propre base. En revanche
  > `ROUTING_POLICY` n'est toujours pas suivi sur les trois mêmes familles, et les
  > méthodes mortes sont **huit** (le neuvième item était `get_insider_transactions`
  > compté deux fois : la version yfinance est appelée, celle de Finnhub non) —
  > revérifiées une par une [code].

---

## 5. Synthèse, triée par criticité

Criticité jugée pour **un agent d'analyse long terme adossé au MCP**. « Coût
d'accès » désigne la source gratuite la plus proche. Ce n'est pas un devis
d'implémentation.

| # | Criticité | Trou ou fragilité | Modules touchés | Gisement gratuit le plus proche | Coût d'accès | État au 2026-09-17 (relu dans le code) |
|---|---|---|---|---|---|---|
| 1 | **CRITIQUE** | Monoculture yfinance (scraper) + FMP quasi mort sur le plan : aucune redondance réelle sur les prix, ratios et estimations | tous | SEC (fondamentaux US), BCE/FRED (FX, macro), TwelveData (prix de secours, 800/j) | élevé | **TOUJOURS OUVERT, et déplacé.** Aucune redondance nouvelle sur les **prix** — le point de rupture unique est intact. Le déséquilibre s'aggrave côté analystes (#100 : `/analyst-estimates` prend un repli yfinance, `/analyst-actions` et `/growth-estimates` n'ont aucune voie FMP, et **deux attributs privés** `Ticker._analysis._earnings_trend` sont dans le chemin) et se réduit ailleurs : macro par FRED/BCE/CFTC (#99, #105), fondamentaux longs et `/quality` par la SEC (#101, #103). FMP n'a rien gagné, et **toujours aucun cache négatif** (cf. ligne 13). |
| 2 | **CRITIQUE** | **DCF impossible** : pas de charges d'intérêts, d'impôt, de D&A, de SBC, de dette CT, d'actions diluées, de BFR | DCF, qualité | concepts us-gaap **déjà dans `companyfacts` en cache** (`xbrl_facts.CONCEPTS`) | **faible** | **PARTIEL (#101, #103) — les postes existent, le moteur non.** `len(CONCEPTS)` = **35 au 17/09** contre 14 au 14/09 [code], dont les seize postes visés : `interest_expense`, `income_tax`, `pretax_income`, `depreciation_amortization`, `share_based_compensation`, `debt_current`, `long_term_debt_current`, `short_term_borrowings`, `shares_outstanding_diluted`, `eps_diluted`, `dividends_paid`, `share_repurchases`, `research_and_development`, `goodwill`, `inventory`, `accounts_receivable`. **Reste : le DCF n'est pas implémenté** — aucun moteur, aucune hypothèse versionnée, et le **WACC reste hors périmètre** (`grep -ri wacc app/` → 0 fichier [code], arbitrage non tranché : « la prime de risque est une hypothèse, pas une mesure »). **La variation du BFR n'est toujours pas dérivable** : `accounts_payable` n'est pas dans `CONCEPTS`. Trois pièges mesurés à connaître avant de consommer ces postes : la dette courante **ne s'additionne jamais** (somme > total dans 167 couples sur 741), D&A tranché par mesure (1 452 conflits contre 586), R&D « hors IPR&D acquise » **avant** le total. |
| 3 | **CRITIQUE** | **Portefeuille réel mal couvert** : émetteurs IFRS/20-F et non-US exclus des briques SEC (RIO 404, AIXA exclu) | qualité, DCF, earnings, dividendes | edgartools `TwentyF`/`SixK`/`CurrencyConverter` ; yfinance `ttm_*`, estimations hors US | moyen | **PARTIEL (#101, #104) — RIO est servi pour de bon.** La gate de `/fundamentals/long` ne porte plus sur `ifrs-full` mais sur l'absence des **deux** taxonomies ; la taxonomie principale se lit sur le **dernier rapport annuel original** (166 émetteurs du bulk reclassés) ; la devise de **présentation** est servie sans aucune conversion ; `/quality` hérite du même chemin ; et RIO.L (GBp) est corrigé du **facteur 100 d'`Adj Close`** (#104 : +50,8 % de rendement total sur 5 ans au lieu de +112,2 % avant correctif). **Reste : `AIXA.DE` est toujours 404 `out_of_coverage`** sur les neuf endpoints à source US (regex `is_us_ticker` inchangée) ; `TwentyF`/`SixK`/`CurrencyConverter` d'edgartools toujours non utilisés ; `ttm_income_stmt`/`ttm_cash_flow` toujours jamais appelés [code]. |
| 4 | **HAUTE** | Pas de coût de la dette ni de bêta contrôlable ; ni prime de risque ni taux sans risque EUR | DCF, risque | FRED `DBAA`/`BAA10Y`/`BAMLC0A0CM` ; bêta calculable depuis `risk.py` ; BCE `YC` ; Damodaran | faible à moyen | **PARTIEL (#99, #102, #105).** Servis : les rendements Moody's et tous les OAS (`MOODYS_BAA`, `MOODYS_AAA`, `BAA_SPREAD_10Y`, `AAA_SPREAD_10Y`, `IG_OAS`, `BBB_OAS`, `CCC_OAS`, `EM_CORP_OAS`, `EURO_HY_OAS`), les taux réels et points morts, `interest_expense` par exercice, et un **bêta calculé et contrôlable** par `/ticker/{s}/risk-metrics` — quotidien **et** hebdomadaire, avec erreur-type, variante de Blume, indice servi (`benchmark.selection`) et les désaccords **nommés** (`currency_mismatch`, `close_time_mismatch` : RIO 0,927 en quotidien contre 1,083 en hebdomadaire). €STR sert de taux sans risque à `/portfolio/performance`. **Reste : prime de risque actions et primes pays** (Damodaran toujours non screené), **courbe EUR `YC` absente** (`EcbClient.SERIES` = 7 clés, aucune `YC`), aucune notation synthétique, valeur de marché de la dette, et le **WACC hors périmètre**. |
| 5 | **HAUTE** | Aucun trimestriel ni TTM long ; aucun historique de multiples ni d'actions en circulation | qualité/valorisation, earnings, quant | faits 10-Q de `companyfacts` (filtrés) ; yfinance `get_shares_full` ; edgartools `TTMCalculator` | faible à moyen | **TOUJOURS OUVERT.** `ANNUAL_REPORT_FORMS` filtre toujours les faits 10-Q du `companyfacts` déjà en cache, `get_shares_full` est toujours jamais appelé [code], `TTMCalculator` non utilisé, et **aucun historique de multiples** n'existe. Seul gain de bord (#103) : `shares_outstanding_diluted` et `shares_outstanding_end` existent **par exercice**, donc la dilution **annuelle** est lisible — pas la trimestrielle, et pas les multiples dans le temps. |
| 6 | **HAUTE** | Guidance, communiqués de résultats et MD&A non exploités (le vrai manque du module earnings, avant les transcripts) | earnings | edgartools `EightK.earnings` → `EarningsRelease.guidance/.eps_reconciliation` ; `TenQ` | moyen (parsing heuristique, `SEC_LIMITER`) | **TOUJOURS OUVERT, et intact.** `grep -rn "EarningsRelease\|risk_factors\|management_discussion\|TwentyF" app/` → **0 occurrence** [code]. Ni guidance, ni communiqué EX-99.1, ni réconciliation non-GAAP, ni MD&A. Le constat du §3.2(b) tient donc en entier : c'est le trou majeur du module earnings, avant les transcripts, et il n'a pas été touché. |
| 7 | **HAUTE** | CA par segment et par zone absent ; `companyfacts` n'a pas de dimensions | secteur, DCF | edgartools `by_dimension` par dépôt ; SEC Financial Statement and Notes data sets | élevé (normalisation par émetteur) | **TOUJOURS OUVERT, et intact.** `grep -rn "by_dimension\|segment" app/ --include=*.py` → **0 occurrence** [code]. `companyfacts` reste sans dimensions par construction ; ni le chemin par dépôt (edgartools) ni les *Financial Statement and Notes data sets* n'ont été ouverts. |
| 8 | **HAUTE** | Ratios AAOIFI (dette/cap, trésorerie/cap, créances/actif) non mesurés sur un terminal halal ; ratio de purification introuvable | transverse halal, dividendes | dette + cash XBRL × capitalisation yfinance (mesure sans verdict) ; purification : aucune source gratuite | faible (ratios) / sans source (purification) | **TOUJOURS OUVERT — et c'est le trou dont l'écart au possible s'est le plus creusé.** Les numérateurs sont désormais **tous** extraits par exercice (`long_term_debt`, `debt_current`, `long_term_debt_current`, `short_term_borrowings`, `cash_and_equivalents`, `accounts_receivable`, `assets`) et le prix remis dans la base du dépôt est déjà résolu pour l'Altman Z (#103, `split_factor_since_filing`). Mais **aucun ratio AAOIFI n'est calculé** : les quatre occurrences d'« AAOIFI » dans `app/` sont des docstrings de doctrine [code]. **Arbitrage non tranché** — la doctrine interdit un verdict maison, pas une mesure, mais rien n'a été décidé. Le **ratio de purification reste sans aucune source gratuite**. |
| 9 | **HAUTE** | Indicateurs dérivés invisibles pour l'agent (drawdown, bêta et corrélation glissants, rendements glissants, force relative) + plafond MCP ~4 ans d'OHLCV | technique, quant, risque | calcul interne sur les séries yfinance déjà reçues ; hebdomadaire/mensuel via `interval` | faible | **PARTIEL (#102) — largement bouché côté agent.** `/ticker/{s}/risk-metrics` sert drawdown max et courant, courbe sous l'eau hebdomadaire, VaR/CVaR 95 % et 99 % historiques, bêta, corrélation, R², alpha **avec son erreur-type**, Sharpe, Sortino, Calmar, information ratio, Treynor, tracking error, rendements glissants et force relative — chacun avec son **seuil d'observations mesuré** (189 / 378 / 504 / 756) et `insufficient_history` plutôt qu'un chiffre bruité. **Reste : `/ohlcv` n'a toujours ni hebdomadaire ni mensuel** (`timeframe` ∈ {`1day`, `1hour`, `4hour`} [code `ticker.py:264`]), le **plafond MCP de 200 Ko est inchangé** (~4 ans d'OHLCV par appel), saisonnalité et régimes de volatilité absents, et les indicateurs du front (SMA 50/200, Bollinger, RSI, MACD, ATR) restent **invisibles pour l'agent**. |
| 10 | **MOYENNE** | Révisions d'estimations capturées en base mais servies par aucune route ; `upgrades_downgrades`, `growth_estimates`, `calendar` inutilisés | earnings, DCF | table `analyst_estimates_snapshot` ; yfinance | **faible** | **BOUCHÉ (#100).** `/ticker/{s}/estimate-revisions` + outil `ticker_estimate_revisions` servent `analyst_estimates_snapshot` depuis Postgres, **sans Redis** (un cache rendrait invisible la capture de 22:00 UTC) ; `upgrades_downgrades` est servi par `/analyst-actions` (TTL 6 h : une note est un **événement daté**) et `growth_estimates` par `/growth-estimates` (référence `SP5` **nommée** dans le payload). **Reste hors périmètre : `calendar` de yfinance n'est toujours pas appelé** [code], donc pas de date d'ex-dividende ni de date de paiement (cf. ligne 18). |
| 11 | **MOYENNE** | Macro incomplète et tronquée : pas de spreads IG, taux réels, `T10Y3M`, DFR, courbe EUR ; 120 observations (~6 mois en quotidien) ; pas d'EIA/COT pour 75,8 % du portefeuille adossé aux matières | macro | FRED, BCE, EIA, CFTC (déjà screenés PRENDRE) | faible à moyen | **PARTIEL, largement (#99, #105).** **14 séries FRED au 14/09 → 72 clés au 17/09** (`CORE_SERIES` reste à 14 pour le tableau de bord, écart délibéré : 58 appels par chargement évités) ; **6 séries BCE → 7** ; la profondeur n'est plus tronquée (`observation_start`/`units`/`frequency`/`aggregation_method`/`limit` jusqu'à 100 000, défaut **inchangé octet pour octet**) ; `T10Y3M`, les spreads IG/BBB, les taux réels et la DFR sont servis ; `/macro/us/extended` (7 groupes), `/curve` (une courbe est **une** séance, aucune interpolation), `/net-liquidity` (`RRPONTSYD` en **milliards** contre millions : +38 % sans la conversion), `/calendar` (11 releases, FOMC écarté) et `/macro/cftc/positioning` (9 contrats, Legacy **écarté sur mesure**) existent. **Reste : courbe EUR `YC` et CISS absents ; l'API EIA n'est toujours pas branchée** (`grep -ril eia app/` → 0 [code] — chantier en cours hors `main`) ; 3 ans seulement sur les 6 séries ICE BofA (licence, `note` servie) ; **pas de vintages ALFRED**. |
| 12 | **MOYENNE** | Pas d'agrégats sectoriels ni de capitalisation en montant ; GICS approximé ; aucun outil multi-tickers dans le MCP | secteur, valorisation | jointure `financial_metrics` × `universe` ; API SEC `frames` ; `Company.sic` ; `yf.Industry` | faible à moyen | **TOUJOURS OUVERT.** `Universe.market_cap` est toujours une **catégorie textuelle** [code `app/db/models.py:115`], aucun agrégat sectoriel n'est calculé (la jointure `financial_metrics` × `universe` reste à écrire), l'API SEC `frames` et `yf.Industry` ne sont pas appelées, `Company.sic` non lu. Et **aucun des 57 outils MCP n'est multi-tickers** : seuls `screener` et `screener_options` sont transversaux [code]. |
| 13 | **MOYENNE** | Aucun cache négatif : chaque refus FMP reconsomme le budget de 250/j | fiabilité | — | faible | **TOUJOURS OUVERT.** `FMPService._get` n'écrit dans le cache qu'**après** tous ses garde-fous (`fmp.py:142`) : un refus de plan (402/403), un 404 et un corps vide (`DataIncompleteError`) ne laissent aucune trace, donc chaque requête reconsomme le budget de 250/j sur chaque famille [code]. |
| 14 | **MOYENNE** | Aucun taux d'échec mesuré en continu ; `health?deep` sonde AAPL en dur | fiabilité | — | faible | **TOUJOURS OUVERT.** Aucune métrique, aucun Prometheus/Sentry ; `health?deep` pingue toujours **AAPL en dur** (`app/routes/health.py:127-138`), donc ne peut toujours pas voir la restriction par symbole qui touche le portefeuille. **Deux sources neuves ne sont même pas listées dans `/health`** : FINRA et la CFTC (trou nommé dans la doctrine). Tous les taux de ce document restent des sondages ponctuels — **aucun n'a été revérifié au 17/09**. |
| 15 | **MOYENNE** | Refreshes manuels (univers, 13F, bulk) et cron d'estimations non confirmé ; pas d'alerte de péremption | secteur, holders, screener, earnings | — | faible | **TOUJOURS OUVERT.** Les quatre `refresh_*` / `snapshot_estimates` / `set_halal_status` restent manuels, le cron Railway du snapshot d'estimations n'est **toujours pas confirmé**, et aucune alerte de péremption n'existe. L'état du trimestre 13F **n'a pas été vérifié** dans cet addendum. |
| 16 | **MOYENNE** | Dérive de version edgartools et tests verrouillant ses comportements désélectionnés par défaut | fiabilité SEC | — | faible | **TOUJOURS OUVERT, et le risque s'est matérialisé ailleurs.** L'épingle `edgartools ~=5.36` n'a pas bougé et ses tests restent marqués `network`. Surtout : la suite **complète** a porté un échec réel — `tests/test_risk_network.py` épinglait `shape_version == "v1"` alors que #104 a porté `TICKER_VOLATILITY_SHAPE_VERSION` à `v2` [code] — et **`-m "not network"` le cachait**, c'est-à-dire précisément la commande recommandée. **Corrigé par la PR #106** (mergée, `main` à `101b9c2`) : le test lit la constante, et les 4 tests réseau du fichier passent [mesure 17/09]. Leçon portée en doctrine : `grep -rn '"v[0-9]"' tests/` en plus du grep des compteurs d'outils. |
| 17 | **MOYENNE** | Conflits servis sans arbitrage côté route ticker : dates de résultats (34/63), formes selon la source (profile, surprises, dividendes), `/all` non normalisé | earnings, fiabilité | — | faible à moyen | **TOUJOURS OUVERT.** Les 34 désaccords sur 63 restent qualifiés par le seul panneau watchlist, pas par les routes ticker ; `/all` n'est toujours pas normalisé ; les formes qui dépendent de la source restent **3** familles épinglées (`SHAPE_DEPENDS_ON_SOURCE`, [code]). Deux familles neuves **assument** un vocabulaire propre plutôt que d'imiter FMP (`/analyst-actions`, `/growth-estimates`), et la règle est désormais écrite : on ne normalise vers FMP que quand on a **mesuré** que c'est la même donnée. |
| 18 | **MOYENNE** | Dividendes : ni croissance historique, ni couverture FCF, ni calendrier ex-dividende, ni rachats | dividendes | `PaymentsOfDividends`/`…RepurchaseOfCommonStock` XBRL ; yfinance `calendar` | faible | **PARTIEL (#101) — les entrées existent, aucune route ne les sert comme dividende.** `dividends_paid` et `share_repurchases` sont extraits par exercice, donc croissance du dividende **versé**, rachats et couverture par l'OCF sont **dérivables** sans appel réseau nouveau. **Reste : rien ne les expose sous le module dividendes**, le **calendrier ex-dividende est toujours absent** (`calendar` yfinance jamais appelé [code]), l'historique du payout et les retenues à la source n'existent pas, et le ratio de purification reste sans source. |
| 19 | **MOYENNE** | Risque de portefeuille sans drawdown, VaR/CVaR, bêta vs benchmark, stress ni liquidité | risque | séries déjà chargées par `/risk` et `/benchmark` | faible | **PARTIEL (#102).** `/portfolio/performance` sert le **TWR** — et le chantier a d'abord mesuré pourquoi il fallait une route neuve : lus naïvement sur `/history`, qui monte quand on **verse**, les rendements donnaient 138,9 % de volatilité et un drawdown de −55,2 % (une vente lue comme un krach) contre 23,85 % de TWR et 32,00 % réels. Sont servis, sous seuils : volatilité, VaR/CVaR, bêta, corrélation, Sharpe/Sortino/Calmar/IR/Treynor, tracking error, drawdowns. **Conséquence dite dans le payload : au 2026-09-16, 134 observations, donc seuls le TWR et les drawdowns sont réellement servis** (volatilité vers décembre 2026, bêta vers septembre 2027, ratios vers mars 2029). **Reste : contributions marginales au risque, stress tests et scénarios, exposition géographique par CA, liquidité (ADV/position), risque de crédit émetteur, exposition factorielle.** |
| 20 | **BASSE** | Transcripts d'earnings calls absents | earnings | **aucune source gratuite** (FMP/Finnhub payants, SEC n'en publie pas) | payant | **TOUJOURS OUVERT, et toujours sans source.** `grep -ril transcript app/` → **0** [code]. Aucune source gratuite n'est apparue ; la SEC n'en publie pas, FMP et Finnhub les réservent au payant. Le §3.2(b) reste valide dans les deux sens : ce n'est pas le trou majeur du module earnings — la guidance (ligne 6) l'est, et elle est toujours ouverte aussi. |
| 21 | **BASSE** | Parts de marché absentes | secteur | aucune source ; approximation par CA relatif entre pairs (`frames`) ou `yf.Industry` | moyen, approximatif | **TOUJOURS OUVERT.** Aucune source ; ni l'API `frames`, ni `yf.Industry().top_companies` ne sont appelées [code]. L'approximation par CA relatif entre pairs reste à écrire, et devrait être **nommée comme une approximation**. |
| 22 | **BASSE** | 200 vide sur ticker inexistant (10/23 familles) ; 503 au lieu de 404 (refus de plan, `ZZZZ` yfinance) | fiabilité agent | — | faible | **TOUJOURS OUVERT, et le périmètre a grandi.** Un 503 a disparu : `/analyst-estimates` ne rend plus 503 par refus de plan, le repli yfinance répond. Mais **deux familles neuves rejoignent les « 200 avec `data` vide »** — `ticker_growth_estimates` et `ticker_analyst_actions`, mesurées sur `ZZZZ` le 2026-09-16 — portant la liste épinglée de 10 à **12** (`EMPTY_ON_UNKNOWN_TOOLS`, [code]) : un refus Yahoo hors US ressemble trait pour trait à un titre sans historique de notes. `ZZZZ` → **503** sur les familles yfinance : inchangé (défaut amont, `AttributeError` interne). |
| 23 | **BASSE** | Libellés faux ou datés : `DXY` = `DTWEXBGS`, BCE MRR au lieu de DFR ; `period` ignoré côté FMP ; intraday FMP probablement cassé | macro, technique | FRED/BCE | faible | **PARTIEL (#99).** **Bouché : les deux libellés qui mentaient.** `DXY` porte désormais un libellé qui dit `DTWEXBGS` (indice dollar large de la Fed, 26 devises) — **clé conservée** pour le front et le schéma MCP ; `ECB_MAIN_RATE` pointe sur la **DFR** et `ECB_MRR` est ajoutée. Les libellés sont **servis** (`label`, `series_id` dans chaque réponse et les deux tableaux de bord), pas seulement écrits en commentaire. **Reste : `period` toujours ignoré sur la voie FMP de `/ohlcv`**, **intraday FMP toujours avec le symbole dans le chemin** (`/stable/historical-chart/{interval}/{symbol}` [code]) donc probablement toujours vide, et **`/ohlcv` ne nomme toujours pas sa série dans son payload** — choix assumé par #104 (« la série corrigée, sans drapeau »), pas un oubli. |
| 24 | **BASSE** | Code mort et `ROUTING_POLICY` non suivi (9 méthodes, 3 chaînes) ; `twelvedata.get_news` brûle un crédit ; TTL FX en dur ; `CLAUDE.md` à 43 outils au lieu de 46 | dette | — | faible | **PARTIEL.** Bouché : le compteur de `CLAUDE.md`, désormais à **57** et vérifié par grep, avec la règle écrite noir sur blanc (« un compteur global annoncé par un document de branche est périmé à la seconde où une autre branche part »). **Reste : les huit méthodes mortes, revérifiées une par une au 17/09** (FMP `get_key_metrics`, `get_institutional_positions_summary` ; Finnhub `get_news_sentiment`, `get_recommendation_trends`, `get_insider_transactions` ; TwelveData `get_time_series`, `get_statistics` ; yfinance `get_major_holders`) [code] ; `ROUTING_POLICY` toujours non suivi sur `quote`, `ohlcv_daily` et `holders` ; `twelvedata.get_news` **brûle toujours un crédit `/quote` pour rendre `[]`** (`twelvedata.py:125`) ; TTL FX toujours en dur. |
| 25 | **BASSE** | Intraday effectivement absent | technique | yfinance `1h` (730 j) | faible, peu utile à 3-10 ans | **TOUJOURS OUVERT** (et toujours jugé peu utile à 3-10 ans). `timeframe` reste ∈ {`1day`, `1hour`, `4hour`}, l'intraday n'a que la voie FMP probablement cassée, et aucun intervalle yfinance (`1h`, `5m-90m`, `1m`) n'est appelé [code]. |

# tradermonty/claude-trading-skills — RETENU (17/20)

Le nom de l'artefact était **exact** : le dépôt existe sous `tradermonty/claude-trading-skills`.

## Fiche d'identité

| Élément | Valeur mesurée | Commande qui l'a lue |
|---|---|---|
| Nom complet | `tradermonty/claude-trading-skills` | `gh api repos/tradermonty/claude-trading-skills --jq '.full_name'` |
| Licence | **MIT** (fichier LICENSE, 1 068 octets) | `gh api repos/.../license --jq '[.license.spdx_id,.license.name,(.size|tostring)]|@tsv'` |
| Archivé | **non** (`false`) | `gh api repos/... --jq '.archived'` |
| Copie d'un autre dépôt | **non** — `fork=false`, `parent=none` | `gh api repos/... --jq '.fork, (.parent.full_name // "none")'` |
| Étoiles | **10 980** | `gh api repos/... --jq '.stargazers_count'` |
| Forks | 1 605 | `gh api repos/... --jq '.forks_count'` |
| Issues ouvertes | 56 | `gh api repos/... --jq '.open_issues_count'` |
| Taille | **87 065 Ko** (~85 Mo), 3 843 fichiers | `gh api repos/... --jq '.size'` + sortie Gitingest « Files analyzed: 3843 » |
| Créé le | 2025-10-19 | `gh api repos/... --jq '.created_at'` |
| **Dernier commit (branche `main`)** | **2026-12-14T20:56:11Z** — soit **1 jour** avant la mesure (15/12/2026) | `gh api 'repos/tradermonty/claude-trading-skills/commits?per_page=1' --jq '.[0].commit.committer.date'` |
| Branche principale | `main` | `gh api repos/... --jq '.default_branch'` |
| Tests | **839 chemins** portant `test_`, `_test` ou `tests/` | `gh api repos/.../git/trees/main?recursive=1 --jq '.tree[].path' \| grep -ciE "test_\|_test\|tests/"` |
| CI | **15 workflows actifs** : CI, CodeQL, *CoinGecko contract canary*, *Compat nightly*, *Docs site*, *FMP contract canary*, *Packaged deps nightly smoke*, *Public CSV contract canary*, *Quality dashboard refresh*, *Release skills*, *Hand-maintained skill docs drift*… | `gh api repos/.../actions/workflows --jq '.workflows[] \| [.name,.state] \| @tsv'` |
| Dernières exécutions CI | 3 runs du 2026-12-15T08:43:05Z en `action_required` (**en attente d'approbation d'un mainteneur, pas en échec**) | `gh api 'repos/.../actions/runs?per_page=3' --jq '.workflow_runs[] \| [.name,.conclusion,.created_at] \| @tsv'` |

Note de méthode : Gitingest complet a rendu **8,6 M de tokens pour 3 843 fichiers** — trop gros pour une lecture intégrale. Relancé avec `-i "*.md"` (1 143 fichiers, 1,9 M tokens), puis la lecture s'est appuyée sur l'arbre Git et sur `skills-index.yaml` (86 315 octets, 2 715 lignes), que le dépôt maintient lui-même. Le `README.md` **n'a pas pu être lu par Gitingest** (`Error reading file with 'cp1252'`) ; il a été récupéré par `gh api repos/.../contents/README.md --jq '.content' | base64 -d` → 51 841 octets.

## Les skills, comptés

**Le README n'annonce aucun total chiffré** (aucune ligne du type « N skills ») ; c'est donc l'arbre qui tranche.

- **Fichiers `SKILL.md` dans le dépôt : 187.**
- **Noms distincts : 83.**
- `skills-index.yaml` déclare **83 entrées** (`grep -c '^- id:'`) — l'index et l'arbre concordent exactement.

L'écart 187 → 83 vient de la duplication par véhicule, exactement comme sur `anthropics/financial-services` : chaque skill existe dans `skills/<nom>/SKILL.md` **et** dans un plugin (`plugins/analysis`, `plugins/portfolio`, `plugins/screeners`, `plugins/backtesting`), et dix d'entre eux une troisième et quatrième fois sous `examples/weekly-trade-strategy/` et `examples/weekly-trade-strategy/.claude/`.

Répartition des 187 fichiers (`grep '/SKILL.md$' | sed 's|/skills/.*||' | sort | uniq -c`) :

| Emplacement | Fichiers |
|---|---|
| `skills/` (canonique, 1 par nom) | 83 |
| `plugins/portfolio/skills/` | 25 |
| `plugins/analysis/skills/` | 24 |
| `plugins/screeners/skills/` | 20 |
| `plugins/backtesting/skills/` | 15 |
| `examples/weekly-trade-strategy/skills/` | 10 |
| `examples/weekly-trade-strategy/.claude/skills/` | 10 |

**Maturité déclarée par l'index** (`grep -oE '^  status: .*' | sort | uniq -c`) : 63 `production`, 15 `beta`, 5 `experimental`.

**Données exigées**, tirées des blocs `integrations:` de `skills-index.yaml` (comptage par script Python sur les 83 blocs). Intégrations marquées `requirement: required` :

| Source exigée | Skills |
|---|---|
| `fmp` (Financial Modeling Prep) | **20** |
| `websearch` | 5 |
| `user_input` / fichier local | 4 |
| `chart_image` (capture de graphique) | 3 |
| `snapshot_json` | 3 |
| `csv_input` | 2 |
| `public_csv` | 2 |
| `sec_edgar`, `company_ir`, `official_macro`, `coingecko`, `yfinance`, `ohlcv_file`, `mt5_local_files`, `catalyst_events_json`, `manifoldbt` | 1 chacun |

Toutes intégrations confondues (requises **ou** optionnelles) : `local_calculation` 38, `fmp` 34, `websearch` 6, `finviz` 4, `fmp_mcp` 2, `alpaca` 2. **38 skills sur 83 déclarent un calcul purement local** — c'est la part transposable sans aucune source externe.

### Les skills qui servent une case P13, et par quel outil on remplace leur source

| Skill | Sa méthode | Données qu'il exige | Outil MCP FinTerminal qui les remplace | Poste de l'équipe |
|---|---|---|---|---|
| **`cot-contrarian-detector`** | Méthode Jason Shapiro : positionnement net des *large speculators* (« non-commercial ») sur 65 marchés à terme, **indice COT à 3 ans et à 26 semaines par marché**, classement des extrêmes en `CROWDED_LONG` / `CROWDED_SHORT`. Le SKILL.md dit explicitement : « automates crowding DETECTION only (step 1 of 5) — it does not generate trade signals by itself » | API *Commitment of Traders* de FMP | **`cftc_positioning`** (nous servons déjà la donnée brute ; c'est l'indice de foule et le percentile qui nous manquent) | Macro / régimes |
| **`ibd-distribution-day-monitor`** | Règle IBD : clôture en baisse d'au moins 0,2 % sur volume supérieur à la séance de référence ; expiration à 25 séances, invalidation à +5 % ; grappes d5/d15/d25 ; classes de risque NORMAL/CAUTION/HIGH/SEVERE. Gère le piège des demi-séances (référence = dernière séance pleine du calendrier XNYS embarqué) | Clé FMP **requise**, Python 3.9+ avec PyYAML et requests | **`ticker_ohlcv`** (clôture + volume quotidiens de QQQ/SPY suffisent) | Marchés / régimes |
| **`ftd-detector`** | *Follow-Through Day* de William O'Neil — confirmation de bas de marché | OHLCV quotidien | **`ticker_ohlcv`** | Marchés / régimes |
| **`data-quality-checker`** | Contrôle avant publication : cohérence d'échelle de prix (ETF vs futures), notation des instruments, concordance date/jour de semaine, totaux d'allocation, unités. Second mode `check_research_panel.py` : grille structurelle hors-ligne sur un panel point-in-time, qui **bloque sur `INSUFFICIENT_DATA` au lieu de conclure « pas d'edge »**. « No external API keys required. No third-party Python packages required » | **Aucune** — stdlib Python seule, sur un fichier markdown local | **Aucun outil à remplacer** : s'applique tel quel à nos propres livrables (note du matin, fiches) | Transverse / qualité |
| `market-top-detector` | Composite : Distribution Days d'O'Neil + détérioration des leaders selon Minervini | OHLCV + univers | `ticker_ohlcv`, `markets_movers`, `markets_sector_performance` | Marchés |
| `us-market-bubble-detector` | Grille Minsky/Kindleberger révisée, quantitative | FMP + macro | `macro_regime_stress`, `markets_valuation_history`, `markets_volatility` | Macro |
| `downtrend-duration-analyzer` | Histogrammes des durées historiques de repli | OHLCV long | `ticker_ohlcv`, `markets_industry_recessions` | Macro |
| `relative-strength-ranker` | Percentiles **réels** de force relative en coupe, avec couverture auditable et prix datés ajustés | Univers de prix datés | `tickers_batch`, `markets_sector_performance` | Marchés |
| `signal-postmortem` + `weekly-performance-digest` | Enregistrement et analyse *a posteriori* des signaux émis : taux de réussite, espérance, motifs | Journal local de signaux | **`research_signals` / `research_signal`** — nous émettons des signaux mais ne mesurons pas leur devenir | Recherche |
| `institutional-flow-tracker` | Variation de détention institutionnelle et flux de portefeuille (13F) | FMP (endpoint 13F = plan payant) | `ticker_holders`, `ticker_ownership_filings` | Smart money |
| `dividend-growth-ranker` | Classement de la croissance du dividende sur **quatre années civiles complètes**, règles G1 fixes | FMP | `ticker_dividends_splits`, `ticker_shareholder_returns` | Dividendes |
| `finviz-screener` | Traduit une demande en langage naturel en codes de filtre FinViz, **construit l'URL et l'ouvre dans Chrome** | Aucune clé pour le screener public ; FINVIZ Elite auto-détecté via `$FINVIZ_API_KEY` | `screener`, `screener_global`, `screener_global_options` | Screener |

### Ce que nous avons déjà (doublons à ne pas porter)

`macro-regime-detector` (→ `macro_regime_inflation_liquidity`, `macro_regime_stress`), `earnings-calendar` (→ `ticker_earnings_calendar`), `economic-calendar-fetcher` et `fxmacrodata-calendar` (→ `macro_calendar`, `agenda`), `us-stock-analysis` (→ `ticker_tear_sheet`), `technical-analyst` (→ `ticker_technicals`), `market-news-analyst` (→ `ticker_news`), `sector-analyst` (→ `markets_sector`, `markets_sector_detail`, `markets_sectors`).

### Ce que la doctrine du dépôt refuse (exclu de la note d'utilité)

Au moins **huit** skills ne mesurent pas, ils conseillent une position ou une allocation : `position-sizer`, `futures-position-sizer`, `volatility-target-sizer`, `exposure-coach` (« net exposure ceiling, growth-vs-value bias »), `drawdown-circuit-breaker`, `exit-manager`, `pre-trade-discipline-gate`, `options-strategy-advisor`. Le schéma GitDiagram pointe en outre un `allocation_engine.py` dans `stanley-druckenmiller-investment`. `ibd-distribution-day-monitor` lui-même « emit TQQQ/QQQ exposure recommendations » : **on garde sa règle de détection des Distribution Days, on jette sa recommandation d'exposition.** Ajoutons `portfolio-manager` (passe par Alpaca MCP, un courtier) et toute la famille `backtesting` / `mt5-robot-tester` / `manifoldbt-backtester`, hors périmètre d'un terminal de mesure.

## Le schéma

**GitDiagram obtenu.** `https://gitdiagram.com/tradermonty/claude-trading-skills` → mesure `curl` : **HTTP 200, 178 228 octets, `text/html; charset=utf-8`**. La page porte bien un `flowchart TD` Mermaid.

Le schéma regroupe les skills en quatre zones autour d'un nœud central « Investor » : *Market Review* (breadth, uptrend, exposure, macro regime, market top), *Trade Research* (screeners, VCP, analyse technique, dimensionnement, grille pré-trade), *Portfolio and Memory* (portefeuille, dividendes, mémoire du trader, postmortems, performance) et *Research Improvement* (pipeline de recherche d'edge et génération de skills).

Recoupement avec le code : la structure en quatre groupes correspond aux quatre répertoires `plugins/` relevés dans l'arbre (`analysis`, `portfolio`, `screeners`, `backtesting`) ; les liens `click` du Mermaid pointent vers des scripts réels (`market_breadth_analyzer.py`, `position_sizer.py`, `allocation_engine.py`…). **Le point important du schéma est confirmé par les sources : toutes les flèches partent de l'investisseur humain** — aucune n'enchaîne un skill sur un autre. La page le dit elle-même (« the human investor directs each step », « does not assert any calls or ordering between skills ») et précise qu'elle n'a pas échantillonné les manifestes de workflow. Elle se présente comme générée par IA.

## Les trois portes

**Porte A — Accès : OUVERTE.**
- Pas de carte bancaire pour obtenir l'artefact : licence MIT, dépôt public, lecture par `gh api` sans jeton payant.
- Fournisseurs payants : le README est explicite (`grep -niE "paid|subscription|API key"`) — FMP en palier gratuit à **250 requêtes/jour**, avec cette réserve citée mot pour mot : « The free plan does not serve every endpoint: several skills need the stock screener, economic calendar, 13F ownership or some quote endpoints and require a paid plan » ; FINVIZ Elite à **39,50 $/mois ou 299,50 $/an** ; Alpaca via un MCP de courtier. **Mais aucun de ces fournisseurs payants n'est `required`** pour plus de 20 skills (FMP), et FinTerminal route déjà FMP : la règle du projet — garder la méthode, remplacer la source par nos outils MCP — s'applique sans frais nouveaux. Le README documente même un « No API Key Starter Path » de cinq skills.
- Détection de robot : **aucun contournement relevé.** `finviz-screener` *construit une URL* et l'ouvre dans Chrome (« Strict filter validation to prevent URL injection ») ; il ne moissonne pas le HTML et ne récupère aucun cookie de session. Les sources publiques utilisées sont des CSV publics, SEC EDGAR et des pages de relations investisseurs.
- Conditions d'usage : MIT, aucune clause restreignant la reprise.

**Porte B — Utilité : OUVERTE.** Le lot P13 demande des méthodes que nous n'avons pas, et quatre au moins répondent précisément : la foule spéculative COT indexée sur 3 ans/26 semaines (nous servons la donnée CFTC brute, pas l'indice), les Distribution Days et le Follow-Through Day sur nos propres OHLCV, le postmortem de signaux au-dessus de `research_signals`, et une grille de qualité de données qui tombe pile sur la règle maison « aucun chiffre sans sa mesure ». Ce qu'ils calculent est bien ce que la case demande : ce sont des détecteurs documentés règle par règle, pas des avis.

**Porte C — Licence : OUVERTE.** MIT (`spdx_id = "MIT"`, LICENSE de 1 068 octets vérifié). Ni absente, ni AGPL, ni GPL : le code **et** les données sont reprenables.

## La note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **4 / 5** | Sur 83 skills, une douzaine servent une case que nous n'avons pas, dont 4 de premier rang (COT, Distribution Days, FTD, qualité de données). Pas 5 : le gros du dépôt est exécution, dimensionnement, backtesting et journal de trading — hors périmètre d'un terminal qui mesure. |
| Licence | **3 / 3** | MIT. |
| Poids des dépendances | **2 / 3** | La méthode elle-même est légère : Python 3.9+, PyYAML ≥ 6.0, requests ≥ 2.31, et 38 skills en calcul purement local. Mais le dépôt pèse 87 065 Ko / 3 843 fichiers et 34 skills embarquent leur propre client FMP : on recopie des instructions, pas une bibliothèque. |
| Maintenance | **2 / 2** | Non archivé ; dernier commit **2026-12-14**, soit 1 jour — bien en deçà de 6 mois. |
| Tests et CI | **2 / 2** | 839 chemins de test ; 15 workflows actifs, dont trois *contract canaries* (FMP, CSV publics, CoinGecko) qui surveillent la dérive des fournisseurs, plus CodeQL et un *nightly smoke*. Réserve notée : les 3 derniers runs sont `action_required`. |
| Provenance | **2 / 2** | 10 980 étoiles, 1 605 forks, 56 issues ouvertes, auteur identifié. Les SKILL.md citent leurs propres numéros de ticket (#765, #676) et séparent explicitement détection et signal. |
| Doublon avec l'existant | **1 / 2** | Huit familles recoupent nos outils (régimes macro, calendriers, tear sheet, technique, news, secteurs) ; les détecteurs retenus, eux, ne doublonnent rien. |
| Coût réseau | **1 / 1** | Chemins hors-ligne documentés, cache local des barres quotidiennes, 38 skills sans réseau. |
| **Total** | **17 / 20** | |

## Décision

**RETENU.** 17/20, au-dessus du seuil de 14, avec 4/5 en utilité (seuil : au moins 3).

Ce qu'on porte, et seulement cela : les **règles de détection**, réécrites sur nos outils MCP. Par ordre de valeur — `cot-contrarian-detector` (indice COT 3 ans / 26 semaines par-dessus `cftc_positioning`), `ibd-distribution-day-monitor` et `ftd-detector` (règles O'Neil par-dessus `ticker_ohlcv`), `data-quality-checker` (grille de contrôle sur nos propres livrables, sans aucune donnée externe), `signal-postmortem` (mesure du devenir de `research_signals`).

Ce qu'on laisse : les huit skills de dimensionnement, d'exposition et de sortie, l'`allocation_engine.py`, le `portfolio-manager` branché sur un courtier, et toute la famille backtesting. La règle d'arbitrage est au niveau du skill, pas du dépôt : d'un même skill on peut garder la détection et jeter la recommandation d'exposition, et `ibd-distribution-day-monitor` est exactement ce cas.

## Ce que cette fiche ne prouve pas

- **Je n'ai lu que 4 des 83 SKILL.md en entier** (`cot-contrarian-detector` 8 653 o, `data-quality-checker` 11 390 o, `ibd-distribution-day-monitor` 9 794 o, `finviz-screener` 13 867 o). Les 79 autres sont jugés sur leur `summary`, leur `category`, leur `status` et leurs `integrations` tels que `skills-index.yaml` les déclare — un index maintenu par l'auteur, que je n'ai pas recoupé ligne à ligne avec chaque fichier. Un skill peut exiger une donnée que son entrée d'index n'annonce pas.
- **Je n'ai exécuté aucun script du dépôt** et ne peux donc rien dire de la justesse numérique des 839 tests : j'ai compté des chemins de fichiers portant `test`, pas des assertions qui passent.
- **Les 3 dernières exécutions CI sont `action_required`, pas `success`** : je n'ai pas vérifié la dernière exécution *réussie* de chaque workflow, donc « CI verte » n'est pas démontré — seulement « CI nombreuse et active ».
- Le compte de 83 vient de l'arbre Git et de l'index ; **je n'ai pas vérifié que les 187 fichiers dupliqués sont des copies identiques** (seuls les noms de répertoire concordent). Si un plugin porte une variante divergente du fichier canonique, mon compte de noms distincts reste juste mais « ce sont des copies » serait inexact.
- Le périmètre payant est lu dans le README, **pas testé** : je n'ai appelé aucun endpoint FMP ni FinViz et ne peux pas confirmer lesquels basculent réellement en plan payant.
- Le schéma GitDiagram est généré par IA ; j'ai recoupé sa structure en quatre groupes et ses liens `click` avec l'arbre, mais pas le détail de chaque flèche.

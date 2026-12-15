# JerBouma/FinanceToolkit — RETENU comme SOURCE DE FORMULES (15/20), ÉCARTÉ comme dépendance

Lot P23 de l'artefact « Parallèle » — bibliothèque d'analyse fondamentale.
Évalué le 2026-12-15.

## Fiche d'identité

| Élément | Valeur mesurée | Commande qui l'a lue |
|---|---|---|
| Dépôt | `JerBouma/FinanceToolkit` | — |
| Licence | **MIT** | `gh api repos/JerBouma/FinanceToolkit --jq '.license.spdx_id'` → `MIT` ; recoupé par `gh api repos/JerBouma/FinanceToolkit/license --jq '.license.spdx_id + " | " + .path'` → `MIT | LICENSE.txt` |
| Archivé | non (`"archived":false`) | `gh api repos/JerBouma/FinanceToolkit --jq '.archived'` |
| Étoiles | 5 631 | `gh api repos/JerBouma/FinanceToolkit --jq '.stargazers_count'` |
| Forks | 665 | idem, `.forks_count` |
| Issues ouvertes | 13 | idem, `.open_issues_count` |
| Taille du dépôt | 357 057 Ko (≈ 349 Mo) | idem, `.size` |
| Créé le | 2019-04-08 | idem, `.created_at` |
| **Dernier commit de `main`** | **2026-12-09T20:08:19Z** (« v2.4.4 (#952) ») | `gh api 'repos/JerBouma/FinanceToolkit/commits?per_page=1' --jq '.[0].commit.committer.date'` — et **pas** `pushed_at`, qui dit 2026-12-14 (activité de branches, pas de `main`) |
| Version publiée | 2.4.4, roue de 4,69 Mo, mise en ligne le 2026-12-09 | `curl https://pypi.org/pypi/financetoolkit/json` → HTTP 200, 206 836 octets, `application/json` ; `license` = MIT |
| Fichiers de test | **251** fichiers `tests/**/test_*.py` | `gh api 'repos/.../git/trees/main?recursive=1' --jq '[.tree[]|select(.path|test("^tests/.*test_.*\\.py$"))]|length'` |
| CI | 5 workflows : `unit_tests`, `linting`, `release`, `mcp_registry`, `live_sources` | `gh api '...git/trees/main?recursive=1'` filtré sur `.github/workflows` |
| Dernier run CI vert | `Run Unit Tests` **success** le 2026-12-09T20:08:24Z | `gh api 'repos/.../actions/runs?per_page=10&branch=main' --jq '.workflow_runs[] \| "\(.created_at) \(.name) \(.conclusion)"'` |
| Dernier run CI rouge | `Live Sources` **failure** le 2026-12-13T20:52:14Z | idem |
| Issues « source de données » ouvertes | **7**, dont `#996 Data source check failed: Yahoo Finance income statement` (2026-12-13) | `gh api 'repos/.../issues?labels=data-source&state=open&per_page=10'` |
| Sources de l'ingestion | 453 fichiers, **3,9 M de tokens estimés** (16 609 916 octets de texte) | `python -m gitingest https://github.com/JerBouma/FinanceToolkit -o FinanceToolkit.txt -i "*.py" -i "*.md" -i "*.toml" -i "*.yml" -i "*.yaml" -e "tests/*"` |

## Ce que le dépôt fait vraiment

Lu dans le code ingéré, pas dans le README.

**Ce n'est plus « une bibliothèque de ratios ».** Le paquet `financetoolkit/`
compte, par sous-paquet (comptés sur les lignes `FILE: financetoolkit/...` de
l'ingestion) : `economics` 69 modules, `fixedincome` 61, `econometrics` 48,
`models` 41, `options` 38, `portfolio` 36, `risk` 31, `technicals` 28,
`mcp_server` 25, `utilities` 11, `ratios` 11, `cache` 9, `performance` 7,
`etf` 5, `discovery` 3, plus 12 modules à la racine.

Mesures qui servent directement la question P23 (« apporte-t-il un ratio ou un
modèle que nous n'avons pas ? ») :

- **164 méthodes `get_*` dans `ratios/ratios_controller.py`** (compté :
  `grep -cE '^    def get_[a-z0-9_]+'` sur les lignes 211301→239630 de
  l'ingestion). Elles vont du `current_ratio` au
  `cyclically_adjusted_price_to_earnings_ratio`, au `percent_accruals`, au
  `net_operating_assets`, au `composite_equity_issuance`, au
  `cash_based_operating_profitability`, au `net_net_working_capital_per_share`.
- **10 modèles de détresse** dans `models/distress/` :
  `altman_model.py`, `chs_model.py` (Campbell-Hilscher-Szilagyi),
  `fulmer_model.py`, `grover_model.py`, `ohlson_model.py`, `shumway_model.py`,
  `springate_model.py`, `taffler_model.py`, `zmijewski_model.py`, plus
  `credit_model.py`.
- **Valorisation** : `cfroi_model.py`, `damodaran_model.py`, `easton_model.py`,
  `eva_model.py`, `enterprise_model.py`, `intrinsic_model.py`, `wacc_model.py`.
- **Risque** : au-delà de la VaR/CVaR historique, `evar_model.py` (VaR
  entropique), `copula_model.py`, `covar_model.py` (CoVaR / MES),
  `systemic_model.py` (SRISK), `fractal_model.py` (Hurst, Lyapunov, dimension
  de corrélation), `market_liquidity_model.py` (Amihud, VPIN, spread de Roll,
  délai de prix), `backtesting_model.py` (`get_var_backtest`,
  `get_acerbi_szekely_test`), et une batterie de mesures de drawdown
  (`get_conditional_drawdown_at_risk`, `get_entropic_drawdown_at_risk`,
  `get_ulcer_index`, `get_pain_index`, `get_tail_gini`).

**Les fonctions de formule sont pures.** Vérifié sur
`models/distress/ohlson_model.py` : chaque fonction prend des postes de
comptes (`total_assets`, `total_liabilities`, `net_income`…) en `float`,
`pd.Series` ou `pd.DataFrame` et rend le même type. Aucune n'appelle le réseau.
La source de données et le calcul sont donc séparables.

**Les formules sont écrites, référencées et testées.** Mesuré :
784 occurrences de « The formula is as follows » dans la source ingérée. Le
test `tests/test_docstring_formulas.py` vérifie que chaque formule de
docstring suit la grammaire que rend la documentation, et son fichier de
dérogations `tests/formula_exemptions.txt` est **vide** (168 octets, deux
lignes de commentaire : « This list only shrinks »). Trois autres tests
cadrent la documentation : `test_docstring_references.py`,
`test_docstring_prose_maths.py`, `test_docstring_method_blocks.py`.
Le docstring d'Ohlson va jusqu'à expliquer pourquoi `OENEG` porte un
coefficient **négatif** (-1,72) alors que des fonds propres négatifs sont un
signal de détresse : correction de discontinuité sur le terme de levier
`6,03 × TLTA`, à ne jamais lire seul. C'est le niveau de vérifiabilité que la
case demandait.

## D'où viennent ses données

**Fournisseur par défaut : FinancialModelingPrep (FMP).** Mesuré dans la
source : les URL `https://financialmodelingprep.com/stable/...` apparaissent
dans `fmp_model.py` (états financiers, prix EOD, dividendes, chart intraday),
et `determine_subscription_plan(api_key)` sonde la clé pour savoir quel plan
elle ouvre. Le README le dit explicitement (ligne 644 de l'ingestion) :
« **By default, the Finance Toolkit prioritizes Financial Modeling Prep** […]
the toolkit automatically switches to Yahoo Finance as a secondary source. »

**Mais la clé n'est pas obligatoire.** Trois mesures :

1. `enforce_source="YahooFinance"` au constructeur, ou par appel sur
   `get_historical_data`, `get_treasury_data` et les quatre fonctions d'états
   financiers, n'utilise que Yahoo (README ligne 644-646 ; le paramètre est
   documenté ligne 10856 : « If "YahooFinance", only Yahoo Finance is used »).
2. `yfinance_model.py` couvre le chemin sans clé : `get_financial_statement`,
   `get_statistics_statement`, `get_company_information`, `get_historical_data`,
   `get_dividends`, `get_option_chain`, `get_commodity_forward_curve`.
3. Les dizaines de sources macro et taux (BCE, Eurostat, BIS, ONS, BLS, OCDE,
   FMI, Trésor US, Bundesbank, EIOPA, ESMA, Damodaran, Kenneth French, FINRA…)
   ne demandent **aucune** clé : le commentaire d'en-tête de
   `.github/workflows/live_sources.yml` le liste source par source, et seules
   FMP et FRED y sont vérifiées avec un secret.

**Le lien FMP est un lien d'affiliation**, annoncé comme tel (README : « 15 %
discount […] This is an affiliate link and thus supports the project »). Le
plan gratuit est borné à 250 requêtes/jour, 5 ans d'historique et les seules
places américaines (README ligne 635). Ce n'est pas un mur payant : c'est une
profondeur de données réduite.

**Le chemin sans clé est en panne déclarée au moment de l'évaluation.**
L'issue ouverte `#996` (2026-12-13), produite par le contrôle hebdomadaire du
dépôt lui-même, dit : « Yahoo Finance income statement has no TotalRevenue
(quarter=False) ». Sept issues `data-source` sont ouvertes au total. C'est un
fait à écrire : la source de secours gratuite est fragile, et le mainteneur
l'instrumente au lieu de le cacher.

Conclusion de porte A : **les formules sont reprenables sous MIT sans aucune
clé** ; **la source de données par défaut, elle, est un service dont le plan
gratuit est bridé**. Le projet veut les formules, pas la source — et les deux
se séparent proprement parce que les fonctions de formule sont pures.

## Le schéma

Obtenu. `WebFetch` sur `https://gitdiagram.com/JerBouma/FinanceToolkit` a
rendu une page HTTP 200 contenant un diagramme Mermaid, **mis à jour le
2026-09-18** (donc antérieur de ~3 mois à la version lue, 2.4.4) :
`flowchart TD` à cinq sous-graphes — *API, Data & State* ; *Financial
Analytics* ; *Portfolio Analysis* ; *MCP Interface* ; *External Systems* —
une trentaine de nœuds et une trentaine d'arêtes.

Ce que le schéma dit et que le code confirme : la façade `Toolkit`
(`toolkit_controller.py`) tire FMP en premier et Yahoo en secours ; un cache
SQLite avec planificateur de couverture ne va chercher que les plages de dates
manquantes (confirmé : `cache/sqlite_model.py`, `cache/coverage_model.py`,
`cache/policy_model.py`) ; les domaines d'analyse (ratios, modèles,
techniques, risque, performance, options, taux, économie, économétrie)
pendent de la façade (confirmé par l'arborescence) ; un serveur MCP expose les
méthodes par des outils routeurs (confirmé : `financetoolkit/mcp_server/`,
25 modules, et trois entrées `project.scripts`).

La page prévient elle-même que son échantillon a omis la façade, les
adaptateurs de fournisseur et la construction de l'app MCP : les chemins
d'exécution exacts ne sont donc **pas** établis par le schéma. Le schéma est
produit par IA ; tout ce qui est repris ci-dessus a été recoupé dans le code.

## Les trois portes

| Porte | Verdict | Mesure |
|---|---|---|
| **A — Accès** | **OUVERTE** | Aucune carte. Clé FMP facultative : `enforce_source="YahooFinance"` et `yfinance_model.py` couvrent le chemin sans clé, et des dizaines de sources officielles (BCE, Eurostat, BIS, Trésor US…) n'en demandent aucune. Le lien FMP est affilié et son plan gratuit est bridé (250 req./jour, 5 ans, US seulement) — à écrire, pas bloquant. Aucun contournement de détection de robot. MIT n'interdit pas la reprise. |
| **B — Utilité** | **OUVERTE** | La case P23 est précise et il y répond en partie : 164 formules de ratios et 8 modèles de détresse que le terminal n'a pas (détail et contre-mesure du doublon plus bas). |
| **C — Licence** | **OUVERTE** | **MIT**, mesurée par `gh api` sur `repos/.../license` → `MIT | LICENSE.txt`, pas par le README. Recoupée par les métadonnées PyPI (`license: MIT`) et par `pyproject.toml` (`license = {text = "MIT"}`). Reprise du code autorisée avec mention. |

Aucune porte fermée : la note se totalise.

## La note sur 20

| Critère | Note | Mesure |
|---|---|---|
| **Utilité** | **4 / 5** | Ce qu'il apporte et que le terminal n'a pas, mesuré : (a) **164** méthodes de ratios calculées depuis les comptes, contre **6** ratios réellement calculés chez nous (`grep -oE 'row\["[a-z_]+"\]' app/services/financial_metrics.py` → `current_ratio`, `lt_debt_to_equity`, `net_margin`, `operating_margin`, `roa`, `roe`) et 18 clés **relayées** de yfinance dans `GET /ticker/{symbol}/ratios` (`app/routes/ticker.py:913-962`) ; (b) **8 modèles de détresse absents** chez nous : Ohlson, Zmijewski, CHS, Shumway, Springate, Taffler, Fulmer, Grover ; (c) une batterie de risque absente : VaR entropique, copules, CoVaR/MES/SRISK, Hurst/Lyapunov, Amihud/VPIN/Roll, backtests de VaR (Acerbi-Székely). Pas 5/5 : le cœur de la case P23 est déjà construit. |
| **Licence** | **3 / 3** | MIT mesurée par `gh api` (voir porte C). |
| **Poids des dépendances** | **0 / 3** | **Mesuré, et c'est un refus sec** : `python -m pip install --dry-run -c <épingles du back> "financetoolkit==2.4.4"` → `ERROR: ResolutionImpossible` — « financetoolkit 2.4.4 depends on yfinance>=1.6 / The user requested (constraint) yfinance<0.3,>=0.2.50 ». Le plafond `yfinance<0.3` de `requirements.txt` est une décision écrite (`docs/yfinance-1x-arbitrage.md`) et verrouillée par `tests/test_yfinance_pin.py`. Le paquet **ne peut pas entrer dans l'image** sans ouvrir cette porte-là. Pour mémoire, sa fermeture complète mesurée : `pip install --dry-run --ignore-installed` → **29 paquets** (dont `yfinance==1.8.0`, `peewee`, `protobuf`, `websockets`, `lxml`, `python-calamine`, `xlrd`), roue de 4,69 Mo. Rien de la pile de tracé ou de notebook (`matplotlib`, `seaborn`, `jupyter` sont en `dependency-groups.dev` seulement) — le 0 ne vient pas de là, il vient du conflit yfinance. |
| **Maintenance** | **2 / 2** | Dernier commit de `main` **2026-12-09**, version 2.4.4 publiée le même jour, 13 issues ouvertes, non archivé, `dependabot.yml` présent et runs « Graph Update » verts. |
| **Tests et CI** | **2 / 2** | **251** fichiers de test. `unit_tests.yml` : matrice 3.11/3.12/3.13/3.14 sur `main` et branches de release, 3.15 en `continue-on-error`, actions épinglées par SHA. Plus `linting.yml` et surtout `live_sources.yml`, qui vérifie **chaque dimanche** que chaque source répond encore avec des données plausibles et **ouvre une issue par source en panne**. Dernier `Run Unit Tests` : success le 2026-12-09. |
| **Provenance** | **2 / 2** | 784 docstrings « The formula is as follows », chacune avec la formule et, pour les modèles, la référence de littérature et l'explication des coefficients (vérifié ligne à ligne sur Ohlson 1980). `tests/formula_exemptions.txt` **vide** : aucune formule n'échappe au contrôle de grammaire. Le README nomme la limite : l'auteur n'est pas FMP et renvoie les questions de données à FMP, mais revendique « any type of ratios, performance metrics, risk metrics […] this is my own work ». |
| **Doublon avec l'existant** | **1 / 2** | **Mesuré sur le périmètre exact de la case : 13 capacités sur 13 déjà construites.** DCF et DCF inversé (`app/services/dcf.py`), Piotroski + Altman + Beneish + Sloan + DuPont + ROIC (`app/services/quality_scores.py` : `piotroski`, `altman`, `beneish`, `sloan`, `dupont`, `roic`, `solvency`), onglet Qualité (`app/services/quality.py`), valorisation relative (`app/services/relative_valuation.py`), DDM / revenu résiduel / multiples justifiés (`app/services/equity_models.py`), bêta par régression (`risk_metrics.ols`, `risk_metrics.regression_block`), VaR et CVaR historiques (`risk_metrics.historical_var`, `risk._value_at_risk_block`), GARCH (`risk.fit_garch`, `risk.passes_parameter_guards`), décomposition d'Euler (`risk._risk_contribution_block`, cité dans `app/routes/portfolio.py`), Sharpe/Sortino/Treynor/ratio d'information/tracking error/alpha de Jensen/Calmar (`app/services/portfolio_performance.py` et `risk_metrics.py`). Le 1 restant est payé par les 8 modèles de détresse et la batterie de risque qui, eux, sont bien absents. |
| **Coût réseau** | **1 / 1** | Dans l'usage retenu (relire les formules, ne pas installer le paquet) : **zéro requête**. Les fonctions de formule sont pures, elles prennent des postes de comptes que le terminal possède déjà. Si le paquet était installé, il ouvrirait au contraire un second client HTTP hors du routage multi-source du back — raison de plus pour ne pas l'installer. |
| **TOTAL** | **15 / 20** | Seuil ≥ 14 avec utilité ≥ 3 → **retenu**. |

## Décision

**RETENU — 15/20 — comme source de formules, écarté comme dépendance.**

Les deux moitiés de la décision sont mesurées séparément et ne se contredisent
pas :

- **Écarté comme dépendance** : `pip install financetoolkit` est
  `ResolutionImpossible` sous les épingles du back (yfinance ≥ 1.6 contre
  `yfinance<0.3`). Ce n'est pas un arbitrage à rouvrir pour cette
  bibliothèque : l'arbitrage yfinance 1.x a son propre dossier et ses propres
  conditions de bascule.
- **Retenu comme source de formules** : MIT, 784 formules écrites avec leurs
  références, un test qui interdit qu'une formule échappe au contrôle, et des
  fonctions pures qui ne touchent pas au réseau.

**Ce qu'on en reprend concrètement, par ordre de valeur mesurée :**

1. **Les 8 modèles de détresse absents** — Ohlson O-score, Zmijewski, CHS,
   Shumway, Springate, Taffler, Fulmer, Grover. Nos `altman`, `piotroski`,
   `beneish` et `sloan` vivent déjà dans `app/services/quality_scores.py` avec
   la même forme (fonctions de `(_Series, year, classified)`) : ajouter Ohlson
   et Zmijewski y est une addition, pas une refonte, et ils se nourrissent des
   postes XBRL déjà lus. **À reprendre : les formules et les coefficients, en
   citant la source (MIT), pas le code tel quel.**
2. **Les formules de ratios dont nous n'avons que la valeur relayée** —
   `percent_accruals`, `net_operating_assets`, `composite_equity_issuance`,
   `cash_based_operating_profitability`, `gross_profitability`,
   `cyclically_adjusted_price_to_earnings_ratio`. Un ratio relayé de FMP ou de
   Yahoo n'est pas vérifiable ; un ratio calculé chez nous depuis les comptes
   porte sa définition. C'est le même gain que `quality_scores.py` a déjà
   obtenu sur Piotroski.
3. **Les backtests de VaR** (`get_var_backtest`, `get_acerbi_szekely_test`) :
   le terminal sert une VaR historique sans jamais dire si elle a tenu.

**Ce qu'on ne reprend pas** : le paquet, le client FMP, le cache SQLite, le
serveur MCP (le back a déjà le sien), les 69 modules `economics` et les 61
modules `fixedincome` (le back a déjà FRED, BCE, Trésor, Bundesbank par ses
propres services).

## Ce que cette fiche ne prouve pas

- **Elle ne prouve pas que les formules sont justes.** Elle prouve qu'elles
  sont écrites, référencées et contrôlées par un test de grammaire. Aucun
  résultat n'a été recalculé : rien du dépôt n'a été exécuté ni installé,
  conformément à la consigne. Chaque formule reprise devra être revérifiée sur
  sa source primaire (Ohlson 1980, Zmijewski 1984…) avant d'entrer dans le
  back.
- **Elle ne mesure pas le temps de calcul** ni l'empreinte mémoire des
  fonctions, puisque rien n'a tourné.
- **Elle ne dit pas si le chemin sans clé suffit en pratique.** L'issue #996
  montre que le secours Yahoo casse ; mais comme nous ne reprenons pas le
  client, ce risque ne nous concerne que si l'on change d'avis sur le paquet.
- **Le compte « 13 capacités sur 13 déjà construites » porte sur la liste de
  la case**, pas sur l'intégralité de ce que fait chaque côté : il a été
  établi par recherche de noms de fonctions et de fichiers dans
  `app/services` et `app/routes`, pas en lisant chaque implémentation. Deux
  fonctions du même nom peuvent calculer deux choses différentes.
- **Le schéma GitDiagram date du 2026-09-18**, trois mois avant la version
  lue : il peut ignorer des sous-paquets ajoutés depuis.
- **Les 164 ratios** sont un compte de méthodes `get_*` du contrôleur, pas de
  formules distinctes : quelques méthodes rendent un tableau de plusieurs
  ratios et quelques-unes (`get_factor_analysis`, `get_factor_portfolios`,
  `get_fundamental_signals`) ne sont pas des ratios du tout.

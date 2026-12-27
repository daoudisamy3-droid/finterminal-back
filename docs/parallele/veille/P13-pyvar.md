# fibtecltd/pyvar — RETENU (14/20), formules seulement, jamais le skill

Le nom du dépôt était **exact** (`fibtecltd/pyvar`), et le nom du skill aussi : le frontmatter porte bien `name: pyvar-portfolio-analytics`. Seul le chemin diffère de ce qu'on pourrait attendre — le fichier est à `plugins/portfolio-analytics/SKILL.md`, le préfixe `pyvar-` ne vit que dans le frontmatter. Le compte de « ~50 fonctions » est exact : **50 exactement** (vérifié ci-dessous).

## Fiche d'identité

| Élément | Valeur mesurée | Commande qui l'a lue |
|---|---|---|
| Nom complet | `fibtecltd/pyvar` | `gh api repos/fibtecltd/pyvar --jq '.full_name'` |
| Licence | **Apache-2.0** (LICENSE, 11 344 octets) | `gh api repos/.../license --jq '[.license.spdx_id,.license.name,(.size\|tostring)]\|@tsv'` |
| Archivé | **non** (`false`) | `gh api repos/... --jq '.archived'` |
| Copie d'un autre dépôt | **non** — `fork=false`, `parent=none` | `gh api repos/... --jq '.fork, (.parent.full_name // "none")'` |
| Étoiles | **2** | `gh api repos/... --jq '.stargazers_count'` |
| Forks | **2** | `gh api repos/... --jq '.forks_count'` |
| Issues ouvertes | 0 | `gh api repos/... --jq '.open_issues_count'` |
| Taille | **61 012 Ko** (~60 Mo), **1 792 chemins** dans l'arbre | `gh api repos/... --jq '.size'` + `... git/trees/master?recursive=1 --jq '.tree[].path' \| wc -l` |
| Créé le | **2026-05-11** (7 mois) | `gh api repos/... --jq '.created_at'` |
| **Dernier commit (branche `master`)** | **2026-12-14T09:06:51Z** — soit **1 jour** avant la mesure (15/12/2026) | `gh api 'repos/fibtecltd/pyvar/commits?per_page=1' --jq '.[0].commit.committer.date'` |
| Branche principale | **`master`** (et non `main` — piège pour l'appel à l'arbre) | `gh api repos/... --jq '.default_branch'` |
| Tests | **242 chemins** portant `test_` ou `_test`, plus `pytest.ini` et `.pre-commit-config.yaml` à la racine | `gh api repos/.../git/trees/master?recursive=1 --jq '.tree[].path' \| grep -ciE "test_\|_test"` |
| CI | **14 workflows actifs** : `pyvar CI`, `pyvar plugins CI`, `pyvar-client CI`, `pyvar-jupyter CI`, `pyvar Local CI`, `pyvar Local release validate`, 3 workflows de publication, `Dependabot Updates`, `Dependency Graph`… | `gh api repos/.../actions/workflows --jq '.workflows[] \| [.name,.state] \| @tsv'` |
| Dernières exécutions CI | **3 × `success`** : `Scheduled` 2026-12-14T22:45:23Z, `Push on master` 2026-12-14T09:06:54Z, **`pyvar CI` 2026-12-14T08:51:28Z** | `gh api 'repos/.../actions/runs?per_page=3' --jq '.workflow_runs[] \| [.name,.conclusion,.created_at] \| @tsv'` |
| Nature du dépôt | Plateforme complète, pas une bibliothèque : `api/`, `engine/`, `ingestion/`, `migrations/`, `observability/`, `portal/`, `pyvar-cdk/` (AWS CDK), `Dockerfile`, `docker-compose.yml`, `alembic.ini`, `locustfile.py` | arbre Git, chemins de premier niveau |
| Coût d'exploitation revendiqué | README ligne 219 : « AWS cost: **~$900–1,000/month** (real prod invoice, confirmed 2026-08-31) » | `gh api repos/.../contents/README.md --jq '.content' \| base64 -d` |

## Les skills, comptés

- **Fichiers `SKILL.md` : 26.**
- **Noms distincts : 13.**

L'écart vient d'une duplication nette en deux véhicules — exactement le motif relevé sur `anthropics/financial-services` : chaque skill existe une fois sous `.claude/skills/<nom>/SKILL.md` (pour la session de développement du dépôt lui-même) et une fois sous `plugins/<nom>/SKILL.md` (pour la distribution). Les 13 noms : `alm`, `arch-api-gateway`, `arch-compute`, `arch-data-ingestion`, `arch-observability`, `arch-storage`, `credit-risk`, `derivatives`, `liquidity-risk`, `market-risk`, `operational-risk`, **`portfolio-analytics`**, `regulatory`.

Six des treize (`arch-*`) ne sont pas des skills financiers : ce sont les notes d'architecture interne du dépôt (passerelle d'API, calcul, ingestion, observabilité, stockage). **Sept skills financiers, donc**, dont un seul relève du lot P13 : `portfolio-analytics`.

### `pyvar-portfolio-analytics` — les 50 fonctions, comptées

`SKILL.md` : **237 lignes, 17 668 octets**. Le titre annonce « Functions (50) » ; comptage par `awk` de la section → **50 puces de signature**, et `references/functions.md` (**43 589 octets**) porte **50 entrées `###`** correspondantes. L'annonce est exacte, pour une fois.

Répartition mesurée par section :

| Section | Fonctions |
|---|---|
| Risk-Adjusted Performance | 13 |
| **Portfolio Optimisation** | **11** |
| Performance Attribution | 6 |
| Factor Models | 6 |
| Active Risk Analytics | 6 |
| Portfolio Risk Analytics | 6 |
| ESG & Sustainability | 2 |

**Sa méthode, ses données, et le remplacement par nos outils.** Le SKILL.md est un guide d'appel d'API, pas un exposé de méthode : ce sont les formules de `references/functions.md` qui portent la matière transposable (chaque entrée donne la formule en LaTeX, les paramètres, les bornes). Exemple lu intégralement, l'attribution de Brinson :

> `A_i = (w^p_i - w^b_i)(r^b_i - R^b)` ; `S_i = w^b_i(r^p_i - r^b_i)` ; `I_i = (w^p_i - w^b_i)(r^p_i - r^b_i)` ; `R^{active} = \sum_i (A_i + S_i + I_i) = R^p - R^b`
> « The three effects sum exactly to the total active return — the reconciliation property required for performance reporting. »

| Groupe de fonctions | Ce que ça fait | Données exigées | Outil MCP FinTerminal qui les remplace | Poste de l'équipe |
|---|---|---|---|---|
| **Attribution (6)** — `return_attribution_brinson`, `sector_attribution`, `factor_return_attribution`, `gics_sector_exposure`, `factor_exposure_analysis_barra`, `currency_attribution` | Décomposition du rendement actif en allocation / sélection / interaction, par segment et par secteur, avec **réconciliation exacte** à l'actif total | Poids et rendements du portefeuille et de l'indice, par segment | **`portfolio_benchmark`** + **`portfolio_performance`** + **`portfolio_summary`** (poids) + **`markets_sector_performance`** (rendements de segment) | Portefeuille / performance |
| **Modèles de facteurs (6)** — `fama_french_3_factor_model`, `carhart_4_factor_model`, `fama_french_5_factor_model`, `principal_component_analysis`, `correlation_clustering`, `regime_detection_hmm` | Régressions à 3, 4 et 5 facteurs ; ACP d'une matrice de rendements ; classification par corrélation | Rendements excédentaires + séries de facteurs | **`portfolio_history`** / **`ticker_ohlcv`** pour les rendements ; **les séries de facteurs Fama-French restent à router** (trou de données réel) | Risque / recherche |
| **Risque actif (6)** — `active_share`, `residual_risk`, `portfolio_turnover`, `transaction_cost_analysis`, `tracking_error`, `portfolio_beta` | Part active, risque résiduel de la régression à un facteur, rotation, coûts d'exécution | Poids, rendements, prix d'exécution | **`portfolio_benchmark`**, **`portfolio_transactions`**, **`portfolio_history`** | Portefeuille |
| **Mesures de repli** — `ulcer_index`, `conditional_drawdown_at_risk`, `average_drawdown`, `drawdown_duration`, `tail_ratio`, `omega_ratio` | Indice d'Ulcer, CDaR, durée sous l'eau, ratio de queues, ratio Oméga | Série de rendements | **`portfolio_history`**, **`portfolio_risk`** | Risque |
| **Concentration** — `diversification_ratio`, `concentration_risk_hhi`, `liquidity_adjusted_portfolio_var` | Ratio de diversification, Herfindahl-Hirschman, VaR ajustée de la liquidité (fourchettes) | Poids, covariance, fourchettes | **`portfolio_summary`**, **`portfolio_risk`** | Risque |

### Ce que nous avons déjà — doublon franc, 13 fonctions sur 50

`sharpe_ratio`, `sortino_ratio`, `calmar_ratio`, `information_ratio`, `treynor_ratio`, `jensens_alpha`, `maximum_drawdown`, `portfolio_beta` (notre bêta par régression), `tracking_error`, `marginal_contribution_to_risk` (**notre décomposition d'Euler du risque**), `monte_carlo_portfolio_simulation` et `correlation_matrix_portfolio` (→ `portfolio_risk`), `regime_detection_hmm` (→ `macro_regime_inflation_liquidity`, `macro_regime_stress`).

### Ce que la doctrine refuse — 11 fonctions sur 50

**Toute la section Portfolio Optimisation** : `mean_variance_optimisation`, `minimum_variance_portfolio`, `maximum_sharpe_ratio_portfolio`, `risk_parity_portfolio`, `equal_weight_portfolio`, `black_litterman_model`, `resampled_efficient_frontier`, `robust_portfolio_optimisation`, `cvar_constrained_optimisation`, `factor_based_optimisation`, `rebalancing_optimiser`. Toutes rendent des `weights` qui somment à 1 : ce sont des recommandations d'allocation. **Le terminal mesure, il ne conseille jamais une allocation.** Ajouter `esg_score_integration`, dont la seconde jambe est une « ESG-constrained tilt », donc également un optimiseur.

**Le solde est net : 11 refusées + 13 doublons = 24 fonctions sur 50 inutilisables. Il en reste 26 exploitables**, dont les six d'attribution et les six de facteurs forment le vrai apport.

### Le signal le plus inhabituel du dépôt : il s'auto-dénonce

Le SKILL.md porte **6 blocs `Note:`** (`grep -c "^  Note:"`) qui corrigent ses propres fonctions. C'est rare et ça pèse sur la provenance :

- `regime_detection_hmm` : « Despite the name, this is a **STATIONARY 2-component Gaussian mixture** fitted by EM, **not a hidden Markov model**: there is no transition matrix, so regime persistence/switching probability is not modelled ». L'artefact du lot parlait de « modèles de Markov » — **il n'y en a pas.**
- `currency_attribution` : « This is **NOT** Karnosky-Singer … A prior docstring claimed "Karnosky-Singer style" — corrected in the citation cleanup pass ».
- `carbon_footprint_attribution` : la jambe WACI correspond au TCFD, mais « The total_financed_emissions leg does **NOT** match either TCFD's or PCAF's financed-emissions standard … **Flagged as a likely correctness question for the domain owner**, not merely a citation gap ».
- `rebalancing_optimiser` et `transaction_cost_analysis` : « **No published source reproduces this function's exact numbers** — checked, not assumed (Tier 3 #2 audit) ».
- `black_litterman_model` : à l'inverse, « Verified exact match to He & Litterman (1999) conventions ».

### Dépendances réelles de la méthode

Le SKILL.md est explicite, et c'est une bonne nouvelle pour une reprise : **`numpy >= 1.24` et `scipy >= 1.10` seulement** (uniquement `scipy.optimize.minimize`/SLSQP et `scipy.stats`). Et, mot pour mot : « no cvxpy anywhere in this codebase — not imported, not in `requirements*.txt` » ; `statsmodels` et `empyrical` sont présents dans l'AMI mais « this domain's own code does not import either » — les régressions de facteurs sont « a self-contained NumPy OLS via `np.linalg.lstsq` » ; « `scikit-learn` is not a dependency of this codebase at all » — `correlation_clustering` est « a hand-rolled single-linkage agglomerative clusterer » ; « `pandas` is likewise not imported anywhere in `engine/portfolio_*.py` ».

## Le schéma

**GitDiagram NON OBTENU.** Mesuré, parce qu'un code de retour ne suffit pas :

- `WebFetch` sur `https://gitdiagram.com/fibtecltd/pyvar` a rapporté **HTTP 404**.
- Contrôle direct par `curl` : **HTTP 200, 51 554 octets, `text/html; charset=utf-8`**.
- Le 200 ne prouve rien : `grep -c "flowchart"` sur le corps renvoie **0**. La page servie est la coquille de l'application, avec l'invite « diagram of fibtecltd/pyvar: its main components, how they connect… » et **aucun diagramme généré**. Pour comparaison mesurée, les dépôts qui en ont un pèsent 178 228 et 217 977 octets.

Faute de schéma, l'architecture a été relevée directement dans l'arbre et dans le SKILL.md, qui la décrit lui-même : calcul NumPy/Numba, solveur SLSQP via `scipy.optimize` (pas CVXPY), file Celery, PostgreSQL pour les instantanés de portefeuille, Redis pour le cache de VL, API FastAPI sur `/api/v1/portfolio/{function}`, le tout déployé par AWS CDK (`pyvar-cdk/`).

## Les trois portes

**Porte A — OUVERTE, mais pas par le chemin que le skill indique.** C'est le point décisif de cette fiche, et il demande une distinction.

*Le skill tel qu'il est écrit* est un client d'une API hébergée, et il le dit sans détour :

> « This skill is a guide to the **live pyvar.com API**. **It computes nothing by itself**, and every function needs the user's pyvar API key. **Don't substitute your own numpy/scipy code and present the result as pyvar output**: these are regulatory-grade functions and the user wants pyvar's own numbers. »

Avec un quota mesuré — et **contradictoire entre les deux documents du même dépôt** :

| Document | Palier gratuit annoncé |
|---|---|
| `README.md` ligne 27 | « free to try (**20 calls a day** on the free tier) » |
| `SKILL.md` ligne 48 | « `429` the daily quota is used up (free tier: **10 calls per day** across all pyvar functions) » |

La clé s'obtient gratuitement (courriel ou Google, « about a minute », valable un an) et **aucune carte bancaire n'est demandée pour ce palier** : la porte A n'est donc pas fermée pour ce motif. Le SKILL.md impose par ailleurs une hygiène correcte sur la clé (« The key is the user's to hold. Never look for it on their machine … and don't ask them to paste it into the chat »).

*Mais le chemin qui compte pour nous ne passe pas par l'API.* Le même dépôt, sous la même licence Apache-2.0, publie :
- **`engine/portfolio_attribution.py`, `portfolio_drawdown.py`, `portfolio_esg.py`, `portfolio_factor.py`, `portfolio_optimisation.py`, `portfolio_ratios.py`, `portfolio_risk.py`** — le code de calcul lui-même ;
- **`references/functions.md`** (43 589 octets) — les 50 formules en LaTeX ;
- **`pyvar-local/`**, décrit par son propre README comme « An **offline, no-API-key build** of the pyvar compute engine », dont la note de licence confirme : « The code in this image is the same **Apache-2.0-licensed** `engine/` published in this [repository] ».

La méthode est donc obtenable **sans aucune clé, sans réseau et sans compte**. Porte A ouverte — par le dépôt, pas par le skill. Nuance consignée : un abonnement « pyvar Local » est *proposé* dans les documents internes, mais il porte sur le service, pas sur le code, qui reste Apache-2.0.

**Porte B — OUVERTE, partiellement.** La case P13 est servie par 26 des 50 fonctions, et nettement par douze : l'attribution de Brinson avec sa propriété de réconciliation, l'attribution sectorielle, les régressions Fama-French 3 et 5 facteurs et Carhart, l'ACP, la part active, le risque résiduel, l'indice d'Ulcer, le CDaR, le ratio de queues, le ratio de diversification. Ce qu'elles calculent est bien ce que la case demande.

**Porte C — OUVERTE.** **Apache-2.0** (`spdx_id = "Apache-2.0"`, LICENSE de 11 344 octets). Ni absente, ni AGPL, ni GPL : code **et** données reprenables, avec l'obligation d'attribution propre à Apache-2.0.

## La note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **3 / 5** | 26 fonctions exploitables sur 50, dont 12 franchement utiles (attribution de Brinson réconciliée, Fama-French 3/4/5, ACP, part active, Ulcer, CDaR). Mais **24 sur 50 sont mortes pour nous** : 11 optimiseurs refusés par la doctrine + 13 doublons exacts (Sharpe, Sortino, Calmar, information, Treynor, alpha de Jensen, max drawdown, bêta, tracking error, Euler, Monte-Carlo, corrélation, régimes). Juste au seuil des 3. |
| Licence | **3 / 3** | Apache-2.0, vérifiée sur le fichier. |
| Poids des dépendances | **2 / 3** | La *méthode* est la plus légère des quatre candidats : `numpy>=1.24` + `scipy>=1.10` et rien d'autre, ni cvxpy, ni sklearn, ni statsmodels, ni pandas dans `engine/portfolio_*` — le SKILL.md l'écrit noir sur blanc. Mais le *skill livré* dépend d'une API tierce et d'une clé, et le dépôt pèse 61 012 Ko / 1 792 chemins avec Celery, PostgreSQL, Redis, FastAPI et AWS CDK autour (facture AWS revendiquée ~900-1 000 $/mois). |
| Maintenance | **2 / 2** | Non archivé ; dernier commit de `master` **2026-12-14**, soit 1 jour — bien sous les 6 mois. |
| Tests et CI | **2 / 2** | 242 chemins de test, `pytest.ini`, `.pre-commit-config.yaml`, Dependabot ; **14 workflows actifs** et `pyvar CI` en **`success` le 2026-12-14**. `pyvar-local` embarque en outre « the same numerical-property test suite that gates every change to the hosted platform », exécutable par l'utilisateur. Le mieux outillé des quatre. |
| Provenance | **1 / 2** | **2 étoiles, 2 forks, dépôt créé il y a 7 mois** : aucune revue par les pairs, et un éditeur commercial qui a intérêt à ce qu'on appelle son API. En sens inverse — et c'est ce qui sauve le point — le skill **dénonce lui-même six de ses propres fonctions**, dont une qu'il signale comme une probable erreur de fond (`carbon_footprint_attribution`) et une dont le nom ment (`regime_detection_hmm`, qui n'est pas un modèle de Markov). Cette honnêteté vaut mieux que zéro, pas mieux qu'un. |
| Doublon avec l'existant | **1 / 2** | 13 fonctions sur 50 recouvrent exactement nos outils ; 11 autres sont refusées. Près de la moitié de la surface est inerte. |
| Coût réseau | **0 / 1** | Tel que le skill est écrit : **un POST HTTPS vers `pyvar.com` par fonction**, contre un quota de 10 (ou 20) appels par jour, et il faudrait **expédier nos positions de portefeuille à un tiers**. Rédhibitoire pour un terminal personnel. Évitable uniquement en abandonnant le skill pour les formules — ce qui est précisément la décision ci-dessous, mais le critère note l'artefact livré. |
| **Total** | **14 / 20** | |

## Décision

**RETENU, à 14/20 — exactement au seuil** (≥ 14 avec au moins 3 en utilité : 3/5). C'est la décision la plus serrée des quatre, et elle est assortie d'une condition qui en change la nature.

**On ne reprend pas le skill. On reprend ses formules.** Concrètement : `plugins/portfolio-analytics/references/functions.md` (43 589 octets, 50 formules LaTeX) et, si besoin, `engine/portfolio_attribution.py` et `engine/portfolio_factor.py`, tous deux Apache-2.0, réimplémentés sur nos données via `portfolio_benchmark`, `portfolio_performance`, `portfolio_history` et `portfolio_transactions`. Aucune clé, aucun appel à `pyvar.com`, aucune position expédiée à un tiers.

Par ordre de valeur : **l'attribution de Brinson-Hood-Beebower** (allocation / sélection / interaction, avec la propriété de réconciliation exacte à l'actif total — c'est le trou le plus net de notre onglet Portefeuille) et **les régressions Fama-French 3 et 5 facteurs plus Carhart** (en notant que les séries de facteurs restent à router : c'est un trou de données, pas de méthode).

On laisse : les 11 optimiseurs (doctrine), les 13 doublons, `regime_detection_hmm` (son nom ment et nous avons déjà nos régimes), `currency_attribution` (ce n'est pas Karnosky-Singer, le dépôt le dit), et `carbon_footprint_attribution` (le dépôt signale lui-même une probable erreur de fond sur les émissions financées).

Et l'attribution Apache-2.0 est à porter dans notre code.

## Ce que cette fiche ne prouve pas

- **Je n'ai lu qu'un seul des 13 SKILL.md en entier** (`portfolio-analytics`, 237 lignes / 17 668 octets) et une partie de `references/functions.md` (l'entrée Brinson, intégralement ; les 49 autres formules sont comptées, pas lues). Les six autres skills financiers — `market-risk`, `credit-risk`, `liquidity-risk`, `derivatives`, `operational-risk`, `regulatory`, `alm` — **n'ont pas été évalués** ; chacun porte son propre `references/functions.md` et peut contenir d'autres méthodes utiles (ou d'autres auto-dénonciations). Le dépôt annonce 385 fonctions au total ; je n'en ai examiné que 50.
- **Je n'ai exécuté aucun code du dépôt**, ni l'image `pyvar-local`, ni la suite de tests qu'elle embarque. Les 242 chemins de test sont comptés, pas lancés : « CI verte » repose sur le `success` rapporté par l'API GitHub pour `pyvar CI`, pas sur une vérification numérique de ma part.
- **Je n'ai appelé aucun endpoint de `pyvar.com`** : ni le palier gratuit, ni la page d'obtention de clé. Je ne peux donc pas trancher la contradiction 10 vs 20 appels par jour — je constate que **les deux documents du même dépôt se contredisent**, ce qui est en soi le fait à retenir. Je n'ai pas non plus vérifié s'il existe des paliers payants au-delà, ni leur prix.
- **La justesse des 50 formules n'est pas vérifiée.** Je rapporte ce que le dépôt dit de lui-même, y compris ses aveux. Un aveu n'est pas un audit : les 44 fonctions **sans** bloc `Note:` ne sont pas pour autant validées — elles n'ont simplement pas été signalées. Avant de porter la formule de Brinson, il faudra la recouper sur une source indépendante (Bacon 2008, que le dépôt cite lui-même pour une fonction voisine).
- **Provenance faible, assumée** : 2 étoiles et 7 mois d'existence. Rien de ce que ce dépôt affirme n'a été relu par une communauté. Sa transparence sur ses propres défauts est un indice de sérieux, pas une garantie.
- Le périmètre « 26 fonctions exploitables » résulte de **mon** classement doublon / refusé / nouveau, fondé sur la liste d'outils MCP donnée dans la mission. Je n'ai pas ouvert le code de `portfolio_risk` du FinTerminal pour confirmer, fonction par fonction, que nos Sharpe/Sortino/Euler sont bien calculés comme les siens : « doublon » veut dire « même grandeur servie », pas « même formule vérifiée ».

## Lecture entière par Gitingest — ajoutée le 2026-12-27 (R93)

Cette fiche a été écrite sans le premier des trois outils de la doctrine : elle a
lu le dépôt **fichier par fichier**, par `gh api .../contents/`. R93 a comblé ce
trou. **Le verdict ne bouge pas : RETENU (14/20), formules seulement.**

```bash
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest \
  https://github.com/fibtecltd/pyvar -o pyvar-utf8.txt -i "*SKILL.md"
```

Commit lu : `1329fa847f74b4c0fd7a1cbf3b0975edd4306dd6`. **26 fichiers, 108,9k
jetons, 423 191 octets.** Les 26 chemins `SKILL.md` de cette fiche sont confirmés
un pour un, et les **13 noms** du frontmatter aussi.

Deux remarques, dans cet ordre d'importance :

1. **Sans `PYTHONUTF8=1`, Gitingest ne rend que douze noms sur treize.** Il
   annonce pourtant « 26 files analyzed » et remplace en silence le contenu des
   deux `arch-observability/SKILL.md` par
   `Error reading file with 'cp1252': 'charmap' codec can't decode byte 0x90`.
   **Le compte de cette fiche était juste et c'est l'outil qui se trompait** —
   mesure et conséquence pour la doctrine dans
   `docs/phase0/r93-grille-skills-communaute.md`.
2. **L'ingestion de tout le markdown du dépôt pèse 1,2 million de jetons** pour
   287 fichiers. C'est pourquoi la doctrine impose de cibler au-delà de 100k, et
   c'est aussi pourquoi la lecture fichier par fichier s'était imposée ici : sur
   ce dépôt, « lire entier » n'est pas une option, quelle que soit la variable
   d'environnement.

Aucun code n'a été exécuté, aucun code n'a été recopié, aucun skill n'est
installé.

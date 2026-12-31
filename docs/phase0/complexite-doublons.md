# R143 (P3-3) — la complexité et les doublons : `radon`, `jscpd`

## Critères, écrits avant la première mesure (2026-12-31)

Lecture seule. **Rien ne se modifie ni ne se supprime dans ce lot** : une
refonte est une décision de Daoudi, ligne par ligne.

**Périmètre.** Les fichiers suivis par git, rien d'autre (ni `mesures/`, ni
`node_modules/`, ni `dist/`, ni les journaux du poste). Back : `app/`,
`scripts/`, `tests/` (Python). Front : `../depot-front`, lu sans y écrire,
`src/`, `scripts/`, `tests/` (JavaScript, JSX, et le Python de
`scripts/fixtures/`). `radon` ne lit que le Python : **la complexité du front
n'est pas mesurée dans ce lot**, seuls ses doublons le sont.

**Chaque résultat est rangé dans une seule case, par le chemin de son fichier,
par une règle appliquée par le script, jamais à la main :**

1. **fixture** — tout fichier sous un dossier `fixtures/` ou `__snapshots__/`
   (les gels et les fixtures produites par les vraies routes, et les
   générateurs rangés avec elles dans `scripts/fixtures/` du front). **Exclus
   des classements**, comptés et dits.
2. **test** — sous `tests/`.
3. **cadre** — sous `scripts/` : l'outillage autour du produit (sondes de
   mesure, générateurs, contrôles `check:*` du front, inventaire).
4. **code produit** — sous `app/` (back) ou `src/` (front) : ce qui est servi.

Un doublon relie deux fichiers : sa case est celle de ses deux côtés s'ils
s'accordent, sinon « entre *a* et *b* ».

**Complexité (`radon cc`).** Seules les fonctions et méthodes se comptent (le
score d'une classe n'est qu'une moyenne de ses méthodes). Une fonction est
**« à relire » à partir du rang C, complexité cyclomatique 11** ; le nombre se
rend par case et par rang (C, D, E, F).

**Doublons (`jscpd`).** Un doublon est un bloc d'**au moins 50 lignes et
100 jetons** repris à l'identique (seuils passés tels quels à `jscpd`). Le back
et le front se mesurent séparément : un doublon d'un dépôt à l'autre n'est pas
cherché.

**Livrable.** Les **dix fonctions les plus complexes du code produit du back**,
et les **dix plus gros doublons (en lignes) dont au moins un côté est du code
produit**, back et front ensemble, nommés (fichier, ligne, nom), et pour chacun
s'il est **atteint par un test** :

- *back* : mesuré, pas déduit. `coverage` pendant `pytest tests -m "not
  network"` ; une fonction ou un bloc est « atteint » si au moins une de ses
  lignes exécutables a tourné, et la part de ses lignes exécutées se rend avec ;
- *front* : la couverture n'est pas installée dans le front, et ce lot n'y
  écrit pas. Règle statique, plus faible, dite comme telle : le fichier est
  **importé directement** par un test de `tests/` ou par un `scripts/check-*`.

**Critère de lecture** : chaque résultat a une case ; un résultat sans case est
un défaut du script, pas un résultat.

## La mesure (2026-12-31, back `af0ae12e`, front `96285b9`)

Rejouable : les commandes sont en tête de `scripts/measure_complexite.py`
(`radon` et `coverage` installés par `pip install --target`, `jscpd` par
`npx`, rien dans le `.venv` ni dans le front). Le détail est dans
`docs/phase0/complexite-doublons.json`. **Chaque résultat a une case : 0 sans
case.**

### Back, `radon cc` 6.0.1 : 21 532 fonctions dans 1 469 fichiers

| case | fonctions | à relire (rang C ou pire) | C | D | E | F |
|---|---:|---:|---:|---:|---:|---:|
| code produit (`app/`) | 3 454 | **527** | 381 | 96 | 28 | 22 |
| cadre (`scripts/`) | 4 454 | 962 | 647 | 182 | 63 | 70 |
| test (`tests/`) | 13 624 | 244 | 240 | 4 | 0 | 0 |
| **total** | 21 532 | 1 733 | | | | |

Les fonctions imbriquées se comptent à part : `radon` ne les ajoute pas à la
fonction qui les contient (rubik/radon#68).

**Les dix fonctions les plus complexes du code produit**, toutes de rang F,
**toutes atteintes par la suite** (couverture de `pytest tests -m "not
network"` : 14 201 réussis, 238 sautés, 0 échec, 46 min) :

| complexité | fonction | lignes | lignes exécutables atteintes |
|---:|---|---|---|
| 80 | `PortfolioService.get_portfolio_summary` (`app/services/portfolio_service.py:1724`) | 706 | 162 / 162 |
| 70 | `read_table` (`app/services/meeting_votes.py:418`) | 83 | 71 / 73 |
| 65 | `capture_rows` (`app/services/sector_markets.py:1395`) | 142 | 60 / 62 |
| 64 | `_grouped_director_grid` (`app/services/governance.py:5347`) | 62 | 42 / 44 |
| 63 | `build_enriched_quote` (`app/services/markets_enrichment.py:225`) | 219 | 79 / 80 |
| 59 | `read_every_proposal.extract_voting_proposals` (`app/services/governance.py:6738`) | 71 | 43 / 44 |
| 57 | `aggregate_insider_buys` (`app/services/discovery_metrics.py:747`) | 212 | 64 / 66 |
| 54 | `assemble_statement` (`app/services/presented_statements.py:122`) | 146 | 74 / 74 |
| 51 | `compute_positions` (`app/services/portfolio_engine.py:222`) | 331 | 116 / 118 |
| 50 | `_transposed` (`app/services/meeting_votes.py:357`) | 59 | 46 / 46 |

Le résumé du portefeuille, la plus complexe du dépôt, est aussi la plus longue
(706 lignes, dont 271 de commentaires) : c'est elle qu'une
refonte viserait d'abord, et ses tests la couvrent entièrement.

**Sur les 527 fonctions « à relire » du code produit, 7 ne sont atteintes par
aucun test qui tourne sur le poste** :

| complexité | fonction | pourquoi |
|---:|---|---|
| 20 | route `valuation_history` (`app/routes/discovery.py:972`) | aucun test n'appelle `/markets/valuation-history` |
| 20 | route `options` (`app/routes/screener.py:1689`) | ses quatre tests demandent Postgres : **sautés sur le poste, joués en CI** |
| 17 | `RiskService.compute_implied_volatility` (`app/services/risk.py:1617`) | citée par un test, jamais appelée |
| 15 | route `insider_cluster_buys` (`app/routes/screener.py:1877`) | son seul test (deux appels) s'arrête à la validation des paramètres (422) |
| 14 | `YahooDiscoveryService.get_all_sectors` (`app/services/yahoo_discovery.py:788`) | aucun test |
| 13 | `EurostatClient.fetch` (`app/services/eurostat.py:330`) | les tests jouent la tâche avec un `fetch` qui relit des fichiers figés |
| 11 | route `esef_filings_by_ticker` (`app/routes/discovery.py:1482`) | un test vérifie que la route existe, aucun ne l'appelle |

Les 520 autres ont au moins la moitié de leurs lignes exécutées.

### Doublons, `jscpd` 4.3.1, au moins 50 lignes et 100 jetons

| dépôt | fichiers lus | doublons | code produit | cadre | test |
|---|---:|---:|---:|---:|---:|
| back (Python) | 1 408 sur 1 469 | 9 | 0 | 6 | 3 (dont 1 illisible) |
| front (JS, JSX, Python) | 1 005 sur 1 282 | 1 | **1** | 0 | 0 |

Les fichiers non lus (61 et 277) ont tous **moins de 50 lignes** : ils ne
peuvent porter aucun doublon au seuil, la mesure n'a pas de trou. Aucune
fixture n'entre dans un doublon.

**Un seul doublon touche le code produit**, au lieu des dix attendus par le
livrable : les deux tableaux de la page Marchés, `ForexTable.jsx:19-139` et
`IndicesTable.jsx:18-129` (121 lignes, 1 409 jetons) — même cellule de
pourcentage, même tri, même rendu de ligne ; les colonnes et le libellé des
paires de devises diffèrent.
Tous deux sont importés directement par trois tests du front (règle statique).
Le seuil fixé avant la mesure n'a pas été baissé pour en trouver d'autres.

Les neuf du back sont dans l'outillage et les tests : sondes de mesure
recopiées d'une étape à la suivante (`measure_prenom_colle` /
`measure_total_au_dessus`, 95 lignes), deux scripts de DDL
(`discovery_metrics_issuer_ddl` / `fund_position_ddl`, 69 lignes), deux
`refresh_*` (51 lignes), et des faux services recopiés entre tests du
portefeuille.

## Ce que la vérification a trouvé (sans erreur levée)

- **Chaque méthode comptée deux fois** : `cc_visit` rend déjà à plat les
  fonctions, les classes ET leurs méthodes ; les reprendre par
  `Class.methods` doublait chaque méthode (23 332 fonctions au lieu de
  21 532, 1 784 « à relire » au lieu de 1 733, et le résumé du portefeuille
  deux fois en tête du classement).
- **`jscpd` saute en silence les fichiers de plus de 1 000 lignes ou 100 Ko**
  (ses plafonds par défaut) : 1 355 fichiers lus au lieu de 1 408, et un
  doublon manqué. Plafonds levés.
- **`jscpd` rend un doublon dont un côté finit avant de commencer**
  (`test_portfolio_history.py` 517 → 341) : gardé, compté à part, jamais
  classé.
- **La ligne du `def` tourne à l'import** : la compter aurait rendu
  « atteinte » toute fonction d'un module seulement importé. Seul le corps
  compte (docstring exclue).
- **Le traceur C de `coverage` a passé 15 min sur 9 % de la suite** ; le
  traceur `sys.monitoring` l'a faite entière en 46 min. Recoupé sur la route
  `options`, qu'il disait jamais atteinte alors que des tests l'appellent : les
  deux traceurs voient les mêmes lignes, et ces tests sont **sautés** sur le
  poste (Postgres absent) — le traceur n'y était pour rien.

`tests/test_complexite.py` épingle les quatre premiers.

## La grille P0 des trois outils

Gitingest est refusé au pilote (doctrine) : les outils sont lancés, pas
repris ; la fiche d'identité `gh api` suffit. Lu le 2026-12-31.

| outil | licence | dernier commit | archivé |
|---|---|---|---|
| `rubik/radon` | MIT | **2024-10-20** | non |
| `kucherenko/jscpd` | MIT | 2026-12-31 | non |
| `coveragepy/coveragepy` | Apache-2.0 | 2026-12-30 | non |

Portes A, B, C ouvertes. `radon` n'a plus de commit depuis plus de deux ans
(maintenance 0 sur 2, 18/20) : il lit le Python 3.13 du dépôt sans une erreur
(0 fichier illisible sur 1 469), il est gardé pour cette mesure ; une reprise
régulière devrait le revérifier. `jscpd` et `coverage` : 20/20. Rien dans
l'image : `mesures/complexite_pkg` et le cache `npx`.

## Ce que cette mesure ne fait pas

- **Rien n'est modifié.** Les dix fonctions et le doublon du front sont une
  liste pour Daoudi, pas une PR de refonte.
- La complexité du front n'est pas mesurée (`radon` ne lit que le Python).
- « Atteinte » côté back veut dire *exécutée par la suite sur le poste* :
  238 tests y sont sautés (Postgres absent) et tournent en CI ; une fonction
  « non atteinte » ici peut l'être en CI (c'est le cas de `options`). Côté
  front, la règle est statique : un import direct par un test.
- Être atteinte ne veut pas dire être vérifiée : une ligne exécutée par un
  test sans assertion sur son résultat compte comme atteinte.

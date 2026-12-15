# S8 — pmorissette/bt

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `pmorissette/bt` |
| Licence (`.license.spdx_id`) | **MIT** |
| Archivé | non |
| Étoiles | 3 056 |
| Taille (`.size`) | 24 028 Ko |
| Langage | Python |
| Issues ouvertes | 14 |
| **Dernier commit `master`** (`commits?per_page=1` → `.commit.committer.date`) | **2026-12-15T00:11:04Z** (le jour même) |
| CI | 788 exécutions GitHub Actions ; dernière = `Docs` / **success** / 2026-12-15T00:11:07Z |
| Matrice de build | `.github/workflows/build.yaml` : `ubuntu-latest`, `ubuntu-24.04-arm`, `macos-latest`, `windows-latest` × Python 3.11, 3.12, 3.13 |
| Tests | **600** fonctions `def test_…` dans l'ingest Gitingest (63 fichiers, 350,4k tokens) |

Gitingest : `python -m gitingest https://github.com/pmorissette/bt -o bt.txt` → 63 fichiers, 350,4k tokens, commit `12e09d8d9ff909fb206b76771860ff9d5b6b91a2`.

## Ce qu'il fait vraiment

Moteur de backtest **de portefeuille**, en pandas pur, construit comme un arbre de nœuds (`bt/core.py`) parcouru par une pile d'« Algos » (`bt/algos.py`) à chaque date. Ce n'est pas un simulateur de carnet d'ordres : c'est exactement un moteur de **charte d'investissement** — sélectionner, pondérer, rééquilibrer.

Les briques lues dans `bt/algos.py` qui répondent à S8, avec leur ligne dans l'ingest :

- `CorporateActions(dividends, splits)` (l. 2958) — « Used to model dividends and share splits. This allows the backtest to be run **using unadjusted price data** and to get historically correct transactions (position sizes and commissions) ». Dividende crédité en cash à la date `ex`, position ajustée au ratio de division.
- `SelectHasData(lookback, min_count)` (l. 1577) — l'univers du jour = les titres qui ont assez de données sur la fenêtre. `SelectActive` (l. 3725) retire ceux fermés/roulés. `CloseDead` (l. 3114), `ClosePositionsAfterDates` (l. 3563).
- `RunMonthly` / `RunQuarterly` / `RunYearly` (l. 1214/1236/1258), `RunEveryNPeriods` (l. 1458) — rééquilibrage lent.
- `Rebalance` (l. 3194), `RebalanceOverTime` (l. 3319), `LimitWeights` (l. 2610), `LimitDeltas` (l. 2516), `WeighEqually` (l. 2099), `WeighSpecified` (l. 2130), `WeighInvVol` (l. 2245), `WeighERC` (l. 2305), `WeighMeanVar` (l. 2391), `TargetVol` (l. 2679).
- `PTE_Rebalance` (l. 2772) — rééquilibre sur l'**erreur de suivi prévue** contre un portefeuille cible : la seule brique « écart de suivi » trouvée chez un candidat.
- `set_commissions(fn)` (`bt/core.py` l. 6894) — « fn(quantity, price) : Function used to determine commission amount. `quantity` is signed […] The function is also called with **trial quantities** while the allocation is being solved ». C'est une fonction arbitraire, donc un **barème**, pas un pourcentage.

Les mesures viennent de `ffn` (même auteur, dépendance dure) : `calc_cagr`, `max_drawdown`, `drawdown_details` (début/fin/durée de chaque épisode → **durée de récupération**), `calmar`, `calc_information_ratio(returns, benchmark_returns)`. Rotation : `get_transactions()` rend un DataFrame MultiIndex `Date, Security | quantity, price`.

## Schéma (GitDiagram, `https://gitdiagram.com/pmorissette/bt`)

Obtenu (code Mermaid présent dans la page). Cinq couches : couche API (`bt/core.py` Node & AlgoStack, `bt/algos.py` Algos pré-écrits, `bt/backtest.py` Backtest & Result) → moteur d'exécution `Backtest.run()` → couche données « Price Indices (pandas, ffn) » → couche sortie (Result, statistiques). Recoupé avec le code : conforme. Réserve : le schéma fait croire que le moteur « requests data » auprès d'une source ; dans le code il ne fait rien de tel, il reçoit une `DataFrame` de prix que l'appelant fournit.
*Mesure HTTP non disponible* : l'outil de lecture web utilisé ne rend ni code HTTP, ni octets, ni `content-type`.

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune carte, aucun abonnement, aucun fournisseur imposé. `bt` ne va chercher aucune donnée : on lui passe un `DataFrame` de prix. Pas de détection de robot (bibliothèque PyPI).
- **Porte B — Utilité : OUVERTE.** La case S8 est « backtester une charte » : sélection, pondération, rééquilibrage lent, frais, dividendes, mesures contre un indice. C'est littéralement la liste des Algos de `bt/algos.py`.
- **Porte C — Licence : OUVERTE.** **MIT** (`LICENSE`). Pas d'AGPL, pas de GPL, pas de clause Commons. Aucune obligation de publier le code du terminal.

## Note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **4**/5 | Répond à : univers PIT (via `SelectHasData`/`SelectActive`, sous réserve que la matrice de prix porte les radiés), frais sur mesure, dividendes et divisions, rééquilibrage lent, rendement annualisé / volatilité / drawdown + durée de récupération / rotation / écart de suivi (`PTE_Rebalance`) / écart de rendement (`ffn.calc_information_ratio`). **Ne répond pas à** : fenêtres glissantes (aucune boucle d'apprentissage/test : 2 occurrences de `walk.forward|grid.search|optimize` dans 350,4k tokens), journal des essais, change EUR/USD. |
| Licence | **3**/3 | MIT. |
| Poids des dépendances | **1**/3 | `pyproject.toml` : `ffn>=1.1.2`, `pyprind>=2.11`, `tqdm>=4`. Mais `ffn/core.py` l. 705-717 importe **au niveau module** `matplotlib`, `matplotlib.pyplot`, `sklearn.cluster`, `sklearn.covariance`, `sklearn.manifold`, `tabulate` — et `ffn/__init__.py` fait `from .core import *`. Donc `import bt` pose **matplotlib + scikit-learn** dans l'image. Atténuation mesurée : `requirements.txt` du back porte déjà `pandas==3.0.5`, `numpy==2.5.2`, `scipy==1.18.0` ; `pandas>=0.19` et `numpy` sans plafond chez ffn → **aucun conflit de version**. Pas de .NET, pas de notebook, pas de GPU. |
| Maintenance | **2**/2 | Dernier commit 2026-12-15T00:11:04Z, soit le jour de la mesure. |
| Tests et CI | **2**/2 | 600 fonctions de test ; 788 exécutions CI, dernière success 2026-12-15 ; matrice 4 OS × 3 versions de Python. |
| Provenance | **2**/2 | Philippe Morissette, auteur aussi de `ffn` ; 3 056 étoiles ; dépôt vivant depuis plus de dix ans ; pas de fork. |
| Doublon avec l'existant | **2**/2 | `requirements.txt` du back ne porte aucun moteur de backtest. |
| Coût réseau | **1**/1 | Zéro appel réseau : il travaille sur nos DataFrames. |
| **Total** | **17**/20 | |

## Décision

**RETENU** (≥ 14, utilité 4 ≥ 3).

## Ce que la fiche ne prouve pas

- Aucun code de `bt` n'a été exécuté ni installé (règle de mission). Les 600 tests sont comptés dans le texte ingéré, pas lancés.
- L'absence de biais du survivant n'est pas une propriété de `bt` : elle dépend entièrement de **notre** matrice de prix. `bt` n'a pas de base d'actifs avec dates de début/fin, contrairement à zipline-reloaded. `SelectHasData` ne fait que lire la disponibilité des données.
- Le change : 9 occurrences de « currency » dans 350,4k tokens, toutes génériques (« costs are in currency units »), 0 occurrence de « fx ». Il n'y a pas de registre multi-devises. Je n'ai pas vérifié s'il existe une extension tierce.
- `drawdown_details` n'a pas été vérifié sur un cas chiffré : je lis sa présence (`ffn/core.py` l. 2430), pas son exactitude.
- Je n'ai pas mesuré le temps d'exécution d'un backtest de 20 lignes sur 10 ans.

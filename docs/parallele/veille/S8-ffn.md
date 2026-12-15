# S8 — pmorissette/ffn

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `pmorissette/ffn` |
| Licence | **MIT** |
| Archivé | non |
| Étoiles | 2 704 |
| Taille | 11 866 Ko |
| Langage | Python |
| Issues ouvertes | 9 |
| **Dernier commit `master`** | **2026-12-15T00:14:48Z** (le jour même, 3 minutes après celui de `bt`) |
| CI | 662 exécutions ; dernière = `Docs` / **success** / 2026-12-15T00:14:52Z |
| Version | `1.4.1` (`ffn/__init__.py`) |

Gitingest : `-e "tests/*" -e "docs/*" -e "*.ipynb"` → 17 fichiers, 51,9k tokens.

## Ce qu'il fait vraiment

Ce n'est **pas** un moteur de backtest : c'est la bibliothèque de **mesures** de performance, du même auteur que `bt`, et sa dépendance dure. Elle s'ajoute à pandas par accesseurs (`core.extend_pandas()` appelé à l'import).

Ce qu'elle calcule, et qui répond ligne à ligne à la case « mesures » de S8 :

| Exigence S8 | Fonction mesurée |
|---|---|
| rendement annualisé | `calc_cagr` (`ffn/core.py` l. 1167) |
| drawdown maximal | `calc_max_drawdown`, `to_drawdown_series` (l. 2282), `max_drawdown` dans `PerformanceStats` (l. 1171) |
| **durée de récupération** | `drawdown_details(drawdown, index_type=pd.DatetimeIndex)` (l. 2430) — rend début, fin et durée de chaque épisode |
| écart de rendement contre un indice | `calc_information_ratio(returns, benchmark_returns)` (l. 2716) |
| rapport rendement/drawdown | `calmar` (l. 1077) |

`PerformanceStats` agrège tout en un tableau (`cagr`, `max_drawdown`, `calmar`, …).

## Schéma (GitDiagram, `https://gitdiagram.com/pmorissette/ffn`)

Obtenu. Structure plate et honnête : *Core Library* (`ffn/__init__.py` → `core.py`, `data.py`, `utils.py`) s'appuyant sur *(Pandas, Numpy, Scipy, **Matplotlib**)*, plus *Testing Suite* (`tests/test_core.py`, `test_utils.py`), *Documentation (Sphinx)* et *CI/CD*. Recoupé : conforme, et le schéma place matplotlib parmi les dépendances du cœur, ce que le code confirme.
*Mesure HTTP non disponible.*

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucun réseau à l'import. `ffn/data.py` ne définit qu'un `Protocol` `DataProvider` : « Providers own authentication, transport, and optional caching » — le fournisseur est **branché par l'appelant**, rien n'est imposé. `ffn/yahoo.py` existe mais n'est qu'un adaptateur parmi d'autres.
- **Porte B — Utilité : OUVERTE, sur une seule case.** Il ne backteste rien ; il mesure. Mais la case « mesures » de S8 (rendement annualisé, volatilité, drawdown maximal **et durée de récupération**, écart de rendement contre un indice) est couverte avec précision.
- **Porte C — Licence : OUVERTE.** MIT.

## Note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **3**/5 | Couvre la case « mesures » (voir tableau ci-dessus). Ne couvre **aucune** autre case : pas de moteur, pas d'univers, pas de frais, pas d'actions d'entreprise, pas de devises, pas de fenêtres glissantes, pas de journal d'essais. |
| Licence | **3**/3 | MIT. |
| Poids des dépendances | **1**/3 | 7 dépendances dures : `decorator>=5.0.7`, **`matplotlib>=1`**, `numpy`, `pandas>=0.19`, **`scikit-learn>=0.15`**, `scipy>=0.15`, `tabulate>=0.7.5`. Et l'import est **immédiat**, pas paresseux : `ffn/core.py` l. 705-717 fait `import matplotlib`, `from matplotlib import pyplot as plt`, `import sklearn.cluster`, `import sklearn.covariance`, `import sklearn.manifold`, `from sklearn.utils import resample`, `from tabulate import tabulate`, et `ffn/__init__.py` fait `from .core import *`. Donc `import ffn` pose matplotlib **et** son backend pyplot dans l'image qui sert les requêtes. Atténuation : `pandas`, `numpy` et `scipy` sont déjà dans `requirements.txt` du back, et sans plafond chez ffn → pas de conflit de version. |
| Maintenance | **2**/2 | Commit 2026-12-15T00:14:48Z. |
| Tests et CI | **2**/2 | 662 exécutions, dernière success le jour de la mesure ; workflows `build`, `docs`, `regression`. |
| Provenance | **2**/2 | Philippe Morissette, 2 704 étoiles, pas un fork. |
| Doublon avec l'existant | **1**/2 | Chevauchement partiel **mesuré par les outils déjà servis** : le back expose déjà `portfolio_risk`, `portfolio_performance`, `portfolio_benchmark`, `ticker_risk_metrics`, `ticker_volatility` — donc une partie des mesures (volatilité, drawdown, comparaison à un indice) existe déjà quelque part dans `app/`. `drawdown_details` et `calc_information_ratio` sont, eux, nouveaux. |
| Coût réseau | **1**/1 | Aucun appel à l'import ni au calcul. |
| **Total** | **15**/20 | |

## Décision

**RETENU** (≥ 14, utilité 3 ≥ 3) — et de toute façon **il entre avec `bt`**, dont il est la dépendance dure. Rôle : la couche de mesures. Réserve à tenir : vérifier avant adoption si `app/` recalcule déjà volatilité et drawdown, pour ne pas servir deux chiffres différents pour la même grandeur.

## Ce que la fiche ne prouve pas

- Non installé, non exécuté. Les fonctions sont lues, pas vérifiées sur un cas chiffré.
- Le chevauchement avec l'existant est déduit des **noms d'outils** servis par le back, pas d'une lecture de `app/` : je n'ai pas ouvert les modules qui calculent `portfolio_risk` et `portfolio_performance`. C'est le seul point de la note qui repose sur une déduction plutôt que sur une mesure directe.
- L'import eager de matplotlib est lu dans la source ; je n'ai pas mesuré en mégaoctets ce que matplotlib + scikit-learn ajoutent à l'image.
- Le compte de tests est tronqué : mon ingest excluait `tests/*`, donc les 20 `def test_` trouvés viennent de `benchmarks/`. Le nombre réel de tests de `ffn` est **non mesuré** ; la note « Tests et CI » s'appuie sur les 662 exécutions de CI et les trois workflows.

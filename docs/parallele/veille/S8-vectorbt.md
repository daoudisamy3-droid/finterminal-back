# S8 — polakowo/vectorbt

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `polakowo/vectorbt` |
| Licence (`.license.spdx_id`) | **NOASSERTION** → `repos/.../license` rend `name: "Other"`, `path: "LICENSE.md"`. Lu dans l'ingest : **« Apache 2.0 with Commons Clause »** |
| Archivé | non |
| Étoiles | 10 165 |
| Taille | 778 569 Ko (≈ 760 Mo) |
| Langage | Python |
| Issues ouvertes | 144 |
| **Dernier commit `master`** | **2026-11-28T12:55:13Z** (17 jours) |
| Version | `1.2.2` (`vectorbt/_version.py`) |
| CI | workflow `Tests` actif ; dernières exécutions : **success 2026-12-15T04:13:03Z**, success 2026-12-06, success 2026-12-02 ; plusieurs `action_required` (PR externes en attente d'approbation) |

Gitingest, trois passes ciblées (760 Mo) : `-i "LICENSE.md" -i "setup.py" -i "README.md" -i "requirements.txt" -i "vectorbt/_version.py" -i "vectorbt/portfolio/base.py"` → 11 fichiers, 74,1k tokens ; puis `-i "pyproject.toml"` → 2 fichiers, 1,1k tokens.

## Ce qu'il fait vraiment

Backtest **vectorisé** : on lui donne une matrice de prix et des matrices de signaux d'entrée/sortie, il simule toutes les colonnes d'un coup avec numba. Sa force est la **grille de paramètres** — chaque jeu de paramètres devient une dimension supplémentaire du résultat, donc des milliers de variantes sortent dans un seul index.

**Modèle open-core, mesuré dans le README** : « VectorBT is the open-source community edition of VectorBT PRO. PRO extends the library with parallelization, additional data integrations, **portfolio optimization**, pattern recognition, event projections, **limit orders**, **leverage**, and over 100 other features ». Donc l'optimisation de portefeuille — le cœur d'une charte à vingt lignes — est dans la partie **payante**.

`vectorbt/_version.py` : « Copyright (c) 2017-2026 Oleg Polakow. All rights reserved. This code is licensed under Apache 2.0 with Commons Clause license ».

## Schéma (GitDiagram, `https://gitdiagram.com/polakowo/vectorbt`)

Obtenu. Trois couches : *Core* (`vectorbt/base/`, `array_wrapper.py`, `accessors.py`) — *Processing* (`portfolio/`, `indicators/`, `signals/`, `records/`) — *Interface* (`data/`, `returns/`, `labels/`, `utils/`, `messaging/` → services externes, `templates/`). Le flux est `Data → Base → Indicators/Signals → Portfolio → Records → Returns`.
Réserve relevée par la page elle-même : son texte et son diagramme se contredisent sur la place du module `Data`. Recoupé avec `vectorbt/portfolio/base.py` : l'architecture signaux → portefeuille est confirmée. Aucun composant « univers », « actions d'entreprise » ou « devises » n'apparaît — et aucun n'existe dans le code lu.
*Mesure HTTP non disponible.*

## Les trois portes

- **Porte A — Accès : OUVERTE, part payante écrite.** Le noyau s'installe par `pip install vectorbt`, sans clé ni carte. Est **vendu** : `vectorbt.pro` — parallélisation, intégrations de données, **optimisation de portefeuille**, reconnaissance de motifs, ordres à cours limité, effet de levier, « plus de 100 autres fonctions ». La partie libre suffit pour un backtest de signaux ; elle **ne suffit pas** pour la pondération d'une charte, qui est précisément ce que S8 demande.
- **Porte B — Utilité : OUVERTE mais étroite.** Il calcule bien des rendements, un drawdown et des frais, mais sur un univers de colonnes **fixe**. Ce qu'il calcule n'est pas ce que la case « univers point-in-time » demande.
- **Porte C — Licence : OUVERTE, mais ce n'est pas une licence libre.** La **Commons Clause** retire le droit de « Sell », défini ainsi dans `LICENSE.md` : « provide to third parties, **for a fee or other consideration (including without limitation fees for hosting** or consulting/support services related to the Software), a product or service whose value derives, entirely or substantially, from the functionality of the Software ». FinTerminal est un terminal personnel, non vendu, non facturé : l'usage d'aujourd'hui est permis. Mais toute version payante ou hébergée contre paiement serait interdite, et la clause vise explicitement les frais d'hébergement. Ce n'est ni l'AGPL (publication du code) ni la GPL ; c'est une hypothèque sur l'avenir du produit.

## Note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **2**/5 | Univers point-in-time : **non** — `Portfolio.from_signals` prend une matrice de prix à colonnes fixes, il n'existe aucune notion de date de début/fin d'actif. Devises : **non**. Dividendes et divisions : **non** (aucun composant d'actions d'entreprise ; il faut fournir des prix déjà ajustés, ce qui casse le calcul des frais en quantité). Frais : partiel (`fees` en pourcentage, `fixed_fees`, `slippage` par élément — un barème s'exprime en tableau par ordre, pas en fonction de l'ordre). Essais de paramètres : **c'est sa force**, la grille de paramètres est native, mais il ne publie pas de compte d'essais. |
| Licence | **1**/3 | Apache-2.0 **+ Commons Clause** : pas une licence libre, interdiction de vendre ou d'héberger contre paiement, y compris du support. Pas de risque de publication forcée du code, d'où 1 et non 0. |
| Poids des dépendances | **0**/3 | `pyproject.toml`, **17 dépendances dures** : `numpy>=2.4.6`, `pandas>=3.0.3,<4.0`, `scipy`, **`matplotlib`**, **`plotly>=4.12.0`**, **`nbformat>=4.2.0`**, **`ipywidgets>=7.0.0`**, **`anywidget`**, `numba>=0.66`, `dill`, `tqdm`, `dateparser`, **`imageio`**, **`scikit-learn`**, `schedule`, `requests`, `mypy_extensions`. C'est littéralement « une pile de tracé **et** de notebook » dans l'image qui sert les requêtes → zéro par définition du critère. |
| Maintenance | **2**/2 | Commit 2026-11-28, soit 17 jours avant la mesure. |
| Tests et CI | **2**/2 | Workflow `Tests` actif, success le 2026-12-15T04:13:03Z. |
| Provenance | **2**/2 | Oleg Polakow, 10 165 étoiles, pas un fork. |
| Doublon avec l'existant | **2**/2 | Aucun moteur de backtest dans `requirements.txt`. |
| Coût réseau | **1**/1 | Travaille sur nos tableaux ; les intégrations de données (`yfinance`, `ccxt`, …) sont dans l'extra `full`, optionnel. |
| **Total** | **12**/20 | |

## Décision

**S'INSPIRER** (8 à 13). Deux choses à lui emprunter sans toucher au code : (1) l'idée de porter la grille de paramètres **dans l'index du résultat** plutôt qu'à côté — c'est exactement ce que S8 demande quand elle exige que le nombre d'essais soit publié avec le résultat ; (2) le découpage `signals → portfolio → records → returns`. Rien à reprendre au code lui-même : la Commons Clause + 17 dépendances dont plotly, matplotlib, ipywidgets et scikit-learn le disqualifient pour l'image de production.

## Ce que la fiche ne prouve pas

- Non installé, non exécuté.
- Je n'ai lu que `vectorbt/portfolio/base.py`, pas les modules `records/`, `returns/`, `signals/` : l'absence d'actions d'entreprise et de devises est établie sur le README, le `pyproject.toml`, le schéma et `portfolio/base.py`, pas sur une lecture exhaustive des 760 Mo.
- Je n'ai pas mesuré le prix de vectorbt PRO ni vérifié s'il existe un palier gratuit.
- Je n'ai pas fait relire la Commons Clause par un juriste : la mission exclut le juridique. Ce que j'écris est la lecture littérale du texte de `LICENSE.md`.
- `pandas>=3.0.3,<4.0` est **compatible** avec le `pandas==3.0.5` du back : ce point-là ne lui est pas reproché.

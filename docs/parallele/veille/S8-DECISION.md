# S8 — Quel moteur de backtest pour FinTerminal : la décision

Mesures faites le **2026-12-15**. Méthode : Gitingest en ligne de commande, GitDiagram, `gh api` — pour chaque candidat, dans cet ordre. Aucun dépôt n'a été installé ni exécuté. Aucun fichier de `finterminal-back` n'a été modifié.

## Le tableau

| Candidat | Licence | Dernier commit (branche par défaut) | Total /20 ou porte fermée |
|---|---|---|---|
| **`pmorissette/bt`** | **MIT** | **2026-12-15T00:11:04Z** | **17/20 — RETENU** |
| `QuantConnect/Lean` | Apache-2.0 | 2026-12-14T17:17:23Z | 16/20 — retenu au barème, écarté à l'arbitrage |
| `pmorissette/ffn` | MIT | 2026-12-15T00:14:48Z | **15/20 — RETENU** (dépendance dure de `bt`) |
| `stefan-jansen/zipline-reloaded` | Apache-2.0 | 2026-12-01T14:01:48Z | 15/20 — retenu au barème, écarté à l'arbitrage |
| `polakowo/vectorbt` | Apache-2.0 **+ Commons Clause** | 2026-11-28T12:55:13Z | 12/20 — s'inspirer |
| `mementum/backtrader` | **GPL-3.0** | 2023-04-19T14:13:08Z | **porte C fermée** — s'inspirer |
| `kernc/backtesting.py` | **AGPL-3.0** | 2026-08-05T12:39:16Z | **portes B et C fermées** — idée seulement |
| `nautechsystems/nautilus_trader` | LGPL-3.0-only | 2026-12-15T08:23:29Z | **porte B fermée** — écarté |
| `quantopian/zipline` | Apache-2.0 | **2020-10-14T16:36:49Z** | **porte A fermée** (`pandas<=0.22`) — écarté |

Détail des notes dans les neuf fiches `S8-<repo>.md` du même dossier.

### Candidats examinés et écartés avant la grille

Recherche `gh search repos`, puis fiche d'identité `gh api`. Chacun est écarté pour une raison écrite, pas par omission.

| Dépôt | Licence | Dernier commit | Raison de l'écart |
|---|---|---|---|
| `ranaroussi/quantstats` | Apache-2.0 | 2026-11-02 | Bibliothèque de mesures, pas un moteur — même case que `ffn`, qui est plus récent (2026-12-15) et déjà tiré par `bt`. |
| `PyPortfolio/PyPortfolioOpt` | MIT | 2026-07-07 | Optimiseur de pondérations, pas un backtesteur : aucune notion de temps, de frais ni de rééquilibrage. |
| `scrtlabs/catalyst` (ex-`enigmampc`) | Apache-2.0 | 2021-09-22 | **Archivé** (`archived: true`), fork crypto de Zipline, arrêté depuis 5 ans. |
| `AI4Finance-Foundation/FinRL` | MIT | 2026-12-12 | Apprentissage par renforcement, dépôt en Jupyter Notebook : ne répond à aucune case de S8 et pose la pile notebook. |
| `cuemacro/finmarketpy` | Apache-2.0 | 2026-04-16 | Backtest macro/FX sur signaux, sans univers d'actions ni actions d'entreprise. |
| `quantrocket-llc/moonshot` | Apache-2.0 | 2026-10-19 | **Porte A** : exige la plateforme QuantRocket (payante) pour les données et l'exécution ; 300 étoiles. |

## La décision

**Maison en pandas, bâtie sur `pmorissette/bt` + `pmorissette/ffn` (MIT).** Autrement dit : ni LEAN, ni un moteur écrit de zéro. `bt` **est** le « maison en pandas » de l'artefact, déjà écrit, déjà testé, sous MIT — il n'y a pas de troisième voie à inventer.

### Pourquoi pas LEAN, en un chiffre

LEAN note **16/20** et répond mieux au fond financier que tout le reste (38 occurrences de `DataNormalizationMode`, 41 de `Dividend`/`Split`, 26 de sélection d'univers). Il tombe sur le seul critère que la grille déclare décisif pour ce lot : **poids des dépendances, 0/3**. Mesure, dans son propre `DockerfileLeanFoundation` : `dotnet-sdk-10.0`, Miniconda3-py311, Oracle JDK 17, et **288 paquets pip épinglés** dont `tensorflow==2.19.1`, `torch==2.8.0`, `jupyterlab==4.6.6`, `transformers==5.25.0`, `numba-cuda[cu12]`. Et il n'est pas importable : LEAN n'est pas une bibliothèque Python, c'est un processus .NET 10 qui héberge Python. Le back sert des requêtes HTTP sur Railway depuis une seule image construite sur `requirements.txt`.

**Le chiffre décisif : 3 dépendances contre 288 paquets + un runtime .NET 10 + un JDK 17, pour backtester vingt lignes rééquilibrées une fois par trimestre.** `bt` déclare `ffn>=1.1.2`, `pyprind>=2.11`, `tqdm>=4`.

### Pourquoi pas zipline-reloaded, en un chiffre

Il note 15/20 et c'est le **seul des neuf** à porter un vrai univers point-in-time (`AssetFinder.lifetimes`, `auto_close_date`, tables `splits`/`dividends`/`mergers`). Il tombe sur un conflit mesuré, pas sur une préférence : son `pyproject.toml` exige **`pandas>=1.5.3,<3.0`**, le `requirements.txt` du back épingle **`pandas==3.0.5`**. Les deux ne cohabitent pas. L'adopter voudrait dire rétrograder pandas dans tout le back, ou monter un second service avec son propre environnement.

### Ce que `bt` apporte réellement, cité

- `bt/algos.py` l. 2958 — `CorporateActions(dividends, splits)` : **dividendes et divisions sur prix non ajustés**, donc des tailles de position et des frais historiquement justes. Aucun autre candidat sauf zipline-reloaded et LEAN ne le fait.
- `bt/core.py` l. 6894 — `set_commissions(fn(quantity, price))` : une **fonction** arbitraire, donc un barème XTB observé, pas un pourcentage. Seul `zipline-reloaded` fait aussi bien (`CommissionModel.calculate`).
- `bt/algos.py` l. 2772 — `PTE_Rebalance` : rééquilibrage sur **l'erreur de suivi prévue** contre un portefeuille cible. C'est la case « écart de suivi » de S8, et c'est la seule occurrence du lot.
- `bt/algos.py` l. 1214/1236/1258 — `RunMonthly` / `RunQuarterly` / `RunYearly` : le rééquilibrage lent de la charte.
- `ffn/core.py` l. 2430 — `drawdown_details` : début, fin et **durée** de chaque épisode, donc la durée de récupération exigée. L. 2716 — `calc_information_ratio(returns, benchmark_returns)` : l'écart de rendement contre l'indice.
- Et la maintenance : 600 fonctions de test, 788 exécutions de CI, matrice 4 OS × Python 3.11/3.12/3.13, dernier commit **le jour de la mesure**.

### Le prix à payer, écrit

`import bt` tire `ffn`, et `ffn/core.py` l. 705-717 importe **au niveau module** `matplotlib`, `matplotlib.pyplot`, `sklearn.cluster`, `sklearn.covariance`, `sklearn.manifold`. Donc **matplotlib et scikit-learn entrent dans l'image qui sert les requêtes** — c'est ce qui coûte 1/3 au lieu de 3/3 sur le poids des dépendances, et c'est la seule tache du dossier. Trois issues à instruire au lot suivant, dans cet ordre :

1. Vérifier si `requirements.txt` doit vraiment être partagé entre le service web et un service de backtest sur Railway — s'ils peuvent diverger, le coût tombe à zéro pour l'image qui sert les requêtes.
2. Sinon, mesurer ce que matplotlib + scikit-learn ajoutent réellement à l'image, en mégaoctets et en temps de démarrage, avant de décider.
3. Dernier recours seulement : reprendre les ~6 Algos utiles de `bt/algos.py` (MIT, donc autorisé) sans la dépendance `ffn`. À n'envisager que si 1 et 2 échouent : on perdrait 600 tests et la maintenance.

## Ce qu'il faudra écrire nous-mêmes, dans tous les cas

Aucun des neuf candidats ne couvre ces quatre points — pas même LEAN. Ils sont donc à écrire quel que soit le moteur retenu, ce qui est un argument de plus pour prendre le moteur le plus léger.

1. **Le journal des essais et le compte publié.** Mesure : 0 des 9 candidats journalise les essais de paramètres ou publie leur nombre avec le résultat. `vectorbt` s'en approche le plus (la grille de paramètres est une dimension du résultat) mais ne compte rien. C'est l'exigence la plus singulière de S8 et elle est entièrement à notre charge.
2. **Les fenêtres glissantes.** Mesure : 2 occurrences de `walk.forward|walkforward|grid.search|optimize` dans les 350,4k tokens de `bt`. Aucune boucle apprentissage → test. À écrire : le découpage des périodes, l'ajustement sur l'une, l'évaluation sur la suivante, et l'enregistrement de chaque passage dans le journal du point 1.
3. **Le change EUR/USD.** Mesure : 0 occurrence de « fx » et 9 de « currency », toutes génériques, dans `bt` ; 0 occurrence de `exchange_rate|fx_rate|currency_conversion` dans le code de simulation de `zipline-reloaded` lu. Seuls LEAN (`SetAccountCurrency`) et Nautilus (`fx_rollover.rs`) le portent, et tous deux sont écartés. **Atténuation** : le back sert déjà `portfolio_fx_eurusd` et `portfolio_dividends_by_country` — la donnée de change existe, c'est la conversion dans le registre du backtest qui est à écrire.
4. **L'univers point-in-time sans biais du survivant.** `bt` ne le garantit pas : `SelectHasData` et `SelectActive` ne lisent que la disponibilité des données, il n'y a pas de base d'actifs avec dates de vie. La garantie dépendra donc entièrement de **notre** matrice de prix, qui doit porter les titres radiés jusqu'à leur radiation. **Le modèle à copier est celui de zipline-reloaded** : `start_date`, `end_date`, `auto_close_date` par actif, et des tables `splits` / `dividends` / `mergers` séparées — à construire dans notre propre schéma, en lisant `src/zipline/assets/assets.py` et `src/zipline/data/adjustments.py` comme spécification, pas comme code à importer (Apache-2.0, donc l'import serait permis ; c'est le conflit pandas qui l'interdit).

Et le barème XTB : le ticket **#209** a déjà mesuré que le barème déposé contredit le compte (0 % annoncé, 1 € payé sur 14 ordres sur 19). `set_commissions(fn)` prend n'importe quelle fonction — c'est donc le compte réel, et non le barème publié, qui doit être codé dans cette fonction. À trancher dans le lot d'implémentation.

## Ce que cette décision ne prouve pas

- **Aucun code de ces dépôts n'a été exécuté ni installé**, conformément à la mission. Les comptes de tests, de dépendances et d'occurrences sont lus dans le texte ingéré par Gitingest.
- Les neuf GitDiagram : sept obtenus (`bt`, `ffn`, `Lean`, `zipline-reloaded`, `vectorbt`, `backtrader`, `nautilus_trader`), deux non demandés (`quantopian/zipline` — même architecture que son fork ; `backtesting.py` — porte C déjà fermée). Pour les sept obtenus, **la mesure HTTP n'est pas disponible** : l'outil de lecture web ne rend ni code de retour, ni octets reçus, ni `content-type`. Les diagrammes ont été recoupés avec le code ingéré.
- Je n'ai pas comparé les **performances d'exécution** : aucun chiffre de durée pour un backtest de 20 lignes sur 10 ans, chez aucun candidat.
- Je n'ai pas vérifié l'**exactitude des calculs** d'un seul candidat sur un cas chiffré connu. Les fiches établissent que les fonctions existent, pas qu'elles donnent le bon résultat.
- Le chevauchement de `ffn` avec l'existant (`portfolio_risk`, `portfolio_performance`) est déduit des **noms des outils servis** par le back, pas d'une lecture de `app/`.
- Les lectures de licence (Commons Clause, AGPL §13, LGPL) sont **littérales** : ce sont les textes des fichiers `LICENSE`, pas un avis juridique, que la mission exclut.

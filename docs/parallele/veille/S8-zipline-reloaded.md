# S8 — stefan-jansen/zipline-reloaded

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `stefan-jansen/zipline-reloaded` |
| Licence | **Apache-2.0** (confirmé dans `pyproject.toml` : `license = "Apache-2.0"`) |
| Archivé | non — mais **`fork: true`** (fork de `quantopian/zipline`) |
| Étoiles | 2 044 |
| Taille | 200 886 Ko (≈ 196 Mo) |
| Langage | Python |
| Issues ouvertes | **3** |
| Branche par défaut | `main` |
| **Dernier commit `main`** | **2026-12-01T14:01:48Z** (14 jours) |
| CI | 153 exécutions ; dernière = mise à jour `github_actions` / **success** / 2026-12-14T13:01:06Z. `cibuildwheel` sur `cp311-* cp312-* cp313-* cp314-*`, macOS (x86_64/arm64/universal2), Linux auto64, Windows |

Gitingest, deux passes ciblées : `-i "pyproject.toml" -i "README.md" -i "src/zipline/finance/commission.py" -i "src/zipline/assets/assets.py" -i "src/zipline/pipeline/*.py"` → 18 fichiers, 53,2k tokens ; puis `-i "src/zipline/data/adjustments.py" -i "src/zipline/finance/metrics/metric.py" -i "src/zipline/utils/run_algo.py" -i "src/zipline/data/bundles/*.py" -i "src/zipline/currency.py"` → 8 fichiers, 23,1k tokens.

## Ce qu'il fait vraiment

La reprise vivante de Zipline, le moteur de Quantopian. C'est **le seul candidat des neuf qui porte une vraie base d'actifs avec cycle de vie**, donc le seul qui traite le biais du survivant par construction et non par la bonne tenue de nos données.

Mesures précises :

- **Univers point-in-time** : `AssetFinder.lifetimes(dates, include_start_date, country_codes)`, `src/zipline/assets/assets.py` l. 1952 — rend un tableau booléen « True iff `asset` existed on `date` ». Les actifs portent `start_date`, `end_date` et **`auto_close_date`** (l. 624-629), cette dernière étant le mécanisme de radiation : la position est soldée automatiquement.
- **Dividendes et divisions** : `src/zipline/data/adjustments.py` — base SQLite dont `SQLITE_ADJUSTMENT_TABLENAMES = frozenset(["splits", "dividends", "mergers"])` (l. 129), plus les tables `dividend_payouts` et `stock_dividend_payouts` (l. 203, 209) avec `pay_date` distinct de `effective_date`. Les fusions sont traitées aussi.
- **Frais sur mesure** : `src/zipline/finance/commission.py` — `CommissionModel.calculate(order, transaction)` (l. 2168 de l'ingest) est la méthode à redéfinir ; les modèles fournis sont `PerShare`, `PerContract`, `PerTrade`, `PerDollar`, `NoCommission`. Un barème XTB s'écrit en sous-classant, avec accès à l'ordre **et** à la transaction.
- **Pipeline** : moteur de calcul de facteurs/filtres/classifieurs sur l'univers entier à chaque date (`src/zipline/pipeline/engine.py`, `graph.py`, `term.py`) — c'est l'outil de sélection d'univers.

## Schéma (GitDiagram, `https://gitdiagram.com/stefan-jansen/zipline-reloaded`)

Obtenu. Quatre couches : CLI / définition d'algorithme → *Core Processing* (Pipeline Engine `src/zipline/pipeline/`, Trading Algorithm `src/zipline/algorithm.py`, Data Portal `src/zipline/data/`) → *Data Management* (Asset Database `src/zipline/assets/`, Market Data Bundles `src/zipline/data/bundles/`, Trading Calendar) → sorties (`src/zipline/finance/metrics/`). Sous-graphes : `Data Loaders → Factors → Filters → Classifiers → Pipeline Engine` et `Order Management → Position Tracking → Risk Management → Performance Metrics`.
Recoupé : conforme au code lu. La page note elle-même « Data Sources (NASDAQ/Quandl, CSV, custom) », ce que confirme `src/zipline/data/bundles/`.
*Mesure HTTP non disponible.*

## Les trois portes

- **Porte A — Accès : OUVERTE, avec une réserve mesurée.** Le seul paquet de données distant fourni d'origine est **Quandl WIKI** : `src/zipline/data/bundles/quandl.py` l. 24 `QUANDL_DATA_URL = "https://www.quandl.com/api/v3/datatables/WIKI/PRICES.csv?"`, l. 181 `api_key = environ.get("QUANDL_API_KEY")`, et l. 184 « Please set your QUANDL_API_KEY environment variable and retry ». Ce jeu est de toute façon abandonné depuis 2018. **Mais** `src/zipline/data/bundles/csvdir.py` (`csvdir_equities(tframes, csvdir)`) permet d'ingérer nos propres CSV sans aucune clé ni réseau. La porte reste ouverte par ce chemin-là, et par lui seul.
- **Porte B — Utilité : OUVERTE.** C'est le candidat le plus proche de la case « point-in-time sans biais du survivant ».
- **Porte C — Licence : OUVERTE.** Apache-2.0.

## Note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **4**/5 | Univers point-in-time : **oui, mesuré** (`AssetFinder.lifetimes`, `auto_close_date`). Dividendes et divisions : **oui, mesuré** (tables `splits`/`dividends`/`mergers`/`dividend_payouts`). Frais sur mesure : **oui** (`CommissionModel.calculate`). Rééquilibrage lent : oui (`schedule_function`). Mesures : oui (`src/zipline/finance/metrics/`, dépendance `empyrical-reloaded`). **Non** : change EUR/USD, fenêtres glissantes, journal des essais. |
| Licence | **3**/3 | Apache-2.0. |
| Poids des dépendances | **0**/3 | **Conflit dur mesuré** : `pyproject.toml` exige `pandas>=1.5.3,<3.0` ; `requirements.txt` du back épingle **`pandas==3.0.5`**. Les deux ne cohabitent pas dans une image. Au-delà du conflit, **26 dépendances dures** dont trois extensions natives lourdes (`bcolz-zipline>=1.2.6`, `h5py>=2.7.1`, `tables>=3.4.3` → HDF5), plus `numexpr`, `bottleneck`, `networkx`, `statsmodels`, `patsy`, `alembic`, `sqlalchemy>=2`, `intervaltree`, `lru-dict`, `multipledispatch`, `iso3166`, `iso4217`, `six`, `empyrical-reloaded`, `exchange-calendars`. Pas de matplotlib ni de plotly dans le noyau (matplotlib est dans l'extra `test` seulement) — d'où un zéro qui vient du **conflit pandas**, pas d'une pile de tracé. |
| Maintenance | **2**/2 | Commit `main` 2026-12-01T14:01:48Z ; 3 issues ouvertes. |
| Tests et CI | **2**/2 | 153 exécutions, dernière success 2026-12-14 ; `cibuildwheel` sur 4 versions de Python × 3 OS ; `addopts` avec `--strict-markers`, `--maxfail=50`. |
| Provenance | **2**/2 | Fork officiel et assumé de `quantopian/zipline` (auteurs déclarés « Quantopian Inc », mainteneur Stefan Jansen, auteur de *Machine Learning for Algorithmic Trading*). Le statut de fork est ici un gage de filiation, pas un défaut. |
| Doublon avec l'existant | **2**/2 | Aucun moteur de backtest dans le back. Chevauchement partiel sur `exchange_calendars` (déjà en `4.13.3`), `statsmodels`, `patsy`, `sqlalchemy`, `toolz` — qui sont déjà là, donc ne pèsent pas en plus. |
| Coût réseau | **0**/1 | Le paquet de données distant d'origine demande `QUANDL_API_KEY` sur un jeu abandonné ; la voie praticable (`csvdir`) impose de fabriquer nous-mêmes l'arborescence CSV **et** de peupler la base SQLite d'ajustements avec `SQLiteAdjustmentWriter`. C'est du travail d'ingestion avant le premier chiffre. |
| **Total** | **15**/20 | |

## Décision

**Retenu au barème (15 ≥ 14, utilité 4) — écarté à l'arbitrage de S8** pour une raison chiffrable en une ligne : `pandas>=1.5.3,<3.0` contre `pandas==3.0.5` déjà épinglé dans `requirements.txt`. L'adopter voudrait dire soit rétrograder pandas dans tout le back, soit monter un second service avec son propre environnement — pour un backtest trimestriel sur vingt lignes.

**Mais c'est le modèle à copier.** Sa base d'actifs avec `start_date` / `end_date` / `auto_close_date` et ses tables `splits` / `dividends` / `mergers` sont la bonne manière de traiter le biais du survivant, et c'est précisément ce que nous devrons écrire nous-mêmes. Le schéma de données est à reprendre tel quel.

## Ce que la fiche ne prouve pas

- Non installé, non exécuté. Le conflit pandas est lu dans les deux `pyproject.toml`/`requirements.txt`, pas constaté par un `pip install`.
- Le change : je conclus « non » sur une mesure négative — 0 occurrence de `exchange_rate|fx_rate|currency_conversion` dans les 23,1k tokens de `data/adjustments.py`, `finance/metrics/metric.py`, `utils/run_algo.py`, `data/bundles/*.py`, `currency.py`, et 1 seule dans les 53,2k tokens de `assets.py` + `pipeline/`. `src/zipline/currency.py` n'est qu'une classe `Currency` ISO-4217 (code + nom), sans taux. Je n'ai pas lu `src/zipline/finance/ledger.py`.
- Je n'ai pas mesuré l'effort réel d'écriture d'un paquet de données depuis nos sources, ni vérifié que `bcolz-zipline` et `tables` ont des roues pour Python 3.13 sur l'architecture de Railway.
- `empyrical-reloaded` n'a pas été mesuré séparément (licence, dernier commit) : c'est une dépendance transitive non examinée.

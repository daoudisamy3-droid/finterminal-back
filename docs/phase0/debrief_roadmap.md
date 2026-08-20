# Debrief, audit des libs, screening du catalogue et roadmap — FinTerminal

Rapport de lecture seule. Aucun code écrit, aucune dépendance installée ou
retirée, aucun merge. Toutes les mesures datent du **2026-08-20**, contre
`main` des deux dépôts et contre la production Railway.

Convention de lecture : chaque affirmation est soit une **mesure** (commande et
résultat cités), soit un **avis** explicitement étiqueté comme tel.

---

## Partie 1 — État des lieux

### 1.1 Les 7 PRs, sur `main` des deux dépôts

| PR | Dépôt | Commit | Merge | Objet |
|---|---|---|---|---|
| #29 | back | `c6b59a1` | `7c9cffa` | pin Python 3.13 (`.python-version`) |
| #30 | back | `318e97e` | `95b6650` | `GET /portfolio/risk` — covariance + GARCH(1,1) |
| #34 | front | `3486d9e` | `6bac035` | section Risque du Portfolio |
| #31 | back | `4be72bc` | `391c17e` | `GET /ticker/{symbol}/volatility` |
| #35 | front | `62d20fa` | `07289aa` | carte Volatilité dans Prix & Graphique |
| #32 | back | `376aea3` | `bfabc78` | fraîcheur `/summary` + diagonale corrélation |
| #33 | back | `685756e` | `b593ed4` | fallback quote frais + 404/503 discriminés |

Les 7 sont bien sur `main`. `b593ed4` est HEAD du back, `07289aa` HEAD du front.

**Écart de contenu sur #29.** Le message de commit annonce « pin Python 3.13
for the Railpack build », et le contexte de mission parle de « .python-version,
Railpack ». Le diff réel ne contient qu'un seul fichier :

```
 .python-version | 1 +
 1 file changed, 1 insertion(+)
```

Il n'y a **aucun fichier Railpack dans le dépôt** — `ls -a` de la racine ne
rend ni `railpack.json`, ni `railway.json`, ni `railway.toml`, ni
`nixpacks.toml`. Le pin repose entièrement sur la lecture de `.python-version`
par le builder, qui est un comportement du builder et non une configuration du
dépôt. Ce n'est pas un défaut — c'est exactement ce que le commit explique —
mais la formule « .python-version, Railpack » suggère deux artefacts là où il
n'y en a qu'un.

### 1.2 Suite de tests offline

```
python -m pytest -m "not network" -q
596 passed, 1 skipped, 7 deselected, 5 warnings in 103.61s (0:01:43)   EXIT=0
```

Base verte. Les 5 warnings sont connus et inoffensifs : 4 × `PytestUnknownMark`
sur `network` (pas de `pytest.ini`, documenté) et 1 `PendingDeprecationWarning`
de starlette sur `import multipart`.

### 1.3 Production — endpoints clés

Base : `https://finterminal-back-production.up.railway.app/api/v1`

| Endpoint | HTTP | Temps | Vérification |
|---|---|---|---|
| `/portfolio/risk` | **200** | 0,190 s | `shape_version: v2`, 4 positions, `degraded_reason: null` |
| `/ticker/EOG/volatility` | **200** | 0,072 s | `shape_version: v1`, `convergence_flag: 0` |
| `/portfolio/summary` | **200** | 1,915 s | `shape_version: v2`, bloc `pricing` présent |
| `/ticker/ZZZZ/profile` | **404** | 1,006 s | `{"detail":"Ticker ZZZZ introuvable"}` — 404 nu, conforme |
| `/health` | 200 | 0,115 s | 6 sources configurées, Redis et Postgres connectés |

**Les correctifs #32 et #33 sont vérifiés en prod, pas seulement mergés :**

- **Diagonale de corrélation (#32)** — la matrice servie est
  `[[1.0, 0.2237, 0.3195, 0.2414], [0.2237, 1.0, …], …]`. Les quatre termes
  diagonaux valent exactement `1.0`.
- **Fraîcheur `/summary` (#32)** — le bloc `pricing` porte `mode: "live"`,
  `source: "yfinance"`, `cache_ttl_seconds: 60`,
  `priced_at_field: "price_priced_at"`, et chaque ligne porte son
  `price_priced_at` (RIO : `2026-08-19T20:00:02Z`). Plus de prix non daté.
- **Fallback quote (#33)** — `/ticker/EOG/quote` et `/ticker/RIO/quote`
  répondent `source: "yfinance"` avec `priced_at`, `market_state: "PRE"` et
  `price_source: "regularMarketPrice"`. `/ticker/AAPL/quote` répond
  `source: "fmp"`. La bascule FMP → yfinance sur EOG/RIO est bien le **régime
  normal** décrit, et elle est lisible dans le payload.

**Cohérence croisée des deux moteurs GARCH** — `/ticker/EOG/volatility` sert
`annualized_pct: 35.93063189575323` ; le bloc `garch.EOG` de `/portfolio/risk`
sert `35.93063189575323`. Chiffre identique au dernier bit : les deux endpoints
partagent bien `fit_garch`, ce n'est pas de la logique dupliquée.

Volatilités annualisées servies : RIO 31,04 %, EOG 35,93 %, VOXR 55,34 %,
AIXA 67,73 % (USD-converti — conforme aux 67,73 % documentés). Portefeuille :
**24,01 %** sur 1 233 séances d'intersection, en dessous de la moyenne pondérée
des lignes, ce qui est le comportement attendu d'une covariance à corrélations
faibles (plus forte paire RIO/EOG à 0,32, plus faible AIXA/EOG à 0,004).

### 1.4 Écarts constatés

Huit écarts. Aucun n'est bloquant pour la production actuelle ; trois touchent
un invariant écrit dans `CLAUDE.md`.

---

**É1 — `pyxirr` est annoncé « intégré ». Il n'existe nulle part.**

Mesure : `grep -rn "pyxirr"` sur `*.py`, `*.txt`, `*.md` du back → **zéro
occurrence**. Absent de `requirements.txt`. Absent du venv (83 paquets
installés, énumérés un par un). Aucun TRI/XIRR n'est calculé nulle part.

Conséquence : la ligne « pyxirr [intégré] » de la catégorie 12 est fausse, et
l'audit de cette lib (partie 2) n'a rien à auditer. Si le TRI pondéré par les
flux est un besoin réel — il l'est, c'est **la** mesure de performance juste
quand on verse 150-250 €/mois — alors ce n'est pas une lib à auditer mais un
**chantier à ouvrir**.

---

**É2 — 5 144 lignes de doctrine ne sont pas versionnées.**

| Dépôt | `.md` suivis par git | `.md` non suivis |
|---|---|---|
| back | `README.md` **seul** | `CLAUDE.md` (515 l), `etape0_fx.md` (149), `phase0_10k_text.md` (452), `phase0_bulk_screener.md` (299), `phase0_finra_short.md` (785), `phase0_risque_v2.md` (457), `phase0_usaspending.md` (503), `rapport_finra_short.md` (408) — **3 568 lignes** |
| front | `CLAUDE.md`, `README.md` | `phase0_front_risque.md` (231), `phase0_front_screener.md` (241), `phase0_front_short.md` (435), `phase0_front_volatility.md` (172), `rapport_front_short.md` (279), `rapport_merge_screener.md` (218) — **1 576 lignes** |

`git ls-files '*.md'` du back rend exactement une ligne : `README.md`.

Le `CLAUDE.md` du back est le document qui porte les arbitrages **mesurés** —
les 676 collisions inter-tags XBRL, le ×1000 de Black Diamond, le plancher à 1
de `daysToCoverQuantity`, les 32,4 bp de l'écart de fixing, le « pourquoi 6 »
du limiteur SEC. Rien de cela n'est reconstituable depuis le code : le code
porte la décision, pas la mesure qui l'a produite. Ces 3 568 lignes n'existent
que sur un disque, sans sauvegarde et sans historique.

C'est, à mon avis, la dette la plus coûteuse des deux dépôts — développée en
partie 5.

---

**É3 — L'invariant d'enveloppe est rompu sur deux familles, et le front le
compense en reniflant la source.**

`CLAUDE.md` : « Le format de `data` est celui de FMP **quelle que soit la
source** qui répond […] Ajouter une source à une famille déjà normalisée =
écrire son normalizer, sinon le front casse. »

`app/services/normalize.py` expose **cinq** normalizers :
`finnhub_news_to_fmp`, `yfinance_quote_to_fmp`, `twelvedata_quote_to_fmp`,
`twelvedata_market_entry`, `finnhub_earnings_to_fmp`. Il n'y en a **aucun**
pour `analyst_estimates` ni pour `price_target`, alors que ces deux familles
ont un fallback yfinance câblé (`app/routes/ticker.py:422`, et la route
`/price-target`).

Mesuré en prod, même endpoint, deux tickers :

| | `/ticker/AAPL/analyst-estimates` | `/ticker/EOG/analyst-estimates` |
|---|---|---|
| source | `fmp` | `yfinance` |
| forme | 10 lignes prévisionnelles `{date, revenueLow/Avg/High, epsAvg, ebitdaAvg, …}` | 4 lignes de sondage `{period: "0m", strongBuy, buy, hold, sell, strongSell}` |
| sémantique | **prévisions de chiffres** | **compte de recommandations** |

Ce ne sont pas deux formats de la même donnée. Ce sont **deux données
différentes** servies sous le même nom de famille.

Même rupture sur `/price-target` : FMP rend une **liste**
`[{targetHigh, targetLow, targetConsensus, targetMedian}]`, yfinance rend un
**dict** `{targetMeanPrice, targetHighPrice, targetLowPrice,
numberOfAnalystOpinions}`. Type différent, noms de champs différents.

Le front ne casse pas — parce qu'il a été écrit pour renifler la source :

- `src/hooks/useTickerPriceTarget.js` : `if (Array.isArray(d))` → schéma FMP,
  sinon `typeof d === 'object'` → schéma yfinance ;
- `src/utils/tickerData.js:655` :
  `const isYFRecommendations = first.strongBuy !== undefined || first.period !== undefined;`

C'est exactement la dette que le normalizer existe pour éviter : la
connaissance du format de chaque source a fui du back vers le front. Le coût
n'est pas visible aujourd'hui ; il le devient à la troisième source.

---

**É4 — Deux sources de change pour le même portefeuille, 1,01 % d'écart.**

| Endpoint | Service | Source EUR/USD | Valeur servie |
|---|---|---|---|
| `/portfolio/risk` | `app/services/ecb.py` | ECB `EXR.D.USD.EUR.SP00.A` | **1,157600** (fixing du 2026-08-18) |
| `/portfolio/summary` | `app/services/fx.py` | yfinance `EURUSD=X` | **1,169317** (spot, TTL 1 h) |

Écart mesuré : **1,01 %**. Le taux de `/risk` est déduit de la ligne AIXA
(`close_usd / close_native` = 44,54444747 / 38,47999954) ; celui de `/summary`
est le champ `fx_rate_eurusd`.

`CLAUDE.md` documente longuement la divergence de **prix** entre `/summary`
(live) et `/risk` (clôture `as_of`) — assumée, écrite dans les deux payloads.
Il ne documente **pas** la divergence de **source de change**.

L'asymétrie doctrinale est réelle : la section Risque impose « taux de
référence ECB […] aucune interpolation, aucun report de la veille », et
`etape0_fx.md` justifie l'écart de fixing de 32,4 bp par le fait que le taux
ECB est **figé une fois publié**, « là où le spot yfinance bouge d'une requête
à l'autre ». Or `/summary` — qui sert le total EUR, c'est-à-dire le chiffre
regardé en premier — repose précisément sur ce spot mouvant. Le
`fx_effect_eur` de −0,039 € des totaux en dépend directement.

Ce n'est pas un bug : les deux chiffres sont défendables. C'est une
**incohérence de doctrine** entre deux endpoints du même module, et elle n'est
dite nulle part.

---

**É5 — Le quote FMP n'est pas daté, alors que FMP fournit la date.**

Mesuré sur `/ticker/AAPL/quote` (source `fmp`), clés servies :

```
['change','changePercentage','dayHigh','dayLow','exchange','marketCap','name',
 'open','previousClose','price','priceAvg200','priceAvg50','symbol',
 'timestamp','volume','yearHigh','yearLow']
```

`priced_at`, `market_state`, `price_source` : **absents**. Ils ne sont ajoutés
que par `yfinance_quote_to_fmp` (`normalize.py:88-90`) ; la branche FMP
(`app/routes/ticker.py:227-228`) passe le payload brut sans enrichissement, et
`twelvedata_quote_to_fmp` ne les pose pas non plus.

Mais FMP porte `timestamp: 1787169601`, soit **`2026-08-19T20:00:01Z`** — à
deux secondes près le même instant que le `priced_at` yfinance d'EOG
(`2026-08-19T20:00:03Z`). L'information existe, elle n'est pas mappée.

Conséquence : sur un ticker servi par FMP, le front reçoit un prix qu'il ne
peut pas dater — exactement le défaut corrigé côté yfinance par #32 et #33. Le
correctif est resté à mi-chemin : deux sources de quote sur trois servent
encore un prix nu.

---

**É6 — Code mort côté front, avec un piège dedans.**

`src/utils/tickerData.js:125-146`, `extractAnalystEstimates` :

```js
priceTargetAvg: pick(recent, 'estimatedRevenueAvg'),
```

Un **chiffre d'affaires** mappé sur un **objectif de cours**. Sur AAPL cela
afficherait 664 milliards de dollars comme cible.

La fonction est exportée et **importée nulle part** (`extractAnalystEstimatesV2`
l'a remplacée ; `grep` sur `src/` ne rend que sa définition). De plus,
`estimatedRevenueAvg` est un nom d'ère `/api/v3` — FMP `/stable/` rend
`revenueAvg` — donc `pick` rendrait `undefined` aujourd'hui. Double protection
accidentelle : la fonction n'est pas appelée, et son champ n'existe plus.

Inoffensif en l'état, mais c'est une mine amorcée : il suffit qu'un import soit
rétabli pour afficher un chiffre d'affaires à la place d'un objectif de cours.

---

**É7 — `pandas` non pinné résout en 3.0.5, qui charge pyarrow à chaque boot.**

`requirements.txt` : `pandas>=2.0`. Résolu localement : **pandas 3.0.5**.

```
import pandas  ->  'pyarrow' in sys.modules  ==  True
```

pandas 3.0 adosse ses chaînes à Arrow par défaut et importe pyarrow dès qu'il
est présent. Mesuré : **pyarrow pèse 88 Mo** sur disque et est chargé à
**chaque démarrage**, y compris pour servir un `/health`.

Deux problèmes distincts :

1. `>=2.0` autorise le passage d'une majeure sans commit. pandas 3.0 est une
   majeure récente et cassante ; le dépôt manipule des DataFrames dans
   `portfolio_import`, `refresh_universe`, `yfinance_service`
   (`_df_to_records`, `_df_to_dict`, `_series_to_dict`) et `xbrl_facts`. Rien
   ne garantit que la version résolue en prod soit celle testée ici.
2. Ce que #29 protège explicitement — « any package with compiled wheels
   (cp313) would follow it silently » — s'applique littéralement à
   pandas / numpy / pyarrow / scipy. Le pin de Python ferme une porte ;
   celle-ci reste ouverte, et elle est plus large.

---

**É8 — `numpy` est importé directement et n'est pas déclaré.**

`app/services/risk.py:42` : `import numpy as np`. `requirements.txt` ne
mentionne pas numpy ; il arrive comme transitif de pandas, yfinance et arch.
Version résolue : **2.5.2**.

La convention du dépôt est pourtant explicite et déjà appliquée au bloc arch :
« ce ne sont pas des dépendances que nous choisissons, mais elles sont dans
l'image, donc elles sont épinglées ici aux versions réellement résolues ».
numpy est le cas **inverse et plus fort** : c'est une dépendance que nous
choisissons — tout le calcul de covariance en dépend — et elle n'est pas
déclarée du tout.

---

## Partie 2 — Audit des libs intégrées

### 2.0 Méthode et mesures de référence

- **Usage** : `grep` des imports sur `app/`, `scripts/`, `tests/`, puis
  remontée jusqu'aux endpoints servis.
- **Poids** : taille sur disque des paquets du venv local, mesurée
  répertoire par répertoire.
- **Boot** : chronométrage d'`import app.main` et des imports paresseux.

```
site-packages : 511 Mo, 83 paquets
scipy 115 Mo | pyarrow 88 | pandas 67 | statsmodels 51 | numpy 34 (+21 numpy.libs)
edgar 23 | scipy.libs 20 | sqlalchemy 19 | lxml 10 | curl_cffi.libs 9 | arch 5 | openpyxl 3
```

```
import app.main   13 287 ms à froid   |  2 187 - 2 637 ms à chaud
import arch       21 594 ms à froid   |  1 370 - 1 402 ms à chaud
import edgar       4 563 ms à froid   |  1 000 - 1 142 ms à chaud
modules chargés au boot : pyarrow, numpy, pandas, yfinance, lxml
                  (PAS arch, PAS edgar, PAS scipy, PAS statsmodels)
```

Ces chiffres sont **locaux, Windows, disque local avec antivirus**. Les valeurs
absolues ne transposent pas à Railway ; les **rapports** entre elles, si. Le
point qui compte est vérifié : `arch`, `edgar`, `scipy` et `statsmodels`
n'apparaissent pas dans `sys.modules` après `import app.main` — les imports
paresseux tiennent leur promesse. Le 1,4 s mesuré à chaud pour `arch` recoupe
les ~2,1 s documentés dans `CLAUDE.md`.

### 2.1 Back — verdict par ligne de `requirements.txt`

| Ligne | Utilisée ? | Coût | Verdict |
|---|---|---|---|
| `fastapi==0.115.0` | Oui — tout le routage | ~4 Mo avec starlette | **GARDER** |
| `uvicorn[standard]==0.32.0` | Oui — `Procfile` | + `httptools`, `watchfiles`, `websockets` | **GARDER** |
| `httpx>=0.28.1,<0.29` | Oui — 9 services + tests | faible | **GARDER** |
| `yfinance>=0.2.50,<0.3` | Oui — prix, FX, quotes, historiques | tire `peewee`, `protobuf`, `multitasking` | **GARDER** |
| `redis==5.1.1` | Oui — `app/cache.py` | 3 Mo | **GARDER** |
| `python-dotenv==1.0.1` | Oui — `app/config.py:13` | négligeable | **GARDER** |
| `pydantic==2.9.2` | Oui — modèles de réponse, screener | 4 Mo + `pydantic_core` 6 Mo | **GARDER** |
| `curl_cffi==0.7.4` | Oui — session `impersonate` de yfinance et fx | 9 Mo (`curl_cffi.libs`) | **GARDER** |
| `lxml>=5.0.0` | **Aucun import direct** ; exigé par edgartools (`lxml>=4.4`) | 10 Mo | **DOUTE** |
| `sqlalchemy>=2.0` | Oui — 4 tables, screener, portfolio | 19 Mo | **GARDER** |
| `alembic>=1.13` | **Aucun import, aucune migration** | ~2 Mo + `Mako` | **DOUTE** |
| `asyncpg>=0.29` | Oui — driver async Postgres | 3 Mo | **GARDER** |
| `openpyxl>=3.1` | Oui — indirect, via `pd.read_excel` (`portfolio_import.py:107`) | 3 Mo | **GARDER** |
| `pandas>=2.0` | Oui — import, ingestion, XBRL, yfinance | 67 Mo + pyarrow 88 Mo au boot | **DOUTE** |
| `python-multipart>=0.0.9` | Oui — indirect, `UploadFile` (`portfolio.py:204`) | négligeable | **GARDER** |
| `pytest>=8.0` | Oui — mais **uniquement en test** | ~4 Mo dans l'image de prod | **DOUTE** |
| `edgartools~=5.36` | Oui — 3 endpoints + `refresh_13f` | 23 Mo + **pyarrow 88** + rich/rapidfuzz/textdistance/rank-bm25 | **GARDER** |
| `arch==8.0.0` | Oui — 2 endpoints | 5 Mo, mais voir ci-dessous | **GARDER** |
| `scipy==1.18.0` | Non direct — transitif d'arch, pinné à dessein | **115 Mo + 20 Mo** | **GARDER** |
| `statsmodels==0.14.6` | Non direct — transitif d'arch | **51 Mo** | **GARDER** |
| `patsy==1.0.2` | Non direct — transitif de statsmodels | ~1 Mo | **GARDER** |
| *(absent)* `numpy` | **Oui — import direct** `risk.py:42` | 55 Mo | **À DÉCLARER** |
| *(absent)* `pyxirr` | **Non — n'existe pas** | — | **sans objet (cf. É1)** |

#### Ce que les DOUTE demandent de corriger

**`lxml`** — aucun `import lxml` dans `app/`, `scripts/` ou `tests/`. Il est
présent parce qu'edgartools l'exige (`lxml>=4.4`) et il est bien chargé au boot
(via yfinance/BeautifulSoup). Le pin `>=5.0.0` est donc soit un garde-fou
délibéré contre une résolution en lxml 4.x, soit un vestige. À corriger :
**une ligne de commentaire disant laquelle des deux**, sur le modèle du bloc
arch qui explique déjà ce cas de figure. Sans elle, une session future le
retirera comme « inutilisé » et fera silencieusement redescendre la version.

**`alembic`** — zéro import, zéro dossier de migration, et `CLAUDE.md` acte que
« `init_db` fait `create_all` » et qu'« un changement de schéma sur une table
contenant des données doit être migré à la main ». La lib est du poids mort
**aujourd'hui**, mais le besoin qu'elle couvre est réel et non couvert :
`transactions` est la source de vérité du portefeuille et ne peut pas être
recréée (les trois autres tables — `universe`, `thirteenf_breadth`,
`financial_metrics` — sont reconstruites par les scripts `refresh_*`).
À corriger : **trancher**. Soit brancher Alembic sur `transactions` seule, soit
retirer la ligne et écrire dans `CLAUDE.md` que la migration manuelle est le
choix assumé. L'état actuel — la lib présente mais inerte — donne l'illusion
d'un filet qui n'existe pas.

**`pandas>=2.0`** — cf. É7. À corriger : pinner à la version réellement
résolue et testée (`pandas==3.0.5`), comme le bloc arch le fait déjà pour
scipy/statsmodels/patsy. Le même raisonnement s'applique à `numpy` (É8), qui
doit être **ajouté** et pinné.

**`pytest>=8.0`** — expédié dans l'image de production. À corriger : le
déplacer dans un `requirements-dev.txt`. Gain réel : ~4 Mo sur 511, donc
marginal. La vraie raison est doctrinale — les outils de test n'ont pas à être
installables depuis le conteneur qui sert les requêtes. Priorité basse, à faire
en même temps que les pins.

#### Ce que coûte vraiment le bloc GARCH — chiffré, et pourquoi il reste

`arch` pèse 5 Mo. Sa fermeture transitive pèse :

```
scipy 115 + scipy.libs 20 + statsmodels 51 + patsy ~1 + arch 5  =  ~192 Mo
soit 38 % des 511 Mo de site-packages, pour 2 endpoints
```

Chiffre honnête, à connaître. **Verdict inchangé : GARDER**, pour trois
raisons mesurées :

1. Le coût de **boot** est nul, et c'est le seul coût qui se paie à chaque
   requête. Vérifié : `scipy` et `statsmodels` sont absents de `sys.modules`
   après `import app.main`. L'import paresseux dans `fit_garch` fonctionne.
2. Les 192 Mo sont un coût de **build**, une fois par déploiement, sur une
   plateforme où l'image n'est pas facturée à la taille.
3. Il n'y a pas de remplaçant crédible. Réécrire un GARCH(1,1) à la main, ce
   serait réécrire l'optimiseur — et `CLAUDE.md` documente précisément que
   l'optimiseur ment (`convergence_flag == 0` avec `β = 1,0`). Les gardes
   post-fit ne remplacent pas l'optimiseur, elles le surveillent.

Le seul angle de réduction serait `scipy` : arch l'importe pour l'optimisation
et les lois. Il n'est pas retirable sans retirer arch. Non actionnable.

#### edgartools — périmètre exact, pour que la question ne se repose pas

Les trois seuls points d'entrée edgartools du back, tous en import local :

| Fonction | Ligne | Endpoint servi |
|---|---|---|
| `_fetch_smart_money_sync` | `edgar.py:568` | `/ticker/{s}/insiders` |
| `_fetch_ownership_sync` | `edgar.py:717` | `/ticker/{s}/ownership-filings` |
| `_fetch_governance_sync` | `edgar.py:908` | `/ticker/{s}/governance` |

Plus `cusip_ticker_mapping` dans `scripts/refresh_13f.py:206`.

Les autres familles EDGAR — `filings`, `fundamentals/long`, `company_facts`,
`submissions` — passent par httpx direct et **ne dépendent pas** d'edgartools.
Un retrait coûterait donc la réécriture de trois parsers, dont le parse d'un
proxy DEF 14A. Hors de question, et sans bénéfice.

**Point de vigilance : dérive de version.** `requirements.txt` demande
`edgartools~=5.36`, ce qui autorise tout `>=5.36, <6.0`. Version réellement
installée : **5.49.0**, soit treize mineures d'écart. Or `CLAUDE.md` documente
des comportements précis et non contractuels d'edgartools — `.obj()` qui rend
un `httpx.HTTPStatusError` nu, un `TIMEOUT` défini mais jamais utilisé, un
nombre de tentatives figé dans des décorateurs évalués à l'import, les zéros
du legacy rendus à la place de `None`. Ce sont des détails d'implémentation,
pas une API publique : ils peuvent changer sur une mineure sans préavis, et
les tests qui les verrouillent portent `pytestmark = pytest.mark.network`,
donc ils sont **déselectionnés** dans le run par défaut. Rien ne préviendrait
d'une régression.

Avis : ce n'est pas un VIRER, c'est un **pin à resserrer** en même temps que
pandas et numpy.

#### FinanceDatabase — ce n'est pas une lib, et c'est le bon choix

`scripts/refresh_universe.py:5` : « Le package pip `financedatabase` n'est PAS
une dépendance : on lit les CSV bruts. » Vérifié : absent du venv, absent de
`requirements.txt`, aucun import.

Le script lit les CSV du dépôt GitHub (licence MIT) via l'API contents, et date
le snapshot par le SHA du dernier commit. Mesuré en prod :
`snapshot_date: "2026-08-16"`, `snapshot_date_source: "github_commit"`,
**7 266 émetteurs** dans le périmètre du screener.

**Verdict : GARDER l'approche telle quelle.** Une dépendance pip aurait
figé l'univers à la date de publication du paquet ; lire les CSV donne la
fraîcheur du dépôt amont et une date auditable. C'est plus robuste que la lib.

### 2.2 Front — verdict par ligne de `package.json`

Bundle de production mesuré : `dist/assets/index-Ctf8HfxC.js` = **1 132 050
octets** (1,13 Mo), `index-Ckq7gHdZ.css` = 68 547 octets. Un seul chunk JS.

| Dépendance | Utilisée ? | Coût | Verdict |
|---|---|---|---|
| `react` / `react-dom` ^18.3.1 | Oui | socle | **GARDER** |
| `react-router-dom` ^6.27.0 | Oui — 19 fichiers | modéré | **GARDER** |
| `@tanstack/react-query` ^5.59.0 | Oui — **37 fichiers**, le plus utilisé | modéré | **GARDER** |
| `axios` ^1.7.7 | Oui — 1 fichier (`src/lib/api.js`) | ~15 ko gz | **GARDER** |
| `lucide-react` ^0.460.0 | Oui — 28 fichiers | tree-shakable | **GARDER** |
| `lightweight-charts` ^4.2.0 | Oui — 2 fichiers (`PriceChart`, `PricesChart`) | ~45 ko gz | **GARDER** |
| `recharts` ^2.13.0 | Oui — 6 fichiers (fundamentals, governance, short interest) | ~100 ko gz, tire D3 | **DOUTE** |
| `date-fns` ^4.1.0 | Oui — **1 fichier, 4 fonctions** (`src/utils/date.js`) | tree-shakable | **DOUTE** |
| `@fontsource/inter` ^5.1.0 | Oui — CSS, pas d'import JS | woff/woff2 par sous-ensemble | **GARDER** |
| `@fontsource/jetbrains-mono` ^5.1.0 | Oui — CSS | idem | **GARDER** |
| `vite`, `@vitejs/plugin-react`, `tailwindcss`, `postcss`, `autoprefixer` | Oui — build | dev only | **GARDER** |

#### Ce que les DOUTE demandent de corriger

**`recharts` + `lightweight-charts` = deux moteurs de graphiques dans un même
bundle.** Ce n'est pas de la redondance gratuite : `lightweight-charts` est un
moteur de série temporelle financière (crosshair, échelle de prix, style de
ligne) que `recharts` ne remplace pas, et `recharts` fait des barres empilées
et des combos que `lightweight-charts` ne fait pas. La répartition observée est
cohérente : `lightweight-charts` sur les deux graphiques de **prix**,
`recharts` sur les six graphiques de **données** (cash-flow, dette/capitaux,
historique long, marges, pay-vs-performance, short interest).

À corriger, donc, ce n'est pas la duplication mais son **coût de chargement** :
le bundle est un chunk unique de 1,13 Mo, donc les deux moteurs sont
téléchargés par toute page — y compris `/portfolio`, qui n'affiche ni l'un ni
l'autre. Le chantier utile n'est pas « retirer une lib » mais
**`build.rollupOptions.output.manualChunks`** dans `vite.config.js`, plus un
`React.lazy` sur les onglets ticker. Gain estimé : de l'ordre de 40 % du JS
initial. Chantier front d'une demi-journée, sans changement fonctionnel.

**`date-fns`** — quatre fonctions dans un seul fichier
(`fnsFormat`, `formatDistanceToNow`, `formatDistanceToNowStrict`, `parseISO`)
plus la locale `fr`. Vite tree-shake correctement, donc le coût réel est faible.
Mais `formatDistanceToNow` et `formatDistanceToNowStrict` sont deux variantes
de la même chose, appelées par deux helpers différents
(`formatDateRelative` et `formatRelativeTime`) : à corriger, **une seule des
deux**. Le remplacement natif (`Intl.RelativeTimeFormat` + `Intl.DateTimeFormat`
avec `locale: 'fr'`) existe et couvre les quatre usages, mais le gain ne
justifie pas le risque de régression d'affichage sur toutes les pages.
Recommandation : **garder la lib, dédupliquer les deux helpers**.

#### WorldMonitor — service externe, pas une dépendance

Ce n'est ni un paquet npm ni un service back : c'est une **iframe** vers une
application Railway tierce.

- `src/config/worldMonitor.js` : `WM_BASE = import.meta.env.VITE_WM_URL ?? 'https://wm-app-production.up.railway.app'`, deux vues (`carte`, `chaines`) construites par `wmUrl(viewKey)`.
- `src/pages/Monde.jsx` : une `<iframe>` avec `loading="lazy"`,
  `referrerPolicy="strict-origin-when-cross-origin"`, `allow="fullscreen"`.
- Disponibilité vérifiée : `HTTP 200` en 0,137 s.

Coût : **zéro** dans le bundle, zéro dépendance, zéro couplage back. C'est
l'intégration la plus économique du dépôt.

**Verdict : GARDER.** Une réserve, sans chantier associé : une iframe n'a pas
d'état d'erreur observable depuis le parent. Si `wm-app-production` tombe ou
change de contrat d'URL, `Monde.jsx` affichera un cadre blanc sans le dire.
Un `onError` sur l'iframe ne suffit pas (il ne se déclenche pas sur un 502
servi avec un corps HTML). Le seul contrôle honnête serait un ping côté back.
À mon avis, disproportionné pour un onglet secondaire — mais à savoir avant de
chercher pourquoi la page est vide.

### 2.3 Récapitulatif des chantiers de retrait / correction (aucun appliqué)

| # | Chantier | Diff estimé | Risque |
|---|---|---|---|
| L1 | Pinner `pandas==3.0.5`, ajouter `numpy==2.5.2`, resserrer `edgartools==5.49.0` | 3 lignes de `requirements.txt` + un bloc de commentaire | Faible. Un `pip install` de contrôle suffit à valider. |
| L2 | Trancher Alembic : brancher sur `transactions` **ou** retirer la ligne | soit ~40 lignes + un dossier `alembic/`, soit −1 ligne + 3 lignes de doctrine | Faible dans les deux sens |
| L3 | Documenter ou retirer le pin `lxml` | 1 ligne de commentaire, ou −1 ligne | Nul si documenté ; **moyen si retiré** (edgartools redescendrait potentiellement en lxml 4.x) |
| L4 | Sortir `pytest` vers `requirements-dev.txt` | −1 ligne, +1 fichier, + la commande dans `CLAUDE.md` | Faible |
| L5 | Supprimer `extractAnalystEstimates` (mort, É6) | −22 lignes dans `src/utils/tickerData.js` | Nul — aucun appelant |
| L6 | Dédupliquer les deux helpers de temps relatif | −8 lignes dans `src/utils/date.js` | Faible, visuel |
| L7 | Découper le bundle (`manualChunks` + `React.lazy`) | ~20 lignes `vite.config.js` + les imports d'onglets | Moyen — à vérifier page par page |

Aucun de ces sept n'est urgent. L1 est celui que je ferais en premier, et il
est développé en partie 5.

---

## Partie 3 — Screening du catalogue

Grille appliquée à chaque entrée non intégrée :
**(1)** gratuit sans astérisque — **(2)** fiable et performant (source
officielle, académique, ou lib maintenue) — **(3)** utile au process **DCA long
terme halal** décrit (horizon 3-10 ans, 150-250 €/mois, screening halal externe
chez Musaffa, positions RIO / EOG / AIXA.DE / VOXR).

Le critère (3) est celui qui tranche le plus souvent. Beaucoup d'entrées
passent (1) et (2) sans difficulté et échouent sur (3) : elles servent un
trader, un gérant de fonds ou un chercheur, pas un investisseur qui verse tous
les mois pendant dix ans.

### Cat. 1 — Prix mondiaux

| Entrée | Verdict |
|---|---|
| **yfinance** | *[intégré]* — 4 services l'utilisent, y compris le fallback quote de #33 |

Rien à screener.

### Cat. 2 — SEC

| Entrée | Verdict |
|---|---|
| **edgartools** | *[intégré]* — 3 endpoints (cf. 2.1) |
| **Financial Statement Data Sets** | *[intégré via bulk]* — `refresh_bulk_facts.py` |
| **full-text search** | *[intégré]* — `/filings/search` |
| **sec-edgar-downloader** | **ÉCARTER** |

**sec-edgar-downloader — pourquoi écarter.** La lib fait une seule chose :
télécharger les documents d'un dépôt sur disque. Ce dont nous avons besoin est
déjà couvert deux fois : `submissions/CIK*.json` (téléchargé et caché 24 h)
donne l'index, et edgartools donne le document parsé. Surtout, son seul usage
distinctif serait le téléchargement de texte intégral de 10-K — et
`phase0_10k_text.md` (452 lignes) documente **l'abandon** de cette voie. Ce
serait rouvrir un chantier fermé sur mesure.

Argument décisif, tiré du code : la lib ne passerait par **aucune** des deux
portes du budget SEC. `CLAUDE.md` : « tout appel réseau vers la SEC passe par
`SEC_LIMITER`. Sans exception. […] la sanction est un ban par IP à déblocage
manuel. » sec-edgar-downloader a son propre client et son propre throttling,
invisible depuis `SEC_LIMITER` — exactement le problème du sémaphore décrit
dans la doctrine, mais en pire, puisque le budget serait consommé par un tiers.

### Cat. 3 — Macro

| Entrée | Verdict |
|---|---|
| **fredapi / FRED** | *[intégré]* — `app/services/fred.py`, `/macro/us/*` |
| **dbnomics** | **PLUS TARD** |
| **sdmx1** | **ÉCARTER** |
| **wbdata** (GPL) | **ÉCARTER** |
| **frankfurter** | **ÉCARTER** |

**sdmx1 — écarter.** `app/services/ecb.py` parse déjà le SDMX-JSON de
`data-api.ecb.europa.eu` à la main (`_parse_latest`, `_parse_history`), en
production, avec ses propres tests. Introduire une lib générique SDMX
réécrirait du code qui marche, pour couvrir un format déjà couvert. Le gain
serait l'accès à d'autres fournisseurs SDMX — que nous n'interrogeons pas.

**wbdata — écarter, et pas seulement pour la licence.** La GPL est un vrai
sujet, mais secondaire ici : la donnée Banque mondiale est **annuelle et
nationale** (PIB, population, indicateurs de développement). Elle ne parle ni
d'un émetteur, ni d'un secteur, ni d'un horizon d'arbitrage DCA. Échec franc
sur le critère (3).

**frankfurter — écarter, avec un argument mesuré.** Frankfurter est un wrapper
HTTP au-dessus des **taux de référence ECB** — c'est-à-dire exactement la série
`EXR.D.USD.EUR.SP00.A` que `ECBService` interroge déjà en direct. L'ajouter
mettrait un intermédiaire tiers entre nous et la source officielle, sans
apporter une donnée de plus.

Et le vrai problème de change n'est pas un problème de source : c'est É4 —
**deux sources différentes pour le même portefeuille, 1,01 % d'écart**. Ajouter
frankfurter en ferait une troisième. Le chantier utile est l'unification de
`/portfolio/summary` sur `ECBService`, à **dépendance constante**.

**dbnomics — plus tard.** Agrégateur de séries macro, gratuit, sérieux, avec
une API propre. Il donne accès en un point à des séries que FRED et ECB ne
couvrent pas ensemble (INSEE, OCDE, Eurostat, AIE). Ce qui doit arriver avant :
**un besoin nommé**. Aujourd'hui `/macro/us/dashboard` et `/macro/eu/dashboard`
sont servis et suffisent ; personne n'a énoncé la série manquante. Adopter un
agrégateur « au cas où » est le contraire de la doctrine Phase 0. À reprendre
si — et seulement si — la file EIA/CFTC révèle un besoin de séries que ni FRED
ni EIA ne portent.

### Cat. 4 — Univers

| Entrée | Verdict |
|---|---|
| **FinanceDatabase** | *[intégré]* — CSV bruts, cf. 2.1 |
| **OpenFIGI** | **PLUS TARD** |

**OpenFIGI — plus tard, et le prérequis est chiffrable.** L'API est gratuite,
officielle (Bloomberg / OMG), et donne un identifiant stable ticker ↔ FIGI ↔
ISIN. Le besoin est réel et déjà visible dans deux endroits du code :

- `CLAUDE.md`, section short interest : la couverture FINRA plafonne à
  **82,5 %** (6 911 / 8 377) et « les absents sont des warrants, units, rights
  et des entrées **périmées de FinanceDatabase** — la fraîcheur de notre
  univers est le facteur limitant, pas FINRA » ;
- `app/services/ticker_mapping.py` maintient à la main la table
  ticker portefeuille → symbole de cotation (`AIXA` → `AIXA.DE`).

Ce qui doit arriver avant : **mesurer la part réellement périmée**. La phrase
citée nomme le facteur limitant sans le chiffrer. Une Phase 0 courte — croiser
les 9 497 symboles US de l'univers contre le dernier snapshot FINRA et contre
`company_tickers.json` de la SEC, et compter les orphelins par catégorie —
dirait si le problème pèse 2 % ou 15 %. En dessous d'un seuil, OpenFIGI ne
paie pas son intégration. Note : `/portfolio/summary` sert déjà un `isin` par
ligne (RIO : `US7672041008`), donc le besoin est partiellement couvert côté
portefeuille ; c'est l'**univers** qui est en cause, pas les positions.

### Cat. 5 — Énergie et commodities

| Entrée | Verdict |
|---|---|
| **API EIA** | **PRENDRE — prioritaire** |
| **USDA** | **ÉCARTER** |
| **Open-Meteo** | **ÉCARTER** |

**EIA — je confirme le PRENDRE de l'architecte, et le code donne l'argument
que la position ne donnait pas.**

`app/config_portfolio.py` mappe déjà chaque position à ses sous-jacents :

```python
PORTFOLIO_COMMODITY_MAPPING = {
    "RIO":  ["HG=F", "GC=F"],           # cuivre, or
    "EOG":  ["CL=F", "BZ=F", "NG=F"],   # WTI, Brent, gaz naturel
    "VOXR": ["GC=F", "SI=F"],           # or, argent
    "AIXA": [],
}
```

Et `/portfolio/macro-context` sert ces sous-jacents en production (`HTTP 200`
en 0,788 s) — mais **uniquement leur prix et leur variation** :

```json
{"symbol": "CL=F", "name": "WTI", "price": 86.59, "percent_change": …}
```

Pondération mesurée du portefeuille : **EOG 30,8 % + RIO 29,5 % + VOXR 15,5 %
= 75,8 % adossés aux matières premières.** Trois quarts du portefeuille sont
exposés à des sous-jacents dont l'application affiche le prix sans jamais
montrer ce qui le fait bouger. Pour un DCA à 3-10 ans, la question n'est pas
« le WTI a fait −1 % aujourd'hui », c'est « les stocks de brut américains
montent-ils depuis six mois ». C'est exactement ce que l'EIA publie.

**Où ça se branche — le point d'ancrage existe déjà.** Le chantier n'est pas
un nouvel onglet : c'est l'enrichissement du bloc `commodities` de
`/portfolio/macro-context`, plus, si besoin, un `/markets/energy`. Concrètement :

- `app/services/eia.py` sur le patron de `fred.py` / `finra.py` (client httpx,
  `None` + warning au lieu de lever, clé absente ⇒ source désactivée) ;
- **un limiteur propre, `EIA_LIMITER`** — jamais `SEC_LIMITER` ni
  `FINRA_LIMITER`. La doctrine est explicite : « autre régulateur, autre
  politique, autre sanction » ;
- une table `future → séries EIA` à côté de `PORTFOLIO_COMMODITY_MAPPING`
  (`CL=F` → stocks de brut hors SPR, production hebdomadaire ; `NG=F` → stocks
  de gaz en soutirage) ;
- ajout au `lifespan` de `app/main.py`, **init et `close()`**, sinon fuite de
  client httpx.

Point d'attention pour la Phase 0 : l'API EIA v2 **exige une clé** (gratuite,
sans quota affiché). Ce n'est pas un astérisque au sens du critère (1) — une
inscription par e-mail, pas un paiement ni un plan — mais c'est à écrire
noir sur blanc, parce que c'est la première source du dépôt à imposer une clé
pour une donnée publique. Elle doit tomber dans le régime de dégradation
gracieuse : clé absente ⇒ bloc `energy` absent, jamais un boot cassé.

**USDA — écarter.** Aucune ligne agricole au portefeuille, aucune dans
`PORTFOLIO_COMMODITY_MAPPING`. Feature pour la feature. À rouvrir le jour où
une position agro entre au portefeuille, pas avant.

**Open-Meteo — écarter, et c'est le cas le plus net de la catégorie.**
L'argument « la météo explique le prix du gaz » est vrai à l'échelle d'un
trader intraday et **invérifiable chez nous** : nous n'avons ni le degré-jour,
ni le modèle qui le relie au prix, ni le moyen de mesurer si ce lien tient.
Servir une température à côté d'une position, c'est inviter le lecteur à
inventer une causalité que l'application ne mesure pas. C'est le contraire
exact de la règle « on ne flagge que des contradictions vérifiables entre
champs, jamais une impression ».

### Cat. 6 — Positionnement

| Entrée | Verdict |
|---|---|
| **FINRA** | *[intégré]* — `/ticker/{s}/short-interest` |
| **CFTC COT** | **PRENDRE — prioritaire** |

**CFTC COT — je confirme le PRENDRE, avec la même remarque que pour l'EIA : le
point de branchement existe déjà.**

Le Commitments of Traders couvre nommément les cinq futures que
`PORTFOLIO_COMMODITY_MAPPING` référence : Crude Oil (CL), Natural Gas (NG),
Copper (HG), Gold (GC), Silver (SI). La correspondance est directe, et la seule
pièce manquante est une table `symbole Yahoo → code contrat CFTC`.

Ce que ça complète, précisément : FINRA mesure le positionnement vendeur sur
**les actions** ; le COT mesure le positionnement des commerciaux et des
non-commerciaux sur **les matières premières sous-jacentes**. Sur un
portefeuille à 75,8 % adossé aux commodities, c'est la moitié manquante de la
même question.

Trois contraintes à porter dans la Phase 0, tirées de l'expérience FINRA :

1. **Publication hebdomadaire, données au mardi, diffusion le vendredi 15:30
   ET.** La donnée a donc systématiquement 3 jours au minimum. Même exigence
   que le short interest : `report_date`, `published_date`, `data_age_days`
   dans le payload. L'âge se dit, il ne se masque pas.
2. **Deux rapports coexistent** — le format historique (Futures Only) et le
   « Disaggregated » (depuis 2009), qui ne découpent pas les catégories de la
   même manière. Choisir **un** et le nommer dans le payload. Les mélanger
   ferait le même faux que superposer deux émetteurs sur un ticker FINRA.
3. **Limiteur propre**, `CFTC_LIMITER`. Troisième régulateur, troisième budget.

Sur le vocabulaire : le COT sera un **quatrième vocabulaire**, après
`ACCUMULATION`/`DISTRIBUTION`, `BREADTH_UP`/`BREADTH_DOWN` et le short
interest. Comme pour ce dernier, **aucun verdict** en v1 : un
« positionnement extrême » demanderait de calibrer un percentile historique,
ce qui est un chantier distinct.

### Cat. 7 — Facteurs académiques

| Entrée | Verdict |
|---|---|
| Kenneth French, openassetpricing, Global Factor Data, alphalens-reloaded | **ÉCARTER (les quatre)** |

Je confirme l'ÉCARTER, sans réserve. Ces jeux et ces outils servent à
**attribuer la performance d'un portefeuille à des facteurs** (taille, valeur,
momentum, qualité) — un exercice qui a du sens sur des dizaines de lignes et
des années de séries de rendements. Le portefeuille compte **4 lignes**. Une
régression à 3 ou 5 facteurs sur 4 actifs produirait des bêtas dont
l'incertitude excède la valeur : c'est le même défaut, en plus grave, que celui
déjà mesuré sur le GARCH à 500 observations (`α+β` à 0,744 contre 0,991).

`alphalens-reloaded` en particulier évalue la puissance prédictive d'un
**signal de sélection** sur un univers — il présuppose qu'on tourne un
portefeuille. Le DCA long terme est l'exact opposé : on ajoute, on ne tourne
pas. Échec sur (3) par construction, pas par manque de données.

### Cat. 8 — Courbes de taux

| Entrée | Verdict |
|---|---|
| GSW Fed, Svensson BCE, nelson-siegel-svensson | **ÉCARTER (les trois)** |

Je confirme. Ces jeux servent à **interpoler** une courbe zéro-coupon continue
à partir de points cotés — un besoin d'actualisation d'obligations ou de
pricing de dérivés de taux. Le portefeuille ne contient aucun instrument de
taux, et FRED sert déjà les points de la courbe (`DGS2`, `DGS10`, …) pour le
seul usage réel : lire le régime macro.

Le seul usage DCA plausible serait un taux d'actualisation pour un DCF. Ce
serait de la fausse précision : un DCF à 10 ans est dominé par l'hypothèse de
croissance, pas par la troisième décimale du taux sans risque.

### Cat. 9 — Crédit

| Entrée | Verdict |
|---|---|
| **NUS-RMI CRI** | **PLUS TARD — fiche Phase 0 en file longue** (position de l'architecte confirmée) |
| **Formules Merton / Ohlson / CHS** | **PLUS TARD**, avec une nuance importante |

Je confirme le NUS-RMI en file longue.

**La nuance sur les formules, parce qu'elle change le coût du chantier.**
Merton, Ohlson (O-score) et Campbell-Hilscher-Szilagyi ne sont pas des sources
externes : ce sont des **formules** sur des données que le dépôt possède déjà.
`app/services/xbrl_facts.py` expose 14 concepts, dont `assets_current` et
`liabilities_current` ajoutés pour le `current_ratio` du screener bulk. Un
O-score se calcule à partir de l'actif total, du passif total, du fonds de
roulement, du résultat net et du flux d'exploitation — tous présents ou
dérivables.

Coût réel d'un O-score : **zéro dépendance nouvelle**, un module de logique
pure sur le modèle de `financial_metrics.py`, une colonne indexée de plus dans
la table, et un filtre de screener. Aucune commune mesure avec l'intégration
d'une source tierce.

Deux garde-fous à porter dans la fiche, tous deux déjà rencontrés :

- **Couverture plafonnée à ~60,5 %** — `assets_current` / `liabilities_current`
  sont absents chez les banques, assureurs et sociétés d'investissement, qui
  publient un bilan **non classé**. L'absence est sémantique, donc `null`,
  jamais une reconstruction par addition de sous-postes.
- **Aucun verdict.** Un O-score est un nombre, pas un « risque de faillite ».
  Le servir avec une étiquette rouge serait la même faute que servir un
  `SHORT_SQUEEZE_RISK` sans seuil calibré.

Utilité DCA : réelle. Éviter d'accumuler mensuellement dans une société en
détresse est exactement le genre de garde-fou qu'un horizon de 3-10 ans
justifie. Mais c'est **après** EIA et CFTC, qui servent 75,8 % du portefeuille
existant contre un filtre qui sert des achats futurs.

### Cat. 10 — Prévisions économiques

| Entrée | Verdict |
|---|---|
| SPF Philadelphia, ECB SPF, FOMC / CBO | **ÉCARTER (les trois)** |

Je confirme. Ce sont des **prévisions d'économistes**, pas des mesures. Le
dépôt sert des faits datés et vérifiables — un dépôt SEC, une position FINRA à
une date de settlement, un fixing ECB publié. Une prévision de PIB à 2 ans
n'est ni l'un ni l'autre, et sa qualité prédictive est faible et documentée
comme telle dans la littérature.

Argument supplémentaire, propre au produit : sur un horizon DCA de 3-10 ans,
une prévision macro à 12-24 mois n'a aucune conséquence sur l'action à
prendre — qui est « verser 150-250 € ce mois-ci ». Une donnée qui ne change
aucune décision est du bruit, même quand elle est juste.

### Cat. 11 — IPO

| Entrée | Verdict |
|---|---|
| **Jay Ritter data** | **ÉCARTER** |

Je confirme. Les jeux de Ritter sont des **statistiques académiques
rétrospectives** sur la sous-performance à long terme des introductions —
excellents pour une étude, sans usage opérationnel ici. Et le dépôt sert déjà
`/markets/ipo-calendar` pour la seule question opérationnelle qui se pose (quoi
arrive quand).

Un investisseur DCA halal n'achète pas d'IPO : le titre n'a ni historique de
conformité, ni série assez longue pour la volatilité (le seuil de 1 000 séances
l'exclut mécaniquement de `/volatility`). Cohérence à noter : le produit écarte
déjà les IPO par construction technique.

### Cat. 12 — Calcul de portefeuille

| Entrée | Verdict |
|---|---|
| **arch** | *[intégré]* — 2 endpoints |
| **pyxirr** | *[annoncé intégré — **il ne l'est pas**, cf. É1]* → **PRENDRE** |
| **skfolio** | *[évalué, différé — fiche faite]* → **PLUS TARD**, position maintenue |
| **Riskfolio-Lib** | **ÉCARTER** |
| **PyPortfolioOpt** | **ÉCARTER** |
| **quantstats** | **ÉCARTER** |

**pyxirr — le seul PRENDRE que j'ajoute à la liste de l'architecte, et c'est
la conséquence directe de É1.**

Il n'est pas intégré. Or c'est la lib qui manque le plus au profil décrit.
`/portfolio/summary` sert aujourd'hui `total_pnl_pct: 0.0719852…` —
7,2 % — calculé comme `P&L / investi`. Sur un portefeuille alimenté par
versements mensuels, ce ratio **n'est pas un rendement** : il traite un euro
versé il y a trois ans et un euro versé le mois dernier comme équivalents. Le
TRI pondéré par les flux (XIRR) est la mesure juste, et elle est *exactement*
le besoin d'un investisseur DCA — c'est même la seule métrique de performance
qui distingue un DCA d'un achat unique.

Coût : pyxirr est une lib Rust compilée, sans dépendance, ~1 Mo, maintenue.
Toutes les données nécessaires sont déjà en base : `transactions` porte date,
quantité, prix et frais, et `compute_positions` en dérive déjà le coût.

Chantier : un champ `xirr` (et `xirr_since_inception`) dans `/portfolio/summary`,
plus une garde `null` obligatoire — XIRR ne converge pas sur certaines séries
de flux (aucun changement de signe, par exemple), et un non-résultat doit
sortir `null` avec sa raison, jamais un chiffre approché. Note d'attention :
cette PR touche `/portfolio/summary`, donc elle exige un bump de
`SUMMARY_SHAPE_VERSION` (v2 → v3).

**Riskfolio-Lib et PyPortfolioOpt — écarter, et l'argument est dans la charte
du module.** `CLAUDE.md`, section Risque v2, première ligne : « Mesure
seulement — **aucune allocation n'est proposée**. » Ces deux libs n'existent
que pour proposer des allocations : frontière efficiente, poids optimaux, risk
parity. Les intégrer contredirait frontalement le contrat du module.

Le contredire serait défendable si le contrat était arbitraire. Il ne l'est
pas : `phase0_risque_v2.md` a mesuré l'erreur de la somme pondérée à ρ=1 à
**+81,7 %**, et le module a été construit pour ne rien affirmer qu'il ne
mesure. Un optimiseur moyenne-variance sur 4 actifs et 1 233 séances produirait
des poids dont l'écart-type dépasse la valeur — c'est le défaut classique de
Markowitz sur petit échantillon. Servir « allouez 43 % à RIO » serait la plus
grosse affirmation non mesurée que l'application aurait jamais faite.

**quantstats — écarter, deux raisons.** (a) Il produit des rapports HTML avec
ses propres conventions de calcul (annualisation, drawdown, Sharpe) non
exposées : c'est le contraire de « sorties déterministes vérifiables », et
l'application aurait des chiffres qu'elle ne saurait pas justifier. (b) Il tire
matplotlib et seaborn dans une image déjà à 511 Mo, pour produire du rendu —
alors que le rendu est le métier du front, qui a déjà deux moteurs de
graphiques.

**skfolio — plus tard, position maintenue.** La fiche existe, la décision de
différer aussi. Ce qui doit arriver avant, à mon avis : que le portefeuille ait
assez de lignes pour qu'une question d'allocation se pose. À 4 lignes, elle ne
se pose pas.

### Cat. 13 — Pricing et backtesting

| Entrée | Verdict |
|---|---|
| QuantLib, FinancePy (GPL), py_vollib, zipline-reloaded, backtrader (GPL) | **ÉCARTER (les cinq)** |

Je confirme, en deux blocs.

**QuantLib, FinancePy, py_vollib** valorisent des **dérivés** — options, swaps,
obligations à clauses. Le portefeuille n'en contient aucun et n'en contiendra
pas : les dérivés sont exclus par le screening halal, ce qui rend l'écart
définitif et pas seulement circonstanciel. C'est le seul endroit du catalogue
où le critère (3) tranche pour une raison de **conformité**, pas d'utilité.
QuantLib ajoute en prime une compilation C++ lourde.

**zipline-reloaded et backtrader** backtestent des **stratégies de trading**.
Un DCA n'est pas une stratégie à backtester : la règle est « verser tous les
mois », elle n'a pas de paramètre à optimiser. Et un backtest sur 4 lignes
choisies *a posteriori* mesurerait le biais de survie, rien d'autre. Le seul
usage plausible — « qu'aurait donné 200 €/mois depuis 2021 » — se calcule en
quelques lignes sur `transactions` et `get_history`, sans framework.

### Cat. 14 — Technique, charting, news

| Entrée | Verdict |
|---|---|
| **lightweight-charts** | *[intégré]* — 2 fichiers front |
| **pandas-ta** | **ÉCARTER** |
| **TA-Lib** | **ÉCARTER** |
| **mplfinance** | **ÉCARTER** |
| **GDELT** | **ÉCARTER** |
| **feedparser** | **ÉCARTER** |

**pandas-ta et TA-Lib — écarter.** RSI, MACD, bandes de Bollinger et croisements
de moyennes sont des outils de **timing d'entrée et de sortie** sur des
horizons de jours à semaines. Un DCA à 3-10 ans n'a pas de décision de timing :
c'est la définition même du DCA. TA-Lib impose en plus une bibliothèque C à
compiler — un risque de build réel sur Railway, pour une fonctionnalité dont le
produit n'a pas l'usage.

**mplfinance — écarter.** Rendu de chandeliers côté Python, c'est-à-dire côté
back. Le rendu est le métier du front, qui a déjà `lightweight-charts` pour
exactement cela. Ce serait une troisième bibliothèque de graphiques, dans le
mauvais processus.

**GDELT — écarter.** Volume et tonalité d'événements médiatiques mondiaux. Le
« ton » est un score dont ni la construction ni la validité ne sont
vérifiables depuis notre code : nous servirions un nombre que nous ne pouvons
pas justifier, sur une échelle que nous ne pouvons pas interpréter. C'est aussi
la frontière la plus proche de « zéro IA générative dans le produit » — pas de
génération, mais une inférence opaque servie comme un fait.

**feedparser — écarter.** Le seul usage sérieux serait de lire les flux RSS de
la SEC pour détecter un nouveau dépôt sans attendre le TTL. Mais
`submissions/CIK*.json` **est déjà** l'index des dépôts, il est déjà téléchargé
et caché 24 h, et il alimente déjà `/filings`, `/ownership-filings` et la
sélection d'accession de `/governance`. Le RSS donnerait la même information
par un second canal — hors budget `SEC_LIMITER`, qui plus est. Et pour les news
de marché, trois sources sont déjà chaînées (FMP, Finnhub, yfinance) avec un
normalizer.

### Cat. 15 — Pédagogie

| Entrée | Verdict |
|---|---|
| QuantEcon, MIT OCW, ML4T, awesome-quant | **ÉCARTER DU PRODUIT — explicitement** |

Je le dis sans détour, comme demandé : **ces quatre ressources n'ont aucune
place dans le code, dans les dépendances, ou dans l'API.** Ce ne sont pas des
sources de données ni des bibliothèques : ce sont des cours, des notebooks et
des listes de liens. Il n'y a rien à intégrer.

Leur valeur est réelle, et elle est **pour Daoudi, pas pour FinTerminal**.
`awesome-quant` en particulier est utile comme veille — c'est probablement d'où
vient une partie de ce catalogue. La distinction à tenir : une ressource qui
aide à décider quoi construire n'est pas une ressource à construire.

### 3.1 Récapitulatif du screening

| Verdict | Entrées |
|---|---|
| **PRENDRE** | **API EIA** (cat. 5), **CFTC COT** (cat. 6), **pyxirr** (cat. 12, ajouté suite à É1) |
| **PLUS TARD** | dbnomics (cat. 3), OpenFIGI (cat. 4), NUS-RMI + formules Merton/Ohlson/CHS (cat. 9), skfolio (cat. 12) |
| **ÉCARTER** | sec-edgar-downloader ; sdmx1, wbdata, frankfurter ; USDA, Open-Meteo ; les 4 de cat. 7 ; les 3 de cat. 8 ; les 3 de cat. 10 ; Jay Ritter ; Riskfolio-Lib, PyPortfolioOpt, quantstats ; les 5 de cat. 13 ; pandas-ta, TA-Lib, mplfinance, GDELT, feedparser ; les 4 de cat. 15 |

Aucune position de l'architecte n'est contestée. Les deux prioritaires sont
confirmées **avec un argument tiré du code** qu'elles n'avaient pas :
`PORTFOLIO_COMMODITY_MAPPING` et `/portfolio/macro-context` sont le point de
branchement, et 75,8 % du portefeuille est concerné. Le seul ajout est
`pyxirr`, qui n'est pas une découverte de catalogue mais la conséquence
mécanique de É1.

---

## Partie 4 — Confrontation de la roadmap au dépôt

File courte : **(1)** cron estimate revisions — **(2)** micro-fix datation FMP
— **(3)** EIA — **(4)** CFTC COT — **(5)** MCP server.
File longue : NUS-RMI, MD&A keywords, WorldMonitor PR 2, micro-retard `/risk`,
skfolio.

### 4.a — Cron « estimate revisions »

**Les données d'estimations sont-elles servies aujourd'hui ? Oui, par trois
sources, sur quatre endpoints.**

| Endpoint | Source primaire | Fallback | Vérifié en prod |
|---|---|---|---|
| `/ticker/{s}/analyst-estimates` | FMP `/stable/analyst-estimates` | yfinance `.recommendations` | AAPL → `fmp` (10 lignes) ; EOG → `yfinance` (4 lignes) |
| `/ticker/{s}/analyst-grades` | FMP `/stable/grades-consensus` | **aucun** | AAPL → 1 ligne ; EOG → `[]` |
| `/ticker/{s}/price-target` | FMP `/stable/price-target-consensus` | yfinance `.info` | AAPL → `fmp` ; EOG → `yfinance` |
| Finnhub `recommendation` | `finnhub.py:130` | — | câblé, non exposé directement |

**Ce que ça implique pour le chantier, et ce n'est pas neutre : ces sources
servent un ÉTAT, jamais une HISTOIRE.** FMP `grades-consensus` rend un objet
unique (`{strongBuy: 1, buy: 69, hold: 32, sell: 9, strongSell: 0}`), sans date.
`price-target-consensus` rend quatre nombres, sans date. Une « révision »
est une **différence entre deux instants** : elle n'est nulle part dans ces
payloads, et aucune des trois sources ne la fournit.

C'est donc, structurellement, un chantier d'**ingestion**, pas un chantier
d'endpoint : il faut prendre un instantané périodique et le stocker, sinon il
n'y a rien à comparer. Le corollaire est brutal et doit être dit avant de
commencer : **le jour du déploiement, la valeur du chantier est nulle.** La
première révision lisible arrive au deuxième snapshot ; une tendance
exploitable, après quelques mois. C'est le seul item de la file courte dont le
bénéfice est différé de plusieurs semaines après sa livraison.

Nuance utile : `yfinance .recommendations` est la seule des trois à porter une
profondeur native (4 périodes, `0m`, `-1m`, `-2m`, `-3m`). Elle donne
gratuitement un historique à 3 mois — sur les tickers où elle répond,
c'est-à-dire ceux que FMP ne couvre pas. Un chantier « révisions » qui ignore
cette asymétrie fabriquerait deux profondeurs différentes selon la source, sans
le dire.

**L'infrastructure `refresh_*` est-elle réutilisable ? Oui, le patron est
prêt.** Trois scripts existent (`refresh_universe.py`, `refresh_13f.py`,
`refresh_bulk_facts.py`), tous sur le même modèle : httpx + upsert Postgres via
`pg_insert(...).on_conflict_do_update`, lancés **à la main**. Quatre tables
(`transactions`, `universe`, `thirteenf_breadth`, `financial_metrics`).

Le chantier ajoute une cinquième table — nommons-la `analyst_snapshots` — avec
une clé `(symbol, snapshot_date, source)` et le payload consensus. Rien de
nouveau architecturalement.

**Contrainte scheduler Railway — c'est le point qui n'est pas prêt.**

`Procfile` contient **une seule ligne** :

```
web: uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Pas de process `cron`, pas de `railway.json`, pas de `railway.toml`. **Aucun
ordonnancement n'existe dans le dépôt.** Les trois `refresh_*` sont documentés
comme manuels, et leurs cadences naturelles le permettent (univers ponctuel,
13F trimestriel, bulk trimestriel).

Un cron d'estimations est différent : sa cadence utile est hebdomadaire ou
quotidienne, ce qui exclut le manuel. Trois options, avec leurs coûts :

| Option | Mécanisme | Coût / risque |
|---|---|---|
| **A** — service Railway dédié à horaire cron | Deuxième service, même image, start command `python -m scripts.refresh_estimates` | Configuration **dans le dashboard Railway**, hors dépôt : invisible à la revue de code, et c'est une action de Daoudi, pas la mienne |
| **B** — ordonnanceur dans le process web | `asyncio` dans le `lifespan` | **À éviter.** Un redéploiement rate l'échéance ; deux instances la jouent deux fois ; et ça charge le process qui sert les requêtes |
| **C** — déclencheur externe | GitHub Actions appelant un endpoint protégé | Versionné, gratuit, auditable — mais ouvre une route d'écriture authentifiée, ce qu'aucun endpoint ne fait aujourd'hui |

Avis : **A**, pour ne pas mélanger calcul de fond et service de requêtes. Mais
il faut assumer que la configuration vit hors du dépôt — et donc l'écrire dans
`CLAUDE.md`, sans quoi elle sera invisible à la prochaine session.

**Quota FMP.** L'ingestion multiplie les appels par le nombre de tickers suivis.
Sur les 4 positions du portefeuille c'est trivial ; sur les 7 266 émetteurs de
l'univers, c'est un tout autre problème. Le périmètre doit être décidé
**avant** le code, et pas déduit du code.

### 4.b — Micro-fix datation FMP

Les trois questions de la mission, une par une.

**Normalizer localisé ?** Oui, et le point d'insertion est exact :

- `app/services/normalize.py:64` — `_YF_QUOTE_DATING_KEYS = ("priced_at", "market_state", "price_source")`, déjà nommé et commenté ;
- `app/services/normalize.py:88-90` — les trois clés posées par `yfinance_quote_to_fmp` ;
- `app/routes/ticker.py:227-228` — la branche `_fmp()`, qui rend `await fmp.get_quote(symbol)` **brut** ;
- `app/services/normalize.py:116` — `twelvedata_quote_to_fmp`, qui **ne pose pas non plus** les trois clés.

**`priced_at` absent confirmé ?** Confirmé en prod, clés listées en É5.
`/ticker/AAPL/quote` (source `fmp`) ne porte ni `priced_at`, ni `market_state`,
ni `price_source`.

**Ce que le dépôt pré-contient et que la roadmap ne dit pas : la donnée est
déjà là.** FMP `/stable/quote` porte `timestamp: 1787169601` =
`2026-08-19T20:00:01Z`, à deux secondes du `priced_at` yfinance d'EOG. Et
`normalize._iso_from_unix` — la fonction qui convertit exactement ce format —
existe depuis le normalizer Finnhub. Le correctif ne demande **aucune nouvelle
donnée et aucune nouvelle fonction utilitaire**.

**Diff estimé.**

| Fichier | Nature | Lignes |
|---|---|---|
| `app/services/normalize.py` | `fmp_quote_dating(rows)` : mappe `timestamp` → `priced_at` via `_iso_from_unix`, pose `price_source: "fmp.quote.timestamp"`, laisse `market_state: None` | ~15 |
| `app/services/normalize.py` | `twelvedata_quote_to_fmp` : ajouter les trois clés depuis le `timestamp` TwelveData | ~4 |
| `app/routes/ticker.py` | `_fmp()` : envelopper le retour | ~2 |
| `tests/test_quote_hygiene.py` | 3 cas : FMP daté, FMP sans `timestamp` → `null`, TwelveData daté | ~40 |

**≈ 60 lignes, dont deux tiers de tests.** Aucun changement de forme
destructif : trois clés **ajoutées**, aucune retirée, aucune renommée.

**Deux points de vigilance.**

1. **`market_state` reste `null` sur la branche FMP.** FMP ne publie pas d'état
   de marché. C'est la doctrine `null ≠ 0` appliquée telle quelle : ne pas
   déduire `"REGULAR"` d'une heure d'horloge. Le front doit donc traiter
   `market_state: null` comme légitime — à vérifier avant de livrer.
2. **Pas de cache à bumper, mais un TTL à respecter.** La clé `fmp:quote:*` a
   un TTL de 60 s ; le nouveau payload sera servi dans la minute. C'est
   l'exception au « bumper la version de clé » de `CLAUDE.md` — la règle vise
   les TTL longs, et il vaut mieux le noter dans la PR que laisser une session
   future se demander pourquoi il n'y a pas de bump.

### 4.c — EIA et CFTC : confirmation d'absence, et point de branchement

**Rien n'existe. Confirmé par mesure.**

```
grep -rni "eia\.gov|\beia\b|cftc|commitments of traders|\bcot\b"
  sur app/ scripts/ tests/ *.md   ->   0 occurrence
```

Zéro service, zéro route, zéro table, zéro mention documentaire. Aucune Phase 0
n'a été écrite pour l'un ou l'autre.

**Point de branchement — il existe déjà, et c'est le fait le plus utile de
cette partie.**

`/portfolio/macro-context` (`app/routes/portfolio.py`) croise chaque position
ouverte avec son indice de référence et ses commodities corrélées, selon
`app/config_portfolio.py`. Vérifié en prod, `HTTP 200` en 0,788 s :

```json
{"ticker": "RIO", "index_ref": {"symbol": "^FTSE", …},
 "commodities": [{"symbol": "HG=F", "name": "Cuivre", "price": 6.414, …},
                 {"symbol": "GC=F", "name": "Or",     "price": 4529.10, …}]}
```

Le mapping position → future est **déjà écrit et déjà servi** :
EOG → `CL=F`, `BZ=F`, `NG=F` ; RIO → `HG=F`, `GC=F` ; VOXR → `GC=F`, `SI=F`.
Seul le prix est affiché.

Donc :

- **EIA** enrichit le bloc `commodities` avec les **fondamentaux** de ces mêmes
  futures — stocks, production, soutirage. Nouvelle table à créer : `future →
  séries EIA`, à côté de `PORTFOLIO_COMMODITY_MAPPING`.
- **CFTC COT** enrichit le même bloc avec le **positionnement** sur ces mêmes
  futures. Nouvelle table : `future → code contrat CFTC`. Les cinq futures
  utilisés (CL, NG, HG, GC, SI) sont tous couverts par le COT.

Les deux chantiers partagent leur point d'insertion, leur mapping d'ancrage et
leur consommateur front. **Avis : ils devraient être deux PRs consécutives et
non deux chantiers indépendants** — la deuxième réutilise l'échafaudage de la
première (table de mapping, forme du bloc enrichi, composant front).

Rappels d'architecture, non négociables pour les deux :

- limiteur **propre** par régulateur (`EIA_LIMITER`, `CFTC_LIMITER`) — la
  doctrine FINRA est explicite : « autre régulateur, autre politique, autre
  sanction » ;
- ajout au `lifespan` de `app/main.py` **des deux côtés** (init **et**
  `await close()`), sinon fuite de client httpx ;
- clé absente ⇒ source désactivée avec un warning, jamais un boot cassé ;
- nouvelle famille de cache ⇒ nouvelle entrée dans `CACHE_TTL`, TTL calé sur la
  fréquence de **changement** : hebdomadaire pour le COT (publication vendredi),
  hebdomadaire ou mensuelle selon la série pour l'EIA.

### 4.d — MCP server : inventaire de la surface exposable

**Rien n'existe** : `grep -rni "mcp"` sur `app/` et `scripts/` → 0 occurrence.
(Le `.mcp.json` à la racine configure CodeGraph pour l'outillage local ; il
n'a aucun rapport avec l'API.)

**Inventaire : 44 routes**, dont **39 en lecture seule** et **5 mutantes**.

| Module | GET | Mutations |
|---|---|---|
| `health.py` | 1 | — |
| `macro.py` | 4 — `/us/dashboard`, `/us/series/{k}`, `/eu/dashboard`, `/eu/series/{k}` | — |
| `markets.py` | 4 — `/indices`, `/forex`, `/commodities`, `/ipo-calendar` | — |
| `screener.py` | 2 — `/screener`, `/screener/options` | — |
| `portfolio.py` | 6 — `/transactions`, `/transactions/{id}`, `/summary`, `/fx/eurusd`, `/risk`, `/macro-context` | **5** — POST `/transactions`, PUT et DELETE `/transactions/{id}`, POST `/import` |
| `ticker.py` | 22 — profile, quote, ohlcv, fundamentals, fundamentals/long, ratios, analyst-estimates, earnings-surprises, insiders, holders, ownership-filings, governance, short-interest, volatility, dividends-splits, analyst-grades, price-target, earnings-calendar, news, filings, filings/search, all | — |

**Ce que le code pré-contient et qui rend le chantier plus simple que prévu :**

1. **L'enveloppe est déjà une description de soi.** Tout endpoint ticker rend
   `{source, data, symbol, family}`. Un outil MCP qui relaie ce contrat donne
   au modèle la provenance en même temps que la donnée — c'est-à-dire
   exactement ce qu'un agent doit savoir pour ne pas sur-interpréter.
2. **Les codes d'erreur sont déjà porteurs de sens machine.** Trois causes de
   404, trois étiquettes distinctes (`out_of_coverage`, `data_unavailable`,
   `detail` nu). Un outil MCP peut les traduire en messages exploitables sans
   deviner.
3. **FastAPI génère déjà l'OpenAPI** (`/docs` en prod). Les schémas des outils
   MCP peuvent en être dérivés au lieu d'être réécrits.

**Point de vigilance : le périmètre.** Exposer les 5 mutations donnerait à un
agent le droit d'écrire dans `transactions`, qui est **la source de vérité du
portefeuille** — non reconstructible, sans migration branchée (cf. L2), et sans
sauvegarde documentée. Avis franc : **v1 en lecture seule, les 39 GET, zéro
mutation.** L'écriture est un chantier séparé qui demande d'abord de répondre à
« que se passe-t-il si une transaction est supprimée par erreur », question à
laquelle le dépôt n'a aujourd'hui aucune réponse.

Second point : `edgartools` embarque un extra `ai` qui tire `mcp<2.0.0`. Nous
ne l'installons pas, et il ne faut pas s'en servir comme raccourci — il
exposerait edgartools, pas FinTerminal.

### 4.e — Ce qui pourrait changer l'ORDRE

Cinq contraintes, par ordre décroissant de conséquence.

**O1 — Le cron d'estimations est le seul item dont le bénéfice est différé de
plusieurs semaines.** Livré demain, il ne montre rien avant le deuxième
snapshot. Tous les autres items de la file courte produisent un effet visible
le jour du déploiement. Le placer en position 1 met en tête de file celui qui
rend le moins vite.

**O2 — Il est aussi le seul à exiger une infrastructure inexistante.**
`Procfile` n'a qu'un process `web`, aucun fichier de configuration Railway
n'existe. Les quatre autres items sont du code dans le dépôt ; celui-là demande
une décision d'architecture (A/B/C ci-dessus) **et** une action dans le
dashboard Railway. Un item qui commence par une décision non prise n'est pas
prêt à être exécuté.

**O3 — EIA et CFTC partagent leur point de branchement.** Même mapping
d'ancrage (`PORTFOLIO_COMMODITY_MAPPING`), même endpoint enrichi
(`/portfolio/macro-context`), même consommateur front. Les traiter comme deux
chantiers indépendants ferait payer deux fois l'échafaudage. Ils sont bien
consécutifs dans la file (3, 4) — c'est le bon ordre, il faut juste l'assumer
comme **une seule séquence**.

**O4 — Le micro-fix FMP est le meilleur rapport valeur/risque de la file.**
≈ 60 lignes, dont deux tiers de tests, aucun changement destructif, il termine
un chantier de fraîcheur déjà à moitié fait (#32, #33) et il supprime le
dernier prix non daté de l'API. Il est en position 2 ; il pourrait être en
position 1 sans coût.

**O5 — Le MCP server dépend de la stabilité des contrats qu'il expose.** Il
figerait la forme de 39 endpoints dans des schémas d'outils. Or É3 signale que
deux familles (`analyst_estimates`, `price_target`) n'ont **pas** de forme
stable — elle dépend de la source qui répond. Exposer ça en MCP propagerait
l'incohérence à un consommateur automatique, qui n'a pas les moyens du front
pour renifler la source. **Le MCP devrait passer après la normalisation de ces
deux familles**, ou les exclure explicitement de sa v1.

---

## Partie 5 — Avis d'exécutant

Franchise demandée, franchise donnée. Cinq points, du plus au moins important.

### 5.1 La dette bloquante n'est pas dans le code : 5 144 lignes de doctrine ne sont pas versionnées

C'est mon seul point d'alerte réel, et il précède tout le reste de la roadmap.

Le `CLAUDE.md` du back — 515 lignes — n'est pas suivi par git. Les sept
documents de Phase 0 et de rapport non plus. Côté front, six autres. Total :
**5 144 lignes** qui n'existent que sur un disque, sans historique, sans
sauvegarde, sans revue.

Ce que contiennent ces lignes n'est pas de la documentation d'usage — c'est le
**produit d'un travail de mesure irréproductible à bon compte** :

- les 676 collisions inter-tags XBRL sur un panel de 12 émetteurs ;
- le ×1000 de Black Diamond et le ROE à 19 933 % qu'il produisait ;
- le plancher à 1 de `daysToCoverQuantity`, reconstitué sur 22 341 lignes ;
- les 32,4 bp de l'écart de fixing ECB, mesurés sur 5 ans d'AIXA.DE ;
- le « pourquoi 6 » du limiteur SEC, et pourquoi un sémaphore ne suffit pas ;
- les 39,6 s de `get_filings` sur JPM, qui ont dicté toute l'architecture de
  `/governance`.

Le code porte les **décisions**. Il ne porte pas les **mesures** qui les
justifient. Un `_MARKET_CLOSE_LOCAL` avec 16:00 et 18:00 ne dit pas qu'on a
observé un dernier print à 17:37:31 sur AIXA.DE. Sans le document, la prochaine
session lira une constante arbitraire et la « corrigera ».

Coût du sinistre : refaire les mesures, soit plusieurs jours de travail et des
milliers de requêtes SEC/FINRA. Coût de la prévention : `git add`, un commit,
un push.

**Avis : c'est la première chose à faire, avant tout item de la roadmap.** Ce
n'est pas un chantier — c'est un commit. Et c'est un merge, donc une action de
Daoudi.

Une réserve honnête à porter avec : `.env` est ignoré, mais ces documents
contiennent des mesures brutes de production. Une relecture rapide pour y
vérifier l'absence de clé ou de jeton avant le premier commit est prudente.

### 5.2 L'ordre est contestable sur un point, et c'est le premier

La file courte est : cron → datation FMP → EIA → CFTC → MCP.

Je conteste la position 1. Le cron d'estimations cumule les trois handicaps
d'ouverture de file (O1, O2, O5) :

- son bénéfice est **différé de plusieurs semaines** après livraison — c'est le
  seul de la file dans ce cas ;
- il exige une **infrastructure qui n'existe pas** et une **décision
  d'architecture non prise** (service Railway dédié, ordonnanceur interne, ou
  déclencheur externe) ;
- il vient se poser sur `analyst-estimates`, l'une des deux familles dont la
  forme **n'est pas stable** (É3) — on ingérerait deux schémas différents dans
  la même table selon la source qui répond, ou on se limiterait à FMP en
  laissant les tickers comme EOG sans révisions, sans que ce soit dit.

Ce troisième point mérite d'être vu en face : **le cron d'estimations est
techniquement bloqué par É3**, pas seulement gêné. `analyst_snapshots`
recevrait des lignes `{revenueAvg, epsAvg, …}` pour AAPL et `{strongBuy, buy,
hold, …}` pour EOG. Ce ne sont pas deux formats — ce sont deux données.
Il faudrait soit deux tables, soit une colonne `schema`, soit restreindre le
périmètre à FMP. Cette décision doit être prise **avant** le code, et elle ne
figure pas dans la roadmap.

**Ordre que je proposerais** — les cinq items restent, seul le rang change :

| Rang | Item | Pourquoi ici |
|---|---|---|
| 0 | **Versionner la doctrine** (5.1) | Un commit. Supprime le seul risque irréversible. |
| 1 | **Micro-fix datation FMP** | ≈ 60 lignes, risque nul, termine #32/#33, effet immédiat. |
| 2 | **EIA** | 75,8 % du portefeuille, point de branchement déjà là. |
| 3 | **CFTC COT** | Réutilise l'échafaudage d'EIA. Séquence, pas chantier séparé. |
| 4 | **Normaliser `analyst_estimates` et `price_target`** *(nouveau)* | Débloque le cron **et** le MCP. |
| 5 | **Cron estimate revisions** | Une fois 4 fait et la décision scheduler prise. |
| 6 | **MCP server**, lecture seule | Une fois les contrats stables. |

L'item 4 n'est pas dans la roadmap actuelle. Il n'est pas gros — deux
normalizers sur le modèle des cinq existants — et il conditionne deux items sur
cinq de la file courte.

### 5.3 Prérequis manquants — trois décisions à prendre avant du code

**P1 — Le périmètre du cron d'estimations.** 4 tickers du portefeuille ? Les
positions plus une watchlist ? Les 7 266 émetteurs de l'univers ? L'écart de
coût entre le premier et le dernier est de trois ordres de grandeur en appels
FMP. Cette décision ne se déduit pas du code.

**P2 — Le mécanisme d'ordonnancement.** A (service Railway dédié), B
(ordonnanceur dans le process web) ou C (déclencheur externe versionné). Chacun
a un coût de configuration hors dépôt ou un risque d'exécution. Je recommande
A, en écrivant la configuration dans `CLAUDE.md` puisqu'elle vivra hors du
dépôt.

**P3 — La clé EIA.** L'API v2 exige une clé gratuite. C'est la première source
du dépôt à imposer une inscription pour une donnée publique. À obtenir avant la
Phase 0, sinon la Phase 0 ne peut rien mesurer.

### 5.4 Dettes non bloquantes, par ordre d'urgence décroissante

**D1 — Trois pins manquants ou trop larges (É7, É8, edgartools).**
`pandas>=2.0` résout en 3.0.5 ; `numpy` est importé directement et non déclaré ;
`edgartools~=5.36` a résolu en 5.49.0, treize mineures plus loin, alors que
`CLAUDE.md` documente des **détails d'implémentation** d'edgartools comme
acquis — et que les tests qui les verrouillent portent `pytestmark =
pytest.mark.network`, donc sont **déselectionnés** du run par défaut. Rien ne
préviendrait d'une régression.

L'ironie est utile à voir : #29 a pinné l'interpréteur en expliquant qu'« any
package with compiled wheels (cp313) would follow it silently ». Les paquets
qui suivraient silencieusement sont pandas, numpy, pyarrow et scipy — et trois
d'entre eux ne sont pas pinnés. Le raisonnement de #29 est juste et n'a été
appliqué qu'à moitié. **≈ 3 lignes de `requirements.txt`.** C'est la meilleure
minute de travail disponible dans les deux dépôts.

**D2 — É4, les deux sources de change.** 1,01 % d'écart sur le même
portefeuille le même jour. Les deux chiffres sont défendables, l'incohérence
n'est écrite nulle part. Le chantier — unifier `/summary` sur `ECBService` — est
à dépendance constante et exige un bump de `SUMMARY_SHAPE_VERSION`. Si le
choix est de **garder** les deux sources, alors c'est `CLAUDE.md` qui doit le
dire, comme il dit déjà la divergence de prix.

**D3 — Alembic (L2).** La lib est présente et inerte. `transactions` est la
seule table non reconstructible et n'a aucun chemin de migration. L'état actuel
donne l'illusion d'un filet. Trancher dans un sens ou dans l'autre.

**D4 — Le front n'a ni tests, ni typage, ni linter.** Son `CLAUDE.md` l'assume
(« Verification is done by running `npm run dev` and looking at the page »), et
c'est un choix cohérent pour un outil personnel. Mais É3 et É6 sont deux
défauts front qu'un test unitaire sur `src/utils/tickerData.js` aurait
attrapés — ce fichier est de la logique pure, sans DOM, exactement le genre de
code qui se teste sans infrastructure. Avis : pas un chantier de test complet,
juste **un runner et une poignée de tests sur `utils/`**, le jour où l'un de
ces fichiers sera retouché.

**D5 — Bundle front monolithique (L7).** 1,13 Mo de JS en un chunk, deux
moteurs de graphiques téléchargés par toute page. Confort, pas correction.

### 5.5 Ce qui va bien, et qu'il faut dire

Le rapport liste des écarts parce que c'est ce qui m'était demandé. Il serait
malhonnête de laisser croire que c'est l'état général du dépôt.

- **596 tests offline verts en 103 s**, sur de la logique pure testée avec des
  fixtures issues de mesures réelles. Zéro mock de source, conformément à la
  doctrine.
- **Les deux moteurs GARCH rendent le même chiffre au dernier bit** entre
  `/ticker/EOG/volatility` et `/portfolio/risk`. La factorisation tient.
- **Les correctifs #32 et #33 sont vérifiables depuis l'extérieur** : la
  diagonale vaut 1.0, le bloc `pricing` dit son mode, les lignes portent leur
  `price_priced_at`. Un correctif dont on peut vérifier l'effet sur la
  production sans lire le code est un correctif bien fait.
- **Les imports paresseux tiennent leur promesse** — mesuré : ni `arch`, ni
  `edgar`, ni `scipy`, ni `statsmodels` dans `sys.modules` après
  `import app.main`. Les décisions de `CLAUDE.md` ne sont pas que des
  intentions.
- **La doctrine `null ≠ 0` est appliquée avec discernement**, y compris là où
  elle s'inverse : `coerce_disclosed` transforme les zéros du legacy en `null`,
  `coerce_money` garde le zéro d'un salaire. C'est le signe d'une règle
  comprise plutôt que récitée.
- **Les endpoints de production répondent entre 0,07 s et 1,92 s**, très en
  dessous du timeout front de 20 s.

Le dépôt est en bon état. Les écarts relevés sont, sans exception, des travaux
**inachevés** plutôt que mal faits — la datation des prix faite sur une source
sur trois, la normalisation faite sur cinq familles sur sept, le pin des
versions fait sur l'interpréteur mais pas sur les paquets. C'est un profil de
dette sain : elle se solde par de petits diffs, pas par des réécritures.

---

## Arrêt

Rapport terminé. Conformément à la mission : **aucun retrait, aucune
installation, aucun code, aucun merge.** Les verdicts de libs (partie 2), les
verdicts de catalogue (partie 3) et l'ordre de roadmap proposé (partie 5.2)
sont des **propositions d'exécutant**, à arrêter par Daoudi et l'architecte.

Trois questions sur lesquelles je n'ai pas tranché et qui vous reviennent :

1. **`pyxirr` (É1)** — annoncé intégré, il n'existe pas. Chantier à ouvrir, ou
   simple correction de la liste du catalogue ?
2. **É4, les deux sources de change** — unifier `/summary` sur l'ECB, ou
   documenter la divergence comme assumée ?
3. **L'item 4 que je propose d'insérer** (normaliser `analyst_estimates` et
   `price_target`) — il débloque le cron et le MCP. Entre-t-il dans la file
   courte, ou reste-t-il une dette acceptée ?

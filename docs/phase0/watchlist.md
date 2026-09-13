# Phase 0 — l'onglet WATCHLIST du portefeuille

**Date des mesures** : 2026-09-13, 12:45 → 14:20 UTC.
**Base de code** : `main` à `ebfec0d`. Aucun déploiement en cours.
**Périmètre** : lecture et mesure seules. Aucune ligne de code de production,
aucune PR de code. Sondes `GET` sur la production (`/api/v1/health`, outils MCP
en lecture) et `SELECT` / `EXPLAIN ANALYZE` sur la base de production via le
proxy Railway. **Aucun `POST`, `PUT`, `DELETE`, aucune écriture, aucun
`create_all`** — l'application n'a volontairement pas été démarrée en local
contre la base de prod, parce que `init_db` y aurait *supprimé et recréé*
`oauth_authorization_codes` et `oauth_tokens` si elles étaient vides
(`app/db/database.py:_RECREATED_WHEN_EMPTY`), ce qui aurait déconnecté le
connecteur claude.ai. Les coûts fournisseur ont donc été mesurés en appelant
`yfinance` directement, hors application.

**Objet** : chiffrer la demande produit — un onglet WATCHLIST dans le
portefeuille, avec barre de recherche sur l'univers, ajout aux favoris
persistants, tableau à colonnes, et au-dessus une courbe comparative sur 1 an
(titres suivis + S&P 500 + courbe du portefeuille). Souhaits complémentaires :
volatilité et calendrier des publications.

---

## 0. Résumé exécutif

| Question | Réponse mesurée |
|---|---|
| La recherche existe-t-elle déjà ? | **Oui, entièrement.** `GET /api/v1/screener?q=…` cherche symbole **et** nom, classe par pertinence, et le front l'appelle déjà (`SymbolAutocomplete.jsx`). **Zéro ligne à écrire.** |
| Combien coûte-t-elle ? | **~150 ms de Postgres**, dont **106 ms pour le seul comptage** et 43 ms pour la page. Parcours séquentiel parallèle sur 112 671 lignes, mesuré à l'`EXPLAIN ANALYZE` |
| Une table neuve est-elle risquée ? | **Non, et c'est prouvé en production.** `halal_status` et `portfolio_settings` sont nées exactement ainsi. `create_all` ne crée que ce qui manque |
| Quelle est la colonne la moins chère ? | **Six colonnes pour un seul appel réseau** : prix, variation jour, 1 mois, 1 an, haut/bas 52 s. et position dans la bande sortent toutes de `history(1y)` — **0,44 s pour 25 titres** |
| Quelle est la plus chère ? | **Le calendrier des publications : 3,75 s pour 25 titres**, soit 8,5× le panier des six colonnes ci-dessus, pour **une** colonne |
| La volatilité GARCH est-elle tenable ? | **Oui, contre toute attente** : 0,6 s de réseau pour 10 × 5 ans d'historique, puis **~25 ms de fit par titre**. Mais **TTAN rend `null`** — 437 séances contre 1 000 requises |
| La courbe comparative est-elle servable telle quelle ? | **Non.** Trois unités incompatibles mesurées le même jour : AIXA.DE à **37,54 €**, CRWD à **206,74 $**, ^GSPC à **7 656,98 points**. Sans rebasage base 100, le graphe est illisible |
| La courbe du portefeuille tient-elle sur 1 an ? | **Non : 137 séances, du 2026-03-03 au 2026-09-11.** Six mois, pas douze. Et elle monte quand on verse — la rebaser base 100 la ferait lire comme une performance |
| Y a-t-il une source S&P 500 ? | **Oui, `^GSPC` via yfinance** (`YAHOO_INDICES`), 251 séances sur 1 an, 115 ms. **Le benchmark du portefeuille n'est PAS le S&P 500** : c'est `ISDW.L`, MSCI World Islamic |
| Le statut halal est-il affichable ? | **Oui sans mentir** — l'endpoint distingue déjà « jamais vérifié » de « non conforme ». **Mais la table est VIDE en production (0 ligne)** : aujourd'hui, 100 % des lignes afficheraient « jamais vérifié » |
| Le pire piège ? | **L'identité du symbole.** `AIXA` — position réellement détenue — **n'existe pas dans `universe`**. Une watchlist alimentée par la recherche stockera `AIXA.DE`, que ni `transactions` ni `halal_status` ne connaissent |
| Recommandation | **Découpage en 4 PR. La PR 1 ne porte que la persistance + six colonnes + la recherche déjà existante.** La courbe comparative est repoussée en PR 3 et **redéfinie**, le calendrier des publications en PR 4 ou abandonné |

**La mesure qui décide du découpage** : un seul appel `history(1y)` par titre
rend six colonnes ET la série d'un an nécessaire au graphe. Tout le reste —
PER, rendement, volatilité, prochaine publication — coûte **un appel réseau
supplémentaire par titre et par colonne**, sans rien partager. Le tableau utile
n'est donc pas « toutes les colonnes en une fois », c'est « la colonne gratuite
d'abord, les payantes une par une ».

---

## 1. L'UNIVERS DE RECHERCHE — il est déjà là, et il est déjà bon

### 1.1 La source

`GET /api/v1/screener` (`app/routes/screener.py`), servi **100 % depuis
Postgres, zéro appel réseau externe au runtime**. Deux tables :

| table | nature | lignes mesurées |
|---|---|---|
| `universe` | FinanceDatabase, couche de **découverte** | **112 671** |
| `financial_metrics` | ratios calculés depuis le bulk XBRL SEC | **6 985** |

```
universe_count      112 671
universe_live       102 268   (delisted = false)
universe_us          29 975   (country = 'United States')
financial_metrics     6 985
halal_status              0
transactions             46   (10 tickers distincts)
```

Champs servis par ligne (`LIST_COLUMNS` + `METRIC_LIST_COLUMNS`) : `symbol`,
`name`, `sector`, `industry`, `country`, `market_cap`, `exchange`, `mic`, puis
`fiscal_year`, `fiscal_period_end`, `roe`, `roa`, `net_margin`,
`operating_margin`, `lt_debt_to_equity`, `current_ratio`, `revenue_cagr_3y`,
`revenue_cagr_5y`, `net_income_cagr_3y`.

Rappel de doctrine, qui contraint ce qu'une watchlist peut afficher :
`universe.market_cap` est une **catégorie textuelle** (« Large Cap »), pas un
montant, et son GICS est approximé par la communauté. Aucun de ces champs ne
doit alimenter un calcul. Ils décrivent, ils ne mesurent pas.

### 1.2 La recherche par nom/ticker existe — et elle est déjà branchée

`build_search_filter` (`screener.py:184`) : `ILIKE '%terme%'` sur `symbol` **OU**
`name`, casse indifférente, avec `%`, `_` et `\` neutralisés pour qu'un `%`
tapé ne devienne pas un joker.

`build_relevance_order` (`screener.py:204`) classe en quatre rangs — symbole
exact, symbole préfixe, nom préfixe, reste — puis départage par place secondaire
allemande, longueur de symbole, et symbole. C'est ce classement qui rend la
recherche utilisable : mesuré ci-dessous, **19 lignes de l'univers portent
« AIXTRON » dans leur nom**.

Et les deux défauts implicites (`country=United States`, places US) **tombent
dès qu'il y a un `q`** (`screener.py:346`), sans quoi `q=AIXA` rendrait vide.

Le front l'appelle déjà : `src/components/portfolio/SymbolAutocomplete.jsx` via
le hook `useSymbolSearch`. Son propre docstring pose déjà le problème d'identité
du §2.4 : « Choisir « AIXTRON SE » sur XETRA saisit `AIXA.DE`, pas `AIXA` ».

**Conclusion §1 : il n'y a rien à écrire pour la recherche. Ni endpoint, ni
composant.**

### 1.3 La latence, mesurée

`EXPLAIN (ANALYZE, BUFFERS)` sur la base de production, requête de page,
terme `aixtron` :

```
Limit  (cost=22892.85..23064.59 rows=25) (actual time=40.522..43.052 rows=19)
  ->  Nested Loop Left Join
        ->  Gather Merge   Workers Launched: 2
              ->  Sort   Sort Method: quicksort  Memory: 26kB
                    ->  Parallel Seq Scan on universe u  (actual time=2.810..38.223)
                          Filter: ((NOT delisted) AND ((symbol ~~* '%aixtron%') OR (name ~~* '%aixtron%')))
                          Rows Removed by Filter: 37551
        ->  Index Scan using financial_metrics_pkey  (loops=19)
Execution Time: 43.085 ms
```

Les quatre requêtes que fait **chaque** appel `/screener`, temps serveur mesuré :

| requête | temps serveur | commentaire |
|---|---|---|
| `count(*)` avec les mêmes filtres | **106 ms** | le poste de coût principal |
| la page (`LIMIT 25`) | **43 ms** | parcours parallèle + tri |
| `read_snapshot` | 0,02 ms | |
| `read_metrics_snapshot` | 0,11 ms | |
| **total Postgres** | **~150 ms** | |

Aller-retour complet depuis ce poste (proxy Railway, RTT médian mesuré 21 ms) :

| terme | résultats | count | page | somme |
|---|---:|---:|---:|---:|
| `a` | 84 867 | 126 ms | 108 ms | 234 ms |
| `ai` | 4 962 | 131 ms | 73 ms | 204 ms |
| `aix` | 49 | 127 ms | 64 ms | 191 ms |
| `aixtron` | 19 | 134 ms | 77 ms | 211 ms |
| `AAPL` | 12 | 127 ms | 67 ms | 195 ms |
| `apple` | 46 | 123 ms | 65 ms | 188 ms |
| `rio` | 658 | 117 ms | 66 ms | 183 ms |
| `tmdx` | 2 | 121 ms | 64 ms | 185 ms |

**La latence ne dépend pas du nombre de résultats** : c'est un parcours
séquentiel de toute façon. Un terme d'une lettre coûte le même prix qu'un terme
de sept. `name` n'est pas indexé, et c'est assumé dans le code.

**Ce qu'il faut en retenir pour la watchlist** : ~200 ms par frappe est correct
pour une autocomplétion débouncée, et **le comptage représente 70 % du coût
pour une information qu'une barre de recherche n'affiche pas**. Si la watchlist
veut une recherche plus vive, le levier mesuré n'est pas un index, c'est de ne
pas compter — mais c'est un changement du contrat de `/screener`, donc hors
PR 1.

---

## 2. LA PERSISTANCE — une table neuve, et c'est déjà arrivé deux fois

### 2.1 `create_all` crée bien une table neuve, et c'est vérifié en production

`app/db/database.py:init_db` fait `Base.metadata.create_all`, dont le
`checkfirst` par défaut **ne crée que les tables manquantes**. Une table neuve
naît donc au boot, sans migration.

Ce n'est pas une déduction de lecture : `information_schema` sur la base de
production rend aujourd'hui

```
analyst_estimates_capture, analyst_estimates_snapshot, financial_metrics,
halal_status, oauth_authorization_codes, oauth_tokens, portfolio_settings,
thirteenf_breadth, transactions, universe
```

`portfolio_settings` et `halal_status` sont arrivées exactement par ce chemin,
et leurs docstrings le disent. **Le mécanisme est prouvé en prod, pas supposé.**

Le risque pour l'existant est nul **à une condition** : ne pas ajouter la
nouvelle table à `_RECREATED_WHEN_EMPTY`. Ce tuple ne contient que
`transactions`, `oauth_authorization_codes` et `oauth_tokens` ; une table
absente du tuple n'est **jamais** inspectée ni supprimée au boot. L'y mettre
ferait perdre les favoris le jour où la table serait momentanément vide.

**Le vrai risque, celui qui ne se voit qu'en production** : `create_all` ne
touche jamais une table qui existe déjà. **Une colonne ajoutée après coup n'est
jamais émise**, et le défaut apparaît à la première écriture sous la forme
d'une colonne inconnue. C'est mot pour mot l'avertissement de `HalalStatus`.
Corollaire : **le schéma de la watchlist doit être complet du premier coup**, et
il faut un champ de texte libre pour absorber ce qui n'a pas été prévu.

### 2.2 Modèle proposé

```python
class WatchlistItem(Base):
    """Un titre suivi. Une ligne = un symbole que l'utilisateur a mis en favori.

    Table NEUVE : `create_all` la crée au boot, comme `portfolio_settings` et
    `halal_status` avant elle. NE PAS l'ajouter à `_RECREATED_WHEN_EMPTY` —
    une watchlist vide est un état normal, pas une table à recréer.

    Aucune jointure SQL vers `transactions` : les deux tables ne parlent pas la
    même langue de symboles (cf. §2.4), et une clé étrangère figerait une
    équivalence qui n'existe pas.
    """

    __tablename__ = "watchlist"

    # Le symbole tel que `universe` le porte — c'est de là qu'il vient, et
    # c'est la seule forme dont on sache qu'elle désigne une ligne cotée.
    # PAS la forme portefeuille : `AIXA` n'existe pas dans `universe`.
    symbol = Column(String, primary_key=True)

    # Copiés au moment de l'ajout, jamais rafraîchis. Ce ne sont pas des
    # données vivantes, c'est ce que l'utilisateur a vu quand il a cliqué —
    # un émetteur renommé ou un symbole réattribué se repère en comparant.
    company = Column(String, nullable=True)
    mic = Column(String, nullable=True)

    # Quand le titre a été mis en favori. Sert l'ordre d'affichage par défaut
    # et rien d'autre.
    added_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    # Rang manuel, NULLABLE. `null` ≠ 0 : `null` = « jamais rangé », `0` =
    # « premier ». Un défaut à 0 rendrait les deux indiscernables et ferait
    # apparaître un classement que personne n'a posé.
    sort_order = Column(Integer, nullable=True)

    # Texte libre, présent dès la v1 : c'est la soupape de sécurité imposée
    # par l'absence d'Alembic (cf. docstring de HalalStatus).
    notes = Column(Text, nullable=True)
```

**La contrainte d'unicité est la clé primaire elle-même.** `symbol` en
`primary_key` suffit : un portefeuille, un porteur, il n'y a pas
d'authentification et donc pas de second utilisateur à distinguer — même
raisonnement, et même phrase, que `PortfolioSettings`. Le jour où il y en
aurait un, c'est une colonne de plus dans une clé composite, pas une refonte.

**Pas de colonne `target_price`, `alert_threshold` ni `tags` dans la v1.** Elles
seraient des champs que personne n'a demandés, et `notes` absorbe le cas d'usage
en attendant qu'il soit formulé.

### 2.3 Les endpoints d'écriture — le précédent existe, et il est nommé

La watchlist a besoin d'écrire, ce que ni `halal_status` ni `universe` ne font.
Le précédent est `PUT /api/v1/portfolio/dca/target` (`portfolio.py:809`) :
écriture derrière la clé partagée, **volontairement hors MCP** — « les outils
MCP sont en lecture seule par construction ».

La watchlist doit suivre exactement ce précédent :

| verbe | chemin | MCP |
|---|---|---|
| `GET` | `/api/v1/portfolio/watchlist` | **oui**, lecture |
| `POST` | `/api/v1/portfolio/watchlist` | **non** |
| `DELETE` | `/api/v1/portfolio/watchlist/{symbol}` | **non** |

L'objection « la clé partagée n'est pas une authentification » (elle part en
clair dans le bundle du front) **ne s'applique pas ici comme elle s'applique au
halal**. L'argument de `halal.py` est que le coût d'une écriture fausse est un
verdict religieux faux. Le coût d'une écriture fausse sur la watchlist est une
ligne de trop dans une liste de favoris, effaçable en un clic. Les deux
décisions sont justes, chacune pour sa donnée — et c'est pourquoi la seconde
doit être écrite à côté de la première plutôt que de paraître la contredire.

### 2.4 LE PIÈGE — un symbole de watchlist n'est pas un symbole de portefeuille

C'est le constat le plus lourd de cette Phase 0, et il est déjà documenté :
`docs/phase0/identite_symbole.md` (2026-09-07). Remesuré aujourd'hui :

| ticker `transactions` | présent dans `universe` ? | ce que `universe` porte |
|---|---|---|
| **`AIXA`** | **NON** | — |
| `AIXA.DE` | oui | AIXTRON SE, XETR |
| `CRWD` | oui | CrowdStrike Holdings, Inc. Class A, XNAS |
| `EOG` | oui | EOG Resources, Inc., XNYS |
| `NVO` | oui | Novo Nordisk A/S, XNYS |
| `RIO` | oui | Rio Tinto plc, XNYS |
| `TMDX` | oui | TransMedics Group, Inc., XNAS |
| `TTAN` | oui | ServiceTitan Inc. Class A, XNAS |
| `VOXR` | oui | Vox Royalty Corp., XNAS |

Et « AIXTRON » occupe **19 lignes** de l'univers :

```
AIIXY  AIXXF  AIX2.F  AIXA.F  AIXN.F  0NP9.IL  AIXA.BE  AIXA.DE  AIXA.DU
AIXA.HA  AIXA.HM  AIXA.MU  AIXA.SG  AIXA.TI  AIXN.DE  AIXT.VI  MI56.VI
MI57.VI  AIXAD.XC
```

Le pont existe mais il est **unidirectionnel et manuel** :
`app/services/ticker_mapping.py` contient **une seule entrée**,
`{"AIXA": "AIXA.DE"}`, qui sert uniquement à aller chercher un prix. Il ne sait
pas remonter de `AIXA.DE` vers `AIXA`, et il ne le saura pas sans référentiel.

**Conséquence directe sur la demande** : « un ticker de la watchlist devient une
position ouverte » n'est **pas détectable** aujourd'hui pour le seul titre du
portefeuille où la question se pose. Un `AIXA.DE` en watchlist et un `AIXA` en
position ne se rencontrent jamais.

### 2.5 Que faire quand un titre suivi devient une position — les trois réponses

| option | ce que ça fait | coût | verdict |
|---|---|---|---|
| **Retrait automatique** | la ligne disparaît de la watchlist dès qu'une position s'ouvre | jointure sur les positions calculées + résolution d'identité | **NON.** Détruire une saisie de l'utilisateur sur la foi d'une équivalence de symboles qui échoue sur 1 titre sur 9 |
| **Marquage** | la ligne reste, un badge « détenu » | une lecture de `/portfolio/summary` ou de `transactions` + la même résolution d'identité | **PLUS TARD.** Utile, mais faux sur `AIXA` tant que le §2.4 n'est pas tranché — et un badge absent se lit « pas détenu », ce qui serait un mensonge |
| **Rien** | les deux listes cohabitent | zéro | **OUI pour la PR 1** |

**Recommandation : rien, et le dire.** Une watchlist et un portefeuille sont
deux listes à deux usages ; rien n'interdit de suivre un titre qu'on détient
déjà. Le marquage devient honnête le jour où l'identité des symboles est
tranchée — c'est le chantier N4 déjà nommé dans `SymbolAutocomplete.jsx`, pas
celui-ci.

Note de périmètre respectée : **aucune écriture, aucune lecture et aucune
jointure vers `transactions`** dans le modèle proposé. Le §2.5 est précisément
ce qui permet de tenir cette contrainte sans perdre de fonctionnalité demandée.

---

## 3. LES COLONNES — le chiffrage

### 3.1 La mesure qui structure tout : quatre paniers, pas dix colonnes

Les dix colonnes candidates ne coûtent pas dix appels : elles se regroupent en
**quatre paniers** selon l'appel fournisseur qui les sert. Mesuré à froid,
8 requêtes en parallèle, `yfinance` appelé directement (chemin de repli
universel, sans clé ; en production FMP passe d'abord sur `quote` et `ratios`) :

| panier | appel par titre | colonnes rendues | N=10 | N=25 |
|---|---|---|---:|---:|
| **1** | `history(period="1y")` | prix, variation jour, 1 mois, **1 an**, haut/bas 52 s., position dans la bande, **+ la série du graphe** | **0,25 s** | **0,44 s** |
| **2** | `.info` (`get_quote_snapshot`) | PER (`trailingPE`), rendement du dividende | 0,81 s | 1,30 s |
| **3** | `get_earnings_dates` | prochaine publication | **2,13 s** | **3,75 s** |
| **4** | `history(period="5y")` + fit GARCH | volatilité | 2,13 s* | 1,41 s* |
| | **les 4 paniers, l'un après l'autre** | | 5,32 s | 6,91 s |
| | **les 4 paniers en parallèle** | | **2,04 s** | **4,79 s** |

\* Le panier 4 à N=25 mesure plus vite qu'à N=10 parce que les dix premiers
symboles étaient déjà chauds côté `yfinance` dans le même processus. **La mesure
honnête du panier 4 est celle de N=10 : ~2,1 s pour dix titres à froid.**

Chaque ligne de ce tableau est **un appel réseau par titre**. Il n'existe
aucun endpoint groupé dans le dépôt : `grep` sur `app/routes/` ne rend aucun
paramètre `symbols` pluriel. Une watchlist de 25 titres qui veut les quatre
paniers, c'est **100 appels fournisseur**.

### 3.2 Colonne par colonne

| colonne | source | service / endpoint existant | TTL applicable | appels réseau pour N titres |
|---|---|---|---|---|
| **Prix** | yfinance `.info` (FMP d'abord en prod) | `GET /ticker/{s}/quote`, `yfinance_service.get_quote_snapshot` | **`quote` = 60 s** | **N** — cf. l'avertissement §3.3 |
| **Variation jour** | dérivée de `history(1y)` | `markets_enrichment.build_enriched_quote` | `ohlcv_daily` = 24 h | **0** si le panier 1 est déjà pris |
| **Variation 1 mois** | idem, `compute_perf_n_back(values, 22)` | idem | idem | **0** |
| **Variation 1 an** | idem, premier vs dernier point | idem | idem | **0** |
| **Distance au plus-haut 52 s.** | idem, `compute_52w_position` | idem | idem | **0** |
| **PER** | yfinance `.info.trailingPE`, ou FMP `/ratios` | `GET /ticker/{s}/ratios` | **`quote` = 60 s** (déjà corrigé dans le dépôt : « un PER d'il y a une semaine sur un titre qui a bougé de 10 % est faux, pas approximatif ») | **N** |
| **Rendement du dividende** | yfinance `.info.dividendYield`, même blob que le PER | `GET /ticker/{s}/ratios` | `quote` = 60 s | **0 de plus que le PER** |
| **Volatilité GARCH** | 5 ans d'historique + fit `arch` | `GET /ticker/{s}/volatility`, `risk.compute_ticker_volatility` | **`risk` = 7 j**, clé portant `as_of` = dernière séance close | **N** |
| **Prochaine publication** | Finnhub (US) → FMP ; yfinance hors app | `GET /ticker/{s}/earnings-calendar` | `earnings_calendar` = 1 h | **N** |
| **Statut halal** | `halal_status`, SAISIE MANUELLE | `GET /ticker/{s}/halal` | aucun — lecture SQL directe | **0 réseau**, **N requêtes SQL** (ou 1 `IN (...)`) |

### 3.3 L'avertissement qui décide de la forme du payload

Le panier 1 est presque gratuit et rend le prix. **Il ne faut pas servir ce
prix comme un prix.**

`app/config.py` est explicite : `"quote": 60` est « le TTL que doit prendre
TOUT prix servi, d'où qu'il vienne », et la raison est un incident mesuré —
un prix servi sous la clé `profile` (7 jours) a rendu les clôtures du 14/08
jusqu'au 20/08, **AIXA à 41,27 contre 37,30, soit +10,6 % sur la ligne**.

Le namespace du panier 1 est `history_1y_1d`, TTL `ohlcv_daily` = **86 400 s**.
Servir son dernier point dans une colonne « Prix » reproduirait exactement cet
incident, à l'échelle de toute la watchlist.

**Deux sorties, et il faut en choisir une explicitement :**

1. **Nommer la colonne pour ce qu'elle est** — `dernière clôture` + sa date,
   pas `prix`. Coût : **zéro appel**. C'est la doctrine « aucune source ne ment
   sur son nom » appliquée à une colonne.
2. **Servir un vrai prix** — un appel `quote` par titre, TTL 60 s. Coût :
   **N appels**, soit le panier 2 (1,30 s pour 25 titres, qui rend aussi PER et
   rendement).

**Recommandation : l'option 1 en PR 1.** Une watchlist est une liste de veille,
pas un carnet d'ordres ; une clôture datée y est honnête, et elle est gratuite.

### 3.4 La volatilité GARCH — moins chère que prévu, mais elle rend `null`

Mesuré avec les fonctions réelles de `app/services/risk.py`
(`LOOKBACK_PERIOD = "5y"`, `MIN_SESSIONS_GARCH = 1000`) :

```
10 × history(5y) en parallèle : 0,59 s de mur
  AIXA.DE 1274 séances   CRWD 1255   EOG 1255   NVO 1255   RIO 1255
  TMDX 1255   TTAN  437   VOXR 1255   NVDA 1255   AAPL 1255

import arch (une fois par process) : 1 848 ms   ← d'où l'import paresseux
fit GARCH : 18 à 44 ms par titre, 0,21 s au total pour 10 titres
```

Le fit n'est pas le coût. Le coût est l'historique, et il est modeste.

**Mais TTAN rend `degraded_reason: "insufficient_history"`** — 437 séances
contre 1 000 requises. Ce n'est pas un défaut à contourner : servir un GARCH sur
437 séances servirait du bruit avec un intervalle de confiance implicite. La
colonne doit donc afficher **`null`, et non 0**, et la watchlist doit pouvoir
dire *pourquoi* — `insufficient_history` n'est pas `degenerate_fit`.

Sur un portefeuille de 9 titres, **1 sur 9 est déjà concerné**. Sur une
watchlist nourrie par la recherche libre — donc riche en introductions récentes
et en lignes secondaires — la proportion sera plus haute, pas plus basse.

Cache : la clé porte `as_of` (dernière séance close **du marché du ticker**) et
le TTL `risk` vaut 7 jours. Une watchlist rechargée dix fois dans la journée ne
paie qu'une fois par titre et par séance. **C'est la colonne chère qui se cache
le mieux.**

### 3.5 Le calendrier des publications — la colonne à refuser en PR 1

**3,75 s pour 25 titres, pour une colonne.** C'est 8,5× le panier 1, qui en rend
six plus la série du graphe. Détail mesuré (chemin yfinance) :

```
AIXA.DE 2026-10-29   CRWD 2026-12-01   EOG 2026-11-05   NVO 2026-11-04
RIO 2027-02-18       TMDX 2026-10-29   TTAN 2026-12-03  VOXR 2026-11-11
NVDA 2026-11-17      AAPL 2026-10-29
```

Trois choses à savoir avant de la chiffrer plus loin :

1. **En production, ce n'est pas ce chemin.** `GET /ticker/{s}/earnings-calendar`
   route Finnhub → FMP, et **Finnhub est explicitement sauté pour un ticker non
   US** (`ticker.py:971`). Une watchlist d'européens tombe donc sur FMP, dont la
   couverture hors US est celle que le dépôt documente ailleurs comme
   irrégulière.
2. **TTL 1 h.** Pour une date qui bouge quelques fois par an, c'est un TTL de
   confort, pas de fraîcheur — et il fait repayer les N appels toutes les heures.
3. La valeur produit est réelle mais **elle n'a pas besoin d'être une colonne**.
   Un panneau « prochaines publications des titres suivis », chargé à la
   demande, rend le même service pour le même coût mais **hors du chemin
   critique du tableau**.

**Recommandation : hors PR 1, et en panneau séparé plutôt qu'en colonne.**

### 3.6 Conclusion : ce qui est servable en une page

| | colonnes | coût mesuré à N=25 | verdict |
|---|---|---|---|
| **Servable, et presque gratuit** | dernière clôture (datée), variation jour, 1 mois, 1 an, haut/bas 52 s., position dans la bande | **0,44 s**, 25 appels, cache 24 h | **PR 1** |
| **Servable, un appel de plus** | PER, rendement du dividende | **1,30 s**, 25 appels, cache 60 s | **PR 2** |
| **Servable, bien caché** | volatilité GARCH (`null` assumé) | **~2,1 s à froid**, cache 7 j par séance | **PR 2** |
| **Servable sans réseau** | statut halal | 1 requête SQL groupée | **PR 1**, cf. §5 |
| **Pas en colonne** | prochaine publication | **3,75 s** pour une colonne | **PR 4 ou abandon** |

**Le plafond honnête d'une page est de 25 titres**, et il est fixé par le
panier 3, pas par les autres. Sans lui, 25 titres coûtent **1,74 s à froid** et
quasiment rien à chaud.

---

## 4. LA COURBE COMPARATIVE — la demande n'est pas réalisable telle quelle

### 4.1 Ce qui existe

| brique | endpoint | ce qu'elle sert | mesuré |
|---|---|---|---|
| courbe du portefeuille | `GET /api/v1/portfolio/history` | valeur **en EUR**, une valeur par séance | **137 points**, 2026-03-03 → 2026-09-11, 9 tickers, `period_requested: "1y"` |
| comparatif existant | `GET /api/v1/portfolio/benchmark` | les **mêmes flux aux mêmes dates** placés dans un ETF | benchmark = **`ISDW.L`**, MSCI World Islamic, **pas le S&P 500** |
| indice | `yfinance_service.YAHOO_INDICES["SP500"] = "^GSPC"` | snapshot via `/api/v1/markets/indices` | `^GSPC` : **251 séances sur 1 an, 115 ms** |
| série d'un titre | `yfinance_service.get_history(period="1y")` | clôtures | **0,44 s pour 25 titres** |

Il n'existe **aucun endpoint qui serve une série longue d'indice** :
`/markets/indices` sert un instantané enrichi (perfs, 52 semaines, sparkline
30 jours), pas une courbe d'un an. La série existe côté service
(`_sync_fetch_market_history` prend déjà `period="1y"`), elle n'est simplement
pas exposée.

### 4.2 Le problème d'échelle, mesuré

Trois clôtures du même jour :

```
AIXA.DE     37,54  EUR
CRWD       206,74  USD
^GSPC    7 656,98  points
portefeuille  295,01 EUR   (dernier point de /portfolio/history)
```

Tracées ensemble en valeur absolue, les trois premières courbes sont trois
lignes plates au bas d'un graphe dont l'axe est réglé sur 7 657. **La demande,
prise au mot, produit un graphe illisible.** Le rebasage base 100 n'est pas une
finition, c'est la condition d'existence du graphe.

### 4.3 Le problème qui ne se règle pas par un rebasage

**La courbe du portefeuille n'est pas une performance.** Son propre payload le
dit : « elle monte quand on verse et descend quand on retire ». Mesuré, elle
passe de 71,29 € à 295,01 € — l'essentiel venant des versements, pas des cours.

Rebasée base 100 à côté de titres et d'un indice, elle afficherait **+314 %** et
serait lue comme une performance de 314 %. **Ce serait le faux vert que le dépôt
proscrit partout ailleurs**, et il serait au centre de l'écran.

Deuxième obstacle, indépendant : **la courbe ne couvre pas un an.** 137 séances
du 2026-03-03 au 2026-09-11, contre 251 pour `^GSPC`. Sur les 114 premières
séances de la fenêtre, il n'y a rien à tracer.

**Trois issues, et il faut en choisir une :**

| issue | ce qu'on trace | honnête ? |
|---|---|---|
| **A** — sortir le portefeuille du graphe | titres suivis + `^GSPC`, base 100 sur 1 an | **oui**, et c'est la seule qui ne demande aucune arbitrage |
| **B** — tracer la courbe existante sur son axe propre, à droite, en EUR | valeur en EUR, non rebasée | **oui**, mais deux axes sur un même graphe se lisent mal |
| **C** — tracer un **rendement** du portefeuille | il faudrait le construire : `/summary` sert un `xirr`, pas une série | **coûteux** : c'est un chantier à part entière, pas une colonne de graphe |

**Recommandation : A en PR 3.** La comparaison portefeuille / référence existe
déjà, ailleurs, et honnêtement : c'est `/portfolio/benchmark`, flux pour flux,
avec ses `caveats`. Il n'y a pas à la refaire moins bien dans la watchlist.

### 4.4 Le calendrier : UNION, et la règle s'applique bien ici

Mesuré sur 26 séries d'un an (25 titres + `^GSPC`) :

```
UNION        = 258 séances
INTERSECTION = 246 séances
perte de l'intersection = 4,7 %

^GSPC et les 23 titres US : 251 séances
AIXA.DE (XETR) : 253     ASML.AS (XAMS) : 255
```

**4,7 %**, à comparer aux **4,9 %** mesurés par `portfolio_history` sur son
propre portefeuille. Le phénomène est le même — jours fériés XETRA, NYSE et
Euronext non alignés — et la réponse doit être la même : **UNION avec report de
la dernière clôture connue**, borné et signalé.

`/portfolio/risk` intersecte, et il a raison **pour une covariance** : un
rendement n'existe pas sans ses deux bornes. Un graphe comparatif n'a pas cette
contrainte — une courbe vaut quelque chose tous les jours où sa place cote.
C'est exactement l'arbitrage déjà tranché en D4, et il se transpose sans
discussion.

**La règle de change vers l'arrière ne s'applique PAS ici**, et c'est la seule
divergence. Si l'issue A est retenue, les séries sont rebasées base 100 **dans
leur devise de cotation** : une courbe base 100 en euros et une courbe base 100
en dollars comparent deux rendements locaux, ce qui est la question posée.
Convertir ajouterait la performance de l'EUR/USD à celle du titre — exactement
le raisonnement qui a fait retirer la conversion de `/ticker/{s}/volatility`.
**Il faut donc que le payload NOMME la devise de chaque série et dise que le
rebasage est local**, faute de quoi le lecteur croira comparer des rendements
en euros.

Si un jour la conversion est voulue, alors et seulement alors `fx_rule:
"backward_lookup"` et `fx_max_staleness_days` reprennent tout leur sens et
doivent être servis comme dans `portfolio_history`.

### 4.5 Le poids du payload et le plafond de lisibilité

Séries rebasées base 100, JSON compact, mesuré :

| forme | N=5 | N=10 | N=25 |
|---|---:|---:|---:|
| liste de paires `(date, valeur)` par série | 33,5 Ko | 61,3 Ko | **144,2 Ko** |
| **dense** : `dates` une fois, puis un tableau aligné par série | — | **24,3 Ko** | **52,1 Ko** |

**La forme dense divise le payload par 2,8.** Elle est aussi celle qui rend la
règle UNION vérifiable : un `null` dans un tableau aligné est un trou visible à
sa date, là où une liste de paires le rend indiscernable d'une série plus courte.

Forme proposée :

```json
{
  "shape_version": "v1",
  "calendar_rule": "union",
  "stale_price_policy": "carry_forward",
  "max_carry_forward_days": 10,
  "rebase": "base_100_first_session",
  "rebase_scope": "native_currency",
  "from": "2025-09-13",
  "to": "2026-09-11",
  "sessions": 258,
  "dates": ["2025-09-15", "…"],
  "series": [
    {"symbol": "^GSPC", "kind": "index",  "currency": "USD",
     "values": [100.0, 100.4, null, "…"], "carried_forward_points": 0},
    {"symbol": "AIXA.DE", "kind": "equity", "currency": "EUR",
     "values": ["…"], "carried_forward_points": 5}
  ],
  "silent_symbols": []
}
```

**Le plafond.** Deux plafonds différents, et c'est le plus bas qui décide :

| contrainte | plafond mesuré |
|---|---|
| **lisibilité** | **8 à 10 courbes.** Au-delà, aucune palette ne distingue les séries et la légende dépasse le graphe. Ce n'est pas une mesure de ce dépôt, c'est une limite de forme — mais elle mord bien avant les autres |
| **poids du payload** | 25 séries = 52,1 Ko dense, ce qui ne gêne pas |
| **coût réseau** | 26 séries à froid = **0,95 s**, cache 24 h |

**Recommandation : le graphe trace au plus 10 séries, sélectionnées par
l'utilisateur parmi les titres suivis, plus l'indice.** Le tableau peut en
porter 25 ; le graphe non. C'est une contrainte à poser dans l'API (un
paramètre `symbols` borné) et pas seulement dans le front, sinon elle sera
contournée le premier jour.

---

## 5. LE STATUT HALAL — affichable sans mentir, mais vide aujourd'hui

### 5.1 L'endpoint dit déjà la bonne chose

`GET /api/v1/ticker/{symbol}/halal` (`app/routes/halal.py`) sert **trois états**
qui ne se confondent pas :

| état | `verdict` | ce que ça dit |
|---|---|---|
| `never_verified` | **`null`** | aucune ligne : on ne sait pas |
| `verified` | `COMPLIANT` \| `NON_COMPLIANT` \| `QUESTIONABLE` | vérifié, et frais |
| `expired` | le verdict est **conservé** | vérifié, mais périmé — avec `age_days` et `expired_since_days` |

Il n'existe **pas** de valeur `UNKNOWN` dans `VERDICTS`, et le commentaire dit
pourquoi : elle rangerait une absence à côté de trois faits, et un lecteur qui
écrit `verdict != 'COMPLIANT'` ramasserait des titres dont on ne sait rien —
« une ignorance transformée en accusation ».

**Pour un titre sans saisie, la watchlist affiche donc `null` / « jamais
vérifié », jamais « non halal ».** La contrainte est déjà tenue par la source ;
il suffit que le front ne la casse pas avec un `?? false` ou un badge rouge par
défaut.

Une distinction de plus, à ne pas perdre : l'endpoint lève
`SourceUnavailableError` — jamais `null` — quand la **base** est injoignable.
« la table ne contient rien pour ce symbole » et « je n'ai pas pu ouvrir la
table » sont deux faits différents, et la watchlist doit les afficher
différemment : `jamais vérifié` d'un côté, `indisponible` de l'autre.

### 5.2 Ce qui empêche la colonne d'être utile aujourd'hui

**Deux mesures, et elles vont dans le même sens :**

1. **`halal_status` contient 0 ligne en production** (mesuré le 2026-09-13). La
   colonne afficherait « jamais vérifié » sur 100 % des lignes, pour toujours,
   tant que le product owner n'a pas saisi.
2. **La clé est la forme PORTEFEUILLE du symbole** — `AIXA`, jamais `AIXA.DE`,
   c'est écrit dans la docstring de `HalalStatus`. Une watchlist qui stocke la
   forme `universe` (§2.4) **ne joindra jamais**, même une fois la table peuplée.
   Et le coût est nommé dans le dépôt : AIXTRON occupe 19 lignes de l'univers,
   et une saisie sur `AIXA` en laisse 18 en « jamais vérifié ». Propager par
   heuristique de ticker est exactement ce que la doctrine interdit.

**Recommandation** : la colonne est **gratuite** (une requête SQL
`WHERE symbol IN (...)`, aucun réseau) et **honnête par construction**. La
servir en PR 1 ne coûte rien et ne ment pas. Mais **il faut dire dans la PR
qu'elle sera vide**, sans quoi elle passera pour un défaut au premier
chargement. Et la jointure doit se faire sur le symbole **tel que la watchlist
le stocke**, en acceptant qu'elle rate `AIXA` — plutôt qu'en inventant une
équivalence.

---

## 6. DÉCOUPAGE EN PR

### 6.1 Les quatre PR

#### **PR 1 — la watchlist existe et se charge** — *recommandée en premier*

| | |
|---|---|
| **Back** | table `watchlist` (§2.2) ; `GET` / `POST` / `DELETE /api/v1/portfolio/watchlist` ; outil MCP en **lecture seule** ; un endpoint de vue qui joint la watchlist à `universe` et à `halal_status` en **SQL pur** |
| **Front** | une section WATCHLIST dans `PortfolioPage.jsx` ; réemploi de `SymbolAutocomplete` **tel quel** ; un `DataTable` |
| **Colonnes** | symbole, société, place, **statut halal**, dernière clôture datée, variation jour, 1 mois, 1 an, haut/bas 52 s., position dans la bande |
| **Coût réseau** | **0,44 s à froid pour 25 titres**, 1 appel `history(1y)` par titre, cache 24 h. Le SQL est une requête |
| **Ce qu'elle ne fait pas** | pas de graphe, pas de PER, pas de volatilité, pas de calendrier, **aucun lien avec `transactions`** |
| **Utile seule ?** | **oui** — une liste de veille persistante avec les six variations et le statut halal est déjà le produit demandé |
| **Risque** | le schéma doit être complet du premier coup (§2.1). C'est le seul |

*Note de forme* : `PortfolioPage.jsx` n'a **pas** de système d'onglets
aujourd'hui — c'est une page de sections empilées (498 lignes). « Onglet » se
lira donc « section », ou il faut poser le système d'onglets, ce qui est un
chantier front à part et ne doit pas être glissé dans la PR 1.

#### **PR 2 — les colonnes payantes**

| | |
|---|---|
| **Ajoute** | PER, rendement du dividende (panier 2, un appel), volatilité GARCH (panier 4, un appel, `null` assumé et motivé) |
| **Coût** | +1,30 s et +~2,1 s à froid pour 25 titres ; caches 60 s et 7 jours |
| **Utile seule ?** | **oui** — trois colonnes de plus sur un tableau qui existe |
| **Condition** | les colonnes doivent être **chargées après** le tableau, pas avec lui : la PR 1 reste rapide, ces trois-là arrivent en différé |

#### **PR 3 — la courbe comparative, redéfinie**

| | |
|---|---|
| **Livre** | `GET /api/v1/portfolio/watchlist/series?symbols=…` — séries base 100 sur 1 an, calendrier UNION avec report borné et signalé, payload dense (§4.5), **plafonné à 10 séries + l'indice** |
| **Trace** | les titres choisis + `^GSPC` |
| **Ne trace PAS** | la courbe du portefeuille — §4.3, avec l'arbitrage à faire remonter au product owner |
| **Coût** | 0,95 s à froid pour 26 séries, 52,1 Ko de payload, cache 24 h |
| **Utile seule ?** | **oui** — un comparatif de titres suivis se lit sans le portefeuille |
| **Risque** | c'est la PR où l'on peut mentir sans le vouloir : le rebasage local doit être **nommé dans le payload** |

#### **PR 4 — le calendrier des publications** — *ou son abandon*

| | |
|---|---|
| **Livre** | un panneau « prochaines publications », **pas une colonne** |
| **Coût** | **3,75 s pour 25 titres**, TTL 1 h, couverture non US irrégulière (Finnhub sauté hors US) |
| **Utile seule ?** | oui, mais c'est la moins utile des quatre pour le plus cher |
| **Recommandation** | **attendre.** À rouvrir seulement si l'usage réel de la watchlist le réclame |

### 6.2 Ce qui n'est PAS réalisable à coût raisonnable

| demande | pourquoi |
|---|---|
| **« Le titre passe dans les positions »** | `AIXA` n'existe pas dans `universe` et `AIXA.DE` n'existe pas dans `transactions` (§2.4). Toute automatisation se tromperait sur 1 titre du portefeuille sur 9, et se tromperait **silencieusement**. À rouvrir après le chantier d'identité des symboles, pas avant |
| **La courbe du portefeuille dans un graphe base 100** | elle afficherait +314 % de « performance » là où l'essentiel vient des versements (§4.3). Le comparatif honnête existe déjà : `/portfolio/benchmark` |
| **25 courbes sur un graphe** | le payload tient (52,1 Ko), la lecture non. Plafond à 10 |
| **Le calendrier des publications en colonne** | 3,75 s pour une colonne, contre 0,44 s pour six (§3.5) |

### 6.3 Les deux questions qui appellent un arbitrage AVANT la PR 1

1. **La colonne « prix » est-elle une clôture datée (gratuite) ou un vrai prix
   (un appel de plus par titre) ?** §3.3. La recommandation est la clôture
   datée, mais c'est un choix de produit, et il est irréversible sans changer
   le nom d'une colonne sous les yeux de l'utilisateur.
2. **La courbe comparative trace-t-elle le portefeuille, et sous quelle
   forme ?** §4.3. Aucune des trois issues n'est neutre.

---

## 7. La baseline de tests — confirmée, et les deux `ERROR` n'existent pas

Suite complète relancée sur `main` à `ebfec0d`, sans aucune modification :

```
python -m pytest -q
1380 passed, 55 skipped, 18 warnings in 252.13s (0:04:12)
```

**1 380 passés, 55 ignorés, zéro `ERROR`.**

La baseline annoncée était « 1 378 passés / 55 ignorés + 2 `ERROR` de flakiness
de poste (`test_edgar`, `test_oauth_consent`, Postgres réel) ». Les deux comptes
se réconcilient exactement : **1 378 + 2 = 1 380**. Les deux tests qui avaient
`ERROR` ont passé cette fois. C'est la confirmation demandée — **ces deux-là
sont bien de la flakiness de poste, et toute PR future qui les verra en `ERROR`
ne doit pas être lue comme une régression**. Le chiffre à comparer désormais est
**1 380 / 55**, et il n'y a aucune tolérance d'`ERROR` à accorder au-delà de ces
deux tests nommés.

Aucune Phase 0 ne touche au code, donc ce chiffre est aussi le point de départ
de la PR 1.

---

## 8. Vérifications d'intégrité de cette Phase 0

- **Aucune écriture.** Toutes les sondes base sont des `SELECT` ou des
  `EXPLAIN (ANALYZE)` — `EXPLAIN ANALYZE` exécute la requête, et toutes les
  requêtes sondées sont des lectures. Aucun `POST` sur la production ; les seuls
  appels applicatifs sont `GET /api/v1/health` (public) et
  `portfolio_history` via l'outil MCP, en lecture.
- **L'application n'a pas été démarrée contre la base de production**, pour la
  raison donnée en tête : `init_db` aurait supprimé et recréé les deux tables
  OAuth si elles étaient vides.
- **Rien n'a tronqué une mesure entre sa production et sa lecture** : les sorties
  de sonde sont intégrales, les `EXPLAIN` sont rendus en entier, et les tableaux
  de latence portent la médiane de trois exécutions.
- **Le seul chiffre marqué douteux l'est explicitement** : le panier 4 à N=25
  (§3.1), mesuré chaud. La valeur retenue dans les conclusions est celle de
  N=10, mesurée à froid.
- **`yfinance` a été appelé directement**, hors application : c'est le chemin de
  repli universel, sans clé. En production, FMP passe d'abord sur `quote` et
  `ratios`, et Finnhub d'abord sur le calendrier des publications (US seulement).
  Les coûts mesurés sont donc **un ordre de grandeur, pas le chiffre de prod** —
  ce qu'ils suffisent à trancher, c'est le rapport entre paniers, qui lui ne
  dépend pas du fournisseur.

# Phase 0 — Snapshot quotidien des estimations d'analystes

**Branche** `feat/analyst-estimates-snapshot`, ouverte depuis `main` (`a6cff3d`).
**Aucune ligne de code écrite.** Rapport seul, arbitrage attendu avant la suite.

**Mesures faites le 2026-09-02, 17:55 → 18:10 UTC**, contre la production
(`https://…/api/v1`, clé partagée présente), 15 appels réels.

---

## 0. Le résultat qui commande tout le reste

La commande supposait que le chantier était un problème d'**ingénierie**
(schéma, scheduler, rétention). La mesure dit que c'est d'abord un problème de
**couverture de la source** :

> **Les 4 tickers du portefeuille sont TOUS refusés par FMP.**
> `RIO`, `AIXA`, `EOG`, `TMDX` → 503, aucun ne rend une estimation.

Un snapshot quotidien limité au portefeuille capturerait donc, aujourd'hui,
**zéro ligne par jour**. Ce n'est pas un détail de périmètre à arbitrer après le
schéma : c'est la première question, et elle précède le reste.

Le second résultat, moins visible mais aussi bloquant :

> **Le cache FMP de 7 jours ferait mentir le snapshot.** Un job quotidien qui
> appelle `FMPService.get_analyst_estimates` relit Redis six jours sur sept et
> écrirait six copies identiques horodatées de six jours différents.

Le troisième :

> **Il n'existe AUCUN scheduler dans ce projet.** Pas de dépendance, pas de
> tâche de fond, pas de `railway.json`, pas de GitHub Actions. Le `Procfile` ne
> déclare qu'un process `web`.

Le reste du rapport chiffre ces trois points, puis propose.

---

## 1. Le service réel — ce que le code fait aujourd'hui

### 1.1 L'endpoint

`app/services/fmp.py:195` :

```python
async def get_analyst_estimates(self, symbol: str) -> Any:
    return await self._get(
        "/stable/analyst-estimates",
        {"symbol": symbol, "period": "annual", "page": 0, "limit": 10},
        "analyst_estimates",   # namespace de cache
        "fundamentals",        # clé de TTL
        symbol,
    )
```

Quatre paramètres **figés dans le code**, dont deux qui pèsent sur le chantier :

- **`period: "annual"`** — le trimestriel n'est pas servi. FMP l'expose
  (`period=quarter`) mais rien dans le dépôt ne l'appelle. Un schéma qui
  n'anticipe pas cette dimension se ferme la porte (cf. §4.1, sur l'absence de
  migrations).
- **`limit: 10`** — 10 exercices par appel, mais **la fenêtre n'est pas la même
  d'un émetteur à l'autre** (mesuré §2.2 : JPM s'arrête à 2028, MSFT va à 2031).

### 1.2 La forme servie

Route `app/routes/ticker.py:424`, enveloppe standard du dépôt :

```json
{"source": "fmp", "data": [ … ], "symbol": "AAPL", "family": "analyst_estimates"}
```

`data` est une **liste d'objets à 21 champs**, un par exercice, du plus lointain
au plus proche :

```
symbol  date
revenueLow      revenueHigh      revenueAvg
ebitdaLow       ebitdaHigh       ebitdaAvg
ebitLow         ebitHigh         ebitAvg
netIncomeLow    netIncomeHigh    netIncomeAvg
sgaExpenseLow   sgaExpenseHigh   sgaExpenseAvg
epsLow          epsHigh          epsAvg
numAnalystsRevenue    numAnalystsEps
```

**Trois remarques qui deviennent des contraintes de schéma :**

1. **`date` est la fin d'exercice, et elle BOUGE.** Apple : `2024-09-28`,
   `2025-09-27`, `2026-09-27` — exercices de 52/53 semaines. La date n'est donc
   pas dérivable de l'année, et l'année n'est pas dérivable proprement de la
   date sans convention.
2. **Aucun horodatage de la donnée.** FMP ne sert ni `updatedAt`, ni date de
   révision du consensus. **C'est précisément ce qui justifie le chantier** : la
   seule façon de savoir quand un consensus a bougé est de l'avoir capturé la
   veille. Corollaire : `fetched_at` devra être posé par NOUS, et il datera la
   *capture*, jamais la *révision*.
3. **Deux compteurs d'analystes, pas un** — `numAnalystsRevenue` et
   `numAnalystsEps` diffèrent régulièrement (AAPL FY2030 : 11 contre 9). Les
   fondre en un seul « nombre d'analystes » fabriquerait un chiffre qui n'existe
   pas.

### 1.3 Le coût en appels — ce qui est mesuré, et ce qui ne l'est pas

**Mesuré :** un appel `/ticker/{symbol}/analyst-estimates` déclenche **au plus
un** appel FMP. Il n'y a ni pagination, ni fan-out : `page: 0`, un seul `GET`.

**Mesuré :** un **succès** est mis en cache sous `fmp:analyst_estimates:{SYMBOL}`
avec le TTL `fundamentals` = **604 800 s (7 jours)** (`app/config.py:181`).

**Mesuré :** un **échec n'est jamais mis en cache** — `_get` lève avant
`cache.set`. Donc **un ticker refusé par FMP recoûte un appel à chaque
tentative**, indéfiniment. Sur un job quotidien qui balaierait le portefeuille
actuel, c'est 4 appels/jour pour 0 ligne écrite.

**NON mesuré — et je ne peux pas le mesurer d'ici : le plafond de 250/jour.**
La clé FMP n'est pas dans le `.env` local (il ne contient que `DATABASE_URL`),
et rien dans l'API ne remonte le quota consommé. Le chiffre de 250/jour reste
donc **une hypothèse de travail non vérifiée**, ce que ce rapport ne doit pas
maquiller en mesure. La commande qui tranche, à lancer par Daoudi :

```bash
curl -s "https://financialmodelingprep.com/stable/analyst-estimates?symbol=EOG&period=annual&limit=10&apikey=$FMP_API_KEY" | head -c 600
```

Deux informations d'un coup : le quota (un dépassement rend un message
explicite) **et** le message exact que FMP oppose à `EOG` — la question ouverte
du §2.3.

**Ce que le plafond, quel qu'il soit, implique déjà : il est PARTAGÉ.** Le job
de snapshot et l'API vivante consommeraient la même clé. Un job qui dépense 240
appels le matin laisse 10 appels aux utilisateurs pour la journée. Toute
proposition de périmètre doit donc réserver une marge, pas remplir le seau.

---

## 2. Les mesures — 9 tickers, un appel réel chacun

### 2.1 Le tableau des résultats

| # | ticker | origine | HTTP | source | lignes |
|---|---|---|---|---|---|
| 1 | **RIO** | portefeuille | **503** | — | 0 |
| 2 | **AIXA** | portefeuille | **503** | — | 0 |
| 3 | **EOG** | portefeuille | **503** | — | 0 |
| 4 | **TMDX** | portefeuille | **503** | — | 0 |
| 5 | AAPL | univers | 200 | fmp | 10 |
| 6 | JPM | univers | 200 | fmp | 10 |
| 7 | XOM | univers | 200 | fmp | 10 |
| 8 | TSLA | univers | 200 | fmp | 10 |
| 9 | **HALO** | univers | **503** | — | 0 |

Deux appels supplémentaires pour cerner la frontière : **MSFT** 200 / 10 lignes,
**KO** 200 / 10 lignes.

**4 refus sur 4 côté portefeuille. 1 refus sur 5 côté univers.**

`RIO` a été appelé **deux fois**, à ~10 minutes d'écart : 503 les deux fois. Ce
n'est pas un incident passager.

### 2.2 Les champs servis, sur l'exercice en cours de chaque émetteur

Collés tels quels, exercice le plus proche (`date` = fin d'exercice) :

```
ticker  date         revenueAvg          epsAvg      ebitdaAvg          nAR  nAE
AAPL    2026-09-27   477 407 185 590      8.83152    172 781 434 686     27   27
MSFT    2026-06-30   329 466 482 561     17.00426    195 011 357 392     41   25
JPM     2026-12-31   207 534 628 307     24.82611     94 751 874 714      9    9
XOM     2026-12-31   405 761 190 811     11.54660     96 873 967 336     10   13
TSLA    2026-12-31   106 237 542 099      1.68445     14 571 355 551     35   25
KO      2026-12-31    49 727 688 707      3.30544     20 369 321 384     14   13
```

**Profondeur servie, par émetteur — elle n'est PAS uniforme :**

```
ticker  premiere periode   derniere periode   exercices futurs
AAPL    2021-09-25         2030-09-27         5
MSFT    2022-06-30         2031-06-30         6
JPM     2019-12-31         2028-12-31         3
XOM     2021-12-31         2030-12-31         5
TSLA    2021-12-31         2030-12-31         5
KO      2021-12-31         2030-12-31         5
```

`limit: 10` rend bien 10 lignes partout, mais **la part de futur va de 3 à 6
exercices**. Un schéma qui supposerait « N années en avant » serait faux sur JPM.
Et les lignes passées (2019-2025) sont des consensus **historiques figés**, pas
des réalisés : elles ne bougeront plus, contrairement aux futures. Deux régimes
dans la même liste.

**`numAnalystsRevenue ≠ numAnalystsEps` sur 4 des 6 émetteurs mesurés** (MSFT
41/25, XOM 10/13, TSLA 35/25, KO 14/13). Les deux colonnes sont nécessaires.

### 2.3 Pourquoi les refus sont des 503 et pas des 404 — et ce que ça dit

La route distingue déjà les deux causes (`app/routes/ticker.py:480`) :

| ce que FMP fait | exception | HTTP servi |
|---|---|---|
| rend `[]` | `DataIncompleteError` | **404** `data_unavailable` |
| rend un `Error Message` | `SourceUnavailableError` | **503** |
| rend 429 | `RateLimitError` | **503** |

**Aucun des 5 refus n'est un 404.** Tous sont des 503 : FMP ne rend pas une liste
vide, il **oppose un message**. Ce n'est donc pas « pas de couverture pour ce
titre » — c'est un refus.

**Le refus est lié au SYMBOLE, pas à l'endpoint.** Deux contrôles croisés, sur
des familles qui ont un repli yfinance et nomment leur source :

```
/ticker/RIO/ratios         -> 200  source "yfinance"   (plan : fmp, yfinance)
/ticker/EOG/price-target   -> 200  source "yfinance"   (plan : fmp, yfinance)
```

FMP est **premier** dans les deux plans (`app/routing.py:31,53`) et n'a servi ni
l'un ni l'autre. Le même symbole est donc refusé sur trois endpoints
`/stable/` différents, pendant que la sonde `/api/v1/health?deep=true` mesure
FMP **`ok: true`, 392,6 ms** sur `/stable/quote` d'AAPL — un appel réseau réel,
pas un cache (Redis répondrait en ~1 ms).

**Conclusion mesurée : la clé fonctionne, l'endpoint fonctionne, et FMP refuse
un sous-ensemble de symboles.**

**Ce que je ne peux pas trancher d'ici**, et qui change l'arbitrage :

| hypothèse | conséquence | comment trancher |
|---|---|---|
| **A** — restriction de symboles du plan (free/starter) | le chantier est possible mais borné à une poignée de titres, ou demande un upgrade payant | le `curl` du §1.3 : le message le dit |
| **B** — les 6 succès sont des lectures de cache Redis vieilles de ≤ 7 jours | FMP serait mort pour TOUS les symboles, le chantier est impossible en l'état | le même `curl`, hors de notre cache |

Je penche pour **A** — RIO n'avait aucune entrée de cache FMP sur `ratios` (sinon
`source` aurait dit `fmp`), et la sonde profonde prouve un appel FMP vivant qui
réussit — mais **je ne sers pas une conviction comme une mesure**. Un seul `curl`
avec la clé sépare les deux, et il ne coûte qu'un appel.

---

## 3. Ce qui existe déjà dans le projet, et qui contraint

### 3.1 Aucun scheduler. Aucun.

Vérifié :

```
requirements*.txt      aucune dep apscheduler / celery / rq / schedule
app/main.py lifespan   aucun create_task, aucune boucle de fond
.github/workflows/     n'existe pas
railway.json / .toml   n'existent pas
Procfile               une seule ligne de process : `web: uvicorn …`
```

Les trois ingestions existantes (`refresh_universe`, `refresh_13f`,
`refresh_bulk_facts`) sont lancées **à la main**, et `CLAUDE.md` l'assume : leur
cadence est trimestrielle ou événementielle.

**C'est le premier chantier du dépôt qui exige une cadence QUOTIDIENNE**, et il
n'y a rien pour la porter. Ce n'est pas « brancher le snapshot sur le scheduler
existant » : c'est introduire la notion de tâche planifiée dans le projet.

### 3.2 Aucune migration de schéma

`init_db` fait `create_all` (`app/db/database.py`), qui **crée les tables
manquantes et ne touche jamais aux existantes**. `_RECREATED_WHEN_EMPTY` ne
recrée que trois tables, et seulement si elles sont **vides**.

Conséquence directe et permanente pour ce chantier : **une table de snapshot se
remplit dès le premier jour et n'est plus jamais vide.** Ajouter une colonne six
mois plus tard voudra dire une migration SQL à la main sur des données qu'on ne
peut pas perdre — la table de snapshot est, comme `transactions`, **non
reconstructible** : ce qui n'a pas été capturé le 3 septembre ne le sera jamais.

**Le schéma doit donc être bon du premier coup.** C'est l'argument qui domine
tout le §4.

### 3.3 Le précédent le plus proche : `financial_metrics`

Ce dépôt a déjà arbitré une fois entre « stocker les séries » et « stocker le
résultat » (chantier bulk, `phase0_bulk_screener.md`) :

```
option A - series stockees   710 518 lignes   133 Mo   REJETEE
option B - ratios par ligne    6 909 lignes   6,2 Mo   retenue
```

133 Mo avait été jugé **inacceptable** (+65 % de la base). Ce seuil est le point
de comparaison honnête pour le §4.4.

---

## 4. Propositions

### 4.1 Schéma — deux tables, pas une

La clé naturelle proposée dans la commande, `(ticker, période, date_snapshot)`,
est **la bonne base mais incomplète**. Trois ajouts, chacun pour une raison
mesurée :

**a) `period_type` dans la clé, dès maintenant.** Le service fige
`period="annual"` mais FMP sert aussi `quarter`. Sans cette colonne, servir un
jour le trimestriel exigerait d'ALTÉRER une table peuplée non reconstructible
(§3.2). Elle coûte un octet aujourd'hui et évite une migration impossible.

**b) `period_end` (la date brute) ET `fiscal_year` (dérivé).** `date` bouge d'une
année sur l'autre (AAPL `2025-09-27` → `2026-09-27`, exercices 52/53 semaines).
Clé sur `period_end` — c'est le fait servi. `fiscal_year` en colonne indexée
non-clé, parce que **c'est sur lui qu'on regroupera pour lire une révision** : si
FMP corrigeait un jour `2026-09-27` en `2026-09-26`, une clé sur la seule date
créerait une série parallèle au lieu d'une révision, et personne ne le verrait.

**c) `source` et `fetched_at`, jamais dérivés.** `source = "fmp"` en dur dans la
ligne (la règle du dépôt : la source qui a répondu est toujours nommée), et
`fetched_at` en timestamp UTC **de la capture** — surtout pas la date logique du
job. Un job relancé à 23:50 puis à 00:10 doit produire deux horodatages
différents et un seul `snapshot_date` ou deux, et ça doit se lire.

Proposition, **table 1 — `analyst_estimates_snapshot`** :

```
symbol          str    PK
period_type     str    PK      "annual" | "quarter"
period_end      date   PK      le `date` brut de FMP
snapshot_date   date   PK      jour logique de capture (UTC)

fiscal_year     int    index   derive, pour regrouper les revisions

revenue_low / revenue_avg / revenue_high        float  nullable
ebitda_low  / ebitda_avg  / ebitda_high         float  nullable
ebit_low    / ebit_avg    / ebit_high           float  nullable
net_income_low / net_income_avg / net_income_high  float  nullable
sga_low     / sga_avg     / sga_high            float  nullable
eps_low     / eps_avg     / eps_high            float  nullable
num_analysts_revenue    int   nullable
num_analysts_eps        int   nullable

source          str    "fmp", jamais implicite
fetched_at      datetime(tz)  instant reel de la capture
```

Tous les champs de valeur en **`nullable`** : `null ≠ 0`, et un consensus absent
sur l'EBITDA d'une banque n'est pas un EBITDA nul.

**Table 2 — `analyst_estimates_capture`**, une ligne par (symbole, jour), qu'il y
ait eu des données ou non :

```
symbol          str    PK
snapshot_date   date   PK
status          str            "ok" | "refused" | "empty" | "error"
rows_written    int
http_status     int    nullable
error_message   str    nullable
fetched_at      datetime(tz)
```

**Pourquoi deux tables et pas une.** Sans la seconde, « on a regardé et FMP a
refusé » est indiscernable de « on n'a pas regardé ». C'est exactement la
distinction que le dépôt défend partout (`null ≠ 0`, `unavailable_reason`,
`coverage.gaps` du short interest FINRA). Vu l'état mesuré au §2 — **5 refus sur
9** — cette table ne serait pas un raffinement théorique : elle porterait la
majorité de l'information des premiers jours.

Elle rend aussi le job **rejouable** : relancer un jour déjà capturé se lit comme
un `UPSERT` sur une clé connue, et le journal dit ce que la relance a changé.

### 4.2 Écrire tous les jours, ou seulement les changements ?

Deux variantes, et le choix dépend du périmètre (§4.3) :

| | **plein** — une ligne par jour et par période | **journal** — une ligne seulement si une valeur a bougé |
|---|---|---|
| lisibilité | triviale | demande une jointure sur la dernière valeur connue |
| volume (240 symboles) | ~876 000 l./an | ~quelques milliers/an |
| « a-t-on regardé ce jour-là ? » | oui, par construction | **oui, via la table 2** |

Le **journal** n'est défendable que parce que la table 2 existe : sans elle, un
trou serait ambigu. Avec elle, il ne l'est pas.

Recommandation : **plein si le périmètre reste petit (≤ 20 symboles), journal
au-delà.** Le seuil n'est pas esthétique, il vient du §4.4.

### 4.3 Périmètre — la question que la mesure a retournée

| option | symboles | appels/jour | ce que ça rend AUJOURD'HUI |
|---|---|---|---|
| portefeuille seul | 4 | 4 | **0 ligne.** Les 4 sont refusés (§2.1) |
| portefeuille + watchlist FMP-compatibles | à définir | = nb symboles | dépend entièrement de l'hypothèse A/B du §2.3 |
| univers US entier | **7 266** | 7 266 | impossible : **29 jours** pour un seul passage à 250/j |

Le tableau se lit en une ligne : **aucune des trois options de la commande n'est
exécutable en l'état.**

La seule question de périmètre qui ait un sens aujourd'hui est en amont : **de
combien de symboles la clé FMP dispose-t-elle réellement ?** Le §2 en a établi 6
(AAPL, MSFT, JPM, XOM, TSLA, KO) et infirmé 5. Tant que ce n'est pas tranché,
choisir « portefeuille » ou « univers » revient à choisir entre deux ensembles
vides.

**Ce que je propose de faire dire à la mesure avant d'écrire du code** : un
balayage de cadrage, **une passe unique** sur N symboles (N ≈ 100, tirés de
`universe` par taille décroissante), qui écrit uniquement le journal de capture
et rend la **liste des symboles réellement servis**. Coût : N appels, une fois.
C'est ce chiffre-là — pas le nombre de titres du portefeuille — qui définit le
périmètre atteignable. Il est aussi la seule façon de vérifier le plafond de
250/jour par l'usage.

**Et il reste une décision de fond que la mesure ne prend pas :** si FMP ne sert
pas les titres du portefeuille, un snapshot d'AAPL et de KO n'a **aucune valeur
pour la page portefeuille**. Il en a pour un futur screener de révisions. Ce sont
deux chantiers différents sous un même nom, et c'est un arbitrage, pas une
mesure.

### 4.4 Rétention — pas de purge, et le chiffre qui le permet

**Aucune purge, et c'est la seule position tenable** : la valeur du chantier
*est* l'historique. Purger à 2 ans détruirait exactement ce qu'on capture, et
« chaque jour sans capture est perdu définitivement » vaut aussi pour chaque
jour supprimé.

Ce que ça coûte, à ~200 octets par ligne (21 champs, majoritairement des
`float8`, plus la clé) :

```
perimetre        lignes/an      taille/an     apres 5 ans
4 symboles          14 600         ~3 Mo         ~15 Mo
20 symboles         73 000        ~15 Mo         ~73 Mo
240 symboles       876 000       ~175 Mo        ~876 Mo
7 266 symboles  26 500 000       ~5,3 Go         ~27 Go
```

À comparer au précédent du §3.3 : **133 Mo avaient été jugés inacceptables.** En
mode *plein*, le périmètre bascule donc du côté du refus dès ~180 symboles — et
la variante *journal* du §4.2 est ce qui repousse ce mur de deux ordres de
grandeur, parce qu'un consensus ne bouge que quelques fois par an.

Un `snapshot_date` indexé et une purge **jamais** : la table croît, et c'est le
but.

### 4.5 Scheduler — trois options, et une contrainte que je n'ai pas mesurée

Rien n'existe (§3.1). Les trois chemins possibles :

| option | ce que ça demande | risque |
|---|---|---|
| **Railway Cron** | déclarer un service cron dans le projet Railway | **je n'ai pas pu vérifier** que le plan Railway du projet expose les cron jobs — c'est une contrainte de compte, pas de code |
| **GitHub Actions planifié** | un workflow + la clé en secret + l'URL de la base | sort les secrets du périmètre Railway ; `cron` GitHub dérive de plusieurs minutes |
| **tâche de fond dans `lifespan`** | `asyncio.create_task` + une boucle horaire | **contraire à la dégradation gracieuse du dépôt** : un redémarrage de Railway rate la fenêtre, et deux instances écriraient deux fois |

Recommandation : **Railway Cron s'il est disponible**, exécutant
`python -m scripts.snapshot_estimates` — même forme que les trois `refresh_*`
existants, donc rejouable à la main à l'identique, ce que la dernière option
interdit. À vérifier côté compte avant de coder.

**Le job doit contourner le cache**, pas le subir (§0). Deux façons, à arbitrer :
appeler FMP hors de `FMPService`, ou ajouter un drapeau `bypass_cache` à `_get`.
La seconde touche un chemin partagé par 20 endpoints — à ne pas faire à la
légère.

### 4.6 La règle du projet, appliquée point par point

| règle | application |
|---|---|
| **source nommée** | `source = "fmp"` en colonne, jamais implicite. Une seconde source d'estimations un jour ⇒ la colonne existe déjà |
| **`fetched_at` daté** | timestamp UTC de la capture réelle, distinct de `snapshot_date` (jour logique). Les deux, parce qu'un job qui déborde sur minuit doit rester lisible |
| **`null ≠ 0`** | tous les champs de valeur nullables ; un `ebitdaAvg` absent est `null`. Et `num_analysts` à `null` ≠ `0` analyste |
| **écriture rejouable** | clé naturelle complète ⇒ `UPSERT` idempotent ; la table 2 dit ce qu'une relance a changé ; aucune ligne écrite sans son journal |
| **une vérification ne tronque pas son entrée** | le job compte les lignes écrites ET les refus, et ne journalise jamais un `ok` sur une liste vide |

---

## 5. Ce que ce rapport ne tranche pas — les 4 arbitrages

1. **La cause du refus FMP (A ou B, §2.3).** Un `curl` avec la clé. Tant qu'il
   n'est pas fait, tout périmètre est spéculatif.
2. **Le périmètre**, une fois (1) connu : portefeuille (aujourd'hui vide),
   liste des symboles servis, ou renoncement.
3. **Plein ou journal** (§4.2) — dépend de (2) et du seuil de 133 Mo.
4. **Le scheduler** (§4.5) — dépend de la disponibilité des cron jobs Railway,
   que je n'ai pas pu vérifier depuis le dépôt.

## 6. Ce que ce rapport ne prouve pas

Que FMP refuserait `EOG` demain comme aujourd'hui : deux mesures à 10 minutes
d'écart sur `RIO` ne font pas une semaine. Et il ne dit rien du plafond de
250/jour, qui reste **non mesuré** — la seule affirmation quantitative de la
commande que je n'ai pas pu confirmer, et je préfère l'écrire que la reconduire.

**STOP. Aucun code écrit, aucun schéma créé, aucune table touchée.**

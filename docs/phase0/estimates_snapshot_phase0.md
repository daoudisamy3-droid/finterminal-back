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

> **État au 2026-09-06 : les quatre sont clos, sauf un point du n° 4.** Le n° 1
> a été tranché par `curl` (restriction de symboles du plan) ; le n° 2 par le §8.3
> après la mesure de frontière du §8.1 ; le n° 3 par le §8.4. Reste, du n° 4, la
> seule inconnue factuelle du rapport : **les cron jobs Railway sont-ils
> disponibles sur le plan du projet ?** Cette section est conservée telle qu'elle
> a été écrite — elle date d'avant les mesures des §7 et §8, et l'écraser
> effacerait ce qu'on ignorait à ce moment-là.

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

---

## 7. Les autres sources déjà dans l'infra — mesure sur les 4 titres du portefeuille

**Question préalable posée par Daoudi**, après confirmation par `curl` que le
refus du §2 est bien une **restriction de symboles du plan FMP Basic** (hypothèse
A du §2.3, tranchée) : avant de fixer un périmètre, d'autres sources déjà
câblées servent-elles des estimations sur **ces** titres ?

**Mesures du 2026-09-06, 16:55 → 16:57 UTC**, yfinance 0.2.66 en local, appels
réels, sortie complète écrite dans un fichier avant d'être lue.

### 7.1 yfinance — les 4 titres sont servis, tous les quatre

Aucun des sept accesseurs n'est vide sur aucun des quatre titres :

```
ticker    earnings_  revenue_   eps_    eps_       growth_    analyst_price_  recommen-
          estimate   estimate   trend   revisions  estimates  targets         dations
RIO       4x6        4x6        4x5     4x4        5x2        5 cles          3x6
AIXA.DE   4x6        4x6        4x5     4x4        5x2        5 cles          3x6
EOG       4x6        4x6        4x5     4x4        5x2        5 cles          4x6
TMDX      4x6        4x6        4x5     4x4        5x2        5 cles          4x6
```

**`AIXA.DE` est servi comme les autres** — c'est le point le plus inattendu. FMP
n'a rien hors US et notre `_INTL_ROUTING` pose `analyst_estimates: []` en
conséquence ; yfinance, lui, sert l'allemande avec **15 analystes sur l'EPS** et
un jeu complet, trimestres compris.

### 7.2 Les valeurs, collées

Exercice en cours (`0y`) et suivant (`+1y`), les deux lignes qui portent la
prévision :

```
ticker    periode   eps_avg    eps_low   eps_high   nA(eps)   revenue_avg      nA(rev)
RIO       0y         8.65370    8.39       9.10000     6        62 687 503 370   19
RIO       +1y        8.65013    7.45      10.44089     7        64 273 982 350   20
AIXA.DE   0y         0.73555    0.64169    0.81933    15           576 034 280   14
AIXA.DE   +1y        1.35620    0.98192    1.63000    15           802 465 090   14
EOG       0y        16.57013   14.21378   20.13000    27        29 839 714 780    9
EOG       +1y       14.35556    7.47369   19.26000    28        27 243 496 320    9
TMDX      0y         1.55900    1.16761    1.72000     9           741 714 940   13
TMDX      +1y        2.30550    1.74000    3.04000     9           874 737 980   12
```

`analyst_price_targets`, dict de 5 clés, rempli sur les 4 :

```
ticker    current    low      mean       median   high
RIO       103.27      88.0    104.09222  102.0    125.0
AIXA.DE    36.15      40.0     48.94000   44.0     74.0
EOG       145.19     134.0    159.88889  157.0    193.0
TMDX       89.98      65.0     97.30000   97.5    125.0
```

**Un détail à ne pas relayer sans le voir : AIXA.DE a `low` (40,0) au-dessus de
`current` (36,15).** Ce n'est pas une incohérence de la source — l'objectif le
plus bas peut être au-dessus du cours — mais c'est le genre de couple qu'un front
afficherait en « fourchette » autour du cours, et la fourchette ne le contient
pas. À signaler au consommateur, pas à corriger.

`eps_trend` donne en prime **une révision à 7 / 30 / 60 / 90 jours**, déjà
servie par la source. Sur TMDX, elle est parlante :

```
TMDX eps_trend    current   7j      30j       60j       90j
0y                1.55900   1.55900  1.81432   1.97398   2.16598
+1y               2.30550   2.30550  2.86753   3.19979   3.55306
```

**Ce que ça change pour le chantier** : yfinance porte déjà 90 jours d'historique
de révision sur l'EPS. Le snapshot ne crée donc pas cette information à partir de
rien — il l'**étend au-delà de 90 jours**, et il l'étend **au chiffre d'affaires**,
que `eps_trend` ne couvre pas. L'argument « chaque jour sans capture est perdu
définitivement » reste vrai, mais il est plus faible qu'annoncé sur l'EPS à court
terme : 90 jours de retard sont rattrapables, pas davantage.

### 7.3 Trois pièges mesurés, chacun structurant pour le schéma

**a) Les périodes sont RELATIVES, pas datées.** L'index est `0q`, `+1q`, `0y`,
`+1y` — pas une fin d'exercice. C'est l'opposé de FMP, qui date (`2026-09-27`).
Empiler des `0y` jour après jour empilerait des exercices différents sous une même
étiquette dès le passage d'exercice, **sans que rien ne le signale**.

L'ancre existe et a été mesurée : `info.nextFiscalYearEnd` désigne la fin de
l'exercice **en cours**, donc `0y`. Vérifié sur les 4 : `2026-12-31` partout, et
recoupé par `yearAgoEps` (RIO `0y` porte `yearAgoEps 6.6920`, soit le réalisé
FY2025). **Limite de cette vérification : les quatre titres clôturent tous au
31 décembre.** La règle n'est donc pas testée sur un exercice décalé — un AAPL
(septembre) reste à vérifier avant de s'en servir.

**b) `0` au lieu de `null`, dans la donnée brute.** Les trimestres de RIO :

```
RIO revenue_estimate    avg   low   high   numberOfAnalysts   yearAgoRevenue
0q                        0     0      0                  0              NaN
+1q                       0     0      0                  0              NaN
```

RIO ne guide pas au trimestre (émetteur étranger), et yfinance rend ce vide en
**zéros**, pas en `NaN` — contrairement à `earnings_estimate`, qui rend `NaN` sur
les mêmes lignes. Un chiffre d'affaires trimestriel prévisionnel de **0 $ pour Rio
Tinto** serait servi tel quel par une ingestion naïve. C'est exactement la
doctrine `null ≠ 0` du dépôt, prise à revers par la source elle-même : la
conversion `0 → null` sur les lignes sans analyste est **obligatoire**, et elle
doit s'appuyer sur `numberOfAnalysts == 0`, pas sur la valeur.

**c) Trois comptes d'analystes différents pour un même titre.** Mesuré :

```
ticker    info.numberOfAnalystOpinions   earnings_estimate 0y   revenue_estimate 0y
RIO                                  9                      6                    19
AIXA.DE                             15                     15                    14
EOG                                 27                     27                     9
TMDX                                10                      9                    13
```

**Aucun des quatre titres n'a les trois chiffres égaux.** EOG va de 9 à 27. Ce ne
sont pas des versions d'un même nombre : ce sont trois panels — ceux qui notent
le titre, ceux qui prévoient l'EPS, ceux qui prévoient le chiffre d'affaires.
Servir « nombre d'analystes : 27 » à côté d'un chiffre d'affaires prévu par 9
d'entre eux serait faux. Le schéma porte **un compte par métrique**, comme FMP le
fait déjà (`numAnalystsRevenue` / `numAnalystsEps`).

### 7.4 Ce que yfinance ne donne pas, et que FMP donnait

| | FMP `/stable/analyst-estimates` | yfinance |
|---|---|---|
| profondeur | **10 exercices**, jusqu'à 2030-2031 | **2 exercices** (`0y`, `+1y`) |
| périodes | datées (`2026-09-27`) | relatives (`0y`), à ancrer |
| EBITDA / EBIT / résultat net / SG&A prévisionnels | **oui** | **non** |
| trimestriel | non (le service fige `annual`) | **oui** (`0q`, `+1q`) |
| révision intégrée | non | **oui**, 7/30/60/90 j sur l'EPS |
| couverture des 4 titres du portefeuille | **0 / 4** | **4 / 4** |

Les deux sources ne sont pas substituables : yfinance est **plus large en
couverture et plus court en horizon**, FMP l'inverse. Un schéma commun doit donc
accepter des colonnes nulles selon la source — ce qui est la raison de fond pour
laquelle `source` doit être **dans la clé**, et pas une simple étiquette.

### 7.5 Finnhub tier gratuit — les estimations sont fermées, les 4 titres compris

12 appels réels le 2026-09-06 (4 titres × 3 endpoints), latence 0,15 à 0,26 s.

```
symbole    eps-estimate   revenue-estimate   recommendation
RIO        403            403                200
EOG        403            403                200
TMDX       403            403                200
AIXA.DE    403            403                403
```

Corps identique sur les **8** refus d'estimations :

```json
{"error":"You don't have access to this resource."}
```

**Contrôle négatif, obtenu par accident et gardé pour ce qu'il vaut.** Les mêmes
12 appels relancés **sans jeton** rendent un message *différent* :

```
sans jeton   {"error":"Please use an API key."}          les 12
avec jeton   {"error":"You don't have access to this resource."}   les 8 estimations
             HTTP 200 + charge utile                              les 3 recommandations US
```

Deux messages, deux causes. Sans ce contrôle, on pouvait lire les 403 comme un
défaut d'authentification ; ils disent bien **« authentifié, mais pas
autorisé »**. C'est ce qui autorise à parler de mur de plan plutôt que de clé
invalide — et c'est le genre de distinction qu'on ne fait qu'en ayant vu les
deux sorties.

**`/stock/eps-estimate` et `/stock/revenue-estimate` ne sont pas dans le tier
gratuit.** Ce n'est pas une question de couverture de titre — le refus est le
même sur les quatre, y compris sur EOG et TMDX que Finnhub connaît par ailleurs
puisqu'il en sert les recommandations. C'est un mur de plan, comme FMP Basic,
mais posé un cran plus haut : FMP ouvre l'endpoint et restreint les symboles,
Finnhub ferme l'endpoint.

`AIXA.DE` est refusée jusque sur `recommendation` : **hors US, le tier gratuit ne
sert rien du tout.**

### 7.6 Le piège Finnhub : il répond sur un AUTRE titre, sans le dire

Le seul endpoint ouvert, `recommendation`, rend ceci pour `RIO` :

```json
[{"symbol":"RIO.L","period":"2026-09-01","strongBuy":5,"buy":15,"hold":12,"sell":3,"strongSell":0},
 {"symbol":"RIO.L","period":"2026-08-01","strongBuy":5,"buy":15,"hold":12,"sell":3,"strongSell":0},
 {"symbol":"RIO.L","period":"2026-07-01","strongBuy":5,"buy":12,"hold":14,"sell":2,"strongSell":0},
 {"symbol":"RIO.L","period":"2026-06-01","strongBuy":4,"buy":13,"hold":15,"sell":1,"strongSell":0}]
```

**On a demandé `RIO`, Finnhub a répondu `RIO.L`** — la ligne de Londres, pas l'ADR
de New York que le portefeuille détient. Le champ `symbol` du corps le dit ; rien
dans le statut HTTP ne le signale.

L'écart n'est pas cosmétique. Sur la période courante :

```
                        strongBuy  buy  hold  sell  strongSell   total
Finnhub  RIO.L                  5   15    12     3           0      35
yfinance RIO (ADR NYSE)         1    4     3     1           1      10
```

**35 analystes contre 10, et une distribution qui n'a rien à voir.** Ce sont deux
panels sur deux lignes de cotation du même groupe. Relayer le premier sur la
fiche `RIO` du portefeuille afficherait un consensus qui ne porte pas sur le
titre détenu.

C'est la même famille de défaut que le `GORO` du short interest FINRA
(§`rapport_finra_short.md`) et que la collision `BCPC`/`BC-PC` : **une source qui
résout un symbole autrement que nous, en silence.** La règle qui en découle vaut
au-delà de Finnhub : *toute ligne ingérée doit porter le symbole rendu par la
source, et il doit être comparé au symbole demandé* — pas supposé égal.

EOG et TMDX, eux, rendent bien `"symbol":"EOG"` et `"symbol":"TMDX"`.

### 7.7 Verdict par titre et par source

« Exploitable » = **EPS et chiffre d'affaires prévisionnels, avec un compte
d'analystes**. C'est la définition posée par la commande, appliquée telle quelle.

| titre | FMP Basic | yfinance | Finnhub gratuit |
|---|---|---|---|
| **RIO** | **vide** (503, plan) | **exploitable** | **vide** (403 ; et `RIO.L` sur le seul endpoint ouvert) |
| **AIXA.DE** | **vide** (503, plan ; et hors périmètre `_INTL_ROUTING`) | **exploitable** | **vide** (403 partout) |
| **EOG** | **vide** (503, plan) | **exploitable** | **partiel** — recommandations seules, aucune prévision |
| **TMDX** | **vide** (503, plan) | **exploitable** | **partiel** — recommandations seules, aucune prévision |

**Une seule source est exploitable sur les 4 titres du portefeuille : yfinance.**

Finnhub ne franchit jamais la barre : un comptage d'avis n'est ni un EPS ni un
chiffre d'affaires prévisionnel. C'est précisément la distinction que le dépôt a
déjà tranchée en séparant `/analyst-estimates` de `/recommendations` — la
mesure la reconduit, sur une autre source.

### 7.8 Proposition révisée — snapshot MULTI-SOURCES, `source` DANS la clé

La condition du point 4 est remplie : une source couvre les 4. Le schéma du §4.1
évolue sur un point, et un seul.

**`source` entre dans la clé primaire.** Pas une colonne d'étiquette : une
composante de la clé.

```
symbol          str    PK
source          str    PK      "fmp" | "yfinance"
period_type     str    PK      "annual" | "quarter"
period_end      date   PK      absolu ; ancre yfinance = nextFiscalYearEnd
snapshot_date   date   PK
```

**Trois raisons, toutes mesurées, et la troisième est la vraie :**

1. Les deux sources **se recouvrent** sur l'univers US (AAPL est servi par les
   deux) et se **complètent** sur le portefeuille (yfinance seul). Sans `source`
   dans la clé, une ligne écraserait l'autre selon l'ordre du job.
2. Elles ne portent **pas les mêmes colonnes** (§7.4) : l'EBITDA prévisionnel
   n'existe que chez FMP, le trimestriel et la révision à 90 j que chez yfinance.
   Des `null` par source, jamais par absence de donnée — et `source` est ce qui
   permet de lire la différence.
3. **Elles ne donnent pas les mêmes chiffres.** Deux lignes `AAPL / 2026 / eps`
   à deux sources différentes n'ont aucune raison de coïncider, et **c'est
   l'écart lui-même qui est l'information**. Une clé sans `source` forcerait à
   choisir un gagnant — donc à jeter la moitié de la mesure, en silence.

**Corollaire non négociable : jamais de mélange entre sources pour un même
titre.** Aucun repli automatique, aucun « yfinance si FMP est vide » qui
produirait une série dont la source change en cours de route sans que la courbe
le montre. Une série se lit **à source constante** ; croiser deux sources est une
opération de lecture, faite explicitement, jamais un effet de bord d'ingestion.

**Deux colonnes s'ajoutent, imposées par les §7.3 et 7.6 :**

```
symbol_returned   str    le symbole rendu PAR la source (RIO -> "RIO.L" chez Finnhub)
period_label      str    l'etiquette brute ("0y", "+1q") quand la source est relative
```

`symbol_returned` rend le défaut du §7.6 **détectable en base** au lieu d'être
découvert à l'affichage. `period_label` garde la trace de ce que la source a dit,
à côté du `period_end` que **nous** avons résolu : si l'ancre
`nextFiscalYearEnd` se révélait fausse sur un exercice décalé, la donnée brute
permettrait de recaler après coup au lieu d'être perdue.

### 7.9 Ce que cette mesure change au périmètre — et ce qu'elle ne tranche pas

Le §4.3 concluait qu'aucune option de périmètre n'était exécutable. Ce n'est plus
vrai :

| option | source | appels/jour | ce que ça rend |
|---|---|---|---|
| **portefeuille (4 titres)** | **yfinance** | 4 | **4 titres servis**, EPS + CA, 2 exercices |
| univers US large | FMP Basic | limité par la restriction de symboles | à cadrer (§4.3) |
| les deux | yfinance + FMP | 4 + N | recouvrement mesurable sur l'univers US |

**yfinance n'a pas de quota de clé** — c'est une lecture d'API publique, pas un
plan. Le coût d'un snapshot du portefeuille est donc de **4 appels par jour et
zéro euro**, contre les 250/jour partagés de FMP. C'est la différence la plus
lourde de conséquence de tout ce rapport.

**Ce que la mesure ne tranche pas, et qui reste à Daoudi :**

1. **La fragilité de yfinance est d'une autre nature que celle d'un plan.**
   FMP refuse proprement, avec un code. yfinance scrape : il peut changer de
   forme sans préavis, et il n'y a aucun contrat. Le dépôt le sait déjà — c'est
   sa source de repli partout. L'accepter comme source **primaire** d'un
   historique non reconstructible est une décision, pas une conséquence.
2. **Deux exercices d'horizon contre dix.** Un snapshot yfinance ne capturera
   jamais 2030. Si l'objet est la *révision* — comment le consensus 2026 bouge —
   deux exercices suffisent. Si l'objet est la *trajectoire longue*, non.
3. **Remplacer FMP à terme** : la mesure dit que FMP Basic ne sert aucun titre du
   portefeuille et que yfinance les sert tous les quatre. Elle ne dit pas ce que
   vaudrait un FMP payant, qu'aucun appel n'a testé ici.

---

---

## 8. PROPOSITION FINALE — après arbitrage des trois points du §7

**Arbitrage rendu par Daoudi**, et qui commande cette section :

1. **yfinance source primaire** du snapshot, en connaissance de cause — c'est
   déjà la source primaire de fait du terminal. **FMP snapshoté EN PARALLÈLE**
   sur son univers couvert : deux séries, jamais mélangées.
2. **Horizon 2 exercices accepté** pour le portefeuille. L'horizon long FMP vit
   sur sa propre série, là où elle existe.
3. **FMP ni remplacé ni upgradé** : rétrogradé en source de spécialité. Aucun
   plan payant.
4. Finnhub : hors du chantier, mesuré vide. Clé révoquée.

Toujours **aucune ligne de code**. Ce qui suit est à valider avant d'en écrire.

### 8.1 La frontière FMP, mesurée sur 30 symboles — et ce n'est pas une règle

30 symboles distincts appelés, échantillon volontairement biaisé vers le haut de
la capitalisation pour trouver le bord.

**Servis (12) :**

```
AAPL   MSFT   GOOGL   NVDA   TSLA   INTC
JPM    BAC    WFC     XOM    KO     PFE
```

**Refusés (18) :**

```
RIO   AIXA   EOG    TMDX   HALO   ANET   FSLR   DECK   TTD
SMCI  ENPH   DKS    ZS     TXRH   CROX   OLED   GILD   USB
```

**Trois hypothèses de règle, toutes les trois falsifiées par la mesure :**

| règle supposée | ce qui la casse |
|---|---|
| « les mega caps » | **GILD** (~140 Md$) refusé, **PFE** (~150 Md$) servi — voisins immédiats |
| « le S&P 100 » | **GILD** et **USB** en sont membres et sont refusés |
| « le DJIA » | **TSLA**, **XOM**, **BAC**, **WFC**, **PFE**, **GOOGL** n'en sont pas et sont servis |

Le secteur ne tranche pas non plus : deux banques d'un côté (`JPM`, `BAC`, `WFC`
servies) et une de l'autre (`USB` refusée) ; deux pharmas séparées (`PFE` servie,
`GILD` refusée).

> **Conclusion, et c'est la plus lourde de conséquence de tout le rapport :
> l'ensemble servi par FMP Basic est une LISTE, pas un critère.** On ne peut pas
> prédire si un symbole passera. On ne peut que le demander, et retenir la
> réponse.

C'est exactement ce que la table des refus du §4.1 rend possible, et ça la fait
passer de garde-fou à **mécanisme de découverte**. Le périmètre FMP n'est pas une
donnée d'entrée du chantier : c'est un **résultat** qu'il produit.

**Ce que cette mesure ne dit pas** : la taille de la liste. 12 sur un échantillon
choisi parmi les plus grosses capitalisations ne s'extrapole pas aux 7 266
symboles de l'univers — le taux réel y est nécessairement plus bas, et le
connaître exactement coûterait **7 266 appels, soit 29 jours** à 250/jour. On ne
le fera pas (§8.3).

### 8.2 Schéma définitif

#### Table 1 — `analyst_estimates_snapshot`

```
-- CLE PRIMAIRE (5 colonnes)
source          str    PK    "yfinance" | "fmp"
symbol          str    PK    NOTRE symbole, celui du portefeuille / de l'univers
period_type     str    PK    "annual" | "quarter"
period_end      date   PK    fin d'exercice ABSOLUE, resolue (cf. 8.2.a)
snapshot_date   date   PK    jour logique de capture, UTC

-- TRACABILITE DE LA SOURCE
symbol_returned str          le symbole rendu PAR la source
symbol_matches  bool         symbol_returned == symbol, calcule a l'ecriture
period_label    str          l'etiquette brute ("0y", "+1q") ; null si la source date
fiscal_year     int  index   derive de period_end, pour regrouper les revisions
fetched_at      timestamptz  instant REEL de la capture

-- VALEURS (toutes nullable, sans exception)
eps_low / eps_avg / eps_high                    float
revenue_low / revenue_avg / revenue_high        float
ebitda_low / ebitda_avg / ebitda_high           float    -- fmp seul
ebit_low / ebit_avg / ebit_high                 float    -- fmp seul
net_income_low / net_income_avg / net_income_high  float -- fmp seul
sga_low / sga_avg / sga_high                    float    -- fmp seul

-- LES TROIS COMPTES, SEPARES
num_analysts_eps         int
num_analysts_revenue     int
num_analysts_opinions    int    -- yfinance info.numberOfAnalystOpinions ; null chez fmp

-- CONTEXTE yfinance, gratuit a l'ecriture
year_ago_eps / year_ago_revenue      float
eps_current / eps_7d / eps_30d / eps_60d / eps_90d   float   -- eps_trend
eps_up_7d / eps_up_30d / eps_down_7d / eps_down_30d  int     -- eps_revisions
```

#### Table 2 — `analyst_estimates_capture` (la table des refus, conservée)

```
source          str    PK
symbol          str    PK
snapshot_date   date   PK

status          str    "ok" | "refused" | "empty" | "anchor_unresolved" | "error"
rows_written    int
http_status     int    nullable
error_message   str    nullable
symbol_returned str    nullable
fetched_at      timestamptz
```

**Elle porte trois choses qu'aucune autre ne porte** : « on a regardé et la
source a refusé » (18 lignes sur 30 dès le premier jour), la **découverte du
périmètre FMP** (§8.1), et la preuve qu'une journée n'a pas été sautée.

#### a) `period_end` — règle d'ancrage, écrite y compris pour le non testé

FMP **date** ses périodes (`2026-09-27`) : `period_end` = la valeur brute, rien à
résoudre.

yfinance **étiquette** (`0y`, `+1y`). Règle :

```
period_end('0y')  = info["nextFiscalYearEnd"]          -- fin de l'exercice EN COURS
period_end('+1y') = nextFiscalYearEnd + 1 an, meme mois et meme jour
```

**Vérifié sur les 4 titres** : `2026-12-31` partout, recoupé par `yearAgoEps`
(RIO `0y` porte `6,6920`, le réalisé FY2025).

**Limite assumée : les 4 clôturent au 31 décembre.** La règle n'est donc pas
testée sur un exercice décalé. Trois protections, dont deux existent précisément
pour ce cas :

1. **La règle ne suppose jamais décembre.** Elle lit `nextFiscalYearEnd` chez
   l'émetteur. Un AAPL de septembre serait ancré au 27/09 sans code particulier.
2. **`period_label` conserve l'étiquette brute.** Si l'ancrage se révélait faux,
   la donnée reste **recalable après coup** au lieu d'être perdue. C'est la seule
   raison d'être de cette colonne, et elle vaut son octet.
3. **Garde-fou explicite, pas de devinette.** Si `nextFiscalYearEnd` est absent,
   ou à plus de **400 jours** de `snapshot_date`, la ligne n'est **pas écrite** :
   la table 2 reçoit `status: "anchor_unresolved"`. Une période mal datée est
   pire qu'une période absente — elle se mélangerait silencieusement à une autre.

**Le trimestriel yfinance n'est PAS ingéré au jour 1.** `mostRecentQuarter` est
servi (2026-06-30 sur les 4), mais rien dans la mesure ne prouve que `0q` soit
« le trimestre suivant ». Ancrer sur une supposition contredirait tout le reste
de ce rapport. `period_type: "quarter"` existe dans la clé — elle est là pour le
jour où la règle sera mesurée, ce qui est précisément l'argument du §4.1 sur
l'absence de migrations.

#### b) `0` trimestriel de RIO — règle de conversion, écrite

Mesuré (§7.3.b) : yfinance rend les trimestres non couverts de RIO en **zéros**
dans `revenue_estimate` et en `NaN` dans `earnings_estimate`. Deux
représentations du même vide, dans le même payload.

```
REGLE : une valeur est ingeree comme NULL si le compte d'analystes
        de SA metrique vaut 0 ou est absent.

        Le test porte sur numberOfAnalysts, JAMAIS sur la valeur.
```

**Le test ne porte pas sur la valeur, et c'est le point.** Filtrer « si `avg == 0`
alors `null` » détruirait un vrai zéro — un EPS prévisionnel nul existe, une
société à l'équilibre en publie. Le compte d'analystes, lui, dit combien de gens
ont formulé la prévision : **zéro analyste, donc pas de prévision, donc `null`**.
C'est la doctrine `null ≠ 0` du dépôt appliquée à l'endroit où elle est
vérifiable.

Conséquence sur RIO au jour 1 : les 2 lignes trimestrielles ne seraient pas
écrites (trimestriel hors périmètre), et les 2 annuelles le seraient
intégralement.

#### c) `symbol_returned` — stocké ET comparé

Mesuré (§7.6) : Finnhub rend `RIO.L` quand on demande `RIO`. Finnhub est hors
chantier, mais **la classe de défaut ne l'est pas** — c'est la même que la
réattribution `GORO` et la collision `BCPC`/`BC-PC`.

```
symbol_returned = ce que la source a mis dans SON champ symbole
symbol_matches  = (symbol_returned == symbol), calcule a l'ecriture
```

La ligne est **écrite quand même** avec `symbol_matches: false` — on ne jette pas
une mesure, on la marque. Un `false` est une anomalie à lire, pas une erreur à
taire. Sur les 12 symboles FMP servis, `data[].symbol` est égal au symbole
demandé dans les 12 cas ; la colonne coûte donc zéro aujourd'hui et attrape le
jour où ça change.

#### d) Les trois comptes, séparés — rappel du chiffre qui l'impose

```
ticker    info.numberOfAnalystOpinions   earnings_estimate 0y   revenue_estimate 0y
RIO                                  9                      6                    19
AIXA.DE                             15                     15                    14
EOG                                 27                     27                     9
TMDX                                10                      9                    13
```

Aucun des quatre n'a les trois égaux. Trois panels distincts, trois colonnes.
`num_analysts_opinions` est `null` côté FMP, qui ne sert pas cette notion — un
`null` par **absence de concept**, pas par absence de donnée, et la colonne
`source` suffit à le lire.

### 8.3 Périmètre jour 1, et le coût en appels

| série | source | symboles | appels/jour | lignes/jour |
|---|---|---|---|---|
| **portefeuille** | yfinance | **4** (RIO, AIXA.DE, EOG, TMDX) | **4** | 8 (2 périodes annuelles × 4) |
| **univers couvert** | FMP | **12** (les servis du §8.1) | **12** | 120 (10 périodes × 12) |
| | | **16** | **16** | **128** |

**Coût FMP : 12 appels sur les 250 quotidiens, soit 4,8 % du budget** — et le
budget reste **partagé avec l'API vivante** (§1.3). C'est confortable, et ça le
reste même si la liste double.

**Coût yfinance : 4 appels, aucun quota, aucun euro.** C'est la différence
structurelle entre les deux séries.

**La découverte du périmètre FMP est un job, pas un préalable.** Sonder les
7 266 symboles de l'univers coûterait 29 jours de budget entier ; on ne le fait
pas. À la place, le job quotidien **sonde N candidats non encore testés** en plus
de son périmètre connu, et écrit le résultat dans la table 2 :

```
budget quotidien FMP    250
  API vivante (marge)  -150
  perimetre connu       -12
  sondage               = 88 candidats/jour maximum
```

À 50 candidats/jour — marge volontairement large — les 200 plus grosses
capitalisations de l'univers sont couvertes en **4 jours**, et la liste servie
cesse d'être une devinette. **La table des refus se remplit d'elle-même, et le
périmètre s'étend sans intervention.** Un candidat refusé est re-sondé rarement
(mensuellement, pas quotidiennement) : un refus de plan ne change pas d'un jour à
l'autre, et un refus recoûte un appel à chaque fois puisqu'il n'est jamais mis en
cache (§1.3).

### 8.4 Journal contre plein — chiffré, et je change d'avis

Le §4.2 recommandait « plein si ≤ 20 symboles, journal au-delà ». Le périmètre
mesuré tombe à 16, donc pile sur le seuil. Le calcul refait sur les **vraies**
lignes le tranche autrement, et plus largement.

```
                        lignes/jour   lignes/an    taille/an   ans jusqu'a 133 Mo
plein, perimetre jour 1        128      46 720       ~9,3 Mo               ~14
plein, si la liste FMP
  atteignait 60 symboles       608     221 920      ~44,4 Mo                ~3
journal (estime, cf. infra)    ~15       5 500       ~1,1 Mo              >100
```

**Recommandation : PLEIN.** Trois raisons, dans cet ordre :

1. **Le volume ne justifie pas la complexité.** 9,3 Mo/an, contre les 6,2 Mo de
   `financial_metrics` et les 133 Mo refusés au chantier bulk. Le seuil de refus
   est à **14 ans**. Optimiser maintenant, c'est payer une complexité certaine
   contre un gain hypothétique.
2. **Le journal déplace le coût vers la LECTURE.** Lire « la série du consensus
   EPS 2026 de RIO » sur une table pleine est un `WHERE` ; sur un journal, il
   faut reconstruire par report de la dernière valeur connue — c'est-à-dire
   réintroduire exactement le mécanisme de `carried_forward` que
   `/portfolio/history` a dû expliciter, mais dans l'ingestion.
3. **Le taux de changement n'est pas mesuré, il est estimé.** `eps_trend` donne
   un indice — sur `0y`, RIO et AIXA ont bougé en 7 jours, TMDX non
   (`1.55900` = `1.55900`) — mais trois points ne font pas un taux. **Choisir le
   journal reviendrait à dimensionner sur une estimation ; choisir le plein ne
   suppose rien.**

**Le déclencheur de bascule est écrit d'avance, pour ne pas dépendre d'une
vigilance** : si la table dépasse **500 000 lignes** (≈ 100 Mo, ≈ le seuil déjà
refusé une fois), le passage au journal se pose. La table 2 donne le compteur.

### 8.5 Scheduler — trois options, une recommandation, une vérification à faire

**Rappel de l'état mesuré (§3.1) : il n'existe rien.** Pas de dépendance, pas de
tâche dans `lifespan`, pas de `railway.json`, pas de `.github/workflows`, un seul
process `web` au `Procfile`.

| option | ce que ça demande | ce que ça coûte |
|---|---|---|
| **A — Railway Cron** | un service supplémentaire dans le projet, `startCommand` = `python -m scripts.snapshot_estimates`, `cronSchedule` renseigné | **à vérifier dans le dashboard** : je n'ai aucun moyen de lire le plan Railway depuis le dépôt. C'est la seule inconnue de cette section |
| **B — worker permanent** | un second process au `Procfile` avec sa propre boucle | un conteneur qui tourne 24 h pour 30 s de travail ; et deux instances écriraient deux fois |
| **C — endpoint + cron externe** | une route protégée + un appel planifié depuis l'extérieur | ouvre une route qui écrit en base ; le déclencheur sort du projet |
| **D — tâche dans `lifespan`** | `asyncio.create_task` | **écartée** : un redémarrage Railway rate la fenêtre en silence, et rien ne le signale |

**Recommandation : A, avec repli sur C.**

A est le seul qui garde la forme des trois `refresh_*` existants : **un module
`scripts/` lançable à la main, à l'identique**. C'est ce qui rend une journée
manquée rattrapable — `python -m scripts.snapshot_estimates --date 2026-09-07` —
et c'est la propriété que B et D détruisent tous les deux.

Si les cron jobs ne sont pas disponibles sur le plan, **C plutôt que B** : une
route `POST /internal/snapshot` protégée par `SharedKeyMiddleware` (déjà en
place, §CLAUDE.md) et déclenchée par un cron externe. Le déclencheur est dehors,
mais le code reste dedans et reste rejouable.

**Vérification à faire par Daoudi avant le code** : le projet Railway expose-t-il
des cron jobs ? C'est la dernière inconnue qui change une décision.

### 8.6 Le contournement du cache Redis, sans casser les autres consommateurs

Le problème (§0) : `CACHE_TTL["fundamentals"]` vaut **7 jours**, donc un job
quotidien qui passe par `FMPService.get_analyst_estimates` relirait Redis six
jours sur sept et écrirait six copies identiques sous six `snapshot_date`
différentes. **Un faux vert parfait** : la table se remplit, chaque ligne est
horodatée, et rien n'est frais.

**Trois options, et deux sont mauvaises :**

| option | pourquoi non |
|---|---|
| baisser le TTL `fundamentals` à 24 h | touche **20 endpoints** qui n'ont rien demandé, et multiplie par 7 leur consommation du budget partagé de 250/jour |
| appeler FMP hors de `FMPService` | duplique la gestion d'erreur, le mapping `Legacy Endpoint`, la traduction en exceptions — et les deux chemins divergeront |
| **un drapeau sur `_get`** | ci-dessous |

**Retenu : `bypass_cache: bool = False` sur `FMPService._get`, qui saute la
LECTURE et conserve l'ÉCRITURE.**

```
cache.get   saute si bypass_cache
cache.set   TOUJOURS execute
```

L'asymétrie est le cœur de la proposition, et elle a trois effets :

1. **Le job voit toujours la donnée fraîche** — c'est ce qu'on cherchait.
2. **Les autres consommateurs ne changent pas de comportement** : le défaut
   `False` laisse les 20 endpoints strictement identiques. Un test le verrouille.
3. **Le job RÉCHAUFFE le cache pour tout le monde.** L'API servira au pire une
   donnée de 24 h au lieu de 7 jours, gratuitement, parce que le job est passé.
   Un contournement qui améliore les autres appelants plutôt que de les ignorer.

Côté yfinance, **rien à contourner** : les sept accesseurs d'estimations ne sont
pas encore appelés par le dépôt, donc n'ont ni clé de cache ni TTL. Le job les
lit directement. Si une famille `estimates` était cachée un jour, elle devrait
naître avec sa propre clé de TTL — jamais sous `fundamentals`, dont ce chantier
montre exactement pourquoi il est trop long pour ce genre de donnée.

### 8.7 Ce qui reste à valider avant le code

1. **Le schéma du §8.2** — et il est à valider **pour de bon** : sans migrations,
   une table de snapshot se remplit dès le premier jour et ne se modifie plus
   sans intervention manuelle sur une donnée non reconstructible.
2. **Les cron jobs Railway** (§8.5) — la seule inconnue factuelle qui reste.
3. **La liste FMP du jour 1** : partir des 12 mesurés, ou attendre les 4 jours de
   sondage du §8.3 pour démarrer sur une liste stabilisée.

### 8.8 Ce que cette proposition ne prétend pas

Que la liste FMP des 12 soit complète — elle est le résultat d'un échantillon de
30, biaisé vers le haut de la capitalisation, et le §8.1 dit pourquoi aucune
règle ne permet de la deviner.

Que l'ancrage `nextFiscalYearEnd` tienne sur un exercice décalé — il n'est
vérifié que sur quatre émetteurs qui clôturent tous au 31 décembre, et le
garde-fou des 400 jours existe pour que l'échec soit visible plutôt que silencieux.

Et que le taux de changement du consensus justifie ou non le journal — il est
estimé sur trois points, pas mesuré. C'est la raison pour laquelle la
recommandation est celle qui ne suppose rien.

---

---

## 9. IMPLÉMENTATION — ce qui a été écrit, et les deux défauts que l'écriture a révélés

Schéma du §8.2 validé tel quel, périmètre du §8.3, plein du §8.4, Railway Cron
du §8.5 confirmé disponible. Ce qui suit est le code, et ce que son exécution a
appris.

### 9.1 Les fichiers

| fichier | rôle | lignes |
|---|---|---|
| `app/services/estimates_snapshot.py` | logique **pure** — stdlib, ni réseau, ni base, ni pandas | ~430 |
| `app/db/models.py` | `AnalystEstimatesSnapshot` + `AnalystEstimatesCapture` | +170 |
| `scripts/snapshot_estimates.py` | le job : fetch, périmètre, écriture, CLI | ~430 |
| `app/services/fmp.py` | `bypass_cache` sur `_get` et `get_analyst_estimates` | +25 |
| `tests/test_estimates_snapshot.py` | 44 cas | ~520 |
| `tests/fixtures/estimates/*.json` | jeu réel du 2026-09-06 | 5 fichiers |

La séparation logique pure / job est celle de `thirteenf.py` et
`short_interest.py` : les 44 tests tournent **hors ligne**, sans mock de base ni
de réseau.

### 9.2 DDL rejouable, et aucune écriture sur l'existant

Les deux tables naissent **vides**, donc `Base.metadata.create_all` les crée
sans toucher aux six autres. `init_db` est rejouable : `create_all` ne recrée
pas ce qui existe.

Elles ne sont **volontairement pas** dans `_RECREATED_WHEN_EMPTY`. Dès le
lendemain du premier run elles portent une donnée non reconstructible — un
consensus du 6 septembre ne se rattrape pas — exactement comme `transactions`.
Les y mettre ferait qu'une table momentanément vide serait détruite au boot.

L'écriture est un `INSERT ... ON CONFLICT DO UPDATE` sur la clé naturelle, donc
**idempotente** : vérifié en rejouant le même jour deux fois, 8 lignes puis
8 lignes, sans doublon. Le dialecte est détecté à l'exécution — Postgres en
production, SQLite pour un run local sur base jetable.

Les deux tables sont écrites dans **une seule transaction** : une capture qui
survivrait à des lignes perdues affirmerait « voici ce qu'on a écrit » sur une
table qui ne les porte pas.

### 9.3 Le job, rejouable à la main

```bash
python -m scripts.snapshot_estimates                     # aujourd'hui
python -m scripts.snapshot_estimates --date 2026-09-07   # RATTRAPAGE
python -m scripts.snapshot_estimates --dry-run           # sans écrire
python -m scripts.snapshot_estimates --skip-fmp          # portefeuille seul
python -m scripts.snapshot_estimates --probe-limit 0     # sans sondage
```

**`--date` est la commande de rattrapage d'une fenêtre manquée**, et c'est la
propriété qui a fait préférer un module `scripts/` à une tâche de fond : un
redémarrage rate la fenêtre en silence, un module se rejoue. Le cron Railway
appellera exactement la même commande que Daoudi.

### 9.4 Deux défauts trouvés en EXÉCUTANT, pas en relisant

**a) Les scalaires numpy ne franchissent pas la frontière.** `frame.loc[...]`
rend des `numpy.int64` / `numpy.float64`. `json.dump` les refuse — c'est ainsi
qu'ils sont apparus, en figeant les fixtures — et **`asyncpg` les aurait
refusés à l'écriture en production**, sur un chemin que SQLite tolère. Le
défaut serait donc apparu au premier run Railway, pas en local. `_native()`
convertit à la frontière, et un test le verrouille.

C'est l'argument pour une fixture produite **par le chemin réel** plutôt
qu'écrite à la main : une fixture écrite à la main aurait porté des `int`
Python et n'aurait rien révélé.

**b) `symbol_matches` criait sur un cas normal.** Au premier run réel, `AIXA`
sortait avec `symbol_matches = False` sur toutes ses lignes : yfinance rend
`AIXA.DE` parce que c'est ce qu'on lui a demandé — **notre propre mapping de
cotation**, pas une divergence de source.

La comparaison portait sur le ticker de portefeuille ; elle porte désormais sur
le symbole **demandé**. Le détecteur reste armé — un test vérifie qu'une
réponse sur une troisième place (`AIXA.SG`) est toujours marquée — mais il ne
se déclenche plus sur le cas normal. **Un détecteur qui crie tous les jours
cesse d'être lu, et c'est exactement ce qui aurait masqué un vrai `RIO.L`.**

Aucun des deux ne serait apparu sans l'exigence 4. Ils sont la raison d'être du
run réel.

### 9.5 Le run réel — base jetable SQLite, 2026-09-06

`load_dotenv()` n'écrase pas l'environnement : `DATABASE_URL` posée dans le
shell l'emporte, la base de production n'est jamais ouverte.

```
COMPTE PAR SOURCE  (analyst_estimates_snapshot)
  fmp          4 lignes   1 symbole(s)
  yfinance     8 lignes   4 symbole(s)
  TOTAL       12 lignes

TABLE DES CAPTURES  (analyst_estimates_capture)
  fmp        ok         1
  fmp        refused    3
  yfinance   ok         4
```

**yfinance — 3 lignes servies :**

```
AIXA  0y   2026-12-31  eps=0.73555   rev=576034280.0     nEPS=15 nREV=14 nOPI=15  returned='AIXA.DE' match=1
AIXA  +1y  2027-12-31  eps=1.3562    rev=802465090.0     nEPS=15 nREV=14 nOPI=15  returned='AIXA.DE' match=1
EOG   0y   2026-12-31  eps=16.57013  rev=29839714780.0   nEPS=27 nREV=9  nOPI=27  returned='EOG'     match=1
```

Les trois comptes d'analystes d'EOG sont bien **27 / 27 / 9** en base, séparés.

**fmp — 3 lignes servies :**

```
BAC  2024-12-31  eps=3.20061  rev=102053663167.0  ebitda=28930144432.0  ni=24080120240.0  nEPS=13 nOPI=None label=None
BAC  2025-12-31  eps=3.81486  rev=110576445949.0  ebitda=34243709059.0  ni=28752368295.5  nEPS=15 nOPI=None label=None
BAC  2026-12-31  eps=4.64277  rev=124029785624.0  ebitda=41717859541.0  ni=35899509003.5  nEPS=15 nOPI=None label=None
```

`nOPI=None` et `label=None` : `null` par absence de **concept**, pas de donnée.
FMP ne sert pas de compte d'opinions et date ses périodes, donc il n'y a rien à
ancrer. `source` suffit à lire la différence.

**Les refus, avec message et date :**

```
fmp AAPL 2026-09-06 refused http=503 msg='SourceUnavailableError: Source fmp indisponible : clé absente'
fmp EOG  2026-09-06 refused http=503 msg=...
fmp MSFT 2026-09-06 refused http=503 msg=...
```

**Précision qui compte : ces trois refus viennent de l'absence de clé FMP en
local, pas de la restriction de plan.** Le mécanisme est identique — une
`SourceUnavailableError` devient une ligne `refused` datée et motivée — mais ce
run ne rejoue pas la frontière du §8.1. Les 12 symboles servis y ont été
mesurés en production ; les lignes FMP ci-dessus viennent de la fixture réelle
de BAC, écrite par le vrai chemin d'écriture. **Le premier run Railway avec la
clé sera la première vérification de bout en bout du fetch FMP.**

**Le piège RIO, en base :**

```
labels RIO : ['0y', '+1y']          <- le trimestre n'est PAS ecrit
eps_avg 0y : (8.6537, 62687503370.0)
```

Le trimestre à zéro analyste ne produit aucune ligne, et les deux exercices
annuels portent leurs vraies valeurs.

### 9.6 Les tests

**44 cas**, tous hors ligne. Les quatre pièges de la commande sont chacun un
cas, et plusieurs sont doublés d'un garde-fou sur la fixture elle-même :

- **0 trimestriel de RIO → `null`** — plus `test_a_genuine_zero_survives...`,
  qui est le vrai point : le test porte sur le compte, pas sur la valeur, sinon
  un EPS prévisionnel légitimement nul serait détruit. Et
  `test_rio_quarterly_revenue_is_a_zero_in_the_raw_fixture` tombera le jour où
  yfinance changera de forme, au lieu de laisser la règle protéger un cas
  disparu.
- **`symbol_returned` divergent → ligne écrite, `symbol_matches` false** — plus
  le cas du mapping (`AIXA.DE` n'est pas une divergence) et celui d'un symbole
  absent (`None`, jamais `False` : on ne compare pas ce qui n'existe pas).
- **Ancre irrésoluble → `anchor_unresolved`**, aucune ligne écrite, motif
  conservé. Plus le cas de l'exercice décalé, qui vérifie la **règle** que le
  rapport engage sans pouvoir la mesurer.
- **Refus → capture avec message et date**, et `refused ≠ empty`.
- **`bypass_cache`** : trois cas séparés — la lecture est sautée, l'écriture est
  **conservée**, et le défaut reste inchangé pour les 20 autres endpoints.

```
tests/test_estimates_snapshot.py    44 passed
suite complète                    1215 passed, 55 skipped, 0 échec, 231 s
```

### 9.7 Le câblage cron Railway — après merge, et ce qu'il faudra écrire

Non fait ici, délibérément : la PR n'ajoute aucun fichier de configuration
Railway. Au câblage, à documenter dans ce même rapport :

1. le mécanisme retenu — **Cron Schedule sur un service dédié** ou template —
   et pourquoi ;
2. la `startCommand` exacte, qui doit être `python -m scripts.snapshot_estimates`
   sans argument : le jour logique par défaut est la date UTC du run ;
3. **la commande de rattrapage**, à garder sous la main :

   ```bash
   python -m scripts.snapshot_estimates --date AAAA-MM-JJ
   ```

4. l'heure choisie et son fuseau — un cron UTC qui tombe pendant la séance US
   capturerait un consensus en cours de révision plutôt qu'un consensus de
   clôture.

### 9.8 Ce que cette implémentation ne prouve pas

Que le fetch FMP fonctionne bout en bout : il n'a pas de clé en local, et les
lignes FMP du run viennent de la fixture réelle passée par le vrai chemin
d'écriture. Le premier run avec la clé le tranchera.

Que l'ancrage tienne sur un exercice décalé : la règle est testée, aucun
émetteur réel à exercice non calendaire ne l'est. Le garde-fou des 400 jours
existe pour que l'échec soit visible plutôt que silencieux, et `period_label`
pour qu'il soit réparable.

Et que le trimestriel soit ingérable : il reste hors périmètre tant que
personne n'aura mesuré à quoi `0q` correspond.

---

---

## 10. #78 EN PRODUCTION — et le câblage cron, prêt à exécuter

`#78` mergée en squash (`15277e3`, 2026-09-06T17:59:42Z). `state=MERGED`, `main`
distant à `15277e3`, 0 PR ouverte : trois preuves concordantes, pas une commande
muette prise pour un succès.

### 10.1 Le détecteur, cette fois, ce sont les tables elles-mêmes

Les chantiers précédents basculaient un `shape_version`. Celui-ci n'en a aucun —
aucune route n'expose les deux tables neuves, et rien ne distingue de l'extérieur
« déployé » de « pas encore déployé ».

**Sauf que `create_all` ne tourne qu'au démarrage.** Leur existence en base
prouve donc que le nouveau code a booté :

```
TABLES EN PROD (switchyard.proxy.rlwy.net)
  analyst_estimates_capture                0 lignes  <-- NEUVE
  analyst_estimates_snapshot               0 lignes  <-- NEUVE
  financial_metrics                     6909 lignes
  oauth_authorization_codes                0 lignes
  oauth_tokens                             3 lignes
  thirteenf_breadth                    14812 lignes
  transactions                            26 lignes
  universe                            112611 lignes
```

**Les deux tables existent et sont vides**, ce qui est l'état attendu : aucun run
du job n'a encore eu lieu. Les six autres tables portent exactement les comptes
connus — `transactions` à 26, `universe` à 112 611, `financial_metrics` à 6 909,
`thirteenf_breadth` à 14 812. **Aucune table existante n'a été touchée.**

Structure servie, conforme au §8.2 :

```
analyst_estimates_snapshot : 42 colonnes
  cle primaire : ['source', 'symbol', 'period_type', 'period_end', 'snapshot_date']
analyst_estimates_capture  :  9 colonnes
  cle primaire : ['source', 'symbol', 'snapshot_date']
```

`source` est bien la **première colonne de la clé primaire**, et pas une
étiquette.

### 10.2 Contrôles négatifs

**`/portfolio/summary` inchangé** : `shape_version` **`v9`**, 26 transactions,
les quatre quantités intactes, `cash_eur` toujours `null` sur
`unrepresentable_movements`. Le chantier n'a touché ni le module portefeuille ni
sa forme.

**Le chemin FMP répond normalement** : `/ticker/KO/analyst-estimates` rend
**200**, `source: "fmp"`, 10 exercices. C'est le contrôle qui compte pour
`bypass_cache` — son défaut est `False`, et la route ne le passe pas, donc les
20 endpoints qui traversent `_get` lisent le cache exactement comme avant. Une
régression ici aurait été un `503` ou un contournement du cache généralisé.

**Un bonus non demandé, et qui tombe bien** : `xirr_valuation_date` vaut
**`2026-09-04`** pour un appel du dimanche 06/09, avec `xirr_window_days: 185` et
les quatre `price_priced_at` au vendredi. Le correctif #73 tient toujours — la
date suit les prix, pas le calendrier — quinze jours après le contrôle du §8.12.

### 10.3 Le câblage cron Railway — mécanisme proposé

**Recommandation : un SERVICE DÉDIÉ avec Cron Schedule, dans le projet
existant.** Pas un template.

Trois raisons :

1. **Le service partage les variables du projet** — `DATABASE_URL`, `FMP_API_KEY`,
   `REDIS_URL`. Un template en créerait un jeu séparé, et deux jeux de secrets
   divergent le jour où l'un est tourné et pas l'autre.
2. **Il déploie le MÊME dépôt**, donc le même commit que l'API. Un job qui
   tournerait sur une version différente du code écrirait dans un schéma qu'il
   n'a pas créé.
3. **Le `Procfile` reste intact.** Sa ligne `web:` est la seule ; la commande du
   cron se pose dans les réglages du service, pas dans le dépôt.

**Réglages, précisément :**

```
Source            le meme depot GitHub, branche main
Start Command     python -m scripts.snapshot_estimates
Cron Schedule     0 22 * * *
Restart Policy    NEVER
```

**`Restart Policy: NEVER` n'est pas un détail — c'est le piège.** Un service
Railway redémarre par défaut un process qui se termine. Or ce job **se termine
volontairement** (`sys.exit(main())`, code 0 en succès). Avec la politique par
défaut, une exécution réussie serait relue comme un crash et relancée
immédiatement : le cron deviendrait une boucle, et les 12 appels FMP quotidiens
se transformeraient en un épuisement du budget de 250 en une vingtaine de
minutes. Le job est idempotent, donc la base ne serait pas corrompue — **c'est le
quota qui paierait**, et silencieusement.

> **CORRECTION DU 07/09/2026 — le réglage `Restart Policy` est INOPÉRANT sur un
> service cron.** Le texte ci-dessus reste tel qu'il a été écrit ; c'est son
> mécanisme qui est faux, pas sa conclusion.
>
> Relevé à l'écran par le product owner sur le service `soothing-beauty`,
> l'interface Railway porte sous le champ la mention littérale :
>
> *« Services with a cron schedule do not have a restart policy. »*
>
> Pour un service à horaire cron, Railway n'applique donc **aucune** politique
> de redémarrage — ni `NEVER`, ni `ON_FAILURE`, ni `ALWAYS`. La boucle
> redoutée ici n'était pas évitable par un réglage : **elle n'était pas
> possible.** Poser `Never` ne fait aucun mal, mais ne protège de rien.
>
> Ce qui protège réellement le quota FMP, et qu'il faut retenir à la place :
> la plateforme n'applique aucune politique à un cron, l'horaire `0 22 * * *`
> borne la cadence à une exécution par nuit, et le job est idempotent.
>
> Attention au piège de vérification : l'API GraphQL de Railway **sert quand
> même** `restartPolicyType` pour un service cron (mesuré le 07/09/2026 :
> `ON_FAILURE`, `restartPolicyMaxRetries: 10`). C'est un résidu stocké, pas un
> état effectif, et rien dans la réponse ne le signale. **L'écran fait foi, pas
> l'API** — cette lecture a été faite de travers une fois, le 07/09/2026, et la
> démonstration complète est dans `docs/prod/verif_82_halal_status.md` §7
> et §7bis.
>
> Reste ouvert, et c'est le vrai point de vigilance de ce § : le paragraphe
> suivant, qui demande si Railway lance une occurrence quand la précédente
> tourne encore.

À vérifier au câblage, parce que je ne peux pas le lire d'ici : que Railway ne
lance pas une occurrence si la précédente tourne encore. Le job dure quelques
dizaines de secondes contre 24 h d'intervalle, donc le cas est théorique, mais
il vaut d'être connu avant de raccourcir un jour la cadence.

### 10.4 L'heure : 22:00 UTC, et pourquoi celle-là

Quatre contraintes, et une seule heure les satisfait toutes.

| contrainte | ce qu'elle exclut |
|---|---|
| **après la clôture US** — un consensus capturé en séance est en cours de révision | tout ce qui est avant 20:00 UTC (21:00 l'hiver) |
| **après la clôture XETRA** — `AIXA.DE` est dans le périmètre | avant 15:30 UTC (16:30 l'hiver) |
| **loin de minuit UTC** — le jour logique par défaut est la date UTC du run | 23:00 et au-delà |
| **stable toute l'année** — un cron UTC ne suit pas l'heure d'été américaine | une heure calée au plus juste sur la clôture |

**22:00 UTC** laisse **2 h** après la clôture US en été (20:00 UTC) et **1 h** en
hiver (21:00 UTC) — après la clôture dans les deux régimes, sans avoir à changer
le cron deux fois par an. Et il reste **2 h de marge avant minuit UTC** : un run
qui déborderait ne basculerait pas son `snapshot_date` au lendemain.

C'est ce dernier point qui écarte 23:00 UTC, qui donnerait pourtant une marge
plus confortable l'hiver : à 23:00, un job lent de plus d'une heure écrirait des
lignes datées du lendemain **sans que rien ne le signale** — la capture porte le
jour logique calculé au démarrage, pas à l'écriture.

**Tous les jours, week-ends compris.** C'est la conséquence directe du mode
*plein* arbitré au §8.4 : la série porte un point par jour, et un trou y signifie
« on n'a pas regardé », jamais « rien n'a changé ». Restreindre aux jours
ouvrés fabriquerait des trous attendus qu'il faudrait ensuite apprendre à
distinguer des vrais. Coût : 12 appels FMP par jour sur 250, week-end compris.

### 10.5 Rattrapage d'une fenêtre manquée

```bash
railway run --service <service-cron> python -m scripts.snapshot_estimates --date 2026-09-07
```

Ou en local, avec `DATABASE_URL` pointant sur la production. C'est exactement la
commande du cron, plus `--date` — et c'est la propriété qui a fait préférer un
module `scripts/` à une tâche de fond.

**Ce que le rattrapage NE rend pas** : les estimations *de ce jour-là*. Les
sources ne servent que le consensus courant ; `--date 2026-09-07` lancé le 10
écrirait la valeur du 10 sous la date du 7. **Un jour manqué est perdu**, et le
rattrapage ne vaut que pour un run échoué le jour même. Le champ `fetched_at`
est ce qui rend le mensonge détectable : il porte l'instant réel de la capture,
et un écart avec `snapshot_date` se lit en une requête.

### 10.6 Le premier run avec la clé — ce qu'il faudra regarder

C'est la seule chose que ni les tests ni le run local n'ont pu trancher (§9.8) :
mes trois refus venaient de l'absence de clé FMP, pas de la restriction de plan.

```sql
SELECT source, status, COUNT(*) FROM analyst_estimates_capture
 WHERE snapshot_date = '<le jour>' GROUP BY source, status;
```

Attendu : `yfinance ok 4`, et côté FMP un mélange de `ok` et de `refused` dont
la répartition **est** la frontière du §8.1 — 12 servis attendus sur les 12
amorces, plus le résultat du sondage des 50 candidats. Si les 12 amorces
rendaient `refused`, ce ne serait pas la frontière mais la clé, et le message
conservé dans `error_message` le dirait.

À surveiller aussi : `symbol_matches = false`, qui doit être **vide**. Une ligne
marquée serait une source résolvant un symbole autrement que nous — le cas
`RIO.L`, celui pour lequel la colonne existe.

---

---

## 11. PREMIER RUN CRON RÉEL — et le 402 qui n'est PAS arrivé dans la table

Déclenché par le schedule le **2026-09-06 à 22:02 UTC**, comme prévu au §10.4.
Le fetch FMP avec la clé est prouvé : c'est la vérification que ni les tests ni
le run local ne pouvaient rendre (§9.8).

### 11.1 Ce qui est en base

```
analyst_estimates_snapshot          134 lignes
  fmp        120 lignes   12 symboles   (10 exercices chacun)
  yfinance    14 lignes    7 symboles   (2 exercices chacun)

analyst_estimates_capture            69 lignes
  fmp        ok        12
  fmp        refused   50
  yfinance   ok         7
```

Conforme au compte rendu du job, ligne pour ligne. `symbol_matches = false` :
**0 ligne** — aucune source n'a résolu un symbole autrement que nous.

**yfinance — 3 lignes :**

```
AIXA  0y   2026-12-31  eps=0.73555  rev=576034280      nEPS=15 nREV=14 nOPI=15  returned='AIXA.DE' match=true
AIXA  +1y  2027-12-31  eps=1.35620  rev=802465090      nEPS=15 nREV=14 nOPI=15  returned='AIXA.DE' match=true
CRWD  0y   2027-01-31  eps=1.25634  rev=6006238900     nEPS=49 nREV=47 nOPI=50  returned='CRWD'    match=true
```

**fmp — 3 lignes :**

```
AAPL  2021-09-25  eps=5.60786  rev=366419852406  ebitda=112207740754  nEPS=19  nOPI=null  label=null
AAPL  2022-09-24  eps=6.09835  rev=392776831583  ebitda=128537958615  nEPS=12  nOPI=null  label=null
AAPL  2023-09-30  eps=6.05760  rev=383094279806  ebitda=136090710429  nEPS=24  nOPI=null  label=null
```

**Les 12 servis par FMP sont exactement les 12 amorces du §8.1** — `AAPL BAC
GOOGL INTC JPM KO MSFT NVDA PFE TSLA WFC XOM`, 10 exercices chacun. La frontière
mesurée en Phase 0 se rejoue à l'identique un mois plus tard, cette fois par le
job et non à la main.

### 11.2 Le 402 est dans les LOGS, pas dans la table — et la table dit faux

C'est le résultat le plus important de ce run, et il contredit le compte rendu
attendu.

```
attendu (logs)   402 Payment Required
en base          http_status = 503   sur les 50, sans exception
                 error_message = "SourceUnavailableError: Source fmp indisponible : réponse non JSON"
```

**Zéro ligne à 402.** Deux défauts se composent :

1. **`FMPService._get` ne connaît pas le 402.** Il traite 429, 401/403, 404 et
   ≥500 ; le 402 tombe dans le cas général, `resp.json()` échoue sur un corps
   non-JSON, et l'erreur devient **« réponse non JSON »**. Or ce n'est pas une
   réponse malformée : c'est un refus **parfaitement formé** que personne n'a lu.
2. **`http_status` de la table ne porte PAS le statut de la source.** Il porte le
   `503` que le job écrit en dur dans son `except SourceUnavailableError`,
   c'est-à-dire le code que **notre API** aurait servi. La colonne promet le
   statut de la source et livre notre traduction.

**Pourquoi ça compte, et pas seulement pour l'élégance :** dans six mois,
quelqu'un qui lit cette table conclura que FMP renvoie des réponses malformées
sur les lignes européennes. C'est faux, et c'est indiscernable de la vérité
depuis la table seule. Le rapport a passé des pages à distinguer `refused` de
`empty` pour ne pas re-sonder un symbole hors plan — et la première mesure
réelle enregistre le bon **statut métier** (`refused`) avec le **mauvais motif**.

Le `refused` reste juste, la logique de re-sondage mensuel n'est pas atteinte, et
les 50 lignes ne sont pas à jeter. Mais le motif est à corriger, et les lignes
déjà écrites porteront le mauvais message jusqu'à ce qu'un re-sondage les
réécrive.

**Correctif proposé (PR n° 1 de la file) :** ajouter `402` à la table de
traduction de `_get` — `SourceUnavailableError("fmp", "plan insuffisant (402)")`
— et faire remonter le statut réel jusqu'à la capture plutôt que de l'inventer.
La forme la plus simple est de porter le code HTTP sur l'exception ; le job le
lit s'il existe, et retombe sur `503` seulement s'il n'y en a pas.

**Troisième forme du refus FMP, consignée** : le §2.3 en connaissait deux — un
corps `Error Message` (503 chez nous) et une liste vide (404). En voici une
troisième, **402 avec un corps non-JSON**, que le code ne savait pas lire.

### 11.3 yfinance : 7 symboles et non 4 — écart, pas conformité

Les sept : `AIXA CRWD EOG NVO RIO TMDX VOXR`. Quatre positions ouvertes, et
**trois positions CLÔTURÉES** — `CRWD`, `NVO`, `VOXR`.

Ce ne sont pas des candidats sondés : le sondage n'existe que côté FMP.
`portfolio_symbols()` fait un `SELECT DISTINCT ticker FROM transactions` hors
`CASH`, ce qui rend **tout titre jamais négocié**, pas les positions ouvertes.

**C'est un écart, et il est écrit noir sur blanc dans le code** : le docstring de
la fonction dit « Tickers **ouverts** du portefeuille », ce que la requête ne
fait pas. Un docstring qui décrit une intention que le code ne tient pas est
exactement ce que le dépôt proscrit — et il a fallu la production pour le voir,
parce que la base de test locale n'avait aucune transaction.

**Coût réel : nul.** Trois appels yfinance de plus par jour, sans quota et sans
euro. La question n'est donc pas le coût mais l'intention : capturer les
révisions d'un titre revendu est défendable — on peut y revenir — mais ce doit
être une décision, pas un effet de bord d'une requête qui ne filtre pas.

**Et l'écart a livré ce qui manquait au §9.8.** `CRWD` clôture au **31 janvier** :

```
CRWD  0y   period_end = 2027-01-31   fiscal_year = 2027
CRWD  +1y  period_end = 2028-01-31   fiscal_year = 2028
```

**Le premier émetteur à exercice décalé jamais passé par la règle d'ancrage**,
et elle le date correctement, en production, sans code particulier. Le §9.8
disait « la règle est testée, aucun émetteur réel à exercice non calendaire ne
l'est ». Il l'est maintenant. Les six autres restent au 31 décembre.

**Décision demandée à Daoudi**, et je ne la prends pas : restreindre aux
positions ouvertes (et corriger le docstring), ou assumer les titres clôturés
(et corriger le docstring dans l'autre sens). Le second garde `CRWD`, donc garde
la preuve d'ancrage décalé.

### 11.4 Le sondage a brûlé 50 appels sur des lignes non-US

Les 50 candidats sondés, par suffixe de place :

```
.L (Londres)   42     .F (Francfort)  3     .IL  2
.SZ (Shenzhen)  1     .MU (Munich)    1     .SG  1

au format US ^[A-Z]{1,5}$ : 0 sur 50
```

Échantillon : `002795.SZ`, `07G.F`, `096.F`, `096.MU`, `096.SG`, `0A3N.L`,
`0A40.L`, `0A46.L`… **Aucun n'est un symbole US.**

**Deux causes, et la première est la vraie.**

1. **Le job n'applique pas la gate `is_us_ticker` que la ROUTE applique.**
   `/ticker/{symbol}/analyst-estimates` refuse un symbole hors `^[A-Z]{1,5}$`
   **avant tout appel réseau** ; le job appelle `FMPService` directement et
   court-circuite cette porte. Les 50 appels étaient donc perdus d'avance, et
   une seule ligne de filtre les aurait tous économisés.
2. **`Universe.country == 'United States'` est le pays de la SOCIÉTÉ, pas de la
   place de cotation.** L'univers porte 35 466 lignes de places secondaires
   allemandes (mesuré, `brief_shariah_musaffa.md` §1.3) : filtrer sur le pays
   ramène les lignes londoniennes et francfortoises d'émetteurs américains.

S'y ajoute un facteur aggravant : `next_probe_batch` prend les candidats **dans
l'ordre alphabétique**, et `0A…`, `002795` trient avant les lettres. Le sondage a
donc commencé par le pire segment possible de l'univers.

**Correctif proposé (PR n° 2) :** filtrer les candidats par `is_us_ticker` —
c'est la même fonction que la route, importée telle quelle, pas une regex
recopiée. Puis, en second, ordonner autrement que par ordre alphabétique : la
colonne `market_cap` de `universe` est une **catégorie textuelle**, donc
inutilisable pour trier, mais `financial_metrics.revenues` donne un proxy
numérique déjà en base. Sans ce tri, on sonde 6 900 symboles US dans l'ordre de
l'alphabet — correct, mais on découvre `ZTS` après `AAPL` dans 138 jours.

**Effet chiffré du correctif n° 1** : à 50 candidats/jour, les 50 appels du
premier run auraient tous porté sur des symboles éligibles. Sur les ~7 266 lignes
US de l'univers, la part au format US est ce qui borne le sondage utile ; le
mesurer est le premier travail de cette PR.

### 11.5 La clé FMP apparaît en clair dans les logs

`httpx` journalise l'URL complète à chaque requête, et FMP prend sa clé **en
query string** — c'est le protocole, pas notre choix (`FMPService._get` :
`{**params, "apikey": self.api_key}`). Chaque ligne de log du job porte donc la
clé.

Les logs Railway sont privés, donc ce n'est pas une fuite publique. Mais c'est
contraire à l'hygiène du dépôt, qui refuse jusqu'à exposer un *fragment* de la
clé partagée dans `/api/v1/health` — et une clé en clair traverse ensuite tout
ce qui agrège des logs.

**Correctif proposé (PR n° 3) : un filtre de journalisation qui expurge, pas une
coupure du logger.** Mettre `httpx` en `WARNING` supprimerait aussi les URL, qui
sont utiles au diagnostic. Un `logging.Filter` posé sur `httpx` **et**
`httpcore` remplaçant `apikey=<valeur>` par `apikey=***` garde la ligne et retire
le secret. À installer aux deux endroits — `app/main.py` et le script — sans quoi
le chemin cron resterait découvert.

**Ce que je ne propose PAS : passer la clé en en-tête.** La documentation FMP
`/stable/` ne décrit que le paramètre `apikey`, et rien dans nos mesures ne
prouve qu'un en-tête soit accepté. Le tester est une mesure à faire avant, pas
une hypothèse à câbler — c'est exactement l'écart doc/réalité qui a fait câbler
un porteur OAuth optionnel côté FINRA.

### 11.6 `Pandas4Warning` — dette de dépendance, rien à faire

`yfinance 0.2.66` appelle `pd.Timestamp.utcnow()`, déprécié par pandas 4. Le
warning sort à chaque appel, dans le job comme dans la suite de tests (18
occurrences).

**Bruit connu, aucune action.** Le code fautif est dans `yfinance`, pas chez
nous ; le corriger demanderait de patcher une dépendance. À consigner comme
dette : le jour où pandas retirera la méthode, `yfinance` cassera, et le job
avec — donc le point de vigilance est la **montée de version de pandas**, pas le
warning.

### 11.7 Le service a tourné UNE fois — confirmé par l'heure des écritures

```
premiere ecriture  2026-09-06 22:02:22.434702+00:00
derniere ecriture  2026-09-06 22:02:36.996093+00:00
etendue            14,6 s     69 captures     1 minute distincte     1 snapshot_date
```

**Un seul agrégat de 14,6 secondes**, dans une seule minute, sur une seule date
logique. Une boucle de redémarrage aurait produit des grappes espacées de
quelques secondes tout au long de la nuit — c'est précisément ce que le §10.3
annonçait comme le piège, et `Restart Policy: NEVER` l'a évité.

> **CORRECTION DU 07/09/2026 — la mesure tient, l'attribution du mérite est
> fausse.** L'agrégat de 14,6 s est exact et ce contrôle reste le bon : il
> établit qu'il n'y a pas eu de boucle cette nuit-là. Mais ce n'est pas
> `Restart Policy: NEVER` qui l'a évité — **un service à horaire cron n'a
> aucune politique de redémarrage sur Railway** (cf. la correction du §10.3).
> Aucune valeur du champ n'aurait produit une boucle, donc cette mesure ne
> pouvait pas distinguer `NEVER` d'autre chose : elle prouve l'absence de
> boucle, pas l'efficacité d'un réglage.

Le job idempotent rend ce contrôle possible : une seconde exécution n'aurait pas
créé de doublon, seulement décalé `fetched_at`. C'est donc bien
`max(fetched_at) − min(fetched_at)` qui tranche, pas le nombre de lignes.

### 11.8 La file, dans l'ordre

| # | quoi | pourquoi maintenant |
|---|---|---|
| **1** | **402 lisible dans `_get`, statut réel jusqu'à la capture** | la table dit un motif faux sur 50 lignes, et c'est la mesure de référence du périmètre FMP |
| **2** | **gate `is_us_ticker` sur les candidats du sondage** | 50 appels perdus par run, soit toute la découverte de périmètre |
| **3** | **filtre de log expurgeant `apikey=`** | hygiène, et le correctif est petit et sans risque |
| **4** | *décision* : positions ouvertes ou tous titres négociés | écart docstring/code à refermer d'un côté ou de l'autre |
| — | `Pandas4Warning` | rien à faire, à surveiller lors d'une montée pandas |

Les trois premières sont de petites PR indépendantes. Aucune n'est bloquante :
le job tourne, écrit juste, et sa donnée est exploitable dès maintenant.

---

---

## 12. CORRECTIFS POST-PREMIER-RUN — les quatre points du §11.8

Une PR, quatre correctifs, rien d'autre. Branche `fix/estimates-post-first-run`
depuis `main`.

### 12.1 Le refus porte le statut de la SOURCE

**Le défaut** (§11.2) : `_get` traitait 429, 401/403, 404 et ≥500. Le **402
tombait dans le cas général**, `resp.json()` échouait sur un corps non-JSON, et
un refus parfaitement formé ressortait en « réponse non JSON ». Le job écrivait
par-dessus un `503` en dur — le code que *notre* API aurait servi.

**Trois changements, dans cet ordre logique :**

1. **`_get` lit tout statut d'erreur avant de désérialiser.** `status >= 400`
   lève désormais, avec un motif lisible pour les codes qu'un nombre nu rendrait
   opaques — `402` devient « plan insuffisant (HTTP 402 Payment Required) ».
   Un statut d'erreur se lit **avant** de tenter de parser un corps qui n'a
   aucune raison d'être du JSON.
2. **Les quatre exceptions portent `http_status`**, optionnel et à `None` par
   défaut. Une panne réseau et une clé absente n'ont pas de statut HTTP : en
   inventer un serait le défaut qu'on corrige. Deux tests verrouillent le `None`.
3. **La capture lit le statut de l'exception**, jamais une constante.

**Et une correction qui n'était pas demandée mais que le §2.3 imposait :**
`DataIncompleteError` était traitée comme un refus, avec un `404` inventé. Or
une liste vide est une réponse **réussie sans donnée** — statut **200**. Elle
sort maintenant en `empty`, pas en `refused`. Les confondre faisait re-sonder
mensuellement un symbole hors plan exactement comme un symbole non couvert,
alors que le §8.3 sépare les deux régimes.

Le compte rendu du job gagne un compteur : `… fmp N lignes (x ok, y refusés,
z vides, w sondés)`.

### 12.2 Les 50 lignes du 6 septembre restent telles quelles — et pourquoi

**Elles ne sont pas corrigées.** Trois raisons, dans l'ordre où elles pèsent :

1. **Je ne peux pas vérifier ligne à ligne qu'elles étaient toutes en 402.**
   L'information vient d'une lecture agrégée des logs Railway, pas d'une mesure
   par symbole. Écrire `402` sur les 50 sur cette base, ce serait **inventer une
   donnée pour corriger une donnée inventée** — le défaut exact du §11.2, au
   second degré.
2. **Ces 50 symboles sortent définitivement du périmètre** avec le correctif
   §12.3 : ce sont des lignes `.L`, `.F`, `.SZ`… que la gate US écarte. Elles ne
   seront jamais re-sondées, donc aucune écriture ultérieure ne viendrait
   confirmer ou infirmer une correction manuelle.
3. **Elles ne sont pas nuisibles.** Le statut métier `refused` est **juste** ;
   seul le motif est faux. La logique de re-sondage n'en dépend pas.

**Artefact du jour 1, donc, et il se reconnaît sans ambiguïté :**

```sql
SELECT * FROM analyst_estimates_capture
 WHERE snapshot_date = '2026-09-06' AND http_status = 503
   AND error_message LIKE '%réponse non JSON%';
```

50 lignes, toutes du premier run, toutes sur des symboles non-US. Après ce
correctif, aucune ligne neuve ne peut porter cette combinaison : un vrai 503 est
un 5xx de la source et porterait `HTTP 503` comme motif, pas « réponse non
JSON ». **La signature est donc discriminante**, ce qui rend la correction
inutile plutôt que reportée.

### 12.3 Le sondage : gate US, puis tri par taille — mesuré

**La gate d'abord.** `is_us_ticker` est **importée depuis `app.routing`**, pas
recopiée : deux regex divergeraient le jour où l'une évolue. Elle s'applique
avant tout appel, comme la route le fait déjà.

Effet mesuré sur l'univers réel, en lecture seule :

```
candidats avant gate : 3 741
candidats apres gate :   733   (19,6 %)
```

**80,4 % des lignes « Large Cap / United States » ne sont pas des symboles US.**
C'est la conséquence directe de `Universe.country` = pays de la SOCIÉTÉ et non
de la place de cotation ; l'univers porte les lignes londoniennes et
francfortoises des mêmes émetteurs.

**L'ordre ensuite**, et le contraste est net :

```
AVANT (alphabetique, sans gate)        APRES (gate + taille decroissante)
  002795.SZ                              MCK   403 430 000 000
  07G.F                                  CVS   402 067 000 000
  096.F / 096.MU / 096.SG                CI    274 900 000 000
  0A3N.L 0A40.L 0A46.L 0A4A.L …          CAH   254 248 000 000
                                         ELV   199 125 000 000
                                         F · GM · KR · MPC · PSX · HUM
```

**La capitalisation n'existe nulle part en base**, et c'est une correction à
l'énoncé plutôt qu'un raccourci : `universe.market_cap` est une **catégorie
textuelle** (« Large Cap »), et `financial_metrics` n'a aucune colonne de
capitalisation. Le proxy retenu est `financial_metrics.revenues`, seul montant
de taille numérique déjà stocké, en `LEFT JOIN` avec `NULLS LAST` — un émetteur
sans chiffre d'affaires connu ne passe pas devant un émetteur mesuré. `symbol`
départage, sans quoi deux runs pourraient sonder deux lots différents.

**Portée : 733 candidats à 50/jour, soit ~15 jours** pour épuiser le segment
Large Cap US, contre un sondage qui n'aurait jamais convergé en tirant d'abord
6 900 lignes européennes.

### 12.4 Le périmètre yfinance : positions ouvertes

`portfolio_symbols()` passe par **`compute_positions`**, comme tout le reste du
dépôt — les positions ne sont jamais stockées, elles sont recalculées. La règle
est extraite en fonction **pure**, `open_symbols`, pour se tester hors base :
c'est ce que le premier run a montré comme nécessaire, la base de test locale
n'ayant aucune transaction.

`CRWD`, `NVO` et `VOXR` sortent du périmètre. Trois tests encodent le cas — une
ligne clôturée sort, une ligne **partiellement vendue reste**, et `CASH` n'est
jamais une position.

**Le plan de splits n'est pas fourni**, délibérément : on ne lit ici que
l'appartenance au périmètre, et un split multiplie les deux côtés sans jamais
changer le signe de la quantité résiduelle. Le fournir coûterait un appel réseau
par ligne pour une réponse identique.

**Ce que ça coûte, et qui est une perte réelle :** `CRWD` était le seul émetteur
à exercice décalé jamais passé par la règle d'ancrage (clôture au 31 janvier,
§11.3). Il sortira du périmètre au prochain run. Les lignes déjà écrites restent
— elles sont la preuve, et elles ne bougeront plus. Le jour où le portefeuille
détiendra un émetteur non calendaire, la règle sera re-vérifiée en continu ; en
attendant, la preuve est **historique et figée**, ce qui est moins bien qu'une
preuve renouvelée mais mieux que rien.

### 12.5 La clé expurgée des journaux

`app/log_redaction.py`, un `logging.Filter` et rien d'autre — **pas de
changement de transport**.

**Il traite `record.args` autant que `record.msg`, et c'est LE piège** :
`httpx` ne formate pas son message, il journalise
`'HTTP Request: %s %s "%s"'` avec l'URL dans les arguments. Un filtre qui ne
regarde que `record.msg` laisse la clé intacte **tout en ayant l'air de
fonctionner** — un test le verrouille en construisant un `LogRecord` de la
forme exacte de httpx.

Posé sur `httpx`, `httpcore` et `httpcore.http11` : n'en filtrer qu'un
laisserait la clé sortir par l'autre. Installé aux **deux** points d'entrée,
`app/main.py` et le script — sans quoi le chemin cron, celui qui émet le plus
d'appels FMP, resterait le seul découvert. L'installation est idempotente.

**Ce qui n'est PAS fait : passer la clé en en-tête.** La documentation FMP
`/stable/` ne décrit que le paramètre `apikey`, et aucune mesure ne prouve
qu'un en-tête soit accepté. Le supposer serait l'écart doc/réalité qui a fait
câbler un porteur OAuth optionnel côté FINRA — à mesurer avant, pas à câbler
sur une hypothèse.

### 12.6 Fixtures et suite

**Les fixtures du 2026-09-06 restent valides et ne sont pas refaites.** Le
chemin d'extraction — `fetch_yfinance_payload`, `_rows_of`, `_native` — n'est
touché par aucun des quatre correctifs. Les refaire aurait remplacé un jeu réel
par un autre jeu réel, en perdant la comparabilité avec les §9 et §11 pour zéro
gain.

```
tests/test_estimates_snapshot.py    76 passed   (44 -> 76, +32)
suite complète                    1247 passed, 55 skipped, 0 échec, 215 s
```

Référence avant cette PR : 1 215 passed, 55 skipped.

### 12.7 Ce que cette PR ne fait pas

Elle ne re-sonde pas les 50 symboles du jour 1 (§12.2), ne mesure pas si FMP
accepte une clé en en-tête (§12.5), et ne touche pas au `Pandas4Warning`, dette
de dépendance dont le point de vigilance est une montée de pandas, pas le
warning lui-même.

Et elle ne vérifie rien en production : le prochain run du cron, à 22:00 UTC,
sera la première mesure des quatre correctifs — en particulier le premier lot de
sondage qui devrait porter `MCK`, `CVS`, `CI`… au lieu de `0A3N.L`.

---

**Les quatre correctifs du §11.8 sont écrits et testés (§12), dans une PR ouverte et non mergée. Le prochain run du cron en sera la première mesure en production.**

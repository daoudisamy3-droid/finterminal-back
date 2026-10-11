# La watchlist EXCLUT la bougie partielle du jour — elle ne la nomme pas

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Mesures : `docs/phase0/watchlist-cloture.md`. Sonde :
`scripts/measure_watchlist_partial_candle.py`.

---

## 1. Le défaut

`app/services/watchlist.py` servait `last_close` depuis `closes[-1]` sans
aucune borne, là où son homonyme `risk.parse_closes(rows, until)` en a une
depuis la PR #40. La barre **EN COURS** de la séance entrait donc dans la série
et était servie sous le nom d'une clôture, **datée du jour**. La date était
juste ; la chose datée n'était pas une clôture.

Et **le texte servi affirmait l'inverse de ce que le code garantissait**, à
deux endroits :

| emplacement | ce qui était servi |
|---|---|
| `note` du payload `GET /watchlist` | « `last_close` est une CLÔTURE datée, pas un prix temps réel — son cache vaut 24 h, et c'est `last_close_date` qui en donne l'âge. » |
| description de l'outil MCP `watchlist` | « CE N'EST PAS UN PRIX : `last_close` est une CLÔTURE […]. **Elle sort d'une série cachée 24 h, donc elle ne bouge pas en séance.** » |

La seconde phrase est **mesurée fausse** : sous injection, `last_close` prend
**7 valeurs distinctes** sur la séance du 2026-10-09 pour **chacune** des
6 lignes suivies. Le cache de 24 h ne fige pas la valeur *à une clôture* — il
la fige *à l'instant du miss*.

Les deux textes sont corrigés par cette PR. La phrase retirée est verrouillée
par `tests/test_watchlist_partial_candle.py::test_NO_SERVED_text_promises_a_CLOSE_where_the_code_reads_the_LAST_BAR`,
qui balaie les textes **réellement servis** — le vrai `app.openapi()`
(97 opérations) et le vrai `build_server().list_tools()` (80 outils).

### Ce que ça coûtait, mesuré

12 des 16 champs servis par ligne bougeaient en séance, `change_1d_pct` servait
le **signe inverse** de la vraie séance sur **11 instants sur 42 (26,2 %)**, et
ARDX servait `position_in_52w_pct: 0.0` **exactement** — un plus-bas de
52 semaines FABRIQUÉ, dans un dépôt qui verrouille par ailleurs que ce `0.0`
est une MESURE. Le détail est dans `docs/phase0/watchlist-cloture.md`.

---

## 2. L'arbitrage : EXCLURE, et non NOMMER

Deux options existaient : écarter la barre du jour, ou la servir en la nommant
(comme `/ticker/ohlcv` prétend le faire avec son bloc `partial_candles`). La
décision est **d'exclure**, sur trois raisons mesurées.

### 2.1 Nommer violerait le TTL que le dépôt impose à tout prix servi

`app/config.py` porte `CACHE_TTL["quote"] = 60`, avec en commentaire « le TTL
que doit prendre TOUT prix servi, d'où qu'il vienne » — écrit après l'incident
où AIXA a été servi à 41,27 contre 37,30 en clôture pendant six jours. La série
de la watchlist, elle, vit sous `ohlcv_daily`, soit **86 400 s**.

Nommer la bougie, c'est assumer un **prix intraséance sous un cache de 24 h**.
Cette combinaison n'existe nulle part dans le dépôt, et la description MCP
redirige elle-même vers les deux endroits où un prix se lit :
`portfolio_summary` et `ticker_quote`.

### 2.2 `/ticker/ohlcv` n'est pas un précédent valide

Son mécanisme de nommage est **cassé sur son timeframe par défaut** :
`partial_candles(rows, "1d")` **lève** `ValueError: intervalle sans seau : 1d`
(`app/services/ohlcv_intervals.py:134`), la branche `1day` de
`app/routes/ticker.py:405` ne porte aucun bloc (vérifié en production : les
clés servies sont `['source', 'data', 'symbol', 'family']`), et la description
MCP promet pourtant « le bloc `partial_candles` la nomme ; elle n'est jamais
retirée en silence ».

**On ne cite pas en précédent une doctrine mesurée non implémentée.** Ce défaut
est NOMMÉ ici et **non corrigé** : `/ticker/ohlcv` ne borne pas À DESSEIN sur
`1wk` et `1mo`, et son trou sur `1day` est un lot à part.

### 2.3 Nommer ne corrigerait aucun des douze champs

Un nom ne corrige pas un signe. Les 26,2 % d'instants à signe inversé sur
`change_1d_pct` et le `0.0` fabriqué d'ARDX restent faux sous n'importe quelle
étiquette. Nommer rend la fabrication visible ; exclure l'empêche.

---

## 3. La bordure n'est PAS `risk.last_closed_session_date`, et c'est une mesure

`risk.py` possède déjà une garde. Elle n'est **pas** réutilisée, et les raisons
sont des mesures — dont une qui **contredit l'intuition de départ**.

### 3.1 La raison principale : la watchlist ne connaît pas le fuseau de ses lignes

`last_closed_session_date(now, timezone_name)` a besoin du fuseau de la place.
La table `universe` porte `mic` et `exchange` (vérifié colonne par colonne dans
`app/db/models.py`), **jamais `exchangeTimezoneName`** : ce champ ne vit que
dans `get_info`, c'est-à-dire **un second appel réseau par titre**. Or toute la
conception de ce module est « un appel par titre », chiffrée en Phase 0 à
**0,44 s pour 25 titres**. Le fuseau coûterait plus cher que la mesure
elle-même.

### 3.2 La raison qui tient même avec le fuseau : la table, et sa marge de zéro

`_MARKET_CLOSE_LOCAL` ne contient **que deux entrées** —
`America/New_York → 16:00` et `Europe/Berlin → 18:00`. Deux conséquences
mesurées :

- **New York a ZÉRO seconde de marge.** Mesuré : avec cette garde, la séance du
  2026-10-09 est servie à partir de **16:00 EDT pile**, retard **0,00 h**. Or le
  commentaire de `risk.py` mesure lui-même un dernier print régulier à
  **16:00:03**, soit **3 s APRÈS** le seuil. Berlin, lui, a **1 800 s** de marge
  (18:00 pour une clôture à 17:30). La garde est donc d'une prudence très
  inégale selon la place.
- **L'asymétrie invalide / non tabulé.** Mesuré au 2026-10-09 20:30 UTC :
  `Europe/Paris` (fuseau **valide** mais non tabulé) rend `2026-10-08`, tandis
  que `Pas/Un/Fuseau` (fuseau **invalide**) rend `2026-10-09`, parce qu'il
  retombe sur New York **avec son seuil de 16:00**. **Le nom cassé est traité
  moins prudemment que le nom correct inconnu.** Réutiliser la garde
  importerait cette asymétrie.

`_MARKET_CLOSE_LOCAL` n'a **pas** été élargie : une table d'heures de clôture
est précisément ce qu'il ne faut pas se mettre à entretenir pour une liste de
veille alimentée par une recherche libre sur 112 864 lignes.

### 3.3 LA MESURE QUI CONTREDIT L'INTUITION

On pouvait croire qu'une place **non tabulée** prendrait « un jour de retard
permanent ». **C'est faux, et c'est mesuré.** Le repli est
`now_local.date() - 1 jour`, donc la séance de Tokyo du 2026-10-09 (clôture
15:00 JST) serait servie dès **minuit JST**, soit **9,00 h** de retard. Et avec
l'horloge de New York (le défaut du payload portefeuille), **14,00 h**.

Les deux sont **plus courts** que les 18,00 h de la bordure retenue. La garde
de `risk` n'est donc pas refusée parce qu'elle retarderait trop — elle est
refusée pour les raisons 3.1 et 3.2. Le dire dans l'autre sens serait servir un
argument faux.

---

## 4. La bordure retenue : une règle de CALENDRIER

`app/services/watchlist.session_cutoff(now=None)` rend **la veille, en UTC** :

```
session_cutoff(now) = now.astimezone(UTC).date() − 1 jour
```

Et `parse_closes(rows, until=None)` écarte toute séance `> until`, avec
`until = session_cutoff()` **par défaut** — jamais « pas de borne ». Le défaut
EST la garde : un appelant qui ne passe rien obtient la règle.

Elle est nommée dans les deux payloads sous
`session_boundary: "exclude_sessions_dated_on_or_after_today_utc"`, à côté de
`price_series`, `returns` et `calendar_rule` — le dépôt nomme ses règles plutôt
que de les laisser déduire.

### 4.1 Ce que ça coûte, chiffré par fuseau réellement servi

Les six lignes suivies au 2026-10-11 sont `6525.T` (XJPX), `RS` (XNYS),
`MPWR`, `KEX`, `ARDX`, `TTAN` (XNAS) : **cinq places US sur six, et zéro ligne
européenne**.

| place | fuseau | clôture locale | servie à partir de | retard |
|---|---|---|---|---|
| XJPX | `Asia/Tokyo` | 15:00 JST | 09:00 JST le lendemain | **18,00 h** |
| XNYS / XNAS | `America/New_York` | 16:00 EDT (été) | 20:00 EDT le même jour | **4,00 h** |
| XNYS / XNAS | `America/New_York` | 16:00 EST (hiver) | 19:00 EST le même jour | **3,00 h** |

JST n'a pas d'heure d'été : les 18,00 h de Tokyo sont invariantes, et la
clôture de Tokyo apparaît **exactement à l'ouverture de la séance suivante**.

**Ce prix est acceptable parce qu'il est VISIBLE** : `last_close_date` et
`coverage.window_end` sont servis à côté et disent de quelle séance la valeur
vient. Un jour de retard nommé vaut mieux qu'un prix d'aujourd'hui sous un nom
de clôture.

### 4.2 Pourquoi elle est SÛRE

Minuit UTC du lendemain est postérieur à la clôture de la séance du jour sur
les trois places servies, aux **deux** régimes d'heure (vérifié par assertion
dans la sonde). La règle est sûre pour toute place située à l'est de UTC−8 ;
aucune place d'actions n'est à l'ouest, et aucune de celles servies ne s'en
approche.

### 4.3 La forme suit le précédent du dépôt

C'est exactement la forme retenue par
`tests/test_portfolio_stress.py::test_the_partial_candle_of_the_day_is_EXCLUDED_by_a_CALENDAR_rule` :
la borne est une **DATE** passée en paramètre, pas une heure d'horloge lue à
l'intérieur du calcul. L'horloge entre par la porte (`session_cutoff(now)`), ce
qui rend la règle testable sans horloge.

---

## 5. `watchlist_chart` suit la MÊME borne

`app/services/watchlist_chart.py` importait `parse_closes` sans borne et
l'appelait **deux fois** : pour les séries et pour l'indice. Il reçoit
maintenant `until`, et **une seule** lecture d'horloge sert les deux appels.
Deux bornes distinctes rouvriraient le défaut par le calendrier UNION.

Mesuré avant correctif, avec une bougie partielle sur **UNE SEULE** ligne
(RS à 400,965) :

- `to` passe du 2026-10-08 au 2026-10-09, `sessions` de 260 à 261 ;
- le dernier point de RS est rebasé de **145,880 à 147,370 (+1,02 %)** ;
- **6 séries sur 7** reçoivent un point à cette date **par REPORT**
  (`carried_forward_points` 9 → 10).

Nuance qui compte : **ces 6 reports SONT nommés** (la date est listée dans
`carried_forward_dates`). Le seul point **non nommé** du graphe était celui de
RS, la série qui portait la bougie. Le payload disait donc la vérité sur
6 points fabriqués sur 7 et se taisait sur le 7e. Avec la bordure, la date
n'entre plus dans le calendrier et **les 7 points disparaissent**.

**Piège de vocabulaire à ne pas reprendre** : chaque série porte déjà une clé
`partial`, mais elle qualifie le **DÉBUT** de la série (« elle ne démarre pas à
la séance de référence »), **pas sa fin**. Même mot, autre chose —
`tests/test_watchlist_chart.py:151` porte sur ce début, et la note servie le
dit maintenant explicitement.

---

## 6. Ce que cette PR NE corrige PAS — et il faut le lire

**La bordure referme l'exposition DANS la séance** : 390 minutes par séance
pour une place US.

**Elle ne referme PAS la bougie partielle d'HIER conservée par le cache.** La
clé de cache de la série est `yfinance:HISTORY_1Y_1D_RAW:{symbole}` : elle ne
porte **ni date de séance ni horloge**. Une série tirée pendant la séance de
la veille contient la barre partielle de la veille, et vit 24 h — soit
**1 440 minutes** d'exposition que la bordure laisse passer, puisque cette
barre est datée d'hier et qu'hier est en deçà de la borne.

**Les deux correctifs sont nécessaires, et ni l'un ni l'autre ne suffit.** Le
second est un lot distinct (la clé de cache de la série), volontairement non
touché ici.

---

## 7. Les TROIS `parse_closes` ne fusionnent pas

Ils sont **trois**, pas deux :

| module | signature | type de retour |
|---|---|---|
| `app/services/risk.py:446` | `(rows, until)` | `dict[date, float]`, borné |
| `app/services/watchlist.py` | `(rows, until=None)` | `list[(date, float)]`, triée |
| `app/services/portfolio_history.py:178` | `(rows)` | `dict[date, float]` |

**La fusion est refusée sur mesure.** Les trois répondent à trois questions
différentes, et leurs **TYPES** le disent :

- « quelles clôtures jusqu'à cette séance » → un dict borné ; l'ordre ne sert à
  rien à une covariance ;
- « quelle est la **SUITE** des clôtures » → une liste triée, parce que
  `change_1d_pct` a besoin de « la séance précédente », qui n'a de sens que dans
  une suite ;
- « que valait la ligne CE jour-là » → un dict interrogé par date.

Fusionner, ce serait soit imposer un `until` à un appelant qui n'en a pas la
notion, soit rendre un type qui ne sert bien aucun des trois.

### 7.1 Le seul fragment réellement factorisable : la LECTURE DE LA LIGNE

Mesuré sur **26 cas de lignes identiques** : **6 divergences**, dont **4 sur la
seule VALEUR**. `watchlist` testait `value != value`, c'est-à-dire **le `NaN`
et rien d'autre**, quand `risk` teste `math.isfinite(close) and close > 0`.
`+inf`, `−inf`, `0.0` et `−12,5` entraient donc dans `max()`, `min()` et toutes
les variations.

Et **le docstring disait « même rejet des `NaN` »** : c'était vrai à la lettre,
et c'est exactement pour ça que l'écart ne se voyait pas à la lecture.

**Décision : le rejet de valeur de `watchlist` est aligné sur celui de
`risk`** (`isfinite` et `> 0`), sous test, et le docstring est corrigé.

Coût de la divergence au moment de la décision : **nul en observé** — les six
lignes servies n'ont ni zéro, ni négatif, ni infini. Mais **non borné** le jour
où la source en sert un, et le dépôt a déjà mesuré yfinance servant un `NaN`
puis un close sur la **même séance** (`risk.py:450-454`).

### 7.2 Et la mesure qui nuance le gain

**Le nombre de cas divergents ne baisse pas : il reste à 6 sur 26.** Ce qui
change, c'est **qui est l'intrus** : avant, `watchlist` l'était sur les quatre
cas de valeur ; après, c'est `portfolio_history`, qui accepte toujours `+inf`,
`−inf`, `0.0` et `−12,5`. Ce troisième homonyme **n'a pas été touché** — c'est
un lot à part, nommé ici et non corrigé.

Les **deux** divergences propres à `watchlist` sont délibérées et restent :

- la clé **`index`**, que `reset_index()` produit sans nom et que `risk` ne lit
  pas ;
- **`rows = None`**, toléré ici (rend `[]`) là où `risk` lève `TypeError`.

Aucun autre refactor n'a été fait.

---

## 8. Versions de forme — la raison, dans les deux sens

**`WATCHLIST_SHAPE_VERSION` n'entre dans AUCUNE clé de cache** : le payload
n'est pas caché, il est reconstruit à chaque appel, et le cache de 24 h porte
sur la **SÉRIE** (`ohlcv_daily`), pas sur le payload. Vérifié par la sonde — la
clé servie est `yfinance:HISTORY_1Y_1D_RAW:RS`, sans numéro de forme. **Un bump
n'était donc pas requis pour la raison du cache.**

Il l'est pour l'autre raison, celle que back #158 a payée à l'envers : **le
CONTENU servi change** — des valeurs sur douze champs, une clé de plus, et deux
textes. La doctrine du dépôt est explicite : « le bump ne se limite pas aux
changements de forme […] le contenu servi changeait à chaque fois ».

| constante | avant | après | raison |
|---|---|---|---|
| `WATCHLIST_SHAPE_VERSION` | `v2` | **`v3`** | valeurs changées sur 12 champs, clé `session_boundary` ajoutée, `note` corrigée |
| `CHART_SHAPE_VERSION` | `v1` | **`v2`** | dernier point de chaque courbe changé, clé `session_boundary` ajoutée, `note` corrigée |
| `METRICS_SHAPE_VERSION` | `v1` | **`v1`** | **inchangé, et c'est une mesure** : `watchlist_metrics` ne lit aucune série de clôtures (vérifié : ni `parse_closes` ni `closes[-1]` dans le module), donc aucune bougie partielle ne le traverse par ce chemin |

Les deux bumps sont **documentaires** : ils datent un changement de contrat, ils
n'invalident rien.

L'épingle littérale de `tests/test_sector_exposure.py` est remplacée par son
**intention**, sur la leçon de
`tests/test_portfolio_dca.py::test_the_dca_version_is_INDEPENDENT_of_the_summary_one` :
une épingle sur un numéro finit toujours par tomber sur un bump qui n'a rien à
voir.

---

## 9. Ce qui est NOMMÉ ici et volontairement NON corrigé

Chacun de ces points a été mesuré. Aucun n'est corrigé par cette PR.

### 9.1 `/ticker/ohlcv` — la doctrine de nommage n'est pas implémentée sur `1day`

`partial_candles(rows, "1d")` lève `ValueError: intervalle sans seau : 1d`, la
branche `1day` ne porte aucun bloc, et la description MCP promet le contraire.
`app/routes/ticker.py` et `app/services/ohlcv_intervals.py` ne sont **pas**
touchés : ils ne bornent pas À DESSEIN sur `1wk` et `1mo`. Lot à part.

### 9.2 `history_end` de `/quality` et `/relative-value` — un EN-TÊTE, pas une borne

Décalé de **+1 jour**, servi par 3 routes, lu en 3 points du front
(`finterminal-front/src/utils/quality.js:472`,
`src/utils/valuation.js:1073`, rendu à
`src/components/quality/QualityBlocks.jsx:121`), et il **ne borne aucun calcul
en aval** — `grep history_end app/` ne rend que les deux écritures. Lu seul,
c'est une lecture honnête à un jour près. **Nommé, pas corrigé.**

### 9.3 `relative_valuation.py:355-356` — le plus gros point ouvert

`if at == "latest": close_date, close = closes[-1]` sert un **PRIX**, appelé
depuis `/ticker/shareholder-returns` et `/ticker/valuation-bands`, d'où la
capitalisation **et trois multiples courants** en élasticité **1:1**. Chiffré
sur MPWR : erreur relative maximale sur le P/E servi **1,824 %**, écart maximal
de capitalisation **1 210 571 581 USD**, sous l'étiquette
`price_series: "close_split_adjusted_only"`. Le percentile n'aurait **pas**
bougé sur la séance réelle du 09 (il faudrait −5,56 % pour franchir le seuil).

`tests/test_relative_valuation.py:516` verrouille le comportement actuel : son
**intention** survivrait à une bordure (la dernière clôture reste la dernière
clôture), seule sa fixture tomberait. **Lot à part, proposé, pas fait.**

### 9.4 `markets_enrichment.py` — HORS défaut, et c'est une mesure utile

Il lit `closes[-1]` sans bordure et c'est servi (`/markets/indices`, `/forex`,
`/commodities`), **mais il nomme son champ `price`, pas `last_close`**. Il n'y a
aucun écart entre le nom et la chose : ce n'est pas le même défaut.

### 9.5 La mesure qui coûte à la bordure, et il faut la servir

Sur **TTAN**, `change_1mo_pct` **borné** sert **−10,60 %** quand la bougie
partielle servait **+27,02 à +28,48 %**, pour une vraie clôture à **+27,08 %** :
**39,09 points d'écart, et c'est l'injectée qui est la plus proche du chiffre
final.**

La cause est mécanique : la base du mois est ancrée sur `last_date`, donc
décaler `last_date` décale la base (`2026-09-08` → `2026-09-09`). Reconstituées
depuis les deux chiffres servis, les deux bases valent **81,58** et **57,12** :
TTAN a décroché de **−29,983 %** entre ces deux séances, et c'est ce
décrochage qui entre ou sort de la fenêtre.

**Ce qu'on en fait :** rien de plus que le nommer, et pour une raison
vérifiable. Le chiffre borné n'est pas « moins juste » — il est **exact pour sa
propre base**, et cette base est **SERVIE** (`change_1mo_base_date`). Les deux
nombres répondent à deux questions datées, chacune lisible à côté de sa date.
Ce que la bordure déplace, c'est la **question**, pas la justesse de la réponse.

Mais la nuance est réelle et ne doit pas être enjolivée : **sur ce champ-là, la
bordure éloigne le chiffre servi de la clôture du jour**, et c'est le seul
champ des douze où elle ait ce sens. La contrepartie est que le chiffre servi
cesse de bouger sept fois par séance.

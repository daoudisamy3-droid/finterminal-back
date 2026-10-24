# Phase 0 — Courbe des taux zone euro et Bund 10 ans

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
**mesures**. Feuille P2 de `docs/arborescence-sources.md`, section
Macro › Courbe & taux réels, libellé exact :
**« Courbe des taux zone euro, Bund 10 ans »**.

Mesuré le **2026-10-24** par `python -m scripts.measure_euro_yield_curve`
(11 sous-mesures positionnelles, aucune clé d'API, aucun écrasement : le
script relit `docs/phase0/euro-yield-curve-mesures.json` et n'y remplace que
les sous-mesures demandées). Toutes les sorties sont écrites en UTF-8
explicite — la console est en cp1252.

Rien n'est écrit. Aucune route, aucun outil MCP, aucune série ajoutée à
`EcbClient.SERIES`. Ce document mesure et **tranche** ; l'implémentation est
un lot séparé.

---

## 0. Ce que le mur annoncé valait, et ce qu'il cachait

`docs/arborescence-sources.md` annonçait « des séries SDMX neuves à
identifier ». Elles existent, répondent sans clé, sur **le même hôte** que les
7 séries BCE déjà servies. Le mur annoncé n'existe pas.

**Mais il en cachait un autre, et celui-là est réel** : la seule courbe euro
que la BCE publie est un **modèle ajusté**, là où `/macro/us/curve` sert des
points cotés et où le dépôt a explicitement écarté Svensson. C'est le §4.

---

## 1. Inventaire — lu dans la structure du flux, jamais supposé

`GET /service/data/YC/B.U2.EUR.4F...?detail=serieskeysonly` → **200**,
140 997 octets, **2 165 séries**.

Clé à 7 dimensions : `FREQ.REF_AREA.CURRENCY.PROVIDER_FM.INSTRUMENT_FM.PROVIDER_FM_ID.DATA_TYPE_FM`.
Quatre sont figées à une seule valeur (`B` quotidien jour ouvré, `U2` zone euro
à composition changeante, `EUR`, `4F` BCE). Deux dimensions portent tout le
reste.

### 1.1 TROIS variantes de notation, pas deux

| code | libellé officiel BCE | séries |
|---|---|---|
| `G_N_A` | Government bond, nominal, all issuers whose rating is **triple A** | **1 083** |
| `G_N_C` | Government bond, nominal, all issuers **all ratings included** | **1 080** |
| `G_N_W` | Government bond, nominal, all issuers whose rating is **between AAA and AA** | **2** |

Le brief en annonçait deux. Il y en a trois, et la troisième est un piège
traité au §3.3.

Les **3 séries d'écart** `SRS_10Y_3M`, `SRS_10Y_2Y`, `SRS_10Y_1Y` sont
**présentes en `G_N_A` et absentes en `G_N_C`** — c'est tout l'écart de
1 083 contre 1 080. Aucune série n'existe en `G_N_C` sans exister en `G_N_A`.

### 1.2 Familles de taux et maturités

1 083 valeurs de `DATA_TYPE_FM`, réparties en :

| famille | nombre | ce que c'est |
|---|---|---|
| `SR_*` | **358** | taux zéro-coupon au comptant (spot rate) |
| `PY_*` | **358** | rendement au pair (par yield) |
| `IF_*` | **358** | taux forward instantané |
| `BETA0`…`BETA3`, `TAU1`, `TAU2` | 6 | **les six paramètres du modèle de Svensson** |
| `SRS_*` | 3 | écarts publiés par la BCE (AAA seulement) |

Maturités en années pleines : **`SR_1Y` à `SR_30Y`, sans trou** (30 séries).
En mois : **`SR_3M` à `SR_11M` seulement**.

**Il n'existe AUCUNE maturité sous 3 mois.** `/macro/us/curve` sert un 1 mois
(`TREASURY_1M`) ; la courbe euro n'en a pas, et il ne faut pas en fabriquer un.
Le pendant du `10Y_3M` américain existe, celui du 1 mois non.

Les **11 maturités candidates** retenues pour s'aligner sur `CURVE_TENORS`
(3M, 6M, 1Y, 2Y, 3Y, 5Y, 7Y, 10Y, 15Y, 20Y, 30Y) sont **toutes présentes en
`G_N_A` et en `G_N_C`**, et toutes absentes de `G_N_W` sauf 3M et 6M.

---

## 2. Profondeur et fraîcheur

`firstNObservations=1` et `lastNObservations=1`, sur les 11 maturités × 2
variantes utiles = 44 requêtes.

**Profondeur uniforme : `2004-09-06` pour les 22 séries.** Pas une maturité
plus courte que les autres, pas de trou de début à la façon du 20 ans
américain (trou 1987-1993) ou du 1 mois (après 2001). ~22 ans d'historique.

**Dernière séance servie : `2026-10-22`**, identique sur les 22 séries.
Mesuré le samedi 2026-10-24, soit un âge de **2 jours calendaires**.

**Un décalage d'une séance à nommer, pas à généraliser.** Le vendredi
2026-10-23 est un jour ouvré, il est **absent** de `YC/G_N_A` et `YC/G_N_C`,
et **présent** chez `G_N_W` (§3.3) comme chez la Bundesbank (§6). Une seule
observation : elle suffit à interdire de lire « la dernière valeur de chaque
série » comme une date commune, pas à poser une loi de délai de publication.
À remesurer un jour ouvré.

---

## 3. Alignement — la condition de « une courbe est UNE séance »

`/macro/us/curve` lit sa date sur le 10 ans puis prend chaque maturité **à
cette date exacte** ; une maturité absente sort à `null` dans
`missing_tenors`, jamais complétée par un autre jour. La question est de
savoir si la courbe euro a besoin de ce garde-fou.

### 3.1 L'alignement est PARFAIT sur la fenêtre mesurée

40 dernières observations × 11 maturités, dans les deux variantes
(fenêtre `2026-08-28` → `2026-10-22`) :

- **40 observations pour chacune des 11 maturités**, dans les deux variantes ;
- **0 maturité trouée** sur une date où le 10 ans est publié ;
- **0 date** présente sur une maturité et absente du 10 ans.

### 3.2 Les deux variantes utiles sont rigoureusement synchrones

Sur 520 observations (`2024-10-08` → `2026-10-22`) du `SR_10Y` :

- **0 date présente en `G_N_A` et absente en `G_N_C`** ;
- **0 date dans l'autre sens** ;
- même dernière date.

**Le garde-fou reste.** Il n'est pas gratuit pour autant : `missing_tenors`
sera vide en pratique, et c'est précisément la raison de l'écrire — une
courbe muette sur ses trous est indiscernable d'une courbe sans trou. C'est
la leçon déjà payée côté américain.

### 3.3 `G_N_W` est ÉCARTÉ, sur trois mesures

1. **404 sur 9 maturités sur 11.** Seules `SR_3M` et `SR_6M` existent. Deux
   points ne font pas une courbe.
2. **Son calendrier est différent.** Dernière séance `2026-10-23` contre
   `2026-10-22` pour les deux autres, et **16 jours ouvrés manquants** sur
   deux ans contre 13 (il ferme aussi les 24/12 et 31/12).
3. **Sa fenêtre commence ailleurs** : `2024-10-04` contre `2024-10-08`.

Le servir obligerait à porter une troisième date dans un payload dont tout
l'objet est d'en avoir une seule.

### 3.4 Les trous sont réels et ce sont des fêtes TARGET

13 jours ouvrés manquants sur `2024-10-08` → `2026-10-22`, dans les deux
variantes, **aux mêmes dates** :

```
2024-12-25  2024-12-26  2024-12-31  2025-01-01  2025-04-18  2025-04-21
2025-05-01  2025-12-25  2025-12-26  2026-01-01  2026-04-03  2026-04-06
2026-05-01
```

Noël, Saint-Étienne, Saint-Sylvestre, Nouvel An, Vendredi saint, lundi de
Pâques, 1er mai. Ce sont des fermetures, pas des pannes : **aucune
interpolation, aucun report de la veille**, même contrat que les trous du
short interest FINRA et des taux ECB manquants du bloc risque. Une date
demandée qui tombe un jour férié se résout à la dernière séance antérieure,
comme le fait déjà `_reference_date`.

---

## 4. LA TROUVAILLE CENTRALE — la courbe euro est un modèle, pas des points cotés

`PROVIDER_FM_ID` ne prend qu'une valeur, et elle est signée :

```
SV_C_YM :: Svensson model - continuous compounding - yield error minimisation
```

Confirmé par la présence des six paramètres du modèle comme séries de plein
droit (`BETA0` = 1,7343494235 au 2026-10-22) et par les attributs servis :
`UNIT` = « Percent per annum », `DECIMALS` = « Six », `COLLECTION` = « End of
period », `COMPILATION` pointant les notes techniques de la BCE.

**`CLAUDE.md` écrit, pour `/macro/us/curve` : « Aucune interpolation (GSW/Svensson
restent écartés) : des points cotés, rien d'autre. »** La courbe euro ne peut
pas satisfaire cette règle : **la BCE ne publie aucune courbe euro en points
cotés.** Il n'y a pas d'alternative à mesurer — le composite zone euro est un
ajustement par construction, puisqu'il agrège plusieurs émetteurs.

**Ce n'est pas une violation de la règle américaine, c'est une autre famille.**
La règle américaine dit : quand des points cotés existent, ne pas leur
substituer un ajustement. Ici aucun point coté n'existe à l'échelle de la zone
euro. **Décision : la courbe est servie, et le modèle est NOMMÉ dans le
payload** (`method`, `provider_model: "SV_C_YM"`, `compounding`), au même titre
que `fx.approximation` du bloc risque ou `history_sampling` de la macro
étendue. Une courbe ajustée servie sans le dire serait lue comme une courbe
cotée — règle #172, « un nom servi est une affirmation ».

### 4.1 `SR_` ou `PY_` ? L'écart est mesuré, pas supposé

Trois familles pour chaque maturité, à la même séance (`2026-10-22`,
variante AAA) :

| maturité | `SR_` (zéro-coupon, capi. **continue**) | `PY_` (**rendement au pair**) | `PY − SR` | `IF_` (forward instantané) |
|---|---:|---:|---:|---:|
| 3M | 2,5876 | 2,5874 | **−0,02 pb** | 2,7286 |
| 6M | 2,7101 | 2,7095 | −0,06 pb | 2,9212 |
| 1Y | 2,8697 | 2,8682 | −0,15 pb | 3,1038 |
| 2Y | 3,0075 | 3,0045 | −0,29 pb | 3,1564 |
| 3Y | 3,0579 | 3,0544 | −0,36 pb | 3,1691 |
| 5Y | 3,1333 | 3,1271 | −0,62 pb | 3,3513 |
| 7Y | 3,2312 | 3,2184 | −1,28 pb | 3,5972 |
| **10Y** | **3,3844** | **3,3563** | **−2,81 pb** | 3,8585 |
| 15Y | 3,5694 | 3,5159 | −5,35 pb | 3,9621 |
| **20Y** | 3,6524 | 3,5873 | **−6,51 pb** | 3,8132 |
| 30Y | 3,6177 | 3,5824 | −3,53 pb | 3,2618 |

Toutes à la même date (`same_date: true` sur les 11).

**`/macro/us/curve` sert les `DGS*` de FRED, qui sont des rendements AU PAIR.**
La famille comparable est donc `PY_`, pas `SR_`. Le coût du choix est borné :
**2,81 pb au 10 ans, 6,51 pb au maximum (20 ans), 0,02 pb au 3 mois.**

**Décision : `SR_`, et la convention est nommée.** Trois raisons, dans l'ordre :

1. **C'est ce que la BCE publie sous le nom « euro area yield curve »** — les
   titres servis le disent (`TITLE` = « AAA yield curve - 10-year spot rate »),
   et les trois séries d'écart officielles `SRS_*` sont bâties sur `SR_`
   (§5, concordance 38/38). Servir `PY_` sous ce nom afficherait un chiffre
   que la BCE ne met pas en avant.
2. **L'écart est d'un ordre de grandeur inférieur à celui qui compte
   vraiment** : 2,81 pb de convention contre **71,93 pb** d'écart de notation
   au même point (§5). Choisir la convention avant d'avoir tranché la notation
   serait arbitrer le second ordre.
3. **Un écart nommé est inoffensif ; un écart tu ne l'est pas.** Le payload
   portera `rate_type: "zero_coupon_spot"` et `compounding: "continuous"`, et
   la décision dira les 2,81 pb face aux rendements au pair américains.

**`IF_` est écarté sans hésitation** : 3,8585 contre 3,3844 au 10 ans, soit
**47 pb**. Un forward instantané n'est pas un taux au comptant, et les deux
familles portent la même maturité dans leur nom — c'est exactement la classe
de confusion que `tag_used` et `price_series` nomment ailleurs.

---

## 5. L'arbitrage de notation — 71,93 pb au point le plus lu

Les 11 maturités, variante AAA contre toutes notations, **à la même séance**
(`2026-10-22`, `same_date: true` sur les 11) :

| maturité | AAA (`G_N_A`) | toutes notations (`G_N_C`) | écart |
|---|---:|---:|---:|
| 3M | 2,5876 | 2,7466 | **+15,90 pb** |
| 6M | 2,7101 | 2,8778 | +16,77 pb |
| 1Y | 2,8697 | 3,0687 | +19,90 pb |
| 2Y | 3,0075 | 3,2935 | +28,60 pb |
| 3Y | 3,0579 | 3,4336 | +37,56 pb |
| 5Y | 3,1333 | 3,6552 | +52,19 pb |
| 7Y | 3,2312 | 3,8544 | +62,32 pb |
| **10Y** | **3,3844** | **4,1037** | **+71,93 pb** |
| 15Y | 3,5694 | 4,3657 | +79,63 pb |
| **20Y** | 3,6524 | 4,4713 | **+81,88 pb** |
| 30Y | 3,6177 | 4,4133 | +79,57 pb |

**L'écart croît avec la maturité et atteint 81,88 pb.** Servir « la courbe des
taux zone euro » sans dire de quelle notation il s'agit, c'est se tromper de
72 pb au 10 ans — le point que tout le monde lit.

**Décision : les DEUX variantes sont servies, chacune nommée, aucune par
défaut implicite.** Ce que ça coûte est mesuré et négligeable (§7) : une
courbe à une séance pèse **773 octets**, donc les deux tiennent dans ~2,3 Ko
avec leurs dates de comparaison. Il n'y a aucun arbitrage de budget à rendre,
donc aucune raison d'en choisir une et d'appeler l'autre « plus tard ».

C'est la même décision que `ECB_MAIN_RATE` / `ECB_MRR` : deux taux qui portent
tous deux un nom légitime, servis côte à côte avec leur libellé exact, plutôt
qu'un seul sous un nom qui en promet deux. Et c'est le contraire du cas `DXY`,
où une seule série existait et où seul le libellé mentait.

### 5.1 Les écarts se recalculent — et la BCE le confirme 38 fois sur 38

La BCE publie `SRS_10Y_3M`, `SRS_10Y_2Y`, `SRS_10Y_1Y`, **pour la seule
variante AAA**. Doctrine du dépôt : les écarts sont recalculés sur la courbe
servie, « sinon le spread affiché pourrait ne pas être la différence des deux
taux affichés ».

Recoupement sur 38 séances (`2026-09-01` → `2026-10-22`), série publiée contre
`SR_10Y − SR_3M` et `SR_10Y − SR_2Y` :

**38 couples sur 38, 0 désaccord au-delà de 0,01 pb** (écarts observés :
0,0000 pb, au signe de l'arrondi près). Exemple au 2026-10-22 : publié
0,796822, recalculé 0,796822.

Deux conséquences, et la seconde est décisive :

1. Le recalcul **est** la série officielle. La doctrine ne coûte rien.
2. **`SRS_*` n'existe PAS en `G_N_C`** — mesuré, la requête ne rend aucune
   série. Servir les écarts depuis les séries publiées rendrait donc l'écart
   disponible sur une variante et absent sur l'autre, pour une raison de
   catalogue. **Le recalcul est le seul choix uniforme**, en plus d'être le
   seul cohérent.

Écarts à servir : `10Y_2Y` et `10Y_3M`, sur les deux variantes. Pas de
`10Y_1Y` côté américain, donc pas ici non plus — mais la série existe si le
besoin se présente.

---

## 6. Le Bund 10 ans — un SECOND objet, et il n'est pas sur le même hôte

Le libellé de la feuille porte deux objets : le composite zone euro **et** le
Bund 10 ans, qui est allemand. `YC` n'a aucune dimension d'émetteur : son
`REF_AREA` est figé à `U2`. Le Bund vient donc forcément d'ailleurs.

### 6.1 Ce n'est pas un doublon du composite AAA — mesuré

L'Allemagne étant l'émetteur AAA dominant, le soupçon de doublon est légitime.
Sur **38 séances** communes (`2026-09-01` → `2026-10-22`), Bund quotidien
Bundesbank contre `SR_10Y` AAA :

| | valeur |
|---|---:|
| moyenne | **+3,71 pb** |
| minimum | **−3,52 pb** |
| maximum | **+9,25 pb** |

Le signe change (le Bund passe sous le composite les 13 et 14 octobre). Ce
n'est ni un doublon, ni un gros écart : **deux objets distincts, proches, et
le libellé de la feuille est donc justifié.** À comparer aux ~70 pb qui
séparent les deux variantes de notation : l'écart de notation est **vingt
fois** celui du Bund au composite AAA.

### 6.2 Deux candidats, et aucun n'est parfait

| | **Bundesbank `BBSIS`** | **BCE `IRS.M.DE`** |
|---|---|---|
| fréquence | **quotidienne** | **mensuelle** |
| profondeur | `1997-08-07` → `2026-10-23`, **7 416 obs** | `1990-01` → `2026-09` |
| fraîcheur mesurée le 24/10 | **2026-10-23** (1 j) | **2026-09** (~1 mois) |
| hôte | `api.statistiken.bundesbank.de` — **nouveau** | `data-api.ecb.europa.eu` — **déjà servi** |
| format | SDMX-JSON **1.0** (`{meta, data}`) | SDMX-JSON ancien, déjà parsé |
| nature | **ajustement de Svensson** (« Zinsstrukturkurve (Svensson-Methode) / Börsennotierte Bundeswertpapiere / 10,0 Jahr(e) ») | « Long-term interest rate for convergence purposes » — moyenne mensuelle de rendements cotés |
| décimales | **2** | 3 |

**Décision : la Bundesbank, en quotidien.** La série mensuelle de la BCE ne
peut pas s'asseoir sur l'`as_of` d'une courbe quotidienne — elle aurait un
mois de retard sur chaque autre point du payload, et un point mensuel posé
dans une courbe journalière est exactement le mélange de deux dates que le §3
interdit. Elle reste le repli si le nouvel hôte pose problème, **et dans ce
cas elle sera servie comme ce qu'elle est** : un bloc mensuel séparé, jamais
un point de la courbe.

### 6.3 Trois pièges mesurés sur le nouvel hôte

1. **Le `format=jsondata` de la BCE fait rendre 406.** Première mesure
   erronée de cette phase 0, corrigée : j'en avais conclu que la Bundesbank ne
   servait pas de JSON. Elle en sert, avec `Accept: application/json` **et
   sans le paramètre `format` propre à la BCE**. Les trois formats mesurés :
   `Accept: application/json` → **200** `application/json`, `?format=csv` →
   200 `application/vnd.bbk.data+csv`, sans en-tête → 200 SDMX-ML.

2. **La « même forme SDMX » ne vaut PAS pour cet hôte.** La Bundesbank sert du
   SDMX-JSON **1.0** : `dataSets` et `structure` vivent sous `data`, pas à la
   racine. `EcbClient._parse_history` rend **`None`** sur le payload brut, et
   l'exacte même fonction rend les 7 416 observations sur
   `payload["data"]`. Le coût du pont est donc **un déballage**, mesuré, pas un
   parseur neuf — mais il doit être écrit, et le dire « même forme » serait
   faux.

3. **`lastNObservations` est ININTERPRÉTABLE sur cet hôte.** Mesuré :
   `lastNObservations=5000` rend **3 472** observations depuis `2013-02-14`,
   alors que `startPeriod=1990-01-01` en rend **7 416** depuis `1997-08-07`.
   Le paramètre ne rend donc pas « les N dernières » et en cache plus de la
   moitié **sans rien dire**. `firstNObservations=1` rend, lui, une liste
   **vide**. **Borner par `startPeriod` / `endPeriod`, jamais par un compte**
   — c'est la même classe de piège que le `limit` + `observation_start` de
   FRED, en pire, puisque ici c'est la profondeur qui disparaît.

4. **11 jours ouvrés manquants** sur `2025-03-03` → `2026-10-23` : fêtes
   allemandes et TARGET, aux mêmes dates que la courbe plus les 24/12 et
   31/12. Même traitement : trou, pas report.

### 6.4 Le Bund se lit à l'`as_of` de la courbe, jamais à sa propre dernière date

Mesuré : le Bund porte le **2026-10-23**, la courbe s'arrête au **2026-10-22**.
`dates_in_bund_without_curve` = `["2026-10-23"]`.

Prendre « la dernière valeur » de chaque série mettrait un Bund du vendredi à
côté d'une courbe du jeudi. **Le Bund est donc lu à la date `as_of` de la
courbe**, et vaut `null` avec sa raison s'il n'y est pas — exactement la règle
de `_curve_at`, étendue à un objet venu d'un autre hôte. Et son `as_of` propre
est servi à côté, comme `fx_as_of` l'est face à `as_of` dans le bloc risque,
pour que l'écart soit lisible au lieu d'être déduit.

### 6.5 Et lui aussi est un ajustement de Svensson

Le titre de la série le dit : « Zinsstrukturkurve (**Svensson-Methode**) ».
Le Bund quotidien n'est donc pas davantage un point coté que le composite.
Avec **2 décimales** contre 6 côté BCE : les deux ne seront pas présentés
comme également précis.

---

## 7. Plafond MCP — il ne mord que si on ajoute un historique

Plafond de **204 800 octets** par réponse, qui refuse et ne tronque jamais.

| forme | octets | tient |
|---|---:|---|
| **courbe à une séance** (11 maturités, une variante) | **773** | oui, très largement |
| + historique 130 séances × 11 maturités (1 430 obs) | 67 183 | oui |
| + historique 260 séances (2 860 obs) | 134 240 | oui |
| + historique **390** séances (4 290 obs) | **201 309** | oui, **3 491 octets de marge** |
| + historique **520** séances (5 720 obs) | **268 360** | **NON** |

Coût mesuré : **46,9 octets par observation**.

Deux conclusions :

1. **La forme de `/macro/us/curve` est hors de danger.** Une séance plus ses
   deux dates de comparaison (`1m_ago`, `1y_ago`), sur les **deux** variantes,
   plus le Bund : de l'ordre de 2,5 Ko. Le plafond n'entre pas dans
   l'arbitrage, et c'est ce qui autorise la décision du §5 de servir les deux
   variantes sans rien marchander.
2. **Un bloc d'historique quotidien par maturité est un piège**, et il mord
   entre 390 et 520 séances — soit **à peine un an et demi**. Les 3 491 octets
   de marge à 390 séances sont une fausse sécurité : six décimales et une
   maturité de plus les mangent. Si un historique est demandé un jour, il sera
   borné par paramètre et **échantillonné**, comme `history_sampling:
   "weekly_last"` l'a été pour les 18 séries quotidiennes de la macro étendue.

---

## 8. Ce qui est tranché, et ce qui reste à écrire

**Tranché par la mesure** (à reporter dans `docs/euro-yield-curve.md` au lot
d'implémentation) :

| décision | mesure qui l'impose |
|---|---|
| **Les deux variantes de notation servies, nommées, aucune par défaut** | 71,93 pb au 10 ans, 81,88 pb au 20 ans ; coût 773 octets la courbe |
| **`G_N_W` écarté** | 404 sur 9 maturités sur 11, calendrier et fenêtre propres |
| **Famille `SR_`, convention NOMMÉE dans le payload** | `PY − SR` borné à 6,51 pb ; `SRS_*` officiel bâti sur `SR_` ; 38/38 |
| **`IF_` jamais mélangé** | 47 pb d'écart au 10 ans sous le même nom de maturité |
| **Le modèle Svensson est nommé** (`SV_C_YM`) | aucune courbe euro cotée n'existe ; le dépôt écarte Svensson côté US |
| **Écarts `10Y_2Y` et `10Y_3M` RECALCULÉS** | 38/38 avec la série officielle ; `SRS_*` absent en `G_N_C` |
| **Pas de maturité sous 3 mois, aucune fabriquée** | `SR_3M` est la plus courte des 358 |
| **`as_of` lue sur le 10 ans, maturité manquante en `null`** | alignement parfait aujourd'hui ; le garde-fou nomme ce qui ne se voit pas |
| **Trous = fêtes TARGET, ni interpolation ni report** | 13 jours ouvrés sur 2 ans, aux mêmes dates sur les deux variantes |
| **Bund = Bundesbank quotidien, lu à l'`as_of` de la courbe** | mensuel BCE à un mois de retard ; Bund plus frais d'une séance que la courbe |
| **Borner la Bundesbank par dates, jamais par compte** | `lastNObservations=5000` cache 3 944 observations en silence |

**Reste à écrire, et rien n'est commencé :**

- les clés de série dans `EcbClient.SERIES` — ou, et c'est l'arbitrage de
  structure du lot : 22 clés plates (11 maturités × 2 variantes) gonfleraient
  `get_macro_dashboard_eu`, **qui itère sur `SERIES`**, de 7 à 29 appels
  sortants pour un tableau de bord qui n'en affiche que sept. C'est exactement
  l'écart `SERIES` / `CORE_SERIES` que `fred.py` a dû creuser. **À trancher
  avant la première ligne**, et la piste est un registre de courbe séparé, sur
  le modèle de `macro_extended.SeriesSpec`, plutôt que `SERIES` élargi ;
- le pont de parsing Bundesbank (déballage `payload["data"]`) et la décision
  de l'endroit où il vit — un nouvel hôte n'est pas `EcbClient` ;
- `_SERIES_CACHE_VERSION` : **non concerné**, aucune série existante ne change
  de contenu ; une famille neuve apporte sa propre constante, comme la
  doctrine du cache l'exige ;
- la route, son outil MCP, le `Literal` de ses maturités **comparé par test à
  sa source de vérité** (règle de la section macro), et le compteur d'outils à
  relire par `list_tools()` après merge, jamais recopié.

---

## 9. Reproduire

```bash
python -m scripts.measure_euro_yield_curve                      # les 11 sous-mesures
python -m scripts.measure_euro_yield_curve ratings conventions  # deux d'entre elles
```

Sorties : `docs/phase0/euro-yield-curve-mesures.json` (toutes les mesures
brutes, fusionnées d'un appel à l'autre).

Sous-mesures : `inventory`, `bund_vs_curve`, `payload_ceiling`, `freshness`,
`alignment`, `ratings`, `bund`, `payload`, `conventions`, `calendar`,
`bund_detail`.

Aucune clé d'API. **Épingler l'intention, pas le littéral** : les valeurs de
taux de ce document sont celles du 2026-10-22 et ne se rejouent pas — ce qui
se rejoue, ce sont les ordres de grandeur, les présences/absences et les
concordances (38/38, 0 trou, 404 sur 9 maturités).

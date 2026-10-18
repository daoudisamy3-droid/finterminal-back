# Phase 0 — `Close` porte trois sens selon le `timeframe`

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
**mesures** du lot. La décision qu'elles justifient est dans
`docs/ohlcv-close-trois-sens.md`.

Sonde : `scripts/measure_ohlcv_close_meanings.py`, rejouable sous-mesure par
sous-mesure.

```
python -m scripts.measure_ohlcv_close_meanings all    --out <f> [--json <f>] [--cache-dir <d>]
python -m scripts.measure_ohlcv_close_meanings splits --out <f> [--json <f>] [--cache-dir <d>]
```

**Les sections `M4.a`, `M6.a`, `M6.c` et `M6.e` citées dans ce document
appartiennent à `docs/phase0/ohlcv-intraday-hourly.md`**, le document du lot
horaire, et non à celui-ci. Les sections de celui-ci sont M1 à M4.

Mesuré le **2026-10-18**, sur `main@e3b2e71`.

## Ce que le lot a trouvé, et ce qu'il a REFUSÉ

`GET /api/v1/ticker/{symbol}/ohlcv` sert le champ `Close` avec trois
significations selon le `timeframe`, et le bloc `adjustment_rule` qui l'explique
n'était servi que sur l'une des trois. Le lot **nomme** les trois ; il n'ALIGNE
pas les séries, et ce refus est chiffré en M2.

**La réserve obligatoire de `docs/phase0/ohlcv-intraday-hourly.md` M6.e est
LEVÉE, et elle INVERSE la conclusion de M6.e.** Cette section mesurait la
répartition des causes de l'écart horaire/quotidien sur **RIO.L, cotée en GBp**,
et concluait « deux causes empilées, et c'est la première [la barre de clôture]
qui domine », en portant la réserve « cette répartition n'est pas transportable
sur une ligne non sous-unitaire ». Elle ne l'est effectivement pas :

| ligne | écart vs `1day` BRUT | vs `1day` AJUSTÉ (servi) | part de l'ajustement |
|---|---:|---:|---:|
| MPWR (USD) | 0,0345 % | 0,7028 % | **95,1 %** |
| 6525.T (JPY) | 0,2303 % | 0,9373 % | **75,4 %** |
| BHP.AX (AUD) | **0,0000 %** | **4,1229 %** | **100 %** |
| RIO.L (GBp), M6.e | 0,1030 % | 0,1320 % | 22 % |

Les trois premières lignes viennent de la table M4.a du document horaire, qui
**les portait déjà** : la réserve a été écrite comme si le partage n'existait
que sur RIO.L, alors que M4.a mesurait trois lignes dont **aucune** n'est en
sous-unité. Sur une ligne non sous-unitaire, l'ajustement fait **75 à 100 %** de
l'écart, et non la barre de clôture. Sur BHP.AX la médiane contre le prix brut
est **exactement 0,0000 %** : la dernière barre horaire y recoupe la clôture
quotidienne brute au bit près, et la totalité de l'écart de 4,12 % est du
dividende réinvesti.

**Et la variable cachée n'est pas la seule devise : c'est aussi la PLACE.** Si
Londres garde un écart de 0,1030 % contre le brut quand Sydney est à 0,0000 %,
c'est que la série horaire de Sydney contient son enchère de clôture et celle de
Londres non. La réserve de M6.e nommait la devise ; elle aurait dû nommer les
deux. Une répartition de causes mesurée sur une place ne se transporte pas
davantage qu'une mesurée sur une devise.

---

### M1 La table INTERVALLE → RÈGLE, dérivée et non recopiée

Zéro appel réseau. La règle n'est pas lue dans une liste écrite à la
main : elle dérive de `REBUILT_INTERVALS`, la table que
`yfinance_service.get_history` consulte réellement avant de
reconstruire. Deux tables du même fait divergeraient au premier ajout.

`REBUILT_INTERVALS` = ['1d', '1mo', '1wk']

| `timeframe` | intervalle | règle servie | `minor_unit_applies` | `applied` |
|---|---|---|---|---|
| `1day` | `1d` | `source_adj_close / rebuilt_from_close_and_dividends` | oui | — (dépend de la devise) |
| `1hour` | `1h` | `dividend_unadjusted_close` | NON | `dividend_unadjusted_close` |
| `1month` | `1mo` | `source_adj_close / rebuilt_from_close_and_dividends` | oui | — (dépend de la devise) |
| `1week` | `1wk` | `source_adj_close / rebuilt_from_close_and_dividends` | oui | — (dépend de la devise) |
| `4hour` | `4h` | `dividend_unadjusted_close` | NON | `dividend_unadjusted_close` |

**`applied` n'est servi QUE sur l'intraday**, et c'est la seule
affirmation de règle unique du bloc : ailleurs la règle dépend de la
devise de cotation, absente de la réponse servie. La deviner serait
inventer un champ.

Les trois noms de règle sont DISTINCTS : `source_adj_close`,
`rebuilt_from_close_and_dividends`, `dividend_unadjusted_close`.

### M2 L'écart entre la série SERVIE et le prix COTÉ

Deux séries quotidiennes de la même source, même fenêtre, même titre :
`auto_adjust=True` (ce que `/ohlcv` sert en `1day`) et
`auto_adjust=False` (le prix réellement coté). L'écart est le
dividende réinvesti, et c'est exactement ce qu'un ALIGNEMENT sur le
prix brut déplacerait.

Aucun seuil de tolérance : on rend la distribution de l'écart relatif
absolu, en pourcentage, séance par séance.

| place | symbole | devise | séances | points déplacés | médiane | p95 | MAX | point le plus ancien |
|---|---|---|---:|---:|---:|---:|---:|---:|
| New York | MPWR | USD | 501 | **488** | **0,6666 %** | 1,5220 % | 1,5221 % | **-1,5220 %** |
| Tokyo | 6525.T | JPY | 487 | **474** | **0,7014 %** | 1,7987 % | 1,7987 % | **-1,7987 %** |
| Sydney | BHP.AX | AUD | 508 | **476** | **3,9597 %** | 7,9267 % | 7,9267 % | **-7,9267 %** |

**LE SIGNE EST LA MOITIÉ DE LA DÉCISION.** Il est NÉGATIF partout :
la série servie est plus BASSE que le prix coté dans le passé, parce
que réinvestir un dividende abaisse les cours antérieurs. Aligner sur
le prix brut remonterait donc le passé, c'est-à-dire **RETIRERAIT le
dividende d'une performance** — l'inverse de ce qu'un porteur long
terme lit dans un tableau de performances.

### M3 Où le défaut est INVISIBLE, et c'est au bord DROIT

Le mécanisme « dividendes réinvestis » ne déplace que les cours
ANTÉRIEURS à un détachement. Les deux séries sont donc identiques au
bit près pour toute séance postérieure au dernier coupon — c'est-à-
dire précisément là où on vérifie.

| symbole | 5 dern. | 21 dern. | 63 dern. | 252 dern. | toute la fenêtre |
|---|---:|---:|---:|---:|---:|
| MPWR | 0,0000 % | 0,0000 % | 0,1475 % | 0,2996 % | 0,6666 % |
| 6525.T | 0,0000 % | 0,0000 % | 0,3490 % | 0,3490 % | 0,7014 % |
| BHP.AX | 0,0000 % | 0,0000 % | 0,0000 % | 2,1344 % | 3,9597 % |

| symbole | 1re séance | dernière séance | dernière séance qui DIFFÈRE | séances identiques au bord droit |
|---|---|---|---|---:|
| MPWR | 2024-10-17 | 2026-10-16 | 2026-09-29 | **13** |
| 6525.T | 2024-10-16 | 2026-10-16 | 2026-09-28 | **13** |
| BHP.AX | 2024-10-16 | 2026-10-16 | 2026-09-02 | **32** |

**TOUTE VÉRIFICATION DE CETTE FAMILLE DOIT PORTER SUR DES BOUGIES
ANCIENNES.** Un contrôle sur les dernières séances conclut à tort que
les deux granularités concordent, et l'écart grossit à mesure qu'on
remonte — c'est le même mode de panne qu'une bougie partielle qui ne
se voit pas sur le dernier point.

### M4 Le SPLIT est-il ajusté en horaire ? Le NOM disait plus que la mesure

Le troisième nom de règle nommait l'absence d'ajustement de
**DIVIDENDE**, mesurée en M6.a du document horaire (6 538 barres de
RIO.L, 6 portant un dividende, **0 clôture déplacée**). Le **split**
est un AUTRE mécanisme, et ce nom ne disait rien de lui. **Un nom
servi est une affirmation, exactement comme un chiffre servi** — donc
on le mesure au lieu de le choisir par prudence.

La sonde **cherche** son panel : elle lit la colonne `Stock Splits` de
la série quotidienne de chaque candidat et ne retient que les lignes
qui portent un split DANS la fenêtre horaire, avec au moins 5 séances
cotées de chaque côté. **14 candidats sondés sur quatre places,
2 retenus.**

| ligne | place | split | ratio | continuité au split | horaire / quotidien AVANT le split | `auto_adjust` |
|---|---|---|---:|---:|---:|---|
| CRWD | New York | 2026-07-02 | 4,0000 | 0,9974 | **1,0000** (426 séances) | 0/730 déplacées |
| ANET | New York | 2024-12-04 | 4,0000 | 0,9822 | **0,9999** (33 séances) | 0/730 déplacées |

Trois contrôles indépendants, et ils concordent :

1. **La série ne saute pas au passage du split.** Un 4:1 non ajusté
   ferait un rapport de 4 entre la dernière barre d'avant et la
   première d'après ; on mesure **0,9974** et **0,9822**, soit le
   mouvement de cours réel d'une nuit.
2. **LE DÉCISIF — le recoupement avec la série QUOTIDIENNE**, qui est
   ajustée des splits. Sur les séances ANTÉRIEURES au split, le
   rapport vaut **exactement 1,0000 sur les 426 séances de CRWD** et
   0,9999 sur les 33 d'ANET : l'horaire est servi dans la base
   d'AUJOURD'HUI, comme le quotidien. Le bruit de fond de ce contrôle
   est connu et vaut ~0,1 % (M6.c du document horaire : la dernière
   barre horaire n'est pas la clôture), soit trois ordres de grandeur
   sous le facteur 4 qu'un split non ajusté ferait apparaître.
3. **`auto_adjust` ne déplace rien** : **0 séance sur 730**, sur les
   deux lignes. L'ajustement de split ne vient donc PAS de ce
   paramètre — il est déjà dans la série que Yahoo sert. C'est M6.a
   confirmé par un second chemin.

**CONCLUSION, et elle RENOMME la règle.** La série horaire est ajustée
des splits et pas des dividendes. `unadjusted_close` affirmait
l'absence d'ajustement en général, donc le CONTRAIRE de la mesure sur
l'axe des splits — dans le champ même qui existe pour empêcher ça. Le
nom servi devient **`dividend_unadjusted_close`**. **Aucun chiffre
servi ne change : c'est un nom.**

**RÉSERVE, et c'est la leçon de M6.e appliquée à cette mesure-ci.**
Les deux lignes retenues sont à **New York**. Le panel balayait quatre
places, mais **douze candidats sur quatorze n'ont AUCUN split dans la
fenêtre de deux ans** — dont toutes les lignes hors US (Tokyo,
Francfort, Londres, Sydney). **Cette mesure n'est donc pas
transportable hors de New York, et elle ne prétend pas l'être.**

Ce qui la rend néanmoins suffisante pour renommer : le nouveau nom
**RETIRE** une affirmation au lieu d'en ajouter une. Tout ce qu'il
affirme encore — pas d'ajustement de dividende — est mesuré sur
**Londres** (RIO.L, M6.a), et il ne dit plus rien des splits. Un nom
qui en dit moins ne peut pas être démenti par une place qu'on n'a pas
sondée. **C'est le constat ci-dessus qui porte la réserve, pas le
nom** — et c'est précisément la faute de M6.e, qui avait mis sa
conclusion dans une phrase générale et sa réserve en bas de page.

**Le COÛT en octets, mesuré avant qu'on le demande.** La raison
servie s'allonge pour dire les deux axes, et le payload horaire est la
famille qui frôle le plus le plafond MCP — mesuré à **189 263 o =
92,41 %** des 200 Ko sur AIXA.DE au lot horaire, soit **15 537 o de
marge**. Le bloc `adjustment_rule` complet pèse **804 o** sur `1h` et
`4h` (359 o sur `1day`, 724 o sur la jambe TwelveData, 499 o sur
`source: "none"`), et il apparaît **une fois par réponse, pas par
barre** : il consomme donc **5,2 % de la marge**. Le poste à surveiller
reste `partial_candles` (1 755-1 900 o), pas celui-ci.

Un troisième fait, gratuit et utile : le rapport **exactement 1,0000
sur 426 séances** de CRWD dit que sur New York la dernière barre
horaire EST la clôture quotidienne. M6.c mesurait 0,1030 % d'écart sur
RIO.L (Londres), et M2 ci-dessus 0,0000 % sur BHP.AX (Sydney). **La
variable cachée est encore la PLACE** — troisième fois que ce lot la
rencontre, sur trois axes différents.

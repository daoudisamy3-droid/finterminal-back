# Phase 0 — `Close` porte trois sens selon le `timeframe`

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
**mesures** du lot. La décision qu'elles justifient est dans
`docs/ohlcv-close-trois-sens.md`.

Sonde : `scripts/measure_ohlcv_close_meanings.py`, rejouable sous-mesure par
sous-mesure.

```
python -m scripts.measure_ohlcv_close_meanings all --out <f> [--json <f>] [--cache-dir <d>]
```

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
| `1hour` | `1h` | `unadjusted_close` | NON | `unadjusted_close` |
| `1month` | `1mo` | `source_adj_close / rebuilt_from_close_and_dividends` | oui | — (dépend de la devise) |
| `1week` | `1wk` | `source_adj_close / rebuilt_from_close_and_dividends` | oui | — (dépend de la devise) |
| `4hour` | `4h` | `unadjusted_close` | NON | `unadjusted_close` |

**`applied` n'est servi QUE sur l'intraday**, et c'est la seule
affirmation de règle unique du bloc : ailleurs la règle dépend de la
devise de cotation, absente de la réponse servie. La deviner serait
inventer un champ.

Les trois noms de règle sont DISTINCTS : `source_adj_close`,
`rebuilt_from_close_and_dividends`, `unadjusted_close`.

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

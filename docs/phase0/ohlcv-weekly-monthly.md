# OHLCV hebdomadaire et mensuel — mesures de Phase 0

**Mesuré le 2026-10-04**, yfinance 0.2.66, pandas 3.0.5, depuis le worktree
`feat/ohlcv-weekly-monthly` sur `main` = `8f7da13`.

Sonde, rejouable, **mode positionnel** :

    python -m scripts.measure_ohlcv_intervals octets     --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals plafond    --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals profondeur --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals partielle  --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals agregation --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals fixtures   --out <f>
    python -m scripts.measure_ohlcv_intervals all        --out <f> [--json <f>]

Fichier : `scripts/measure_ohlcv_intervals.py`. Décision :
`docs/ohlcv-weekly-monthly.md`. Tests : `tests/test_ohlcv_intervals.py`.


---

## 0. Le plafond, lu dans le code — et les octets, lus dans la vraie réponse

Le plafond n'est pas « 200 Ko ». Il est écrit une seule fois dans le dépôt,
`app/mcp_server.py` :

    PAYLOAD_LIMIT_BYTES = 200 * 1024

soit **204 800 octets**, c'est-à-dire 200 KiB et non 200 000 octets. L'écart
est de 4 800 octets, soit 23 bougies quotidiennes — assez pour déplacer une
borne d'un mois.

Le plafond porte sur les **octets servis**, enveloppe comprise :
`mcp_server.relay_get` mesure `len(response.content)` avant toute
désérialisation. Le dépassement est un **refus**, jamais une troncature :
`too_large` rend `payload_too_large` avec `bytes`, `limit` et `path`, en
laissant `http_status: 200` — l'API va bien, c'est le transport qui refuse.

**Une erreur de 7,2 % corrigée en cours de route, et c'est elle qui a déplacé
la borne hebdomadaire.** La première écriture de cette sonde encodait
l'enveloppe à la main avec les séparateurs par défaut de `json.dumps` —
`", "` et `": "` — alors que la `JSONResponse` de FastAPI encode en `","` et
`":"`. Deux caractères par champ, huit champs par bougie : sur les 888 bougies
hebdomadaires d'AAPL, la sonde annonçait 185 982 octets là où la route en sert
172 604. Toutes les mesures d'octets de ce document passent donc par
`httpx.ASGITransport` sur l'application réelle, par le même chemin que
`relay_get`, et comptent les blocs `partial_candles` et `adjustment_rule`
puisqu'eux aussi traversent.

---

## 1. Le tableau d'octets — `octets`

Panel de **9 symboles nommés**, aucun tirage : `AAPL` (le plus gros
historique quotidien, 1980), `EOG` (la ligne qui a fait naître le plafond),
`RIO` (l'ADR), `AIXA.DE` (EUR, Francfort), `NVO` (ADR danois), `CRWD`
(introduite en 2019, le cas où `max` est plus court que `5y`), `RIO.L` (la
ligne en GBp), `ISDW.L` (la plus lourde par bougie), `GE` (le mensuel le plus
profond). 3 intervalles × 7 profondeurs × 9 symboles = **189 mesures**, toutes
par la route réelle.

## octets servis — plafond = 204800 octets

| symbole | intervalle | profondeur | bougies | octets | verdict |
| --- | --- | --- | --- | --- | --- |
| AAPL | 1d | 1y | 251 | 47961 | passe |
| AAPL | 1d | 3y | 753 | 144648 | passe |
| AAPL | 1d | 5y | 1255 | 241408 | REFUSÉ |
| AAPL | 1d | 10y | 2514 | 482983 | REFUSÉ |
| AAPL | 1d | 15y | 3772 | 726575 | REFUSÉ |
| AAPL | 1d | 20y | 5031 | 968566 | REFUSÉ |
| AAPL | 1d | max | 11544 | 2250966 | REFUSÉ |
| AAPL | 1wk | 1y | 53 | 11093 | passe |
| AAPL | 1wk | 3y | 157 | 31226 | passe |
| AAPL | 1wk | 5y | 261 | 51245 | passe |
| AAPL | 1wk | 10y | 522 | 101615 | passe |
| AAPL | 1wk | 15y | 783 | 152397 | passe |
| AAPL | 1wk | 20y | 1044 | 202801 | passe |
| AAPL | 1wk | max | 2391 | 468959 | REFUSÉ |
| AAPL | 1mo | 1y | 12 | 3173 | passe |
| AAPL | 1mo | 3y | 36 | 7848 | passe |
| AAPL | 1mo | 5y | 60 | 12527 | passe |
| AAPL | 1mo | 10y | 120 | 24172 | passe |
| AAPL | 1mo | 15y | 180 | 35898 | passe |
| AAPL | 1mo | 20y | 240 | 47565 | passe |
| AAPL | 1mo | max | 502 | 99667 | passe |
| EOG | 1d | 1y | 251 | 48022 | passe |
| EOG | 1d | 3y | 753 | 144574 | passe |
| EOG | 1d | 5y | 1255 | 240241 | REFUSÉ |
| EOG | 1d | 10y | 2514 | 478265 | REFUSÉ |
| EOG | 1d | 15y | 3772 | 716781 | REFUSÉ |
| EOG | 1d | 20y | 5031 | 956964 | REFUSÉ |
| EOG | 1d | max | 9317 | 1772425 | REFUSÉ |
| EOG | 1wk | 1y | 53 | 11112 | passe |
| EOG | 1wk | 3y | 157 | 31238 | passe |
| EOG | 1wk | 5y | 261 | 51010 | passe |
| EOG | 1wk | 10y | 522 | 100805 | passe |
| EOG | 1wk | 15y | 783 | 150540 | passe |
| EOG | 1wk | 20y | 1044 | 200596 | passe |
| EOG | 1wk | max | 1931 | 370254 | REFUSÉ |
| EOG | 1mo | 1y | 12 | 3174 | passe |
| EOG | 1mo | 3y | 36 | 7822 | passe |
| EOG | 1mo | 5y | 60 | 12440 | passe |
| EOG | 1mo | 10y | 120 | 23879 | passe |
| EOG | 1mo | 15y | 180 | 35373 | passe |
| EOG | 1mo | 20y | 240 | 46990 | passe |
| EOG | 1mo | max | 445 | 86584 | passe |
| RIO | 1d | 1y | 251 | 47402 | passe |
| RIO | 1d | 3y | 753 | 142716 | passe |
| RIO | 1d | 5y | 1255 | 237962 | REFUSÉ |
| RIO | 1d | 10y | 2514 | 478205 | REFUSÉ |
| RIO | 1d | 15y | 3772 | 719186 | REFUSÉ |
| RIO | 1d | 20y | 5031 | 959970 | REFUSÉ |
| RIO | 1d | max | 9132 | 1734316 | REFUSÉ |
| RIO | 1wk | 1y | 53 | 10925 | passe |
| RIO | 1wk | 3y | 157 | 30777 | passe |
| RIO | 1wk | 5y | 261 | 50458 | passe |
| RIO | 1wk | 10y | 522 | 100602 | passe |
| RIO | 1wk | 15y | 783 | 150915 | passe |
| RIO | 1wk | 20y | 1044 | 200963 | passe |
| RIO | 1wk | max | 1893 | 362157 | REFUSÉ |
| RIO | 1mo | 1y | 12 | 3120 | passe |
| RIO | 1mo | 3y | 36 | 7703 | passe |
| RIO | 1mo | 5y | 60 | 12292 | passe |
| RIO | 1mo | 10y | 120 | 23806 | passe |
| RIO | 1mo | 15y | 180 | 35380 | passe |
| RIO | 1mo | 20y | 240 | 46960 | passe |
| RIO | 1mo | max | 437 | 84759 | passe |
| AIXA.DE | 1d | 1y | 254 | 47932 | passe |
| AIXA.DE | 1d | 3y | 763 | 145010 | passe |
| AIXA.DE | 1d | 5y | 1275 | 242432 | REFUSÉ |
| AIXA.DE | 1d | 10y | 2542 | 482610 | REFUSÉ |
| AIXA.DE | 1d | 15y | 3808 | 722372 | REFUSÉ |
| AIXA.DE | 1d | 20y | 5080 | 963983 | REFUSÉ |
| AIXA.DE | 1d | max | 7396 | 1402185 | REFUSÉ |
| AIXA.DE | 1wk | 1y | 53 | 10931 | passe |
| AIXA.DE | 1wk | 3y | 157 | 30858 | passe |
| AIXA.DE | 1wk | 5y | 261 | 50615 | passe |
| AIXA.DE | 1wk | 10y | 522 | 100393 | passe |
| AIXA.DE | 1wk | 15y | 783 | 150032 | passe |
| AIXA.DE | 1wk | 20y | 1044 | 199729 | passe |
| AIXA.DE | 1wk | max | 1508 | 288019 | REFUSÉ |
| AIXA.DE | 1mo | 1y | 12 | 3140 | passe |
| AIXA.DE | 1mo | 3y | 36 | 7763 | passe |
| AIXA.DE | 1mo | 5y | 60 | 12363 | passe |
| AIXA.DE | 1mo | 10y | 120 | 23840 | passe |
| AIXA.DE | 1mo | 15y | 180 | 35300 | passe |
| AIXA.DE | 1mo | 20y | 240 | 46734 | passe |
| AIXA.DE | 1mo | max | 348 | 67536 | passe |
| NVO | 1d | 1y | 251 | 47837 | passe |
| NVO | 1d | 3y | 753 | 143371 | passe |
| NVO | 1d | 5y | 1255 | 238441 | REFUSÉ |
| NVO | 1d | 10y | 2514 | 479326 | REFUSÉ |
| NVO | 1d | 15y | 3772 | 720170 | REFUSÉ |
| NVO | 1d | 20y | 5031 | 958826 | REFUSÉ |
| NVO | 1d | max | 11449 | 2203617 | REFUSÉ |
| NVO | 1wk | 1y | 53 | 10999 | passe |
| NVO | 1wk | 3y | 157 | 30892 | passe |
| NVO | 1wk | 5y | 261 | 50526 | passe |
| NVO | 1wk | 10y | 522 | 100796 | passe |
| NVO | 1wk | 15y | 783 | 151017 | passe |
| NVO | 1wk | 20y | 1044 | 200665 | passe |
| NVO | 1wk | max | 2371 | 459280 | REFUSÉ |
| NVO | 1mo | 1y | 12 | 3142 | passe |
| NVO | 1mo | 3y | 36 | 7760 | passe |
| NVO | 1mo | 5y | 60 | 12352 | passe |
| NVO | 1mo | 10y | 120 | 23916 | passe |
| NVO | 1mo | 15y | 180 | 35488 | passe |
| NVO | 1mo | 20y | 240 | 46924 | passe |
| NVO | 1mo | max | 547 | 107077 | passe |
| CRWD | 1d | 1y | 251 | 46613 | passe |
| CRWD | 1d | 3y | 753 | 138912 | passe |
| CRWD | 1d | 5y | 1255 | 232214 | REFUSÉ |
| CRWD | 1d | 10y | 1838 | 340036 | REFUSÉ |
| CRWD | 1d | 15y | 1838 | 340036 | REFUSÉ |
| CRWD | 1d | 20y | 1838 | 340036 | REFUSÉ |
| CRWD | 1d | max | 1838 | 340036 | REFUSÉ |
| CRWD | 1wk | 1y | 53 | 10837 | passe |
| CRWD | 1wk | 3y | 157 | 29923 | passe |
| CRWD | 1wk | 5y | 261 | 49055 | passe |
| CRWD | 1wk | 10y | 382 | 71411 | passe |
| CRWD | 1wk | 15y | 382 | 71411 | passe |
| CRWD | 1wk | 20y | 382 | 71411 | passe |
| CRWD | 1wk | max | 382 | 71573 | passe |
| CRWD | 1mo | 1y | 12 | 3052 | passe |
| CRWD | 1mo | 3y | 36 | 7521 | passe |
| CRWD | 1mo | 5y | 60 | 11988 | passe |
| CRWD | 1mo | 10y | 88 | 17193 | passe |
| CRWD | 1mo | 15y | 88 | 17193 | passe |
| CRWD | 1mo | 20y | 88 | 17193 | passe |
| CRWD | 1mo | max | 89 | 17524 | passe |
| RIO.L | 1d | 1y | 253 | 46324 | passe |
| RIO.L | 1d | 3y | 760 | 142183 | passe |
| RIO.L | 1d | 5y | 1261 | 237389 | REFUSÉ |
| RIO.L | 1d | 10y | 2526 | 479510 | REFUSÉ |
| RIO.L | 1d | 15y | 3789 | 721503 | REFUSÉ |
| RIO.L | 1d | 20y | 5054 | 963324 | REFUSÉ |
| RIO.L | 1d | max | 9809 | 1866610 | REFUSÉ |
| RIO.L | 1wk | 1y | 53 | 10650 | passe |
| RIO.L | 1wk | 3y | 157 | 30404 | passe |
| RIO.L | 1wk | 5y | 261 | 50131 | passe |
| RIO.L | 1wk | 10y | 522 | 100493 | passe |
| RIO.L | 1wk | 15y | 783 | 150776 | passe |
| RIO.L | 1wk | 20y | 1044 | 200894 | passe |
| RIO.L | 1wk | max | 1997 | 382915 | REFUSÉ |
| RIO.L | 1mo | 1y | 13 | 3369 | passe |
| RIO.L | 1mo | 3y | 37 | 7951 | passe |
| RIO.L | 1mo | 5y | 61 | 12554 | passe |
| RIO.L | 1mo | 10y | 121 | 24146 | passe |
| RIO.L | 1mo | 15y | 181 | 35774 | passe |
| RIO.L | 1mo | 20y | 241 | 47378 | passe |
| RIO.L | 1mo | max | 460 | 89428 | passe |
| ISDW.L | 1d | 1y | 253 | 52177 | passe |
| ISDW.L | 1d | 3y | 760 | 157426 | passe |
| ISDW.L | 1d | 5y | 1261 | 261306 | REFUSÉ |
| ISDW.L | 1d | 10y | 2526 | 524222 | REFUSÉ |
| ISDW.L | 1d | 15y | 3789 | 785641 | REFUSÉ |
| ISDW.L | 1d | 20y | 4738 | 981263 | REFUSÉ |
| ISDW.L | 1d | max | 4738 | 981206 | REFUSÉ |
| ISDW.L | 1wk | 1y | 53 | 11874 | passe |
| ISDW.L | 1wk | 3y | 157 | 33532 | passe |
| ISDW.L | 1wk | 5y | 261 | 55056 | passe |
| ISDW.L | 1wk | 10y | 522 | 109775 | passe |
| ISDW.L | 1wk | 15y | 783 | 164294 | passe |
| ISDW.L | 1wk | 20y | 979 | 204783 | passe |
| ISDW.L | 1wk | max | 979 | 205021 | REFUSÉ |
| ISDW.L | 1mo | 1y | 12 | 3334 | passe |
| ISDW.L | 1mo | 3y | 36 | 8362 | passe |
| ISDW.L | 1mo | 5y | 60 | 13376 | passe |
| ISDW.L | 1mo | 10y | 120 | 25982 | passe |
| ISDW.L | 1mo | 15y | 180 | 38603 | passe |
| ISDW.L | 1mo | 20y | 225 | 47674 | passe |
| ISDW.L | 1mo | max | 226 | 48028 | passe |
| GE | 1d | 1y | 251 | 47479 | passe |
| GE | 1d | 3y | 753 | 143384 | passe |
| GE | 1d | 5y | 1255 | 238646 | REFUSÉ |
| GE | 1d | 10y | 2514 | 478919 | REFUSÉ |
| GE | 1d | 15y | 3772 | 718904 | REFUSÉ |
| GE | 1d | 20y | 5031 | 959477 | REFUSÉ |
| GE | 1d | max | 16297 | 3109742 | REFUSÉ |
| GE | 1wk | 1y | 53 | 11020 | passe |
| GE | 1wk | 3y | 157 | 31002 | passe |
| GE | 1wk | 5y | 261 | 50673 | passe |
| GE | 1wk | 10y | 522 | 100895 | passe |
| GE | 1wk | 15y | 783 | 151012 | passe |
| GE | 1wk | 20y | 1044 | 201022 | passe |
| GE | 1wk | max | 3379 | 649392 | REFUSÉ |
| GE | 1mo | 1y | 12 | 3155 | passe |
| GE | 1mo | 3y | 36 | 7798 | passe |
| GE | 1mo | 5y | 60 | 12436 | passe |
| GE | 1mo | 10y | 120 | 24078 | passe |
| GE | 1mo | 15y | 180 | 35696 | passe |
| GE | 1mo | 20y | 240 | 47335 | passe |
| GE | 1mo | max | 778 | 151708 | passe |

Octets par bougie, min → max par intervalle :
- `1d` : 183.1 → 207.5
- `1wk` : 186.9 → 224.0
- `1mo` : 194.0 → 277.8

### Ce que ce tableau dit

- **Le coût par bougie est le MÊME aux trois intervalles** : 183 à 208 octets
  en quotidien, 187 à 224 en hebdomadaire. L'hebdomadaire ne gagne rien par
  bougie ; il gagne **par le nombre de bougies** — une semaine pour 5 séances,
  un mois pour 21. Le haut de la fourchette mensuelle (277,8) est un artefact
  d'amortissement : les blocs `partial_candles` et `adjustment_rule` pèsent un
  peu moins de 2 000 octets fixes, répartis sur 12 bougies seulement en
  `1mo` + `1y`.
- Le coût par bougie dépend du TITRE, pas de l'intervalle : `ISDW.L` est la
  ligne la plus lourde du panel parce que ses prix portent plus de décimales.
  C'est pourquoi la borne se cherche sur le PIRE symbole et jamais sur une
  moyenne.

---

## 2. La borne précise par intervalle — `plafond`

Balayage par année entière, en retenant à chaque profondeur le **pire
symbole** du panel.

## borne par intervalle — plafond = 204800 octets

### `1d`

| profondeur | pire symbole | bougies | octets | verdict |
| --- | --- | --- | --- | --- | 
| 1y | ISDW.L | 253 | 52177 | passe |
| 2y | ISDW.L | 506 | 104741 | passe |
| 3y | ISDW.L | 760 | 157427 | passe |
| 4y | ISDW.L | 1011 | 209510 | REFUSÉ |
| 5y | ISDW.L | 1261 | 261282 | REFUSÉ |

**Borne `1d` : 3 ans** (première profondeur refusée : 4 ans).

### `1wk`

| profondeur | pire symbole | bougies | octets | verdict |
| --- | --- | --- | --- | --- | 
| 13y | ISDW.L | 679 | 142605 | passe |
| 14y | ISDW.L | 731 | 153428 | passe |
| 15y | ISDW.L | 783 | 164264 | passe |
| 16y | ISDW.L | 835 | 174965 | passe |
| 17y | ISDW.L | 888 | 186118 | passe |
| 18y | ISDW.L | 940 | 196879 | passe |
| 19y | ISDW.L | 979 | 204826 | REFUSÉ |
| 20y | ISDW.L | 979 | 204844 | REFUSÉ |

**Borne `1wk` : 18 ans** (première profondeur refusée : 19 ans).

### `1mo`

| profondeur | pire symbole | bougies | octets | verdict |
| --- | --- | --- | --- | --- | 
| 20y | ISDW.L | 225 | 47708 | passe |
| 40y | AAPL | 480 | 95191 | passe |
| 60y | GE | 720 | 140268 | passe |
| 65y | GE | 777 | 151337 | passe |
| 70y | GE | 777 | 151393 | passe |
| 80y | GE | 777 | 151344 | passe |

**Borne `1mo` : 80 ans** (première profondeur refusée : None ans).

### 2.1 Les trois bornes retenues

| intervalle | borne servie | pire cas à la borne | marge | première profondeur refusée |
| --- | --- | --- | --- | --- |
| `1day` | **3 ans** | ISDW.L, 760 bougies, 157 426 octets | 47 374 octets | 4 ans (209 510 octets) |
| `1week` | **18 ans** | ISDW.L, 940 bougies, 196 937 octets | 7 863 octets | 20 ans (204 919 octets) |
| `1month` | **toute la profondeur publiée** | GE, 778 bougies, 151 708 octets | 53 092 octets | aucune, sur ce panel |

### 2.2 À 19 et 20 ans, l'hebdomadaire est SUR le plafond — et le verdict change

C'est la raison pour laquelle la borne servie est 18 ans et pas 20. Mesuré sur
`ISDW.L`, trois appels identiques par profondeur :

| profondeur | octets | verdict | écart entre appels |
| --- | --- | --- | --- |
| 18 ans | 196 937, 196 937, 196 937 | passe | 0 octet |
| 19 ans | 204 743, 204 743, 204 743 | passe (57 octets de marge) | 0 octet |
| 20 ans | 204 919, 204 919, 204 919 | REFUSÉ (119 octets de trop) | 0 octet |
| `max` | 205 026, 205 026, 204 966 | REFUSÉ | **60 octets** |

**Et c'est pour cette raison que ce document se contredit en apparence**, ce
qui est voulu plutôt que corrigé : le tableau du §1 porte `ISDW.L | 1wk | 20y`
à **204 783 octets, donc un PASSAGE**, là où les trois appels du tableau
ci-dessus rendent 204 919, donc un refus. 136 octets séparent les deux
mesures de la même chose. Lisser l'un sur l'autre masquerait exactement le
fait qui décide de la borne.

Le balayage de la section 2 avait rendu 204 826 octets à 19 ans — donc un
REFUS — là où ces trois appels rendent 204 743, donc un passage. **L'écart
entre deux mesures de la même chose dépasse la marge au plafond.** La cause
est la bougie en cours, dont le volume gagne et perd des chiffres au fil de la
séance ; elle suffit à faire basculer le verdict. 18 ans est la profondeur la
plus grande qui passe de façon déterministe, avec 3,8 % de marge.

### 2.3 Le mensuel n'a pas de borne atteignable

Le balayage monte à 80 ans sans jamais dépasser, parce qu'aucune série Yahoo
du panel n'est assez longue. Le plafond serait atteint vers 1 000 bougies,
soit **83 ans** de mensuel ; la plus longue série mesurée en porte 778.

### 2.4 Les refus mesurés, en clair

Chaque dépassement est un refus `payload_too_large` qui dit sa taille. Les
refus que les textes servis citent, avec leur mesure :

| demande | octets servis | rapport au plafond |
| --- | --- | --- |
| `1day` + `period=4y`, ISDW.L | 209 510 octets | 1,02 × |
| `1day` + `period=5y`, AAPL | 241 408 octets | 1,18 × |
| `1day` + `period=max`, GE | 3 109 742 octets | 15,2 × |
| `1week` + `period=20y`, ISDW.L | 204 919 octets | 1,0006 × |
| `1week` + `period=max`, AAPL | 468 959 octets | 2,29 × |
| `1week` + `period=max`, GE | 649 392 octets | 3,17 × |
| `1week` + `period=max`, ISDW.L | 205 026 octets | 1,001 × |

Et les trois bornes passantes, en clair : `1day` jusqu'à 3 ans
(157 426 octets au pire), `1week` jusqu'à 18 ans (196 937 octets au pire),
`1month` sur toute la profondeur publiée (151 708 octets au pire). Le plafond
lui-même vaut 204 800 octets.

---

## 3. Le « ~4 ans en quotidien » d'aujourd'hui : d'où il vient, et il est JUSTE

L'origine n'est pas du folklore, elle est dans `app/mcp_tools_ticker.py`, dans
la description servie de `ticker_ohlcv`, mesurée le 2026-08-21 :

    period=1y   ~48 000        passe
    period=5y  ~240 000        REFUSÉ (plafond 204 800)

À 191 octets par bougie et 251 séances par an, le plafond tombe vers 1 070
bougies, soit 4,26 années de quotidien. **« ~4 ans » est exact.** Mesuré
précisément aujourd'hui : `3y` passe (157 426 au pire), `4y` est refusé
(209 510 au pire). La borne servable est donc **3 ans**, et 4 ans est le point
de bascule.

Trois précisions mesurées autour de ce chiffre :

1. **`yfinance` accepte toute profondeur `<N>y`**, et pas seulement les
   étiquettes de son propre menu (`1d`, `5d`, `1mo`, `3mo`, `6mo`, `1y`, `2y`,
   `5y`, `10y`, `ytd`, `max`). Mesuré sur AAPL : `3y` rend 753 séances, `4y`
   1 004, `15y` 3 772, `20y` 5 031, `30y` 7 547. La route les relaie déjà sans
   rien changer : `period=3y` fonctionnait avant ce lot et personne ne l'avait
   mesuré.
2. **Les chiffres d'août étaient justes pour l'encodage de la sonde d'alors**
   et restent du bon ordre : `period=1y` sur AAPL pèse aujourd'hui 47 961
   octets servis (contre ~48 000 annoncés) et `5y` 241 408 (contre ~240 000).
   La coïncidence est bonne, mais elle ne doit rien au hasard des deux
   encodages : une année de données en plus et des prix au-dessus de 300 ont
   compensé les séparateurs compacts. Un chiffre servi vieillit.
3. Le pire cas du quotidien reste `GE` en `max` : **3 109 742 octets**, soit
   15,2 fois le plafond.

---

## 4. La profondeur réellement couverte par chaque intervalle — `profondeur`

C'est la mesure la plus contraire à l'hypothèse du lot.

## profondeur de `max` par intervalle

| symbole | début `1d` | début `1wk` | début `1mo` | retard du mensuel (jours) |
| --- | --- | --- | --- | --- |
| AAPL | 1980-12-12 | 1980-12-08 | 1985-01-01 | 1481 |
| EOG | 1989-10-04 | 1989-10-02 | 1989-10-01 | -3 |
| RIO | 1990-06-28 | 1990-06-25 | 1990-06-01 | -27 |
| AIXA.DE | 1997-11-11 | 1997-11-10 | 1997-11-01 | -10 |
| NVO | 1981-04-30 | 1981-04-27 | 1981-04-01 | -29 |
| CRWD | 2019-06-12 | 2019-06-10 | 2019-06-01 | -11 |
| RIO.L | 1988-07-01 | 1988-06-27 | 1988-07-01 | 0 |
| ISDW.L | 2008-01-02 | 2008-01-01 | 2008-01-01 | -1 |
| GE | 1962-01-02 | 1962-01-01 | 1962-01-01 | -1 |
| KO | 1962-01-02 | 1962-01-01 | 1985-01-01 | 8400 |
| XOM | 1962-01-02 | 1962-01-01 | 1985-01-01 | 8400 |
| IBM | 1962-01-02 | 1962-01-01 | 1962-01-01 | -1 |
| PG | 1962-01-02 | 1962-01-01 | 1985-01-01 | 8400 |
| JNJ | 1962-01-02 | 1962-01-01 | 1985-01-01 | 8400 |
| CAT | 1962-01-02 | 1962-01-01 | 1985-01-01 | 8400 |
| BA | 1962-01-02 | 1962-01-01 | 1985-01-01 | 8400 |
| MMM | 1962-01-02 | 1962-01-01 | 1962-01-01 | -1 |
| DIS | 1962-01-02 | 1962-01-01 | 1985-01-01 | 8400 |

**8 symboles sur 18** servent un mensuel plus COURT que leur quotidien de plus de 40 jours : AAPL, KO, XOM, PG, JNJ, CAT, BA, DIS.

### `1month` n'est pas « le quotidien en plus profond »

Sur **8 des 18 titres mesurés**, le mensuel de Yahoo commence PLUS TARD que
son propre quotidien, et pas d'un peu :

- `KO`, `XOM`, `PG`, `JNJ`, `CAT`, `BA`, `DIS` : quotidien depuis
  `1962-01-02`, mensuel depuis `1985-01-01` — **8 400 jours, soit 23 ans
  perdus** ;
- `AAPL` : quotidien depuis `1980-12-12`, mensuel depuis `1985-01-01` —
  1 481 jours, soit 4 ans perdus.

Dix titres sont indemnes, dont `GE`, `IBM` et `MMM` qui servent bien leur
mensuel depuis `1962-01-01`. La troncature est donc **par symbole et sans
règle apparente**, toujours sur la même date butoir `1985-01-01`.

L'hebdomadaire, lui, est fidèle partout : son premier seau tombe de 1 à 4
jours avant la première séance quotidienne, ce qui est l'écart attendu entre
un lundi de seau et la séance qui l'ouvre.

**Conséquence pour la case** : pour un titre tronqué, `1week` est le SEUL
intervalle qui couvre tout l'historique, et il est borné à 18 ans. Il
n'existe donc aucun chemin servable qui rende 64 ans de `KO` — ni en
quotidien (3 ans), ni en hebdomadaire (18 ans de borne, et 3 379 bougies à
`max` sur `GE` pèsent 649 392 octets), ni en mensuel (tronqué à 1985 sur ce
titre).

---

## 5. La bougie partielle — `partielle`

## bougie partielle — mesuré le 2026-10-04

### bord droit — le seau calendaire en cours

Dernière bougie `1mo` : `2026-10-01` — O=330.0 H=334.5400085449219 L=325.80999755859375 C=333.69000244140625 V=102830352
Les séances que ce seau contient réellement : **2** (2026-10-01 → 2026-10-02), somme des volumes = 69551800.

Rien, dans l'enregistrement servi, ne distingue cette bougie d'un mois plein.

### bord gauche — la même bougie servie deux fois

| fenêtre | date de la 1re bougie `1wk` | Open | Volume |
| --- | --- | --- | --- |
| début = lundi 31/08 (semaine PLEINE) | 2026-08-31 | 319.6000061035156 | 205019200 |
| début = mercredi 02/09 (semaine TRONQUÉE) | 2026-08-31 | 326.8699951171875 | 110609100 |

**Même date de bougie, deux contenus.** Yahoo tronque la première bougie à la borne demandée mais la DATE toujours du lundi du seau : `2026-08-31` sort avec Open=319.6000061035156 sur la fenêtre pleine et Open=326.8699951171875 sur la fenêtre tronquée.

### Verdict

**Oui, la dernière bougie est partielle, et rien ne la distingue.** Le seau
`2026-10-01` d'AAPL en `1mo` porte l'agrégat de 2 séances sur les 21 d'un mois
plein, avec la même forme d'enregistrement que les 501 autres.

Son **volume n'est même pas réconciliable** : Yahoo sert 102 830 352 pour un
total quotidien de 69 551 800, soit 33 278 552 de plus (+47,8 %). Même
signature en hebdomadaire : le seau `2026-09-28` sort à 224 117 752 contre
190 839 200 sommés depuis le quotidien (+17,4 %). Sur tous les seaux CLOS, en
revanche, le volume hebdomadaire de Yahoo est la somme EXACTE des volumes
quotidiens (§6).

**Et le bord GAUCHE est atteint aussi**, ce qui n'était pas attendu : une
fenêtre ouverte en milieu de semaine fait servir la première bougie tronquée
mais DATÉE du lundi de son seau. La même bougie `2026-08-31` sort avec
Open=319,6 et Volume=205 019 200 sur une fenêtre ouverte le lundi 31/08, et
Open=326,87 et Volume=110 609 100 sur une fenêtre ouverte le mercredi 02/09.
**Même date, deux contenus, aucun marqueur.** Et ce bord-là est touché par
toute profondeur relative dont le jour de départ n'est pas un lundi, c'est-à-
dire par 6 requêtes sur 7.

---

## 6. Volume, dividendes, splits, et la correction du défaut « sous-unité » — `agregation`

## conservation du volume, des dividendes et des splits

Les trois profondeurs ne couvrent pas exactement la même fenêtre (`20y` en quotidien ouvre un mercredi, en hebdomadaire le lundi du seau, en mensuel le 1er du mois) : les sommes de volumes diffèrent donc par les bords, pas par perte.

| symbole | intervalle | bougies | somme des volumes | somme des dividendes | produit des splits |
| --- | --- | --- | --- | --- | --- |
| AAPL | 1d | 5031 | 1611179569700 | 10.5696 | 28.0 |
| AAPL | 1wk | 1044 | 1611925487452 | 10.5696 | 28.0 |
| AAPL | 1mo | 240 | 1597537530652 | 10.5696 | 28.0 |
| RIO.L | 1d | 5054 | 26159880469 | 4701.9453 | 1.0 |
| RIO.L | 1wk | 1044 | 26164769457 | 4701.9453 | 1.0 |
| RIO.L | 1mo | 240 | 25877805454 | 4701.9453 | 1.0 |

## l'agrégation REPRODUIT les bougies brutes de la source

`aggregate_records` appliqué à la série QUOTIDIENNE brute, confronté aux bougies hebdomadaires et mensuelles brutes que Yahoo sert lui-même, sur les seaux communs aux deux séries. Si l'écart est nul, l'agrégation n'invente rien : elle refait ce que la source fait.

| symbole | intervalle | seaux communs | Open | High | Low | Close | Volume |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AAPL | 1wk | 522 | 0.000e+00 | 0.000e+00 | 0.000e+00 | 0.000e+00 | 1.485e-01 |
| AAPL | 1mo | 120 | 0.000e+00 | 0.000e+00 | 0.000e+00 | 0.000e+00 | 3.236e-01 |
| RIO.L | 1wk | 522 | 2.855e-02 | 1.034e-02 | 2.318e-02 | 0.000e+00 | 1.849e-01 |
| RIO.L | 1mo | 120 | 2.118e-02 | 0.000e+00 | 6.033e-03 | 0.000e+00 | 3.467e-01 |
| ISDW.L | 1wk | 522 | 2.683e-02 | 5.289e-03 | 1.524e-02 | 0.000e+00 | 7.138e-02 |
| ISDW.L | 1mo | 120 | 1.206e-02 | 0.000e+00 | 0.000e+00 | 0.000e+00 | 2.419e-01 |

### les seaux où les DEUX séries de Yahoo se contredisent

Chaque seau dont l'ouverture diffère de plus de 1 % entre l'agrégation du quotidien et la bougie que Yahoo sert lui-même, avec la date de la PREMIÈRE séance que le quotidien porte dans ce seau. Quand cette date n'est pas le premier jour du seau, la place était fermée ce jour-là — et l'ouverture hebdomadaire de Yahoo porte alors un prix qu'aucune séance de son propre quotidien ne porte.

| symbole | intervalle | seaux | discordants | exemple | 1er jour du seau | 1re séance tenue | ouverture agrégée | ouverture de Yahoo |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AAPL | 1wk | 522 | 0 | None | None | None | None | None |
| AAPL | 1mo | 120 | 0 | None | None | None | None | None |
| RIO.L | 1wk | 522 | 23 | 2026-05-25 | 2026-05-25 | 2026-05-26 | 7999.0 | 7777.0 |
| RIO.L | 1mo | 120 | 4 | 2019-01-01 | 2019-01-01 | 2019-01-02 | 3651.0 | 3730.0 |
| ISDW.L | 1wk | 522 | 6 | 2020-05-25 | 2020-05-25 | 2020-05-26 | 31.0 | 30.190000534057617 |
| ISDW.L | 1mo | 120 | 1 | 2019-01-01 | 2019-01-01 | 2019-01-02 | 29.09000015258789 | 29.44499969482422 |

## la correction « sous-unité » en hebdomadaire et en mensuel

`gt` = la série quotidienne CORRIGÉE par `rebuild_adjusted_records`, agrégée dans les seaux. C'est la référence : chaque bougie n'y porte que des prix réellement cotés, chacun multiplié par le facteur de SA séance. Les écarts sont relatifs, pris sur les seaux communs.

| symbole | devise | intervalle | candidat | rendement total | écart max Close | écart max Open |
| --- | --- | --- | --- | --- | --- | --- |
| RIO.L | GBp | 1wk | (a) auto_adjust de Yahoo | +165.59 % | 1.114e+00 | 1.114e+00 |
| RIO.L | GBp | 1wk | (b) brut x facteur de fin de seau | +461.35 % | 0.000e+00 | 7.683e-02 |
| RIO.L | GBp | 1wk | (c) reconstruction sur les bougies | +464.58 % | 6.197e-03 | 7.393e-02 |
| RIO.L | GBp | 1wk | (d) agregation du quotidien corrige | +461.35 % | 0.000e+00 | 0.000e+00 |
| RIO.L | GBp | 1mo | (a) auto_adjust de Yahoo | +137.74 % | 1.114e+00 | 1.114e+00 |
| RIO.L | GBp | 1mo | (b) brut x facteur de fin de seau | +402.49 % | 0.000e+00 | 7.683e-02 |
| RIO.L | GBp | 1mo | (c) reconstruction sur les bougies | +406.75 % | 1.044e-02 | 7.050e-02 |
| RIO.L | GBp | 1mo | (d) agregation du quotidien corrige | +429.13 % | 0.000e+00 | 0.000e+00 |
| AAPL | USD | 1wk | (a) auto_adjust de Yahoo | +1179.30 % | 4.775e-07 | 5.134e-03 |
| AAPL | USD | 1wk | (b) brut x facteur de fin de seau | +1179.30 % | 0.000e+00 | 5.134e-03 |
| AAPL | USD | 1wk | (c) reconstruction sur les bougies | +1180.29 % | 8.740e-04 | 4.256e-03 |
| AAPL | USD | 1wk | (d) agregation du quotidien corrige | +1179.30 % | 0.000e+00 | 0.000e+00 |
| AAPL | USD | 1mo | (a) auto_adjust de Yahoo | +1213.53 % | 4.216e-07 | 5.134e-03 |
| AAPL | USD | 1mo | (b) brut x facteur de fin de seau | +1213.53 % | 0.000e+00 | 5.134e-03 |
| AAPL | USD | 1mo | (c) reconstruction sur les bougies | +1216.68 % | 2.395e-03 | 3.614e-03 |
| AAPL | USD | 1mo | (d) agregation du quotidien corrige | +1185.15 % | 0.000e+00 | 0.000e+00 |

### 6.1 Ce que l'agrégation fait du volume, des dividendes et des splits

- **Volume : SOMMÉ, exactement.** Sur les seaux clos, l'agrégat du quotidien
  et la bougie de Yahoo coïncident au flottant près — 0 écart sur 522 seaux
  hebdomadaires et 120 mensuels sur AAPL. Le seul écart du panel est celui du
  seau EN COURS (§5).
- **Dividendes : SOMMÉS, rien n'est perdu.** Sur 20 ans d'AAPL, la somme des
  coupons vaut 10,5696 aux trois intervalles ; sur RIO.L, 4 701,9453 aux trois.
- **Splits : CONSERVÉS, et leur produit aussi.** 28,0 sur AAPL aux trois
  intervalles (les deux splits de 2014 et 2020).
- **Mais la DATE de l'événement est perdue en mensuel.** Le split du
  2020-08-31 est servi sur la bougie `2020-08-01`, et celui du 2014-06-09 sur
  `2014-06-01` : le seau porte l'événement, pas sa date. En hebdomadaire la
  date du seau est le lundi, donc la perte est d'au plus 4 jours.

### 6.2 La correction « sous-unité » : quatre candidats, un seul exact

Le module `app/services/total_return.py` ne corrigeait QUE `1d`, et sa
docstring le justifiait : « un facteur reconstruit sur des clôtures
hebdomadaires ne serait pas celui de la veille ». **La réserve est juste, la
conclusion ne l'était pas** — laisser `1wk`/`1mo` à la source revient à servir
le défaut ×100 intact.

Mesuré sur RIO.L, 10 ans, 522 seaux hebdomadaires et 120 mensuels :

| candidat | hebdo | mensuel | écart max sur Close | écart max sur Open |
| --- | --- | --- | --- | --- |
| (a) `auto_adjust` de la source | +165,59 % | +137,74 % | 1,114 | 1,114 |
| (b) bougie brute × facteur de fin de seau | +461,35 % | +402,49 % | 0 | **0,0768** |
| (c) reconstruction sur les bougies hebdo | +464,58 % | +406,75 % | 0,0062 | 0,0739 |
| (d) **agrégation du quotidien corrigé** | **+461,35 %** | **+429,13 %** | **0** | **0** |

- **(a) est le défaut, intact** : écart relatif de 1,114, soit un rendement
  total 2,8 fois trop petit.
- **(b)** est exact sur la clôture mais faux de **7,68 %** sur l'ouverture des
  bougies qui contiennent un détachement : l'ouverture a été cotée AVANT le
  détachement, pas après, et un facteur unique par bougie ne sait pas le voir.
- **(c)** est fausse de 0,62 % en hebdomadaire et 1,04 % en mensuel sur la
  clôture — c'est exactement la réserve de la docstring, mesurée.
- **(d)** est exacte par construction : chaque bougie n'y porte que des prix
  réellement cotés, chacun multiplié par le facteur de SA séance.

### 6.2 bis `yfinance` dit la MÊME chose dans sa propre source

C'est la corroboration la plus forte du lot, et elle n'est pas une mesure de
plus : c'est une lecture du code amont. `yfinance/scrapers/history.py`, dans
la branche que l'option `repair` ouvre pour `5d`/`1wk`/`1mo`/`3mo`, commente :

    # Yahoo's way of adjusting mutiday intervals is fundamentally broken.
    # Have to fetch 1d, adjust, then resample.

« Fetch 1d, adjust, then resample » est mot pour mot le candidat (d). Les
auteurs de la bibliothèque qualifient donc eux-mêmes l'ajustement multi-jours
de Yahoo de « fondamentalement cassé » — ce que le tableau ci-dessus mesure à
un écart relatif de 1,114 sur RIO.L.

Deux conséquences :

1. **La seule correction amont est derrière l'option `repair`, INTERDITE dans
   ce dépôt** (10 échecs sur 10 sous pandas 3,
   `docs/yfinance-1x-arbitrage.md`, et `tests/test_yfinance_pin.py` vérifie
   qu'elle n'est passée nulle part). Ce lot livre ce que cette option aurait
   livré, sans elle — et sans toucher à l'épingle `yfinance<0.3`.
2. **L'ancrage des seaux n'est pas une convention choisie ici.** Le
   `_resample` de `yfinance` emploie `W-MON` et `MS` avec `label='left'` et
   `closed='left'` : exactement `bucket_start`. Le lundi du seau et le premier
   du mois viennent de la source, pas d'un arbitrage local.

Et une nuance qui limite la portée de la citation : cette branche ne s'exécute
que si l'option est demandée. Sans elle, `yfinance` transmet `interval` à
Yahoo (`params = {"range": period}`) et sert les bougies multi-jours de Yahoo
telles quelles — c'est-à-dire le candidat (a), celui qui est faux sur une
ligne en sous-unité.

### 6.2 ter La borne de gauche de la fenêtre, relue dans la source

`partial_candles.first` compare le premier seau servi au premier jour que la
fenêtre couvre, donc il faut savoir où `yfinance` ouvre sa fenêtre. La
réponse est dans `utils._interval_to_timedelta` : elle rend un
`relativedelta`, donc des **mois et des années CIVILS**, pas 30 ou 365 jours.
Mesuré, les deux calculs coïncident sur douze profondeurs (`1d` à `40y`), sur
le 29 février 2028 et sur le 31 janvier 2026.

La première écriture de `relative_window_start` comptait `6mo` comme 180
jours : au 2026-10-04 elle rendait `2026-04-07` au lieu de `2026-04-04`, soit
**3 jours d'écart** — assez pour signaler tronquée une première bougie qui ne
l'est pas. Un test confronte désormais les deux arithmétiques plutôt que
d'épingler des dates écrites à la main.

Sur AAPL (USD), la source est juste sur la clôture (écart 4,2e-7) et (d) la
reproduit. La règle du dépôt ne bouge donc pas : **on ne corrige que ce qui
est mesuré fautif.**

### 6.3 L'agrégation n'invente rien — sauf là où Yahoo se contredit

Sur **AAPL, 0 seau discordant** : l'agrégat du quotidien brut EST la bougie
hebdomadaire et mensuelle brute de Yahoo, ouverture, plus haut, plus bas,
clôture et volume confondus, sur 522 et 120 seaux.

Sur Londres, en revanche, **les deux séries de Yahoo se contredisent** : 23
seaux hebdomadaires sur 522 et 4 mensuels sur 120 pour RIO.L, 6 et 1 pour
ISDW.L. Tous sont des seaux dont le PREMIER JOUR est férié à Londres. Exemple
nommé : `2026-05-25` (Spring bank holiday), ouverture agrégée 7 999,0 contre
7 777,0 servie par la bougie hebdomadaire de Yahoo — un prix qu'aucune séance
de son propre quotidien ne porte. Autre cas : `2019-01-01`, ouverture agrégée
3 651,0 contre 3 730,0.

La clôture, elle, coïncide toujours (écart nul partout). Ce document ne
tranche pas laquelle des deux ouvertures est la vraie : il constate que la
source n'est pas d'accord avec elle-même, et que l'agrégat est celui des deux
qui ne porte que des prix attribuables à une séance.

---

## 7. Le coût du second appel

La correction des lignes en sous-unité en `1wk`/`1mo` coûte un appel quotidien
supplémentaire. Mesuré sur RIO.L : `1wk` sur `17y` prend 0,12 s, le `1d` de la
même fenêtre 0,21 s ; `1mo` sur `max` prend 0,15 s, son `1d` 0,29 s. Le
surcoût est donc de 0,21 à 0,29 s, et il ne touche QUE les lignes en
sous-unité — c'est exactement le même surcoût que le chemin quotidien paie
déjà depuis le correctif #104.

---

## 8. Le compteur d'outils MCP

**75 outils**, mesuré depuis `list_tools()` :

    python -c "import asyncio; from app.mcp_server import build_server; print(len(asyncio.run(build_server().list_tools())))"

Ce lot n'en ajoute aucun (`docs/ohlcv-weekly-monthly.md` D1), et les quatre
compteurs épinglés — `test_mcp_socle.py`, `test_mcp_ticker_tools.py`,
`test_mcp_data_tools.py`, `test_portfolio_dca.py` — ainsi que les deux
sous-compteurs par module (36 outils ticker, 38 data) sont inchangés.

**Le grep rend 74, et c'est le PÉRIMÈTRE qui est faux, pas la commande.**
Mesuré : `grep -c "@server.tool"` sur `app/mcp_tools_ticker.py` et
`app/mcp_tools_data.py` rend 36 + 38 = 74 ; le 75e outil est `health`, déclaré
dans `app/mcp_server.py`, qui n'est pas un module `mcp_tools_*`. Sur les trois
modules, le grep retombe bien sur 75. Un grep juste reste un grep fragile : il
compte des décorateurs, pas des outils enregistrés, et ne verra ni un outil
enregistré autrement, ni un nom en doublon.

---

## 9. Ce que ce document NE mesure pas

- **L'intraday `1h` sur 730 jours** de la note « Socle technique ». C'est une
  case P2 distincte, et elle n'est pas touchée ici : `timeframe=1hour` reste
  FMP-seul.
- **Les autres sous-unités que GBp.** `ZAc` (NPN.JO) et `ILA` (LUMI.TA) sont
  dans `MINOR_UNIT_CURRENCIES` et empruntent le même chemin, mais aucune n'est
  dans le panel hebdomadaire mesuré : la preuve chiffrée porte sur GBp
  (RIO.L, BP.L, OCDO.L).
- **La vraie ouverture d'un seau ouvert un jour férié à Londres** (§6.3).
  Trancher exigerait une source tierce ; ce n'est pas le périmètre du lot.
- **Le comportement d'un seau contenant DEUX splits.** Aucun cas dans le
  panel ; l'agrégation en rend le produit, et c'est une convention, pas une
  mesure.
- **La cause exacte des 176 octets d'écart entre 19 et 20 ans sur ISDW.L**
  (§2.2). Les deux profondeurs rendent le même nombre de bougies ; l'écart
  n'est pas expliqué, il est seulement constaté — et il suffit à justifier la
  borne de 18 ans.


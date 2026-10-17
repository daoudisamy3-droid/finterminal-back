# Phase 0 — l'intraday HORAIRE de `/ticker/{symbol}/ohlcv`

Mesures prises le **2026-10-17 (samedi)**, places FERMÉES, sur
`wt-ohlcv-1hour` (branche `ohlcv-intraday-1h`, base `main@06e82bc`),
Python 3.13.15, yfinance **0.2.66**.

Sonde : `scripts/measure_ohlcv_hourly.py`. **Huit** sous-mesures nommées,
rejouables une par une :

```
python -m scripts.measure_ohlcv_hourly intervalles --out <f> [--json <f>]
python -m scripts.measure_ohlcv_hourly pas         --out <f> [--json <f>]
python -m scripts.measure_ohlcv_hourly octets      --out <f> [--json <f>]
python -m scripts.measure_ohlcv_hourly quatreh     --out <f> [--json <f>]
python -m scripts.measure_ohlcv_hourly bougie      --out <f> [--json <f>]
python -m scripts.measure_ohlcv_hourly seau4h      --out <f> [--json <f>]
python -m scripts.measure_ohlcv_hourly cache       --out <f> [--json <f>]
python -m scripts.measure_ohlcv_hourly bords       --out <f> [--json <f>]
```

**Aucun chiffre de ce document n'est écrit sans sa sous-mesure.** Chaque
section nomme celle qui le produit. Un passage complet coûte ~65 appels Yahoo
à froid, ~15 une fois les séries figées.

**Deux sous-mesures ont été AJOUTÉES le 2026-10-17, après le premier passage**,
et chacune referme un trou que le rapport d'origine nommait sans le combler :

- **`pas` (M7)** — le pas INTRA-SÉANCE, la **prémisse** qui rend la règle de
  M4 sûre, plus le **piège de méthode** du critère de vérité naïf et la
  **tautologie** qu'il révèle. Sans elle, les « 0 faux négatif » de M4.b
  n'étaient pas interprétables ;
- **`seau4h` (M8)** — la même règle éprouvée sur un seau de **4 h**, que la
  dernière section de ce rapport listait encore comme « non mesuré ».

Deux sections existantes ont été **corrigées ou complétées** au même moment :
**M6.c** (sa prose affirmait une levée que son propre tableau contredisait, et
le cas de la profondeur RELATIVE manquait) et **M6.e** (nouvelle : le témoin
quotidien d'`auto_adjust`, et la dernière barre horaire contre la clôture de
séance). **M3.a** porte en plus le message que Yahoo journalise sans le lever.

**Ce que ce document ne fait pas :** il ne tranche rien. Les arbitrages sont
rendus dans `docs/ohlcv-intraday-hourly.md`.

**Et ce qu'il ne peut pas faire aujourd'hui :** un samedi, aucune barre
horaire n'est en cours. Tout verdict sur la bougie EN COURS est donc pris sur
**horloge injectée** (M4), et la liste de ce qui reste à vérifier un jour de
bourse est en §M4.g — c'est le piège payé le 2026-10-14, « une garde ne se
vérifie pas le jour où elle ne peut pas mordre ».

---

## 0. CE QUI CONTREDIT LE BRIEF

**Neuf** affirmations sont fausses ou incomplètes — sept du cadrage d'origine,
et **deux de ce rapport lui-même** (n° 8 et 9, relevées le 2026-10-17 par les
sous-mesures ajoutées : un document de mesure se contredit comme un autre).
Chacune change
l'arbitrage. Elles sont en tête parce que le dépôt compte cela comme la partie
la plus utile d'un rapport.

| # | ce que le brief affirme | ce que la mesure dit | sous-mesure |
|---|---|---|---|
| 1 | « Y a-t-il un équivalent yfinance de `4hour` ? … **Si NON** » | **`4h` EST SERVI.** 10 barres sur 5 jours, 2 par séance, pas de 240 min. C'est `240m` qui est MUET (0 ligne, aucune levée) | `quatreh` M3.a |
| 2 | « en fait elle met `bucket: None` pour un intervalle inconnu » | `partial_candles` fait **trois** choses selon l'entrée, et la pire n'est pas celle-là : sur une ligne à clé `Date` elle **LÈVE** ; sur une vraie ligne intraday (clé `Datetime`) elle rend **silencieusement** un bloc portant le TEXTE de la règle CALENDAIRE | `bords` M6.c |
| 3 | implicite : une ligne OHLCV porte `Date` | **en intraday la colonne est `Datetime`**, sur les 9 intervalles servis. `_row_day`, `_row_offset` et `_offset_suffix` ne cherchent que `Date`/`date` : ils sont AVEUGLES à l'horaire | `intervalles` M1.a |
| 4 | « demande `period=max`, `2y`, `730d`… » (en supposant `max` ≥ le reste) | **`max` n'est PAS le maximum en horaire** : `max` et `2y` rendent 3 487 barres / 729 jours, `730d` en rend **5 082 / 1 064 jours**. Et `731d` rend 0 ligne avec « must be within the last 730 days » : la garde porte sur la REQUÊTE, pas sur ce que la source RETOURNE | `intervalles` M1.b |
| 5 | « une séance de Tokyo (coupée par la pause déjeuner — vérifie-le) » | **la série horaire NE MONTRE PAS la pause** : 0 trou > 60 min sur `6525.T`, barres de 60 en 60 min de 09:00 à 15:00 | `quatreh` M3.e |
| 6 | « Y a-t-il un défaut ×100 sur l'horaire, ou l'horaire ne porte-t-il simplement aucun dividende ? » | **ni l'un ni l'autre.** RIO.L porte **6 détachements** sur sa série horaire, et `auto_adjust=True` / `False` rendent la MÊME série : 6 538 barres, **0 clôture différente**, écart max 0,000000 %. `auto_adjust` est SANS EFFET en horaire | `bords` M6.a |
| 7 | « anticipe que même `60d` peut dépasser » | `60d` passe largement : à 61 jours (`2mo`), pire cas du panel **77 354 octets**, soit 38 % du plafond. La borne est bien plus loin : **5 mois** | `octets` M2.d |
| 8 | implicite dans M4.b : « 0 faux négatif » prouve que la règle est sûre | **non : sur une barre intra-séance l'accord est vrai PAR CONSTRUCTION** (le pas vaut le seau, la règle lit le seau). Le compte de M4.b est une TAUTOLOGIE sur **85,7 %** de ses barres en `1h` et **50,0 %** en `4h` ; ce qui rend la règle sûre est la PRÉMISSE, mesurée à part | `pas` M7.a, M7.d |
| 9 | « la vérité est l'horodatage de la barre SUIVANTE » (M4.b), sous-entendu utilisable tel quel | utilisable **seulement par séance**. À plat, ce critère rend **3 593 faux négatifs sur 19 260 couples**, retard maximum **8 220 min** — tous artefacts du critère. Une sonde qui l'appliquerait sans grouper condamnerait la règle retenue | `pas` M7.c |

**Et une affirmation CONFIRMÉE, vérifiée sur les ROUTES SERVIES** (pas en
local) le 2026-10-17 : `/ticker/MPWR/ohlcv?timeframe=1hour&period=1mo` et
`/ticker/AAPL/ohlcv?timeframe=4hour&period=1mo` rendent tous deux
`{"symbol":…,"family":"ohlcv","source":"none","data":[]}`. FMP est muet sur
les deux granularités intraday, aujourd'hui, en production.

**Un effet de bord que le brief ne prévoit pas du tout**, et c'est le plus
gros du lot : sur les places non américaines, la PREMIÈRE barre de chaque
séance porte un **volume de 0** — 93,2 % des séances sur AIXA.DE, 91,2 % sur
BHP.AX, 82,0 % sur 6525.T, 62,5 % sur RIO.L, **0 %** sur MPWR et AAPL
(`bords` M6.d).

---

## M1 — ce que yfinance sert réellement en horaire (`intervalles`)

### M1.a Les intervalles qui existent sur la pile servie

MPWR, `period=5d`, un appel par intervalle.

| intervalle | lignes | colonne d'horodatage | première | dernière |
|---|---:|---|---|---|
| `1h` | 35 | `Datetime` | 2026-10-12T09:30:00-04:00 | 2026-10-16T15:30:00-04:00 |
| `60m` | 35 | `Datetime` | idem `1h` | idem `1h` |
| `90m` | 25 | `Datetime` | 2026-10-12T09:30:00-04:00 | 2026-10-16T15:30:00-04:00 |
| `4h` | 10 | `Datetime` | 2026-10-12T09:30:00-04:00 | 2026-10-16T13:30:00-04:00 |
| `240m` | **0** | — | — | — |
| `30m` | 65 | `Datetime` | 2026-10-12T09:30:00-04:00 | 2026-10-16T15:30:00-04:00 |
| `15m` | 130 | `Datetime` | 2026-10-12T09:30:00-04:00 | 2026-10-16T15:45:00-04:00 |
| `5m` | 390 | `Datetime` | 2026-10-12T09:30:00-04:00 | 2026-10-16T15:55:00-04:00 |
| `2m` | 975 | `Datetime` | 2026-10-12T09:30:00-04:00 | 2026-10-16T15:58:00-04:00 |
| `1m` | 1 945 | `Datetime` | 2026-10-12T09:30:00-04:00 | 2026-10-16T15:59:00-04:00 |

**9 intervalles sur 10 rendent des lignes ; le seul muet est `240m`.** Aucun
ne lève. `1h` et `60m` sont des ALIAS : mêmes 35 lignes, mêmes bornes.

**Jeu de colonnes servi, identique sur les 9 :** `['Close', 'Datetime',
'Dividends', 'High', 'Low', 'Open', 'Stock Splits', 'Volume']`. Le quotidien
sert `Date` ; l'intraday sert `Datetime`. C'est la contradiction n° 3, et elle
est structurelle : tout le module `ohlcv_intervals` lit `Date`/`date`.

### M1.b La profondeur RÉELLE de `1h`

MPWR, un appel par profondeur.

| `period` | lignes | première | dernière | jours couverts |
|---|---:|---|---|---:|
| `max` | 3 487 | 2024-10-17T09:30-04:00 | 2026-10-16T15:30-04:00 | 729 |
| `2y` | 3 487 | 2024-10-17T09:30-04:00 | 2026-10-16T15:30-04:00 | 729 |
| **`730d`** | **5 082** | **2023-11-17T09:30-05:00** | 2026-10-16T15:30-04:00 | **1 064** |
| `731d` | 0 | — | — | — |
| `1065d` | 0 | — | — | — |
| `1100d` | 0 | — | — | — |
| `1y` | 1 749 | 2025-10-17T09:30-04:00 | 2026-10-16T15:30-04:00 | 364 |
| `60d` | 420 | 2026-07-24T09:30-04:00 | 2026-10-16T15:30-04:00 | 84 |

Deux faits, aucun des deux dans la doc :

1. **`max` est PLUS COURT que `730d`** — 3 487 barres contre 5 082. Demander
   « tout » rend donc 2 ans, et demander « 730 jours » rend 2 ans et 11 mois.
2. le refus de `731d` porte le message exact
   `"1h data not available for startTime=1729086418 and endTime=1792244818.
   The requested range must be within the last 730 days."` — la garde de Yahoo
   s'applique à la **borne demandée**, et sur une requête acceptée il renvoie
   davantage que la fenêtre. La limite « 730 jours » est donc une limite de
   REQUÊTE, pas de contenu.

### M1.c La profondeur d'un intervalle SOUS l'heure

| `period` | `30m` lignes | première | dernière |
|---|---:|---|---|
| `60d` | 780 | 2026-07-24T09:30-04:00 | 2026-10-16T15:30-04:00 |
| `61d` | **0** | — | — |

Le refus à 61 jours porte `"15m data not available … must be within the last
60 days"` — **le message nomme `15m` alors que la requête portait sur `30m`** :
Yahoo traite les intervalles sous l'heure comme une seule classe à 60 jours.
La limite dépend donc bien de l'intervalle : **730 j (requête) pour `1h`,
60 j pour tout ce qui est plus fin**.

### M1.d Le panel : six lignes, cinq places

| symbole | `period` qui a répondu | lignes | première | dernière | décalage | devise |
|---|---|---:|---|---|---|---|
| MPWR | `730d` | 5 082 | 2023-11-17T09:30 | 2026-10-16T15:30 | `-05:00` | USD |
| AAPL | `730d` | 5 082 | 2023-11-17T09:30 | 2026-10-16T15:30 | `-05:00` | USD |
| 6525.T | **`2y`** | 3 372 | 2024-10-17T09:00 | 2026-10-16T15:00 | `+09:00` | JPY |
| RIO.L | `730d` | 6 538 | 2023-11-28T08:00 | 2026-10-16T16:00 | `+00:00` | GBp |
| AIXA.DE | `730d` | 6 556 | 2023-11-30T09:00 | 2026-10-16T17:00 | `+01:00` | EUR |
| BHP.AX | `730d` | 5 085 | 2023-11-30T10:00 | 2026-10-16T16:00 | `+11:00` | AUD |

**`730d` est REFUSÉ sur `6525.T`** (`startTime=1698192000`, soit 2023-10-25 —
hors de la fenêtre de 730 jours) : la sonde descend la chaîne `729d`, `2y`,
`60d` et DIT laquelle a répondu. Une sonde qui s'arrêterait au premier refus
conclurait « Tokyo ne sert pas d'horaire », ce qui est faux.

**Le décalage est porté par la ligne**, recopié de la source, exactement comme
en quotidien (`_offset_suffix`). C'est ce qui rend la règle de M4 possible sans
table d'heures de clôture.

### M1.e Le pas, et la géométrie de la dernière barre

| symbole | pas intra-journée | barres/séance médian | 1re barre | dernière barre |
|---|---|---:|---|---|
| MPWR | 60 min ×4 352 | 7 | 09:30 | 15:30 |
| AAPL | 60 min ×4 352 | 7 | 09:30 | 15:30 |
| 6525.T | 60 min ×2 888 | 7 | 09:00 | 15:00 |
| RIO.L | 60 min ×5 808 | 9 | 08:00 | 16:00 |
| AIXA.DE | 60 min ×5 826 | 9 | 09:00 | 17:00 |
| BHP.AX | 60 min ×4 356 | 7 | 10:00 | 16:00 |

**Le pas est 60 minutes, sans aucune exception sur les 27 582 intervalles
intra-journée mesurés** (4 352 + 4 352 + 2 888 + 5 808 + 5 826 + 4 356). Pas
de barre de 30 min, pas de trou — y compris au-dessus de la pause déjeuner de
Tokyo (contradiction n° 5, recomptée sur toute la profondeur en M3.e).

**La dernière barre d'une séance est TRONQUÉE, et sa troncature n'est pas
dite.** New York ouvre à 09:30 et la dernière barre est datée 15:30 : elle ne
couvre que 30 minutes si la cloche est à 16:00. Rien dans la ligne servie ne
l'indique — c'est la même classe de défaut que la bougie hebdomadaire tronquée
que `partial_candles.first` nomme.

Deux barres de séance remarquables, lues sur la séance du 2026-10-16 :

- **BHP.AX, barre 16:00** : `O=H=L=C=60.03`, `V=3 619 847`. Une barre
  dégénérée portant 60 % du volume de la séance — l'enchère de clôture servie
  comme une barre horaire ;
- **6525.T, barre 09:00** et **BHP.AX, barre 10:00** : `V=0` avec une
  amplitude `H−L` réelle (7 623 → 7 929 sur 6525.T). Cf. M6.d.

---

## M2 — les octets (`octets`)

Plafond lu dans le code : `app/mcp_server.py:PAYLOAD_LIMIT_BYTES = 204800`.
Le plafond se mesure sur `len(response.content)` dans `relay_get`, donc sur
les octets du corps `JSONResponse` de FastAPI
(`ensure_ascii=False`, `separators=(",", ":")`, UTF-8).

### M2.a Contrôle de l'encodeur — il n'est PAS supposé

| symbole | `period` | HTTP | octets SERVIS par la route | octets de l'encodeur local | identiques |
|---|---|---:|---:|---:|---|
| MPWR | `1y` | 200 | 48 135 | 48 135 | **OUI** |
| AIXA.DE | `6mo` | 200 | 24 962 | 24 962 | **OUI** |

**Encodeur VALIDÉ.** Sans ce contrôle, tout M2 reposerait sur l'hypothèse que
`JSONResponse` est bien ce que FastAPI emploie pour cette route — et la sonde
de #151 a déjà payé 7,2 % pour avoir encodé à la main.

### M2.b Le tableau d'octets de `1hour`

Payload mesuré : le dict que la route rendrait par une jambe yfinance, dans la
forme EXACTE de sa branche `1week`/`1month`
(`{source, data, symbol, family}` + bloc).

| symbole | `period` | bougies | fenêtre servie | octets SANS bloc | verdict | octets AVEC bloc | coût du bloc |
|---|---|---:|---|---:|---|---:|---:|
| MPWR | 5d | 35 | 10-12T09:30 → 10-16T15:30 | 6 681 | passe | 7 291 | +610 |
| MPWR | 1mo | 154 | 09-17T09:30 → 10-16T15:30 | 29 181 | passe | 29 791 | +610 |
| MPWR | 730d | 5 082 | 2023-11-17 → 2026-10-16 | **950 671** | REFUSÉ | 951 281 | +610 |
| AAPL | 5d | 35 | — | 6 783 | passe | 7 393 | +610 |
| AAPL | 1mo | 154 | — | 29 643 | passe | 30 253 | +610 |
| AAPL | 730d | 5 082 | — | **980 476** | REFUSÉ | 981 086 | +610 |
| 6525.T | 5d | 35 | — | 5 236 | passe | 5 846 | +610 |
| 6525.T | 1mo | 126 | — | 18 763 | passe | 19 373 | +610 |
| 6525.T | 730d→2y | 3 372 | — | **497 637** | REFUSÉ | 498 247 | +610 |
| RIO.L | 5d | 45 | — | 6 808 | passe | 7 418 | +610 |
| RIO.L | 1mo | 198 | — | 29 552 | passe | 30 162 | +610 |
| RIO.L | 730d | 6 538 | — | **979 627** | REFUSÉ | 980 237 | +610 |
| AIXA.DE | 5d | 45 | — | 8 639 | passe | 9 249 | +610 |
| AIXA.DE | 1mo | 198 | — | 37 637 | passe | 38 247 | +610 |
| AIXA.DE | 730d | 6 556 | — | **1 248 290** | REFUSÉ | 1 248 900 | +610 |
| BHP.AX | 5d | 35 | — | 6 727 | passe | 7 337 | +610 |
| BHP.AX | 1mo | 156 | — | 29 803 | passe | 30 413 | +610 |
| BHP.AX | 730d | 5 085 | — | **969 542** | REFUSÉ | 970 152 | +610 |

**Pire cas du panel à profondeur maximale : 1 248 290 octets (AIXA.DE),
soit 6,10× le plafond.**

**Coût du bloc `partial_candles` : 610 octets, CONSTANT sur les 18 lignes**
(une seule valeur distincte). À comparer aux **659 octets** du bloc quotidien
livré par #166. L'écart tient au texte de la règle, plus court ici.

**Octets par bougie : 149,6 (6525.T) à 193,8 (AAPL)** — les lignes ne pèsent
pas toutes pareil, et c'est pourquoi la borne de M2.d n'est pas déduite d'une
moyenne.

### M2.c / M2.d La BORNE, mesurée par découpe

La borne entre `1mo` (qui passe) et `730d` (refusé six fois) est mesurée en
DÉCOUPANT la série déjà servie. **Et la découpe est elle-même contrôlée
avant d'en tirer quoi que ce soit** :

| symbole | bougies `1mo` servies | bougies par découpe à 30 j | octets servis | octets découpés |
|---|---:|---:|---:|---:|
| MPWR | 154 | 154 | 29 181 | 29 181 |
| AAPL | 154 | 154 | 29 643 | 29 643 |
| 6525.T | 126 | 126 | 18 763 | 18 763 |
| RIO.L | 198 | 198 | 29 552 | 29 552 |
| AIXA.DE | 198 | 198 | 37 637 | 37 637 |
| BHP.AX | 156 | 156 | 29 803 | **29 808** |

**6/6 lignes rendent le MÊME nombre de bougies, 5/6 les mêmes OCTETS.** Le
résidu de **+5 octets sur BHP.AX** n'est pas un bruit flottant : c'est le
`Volume` de la barre `2026-09-16T15:00+10:00`, qui vaut **0** quand cette
barre est la PREMIÈRE de la fenêtre et **477 782** quand elle est servie au
milieu d'une fenêtre plus large (cf. M6.d). Les bornes ci-dessous sont donc
des mesures à 5 octets près.

Octets **avec** le bloc, par symbole et profondeur :

| symbole | 1mo | 2mo | 3mo | 4mo | 5mo | 6mo | 9mo | 1y |
|---|---|---|---|---|---|---|---|---|
| MPWR | 29 984 | 58 830 | 85 497 | 113 201 | 140 530 | 167 007 | **249 017** | **329 887** |
| AAPL | 30 434 | 59 792 | 86 798 | 114 918 | 142 877 | 169 977 | **253 462** | **336 209** |
| 6525.T | 19 521 | 43 124 | 60 859 | 85 027 | 107 603 | 123 232 | 187 196 | **248 527** |
| RIO.L | 30 309 | 59 611 | 86 521 | 117 368 | 145 305 | 170 574 | **255 235** | **338 175** |
| AIXA.DE | 38 440 | 77 354 | 111 678 | 150 962 | 188 099 | **220 243** | **327 915** | **431 848** |
| BHP.AX | 30 418 | 60 371 | 87 462 | 118 144 | 145 793 | 172 673 | **255 303** | **338 637** |

(en gras : au-dessus du plafond de 204 800)

**La borne horaire est 5 MOIS sur l'ensemble du panel** — pire cas 188 099
octets (AIXA.DE), soit 91,8 % du plafond. **`6mo` est la première profondeur
qui échoue** (220 243 octets, AIXA.DE encore).

Par symbole, la borne est plus large : 6 mois sur MPWR, AAPL, RIO.L et
BHP.AX, **9 mois sur 6525.T** (187 196 octets). AIXA.DE est la ligne qui fixe
la borne commune, exactement comme ISDW.L fixait la borne hebdomadaire de
#151.

À mettre en regard des bornes déjà servies : `1day` 3 ans (pire cas
157 426 o), `1week` 18 ans (196 937 o), `1month` toute la profondeur
(151 708 o). **L'horaire est la granularité la plus courte du catalogue**, et
de loin.

---

## M3 — l'équivalent de `4hour` (`quatreh`)

### M3.a `4h` existe, `240m` non

| intervalle | lignes | horodatages servis (5 j, MPWR) |
|---|---:|---|
| `4h` | **10** | 09:30, 13:30, 09:30, 13:30, 09:30, 13:30 |
| `240m` | 0 | — |

**Complété le 2026-10-17 : le muet PARLE, mais pas par où on l'écoute.** Yahoo
répond bien un message sur `240m` ; **yfinance le JOURNALISE au lieu de le
lever**, donc il ne remonte ni dans le payload ni dans la colonne « levée ». Une
sonde qui ne regarde que les exceptions le manque — c'est ce qui s'est passé au
premier passage. Capturé sur le logger `yfinance` (niveau WARNING) :

```
$MPWR: possibly delisted; no price data found  (period=5d)
(Yahoo error = "Invalid input - interval=240m is not supported.
 Valid intervals: [1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 4h, 1d, 5d, 1wk, 1mo, 3mo]")
```

**`4h` figure dans la liste des intervalles valides, `240m` et `3h` n'y figurent
pas** (les deux ont été demandés, même message). Le vocabulaire est celui de la
source, pas une convention de notre côté.

### M3.b Ce que `4h` sert : 2 barres par séance, ancrées sur l'OUVERTURE

| séance | barres | horodatages | écart |
|---|---:|---|---|
| 2026-10-12 | 2 | 09:30, 13:30 | 240 min |
| 2026-10-13 | 2 | 09:30, 13:30 | 240 min |
| 2026-10-14 | 2 | 09:30, 13:30 | 240 min |
| 2026-10-15 | 2 | 09:30, 13:30 | 240 min |
| 2026-10-16 | 2 | 09:30, 13:30 | 240 min |

Une séance de 6 h 30 rend donc **une barre pleine de 4 h et une barre tronquée
de 2 h 30**. L'ancrage est l'ouverture de la séance, et la troncature n'est
pas dite dans la ligne.

### M3.c Le `4h` servi est EXACTEMENT l'agrégation de son propre `1h`

10 seaux, 4 champs OHLC chacun, plus le volume.

**0 écart OHLC sur 40 champs comparés. 0 écart de volume sur 10 seaux.**

Exemples : seau `2026-10-14T09:30-04:00`, 4 barres horaires,
`O=1295.0000 H=1300.7600 L=1245.3000 C=1250.0200 V=313018` servis comme
agrégés ; seau `2026-10-14T13:30-04:00`, 3 barres,
`O=1249.9800 H=1260.0999 L=1234.3600 C=1242.5601 V=417766` idem.

**Conséquence directe pour l'arbitrage (iii) : il n'y a RIEN à agréger.**
Le `4hour` de la route peut être servi en passant `4h` à
`YFinanceService.get_history`, sans toucher `aggregate_records`, sans seau
intra-journée et sans ancrage à décider. La source a déjà tranché l'ancrage,
et son choix (l'ouverture de séance) est celui qu'aurait fait l'agrégation.

### M3.d Ce qu'il AURAIT fallu pour agréger, si `4h` n'existait pas

Mesuré sur le code, pour que l'arbitrage ait les deux branches :

- `BUCKET_RULES = {'1wk': …, '1mo': …}` — `4h` n'y est pas ;
- `aggregate_records(…, "4h")` lève
  **`ValueError: intervalle sans seau : 4h`** ;
- `bucket_start`/`bucket_end` rendent des `date` : elles ne peuvent PAS
  exprimer un seau intra-journée. Il faudrait un couple d'INSTANTS ;
- le regroupement de `aggregate_records` se fait par `_row_day`, donc par
  DATE : tous les seaux d'un même jour y seraient fondus en un seul ;
- `_row_day` et `_row_offset` ne lisent que `Date`/`date`, jamais `Datetime` :
  sur une ligne intraday ils rendent `None` (M1.a).

Soit quatre modifications de `ohlcv_intervals` pour obtenir ce que `4h` donne
déjà gratuitement.

### M3.e L'ancrage, chiffré sur deux places

Séance du 2026-10-16, barres horaires réellement servies.

**MPWR** (décalage `-04:00`, 7 barres, 09:30 → 15:30) :

| ancrage | répartition | seaux |
|---|---|---:|
| ouverture de la séance | `+0h` → 4, `+4h` → 3 | 2 |
| grille LOCALE 00/04/08/12/16/20 | `08:00` → 3, `12:00` → 4 | 2 |
| grille UTC 00/04/08/12/16/20 | `12:00Z` → 3, `16:00Z` → 4 | 2 |

**6525.T** (décalage `+09:00`, 7 barres, 09:00 → 15:00) :

| ancrage | répartition | seaux |
|---|---|---:|
| ouverture de la séance | `+0h` → 4, `+4h` → 3 | 2 |
| grille LOCALE | `08:00` → 3, `12:00` → 4 | 2 |
| grille UTC | `00:00Z` → 4, `04:00Z` → 3 | 2 |

Les trois ancrages rendent 2 seaux et une répartition 4/3 ou 3/4 — mais **pas
les MÊMES seaux** : sur une grille locale, la première barre de New York
(09:30) tombe dans le seau `08:00`, qui contient aussi 2 barres de la veille
si la fenêtre les porte. Les trois sont défendables et aucune n'est
canonique ; la source a choisi l'ouverture de séance.

**Trous intra-séance > 60 min : 0 sur 4 352 intervalles (MPWR) et 0 sur 2 888
(6525.T), sur TOUTE la profondeur servie** — pas seulement sur la dernière
séance. La pause déjeuner de Tokyo n'apparaît donc nulle part : un seau de 4 h
ancré sur l'ouverture y contient 4 barres dont une couvre une période sans
cotation.

Ce compte-là est aussi ce qui **autorise la définition de vérité de M4.b**
(« la fin d'un seau est l'horodatage de la barre suivante ») : s'il existait
des trous, la barre suivante ne marquerait pas la fin du seau courant et le
compte de faux négatifs serait faux.

À noter, deux anomalies de BORD trouvées au passage et sans trou interne :
la séance Tokyo du **2026-01-13** porte 6 barres commençant à **10:00** au
lieu de 09:00 (la seule du panel), et celle du **2025-11-12** s'arrête à
**12:00**. Les deux sont des séances dont le bord bouge, pas des séries
trouées.

### M3.f L'écart contre un 4 h COTÉ : NON MESURABLE aujourd'hui

Le seul 4 h **coté** du dépôt est FMP (`get_historical_chart`, qui refuse tout
intervalle hors `1hour`/`4hour`). Vérifié sur les routes servies le
2026-10-17 : `source: "none"`, `data: []` sur MPWR `1hour` et AAPL `4hour`.

**L'écart est donc NON MESURABLE aujourd'hui, et aucun chiffre de substitution
n'est servi ici.** C'est un résultat, pas un échec. Ce qui EST mesurable est en
M3.c, et porte sur l'agrégation, pas sur le fournisseur.

---

## M4 — la bougie horaire EN COURS (`bougie`)

### M4.a L'horodatage marque le DÉBUT du seau

Trois recoupements, tous internes à la série servie, aucun ne supposant une
heure de clôture.

**1. La géométrie des séances** (toute la profondeur servie) :

| place | symbole | séances | 1re barre | dernière barre | barres/séance |
|---|---|---:|---|---|---|
| New York | MPWR | 730 | **09:30 ×730** | 15:30 ×723, 11:30 ×7 | 7 ×723, 3 ×7 |
| Tokyo | 6525.T | 484 | 09:00 ×483, 10:00 ×1 | 15:00 ×471, 14:00 ×12, 12:00 ×1 | 7 ×470, 6 ×13, 4 ×1 |
| Sydney | BHP.AX | 729 | **10:00 ×729** | 16:00 ×718, 15:00 ×6, 14:00 ×3, 13:00 ×2 | 7 ×718, 6 ×6, 5 ×3, 4 ×2 |

La première barre porte l'heure d'OUVERTURE de la place sur **730/730**
séances à New York et **729/729** à Sydney.

**2. Le recoupement contre le quotidien de la MÊME source**, écart relatif
absolu en pourcentage, sans seuil de tolérance arbitraire :

| place | symbole | `1d` | séances | `Open` méd. / p95 / max | `Close` méd. / p95 / max |
|---|---|---|---:|---|---|
| New York | MPWR | ajusté (le `1day` servi) | 501 | 0,7318 % / 1,5456 % / 2,505 % | 0,7028 % / 1,5456 % / 1,680 % |
| New York | MPWR | **BRUT** | 501 | **0,0000 %** / 0,5385 % / 1,431 % | 0,0345 % / 0,1488 % / 0,897 % |
| Tokyo | 6525.T | ajusté | 484 | 1,1322 % / 3,1372 % / 6,466 % | 0,9373 % / 2,1027 % / 7,177 % |
| Tokyo | 6525.T | **BRUT** | 484 | 0,3200 % / 2,3342 % / 4,551 % | 0,2303 % / 0,8179 % / 5,249 % |
| Sydney | BHP.AX | ajusté | 508 | **4,2215 %** / 8,6091 % / 8,931 % | **4,1229 %** / 8,6091 % / 8,879 % |
| Sydney | BHP.AX | **BRUT** | 508 | 0,0516 % / 0,3040 % / 0,836 % | **0,0000 %** / **0,0000 %** / 0,327 % |

**Ce tableau tranche DEUX choses.**

- **L'horodatage est bien le DÉBUT du seau.** Contre le quotidien BRUT,
  l'`Open` du jour est celui de la PREMIÈRE barre horaire (médiane d'écart
  NULLE sur MPWR) et le `Close` du jour celui de la DERNIÈRE (médiane et p95
  NULS sur BHP.AX). Si l'horodatage marquait la fin du seau, la première barre
  serait datée `ouverture + 1 h` et son `Open` serait celui de 10:30.
- **L'horaire n'est PAS ajusté des dividendes, et le `1day` SERVI l'est.**
  Contre le quotidien AJUSTÉ — celui que `/ohlcv` sert aujourd'hui — l'écart
  médian passe à l'ordre du pourcent, **jusqu'à 4,22 % en médiane sur
  BHP.AX** et 8,93 % au pire. Ce ne sont pas deux granularités d'une même
  grandeur : l'une est un rendement total reconstruit, l'autre un prix.

**3. Le volume** ne recoupe presque jamais (0/501 sur MPWR, 0/484 sur 6525.T,
1/508 sur BHP.AX), pour la raison mesurée en M6.d.

### M4.b La règle candidate, sur instants injectés et trois places

Règle : **`en cours ⟺ maintenant < début_du_seau + 1 h`**, le début et son
DÉCALAGE étant lus sur la ligne servie.

**La vérité est MESURÉE, pas supposée** : la fin réelle d'un seau est
l'horodatage de la barre SUIVANTE — un fait de la série servie. Pour la
DERNIÈRE barre d'une séance elle n'est pas connue sans table d'heures de
clôture, donc cette borne est FAITE VARIER et les deux colonnes sont rendues.

| place | séance | barres | instants | couples | FN (dern. 60 min) | excès (60 min) | FN (dern. 90 min) | excès (90 min) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| New York | 2026-10-16 | 7 | 145 | 595 | **0** | **0** | 6 | 0 |
| Tokyo | 2026-10-16 | 7 | 145 | 595 | **0** | **0** | 6 | 0 |
| Sydney | 2026-10-16 | 7 | 145 | 595 | **0** | **0** | 6 | 0 |

**435 instants injectés** (3 places, pas de 5 min, de 2 h avant la première
barre à 4 h après la dernière), **1 785 couples (barre, instant)**.

**LE RENVERSEMENT EST MESURÉ, et il va dans le sens du brief.** Le 2026-10-14,
la règle calendaire appliquée à un seau d'UN JOUR déclarait la barre complète
à chaque instant de la séance — 0 instant sur 48 où elle la nommait. Appliquée
à un seau d'UNE HEURE, la même famille de règle ne se trompe plus, et la
raison est structurelle : **la fin du seau tombe DANS la journée, et la série
la porte explicitement** (c'est l'horodatage de la barre suivante).

**Et l'EXCÈS change d'échelle.** La règle quotidienne signale la barre en cours
de la cloche à minuit local, soit 8 à 9 h par séance. La règle horaire ne la
signale au plus que jusqu'à `début + 1 h` : **0 excès sur les barres pleines**,
et au plus 60 min sur la dernière barre d'une séance.

### M4.c Le SEUL cas de faux négatif, et il est réel : la séance écourtée

La règle n'a pas de faux négatif tant que le seau dure 60 min, parce qu'elle
lit exactement cette durée. Elle en a dès que la DERNIÈRE barre d'une séance
dure PLUS d'une heure.

| place | séances | modal | écourtées | dernière barre des écourtées |
|---|---:|---:|---:|---|
| New York | 730 | 7 | **7** | 11:30 |
| Tokyo | 484 | 7 | **14** | 12:00, 14:00, 15:00 |
| Sydney | 729 | 7 | **11** | 13:00, 14:00, 15:00 |

Dates, New York : 2023-11-24, 2024-07-03, 2024-11-29, 2024-12-24, 2025-07-03,
2025-11-28, 2025-12-24. Sydney : 2024-12-24, 2024-12-31, 2025-01-17,
2025-02-14, 2025-02-21, 2025-05-16, 2025-08-29, 2025-10-03, 2025-12-24,
2025-12-31, 2026-04-20.

**Ce compte borne un RISQUE, il ne constate pas un défaut**, et il faut le
dire : une séance à 3 barres au lieu de 7 peut être une demi-séance dont la
dernière barre dure 1 h 30, ou une séance dont la dernière barre dure 60 min
comme les autres. Les distinguer demanderait l'heure de clôture du jour.

**Et le compte de Tokyo dit POURQUOI une table d'heures de clôture est un
piège** : 12 de ses 14 séances non modales sont CONSÉCUTIVES, du 2024-11-05 au
2024-11-20, et leur dernière barre est à **14:00** quand toutes
les autres sont à **15:00**. **La séance de la place a changé de LONGUEUR au
milieu de la fenêtre servie.** Une table figée aurait été fausse sur une partie
de la profondeur qu'elle sert, sans que rien ne le signale — c'est exactement
l'argument de `_MARKET_CLOSE_LOCAL`, qui n'en tabule que deux et refuse
d'approximer les autres. Une séance de novembre 2025 s'arrête même à 12:00.

Ce que coûte le risque, chiffré : si la cloche d'une séance écourtée tombe
90 min après le début de la dernière barre, la règle déclare cette barre
complète **30 minutes trop tôt** — soit les 6 faux négatifs par place de la
colonne « FN (dern. 90 min) » de M4.b, à 5 minutes d'intervalle.

### M4.d Les MUTATIONS, mesurées SUR CE PANEL

Panel : 435 instants, pas de 5 min, 3 places. Dernière barre comptée à 60 min.

| règle | FN New York | FN Tokyo | FN Sydney | FN total | excès NY | excès Tokyo | excès Sydney | excès total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **RETENUE** `maintenant < début + 1 h` | 0 | 0 | 0 | **0** | 0 | 0 | 0 | **0** |
| mutation `<=` au lieu de `<` | 0 | 0 | 0 | **0** | 7 | 7 | 7 | **21** |
| mutation date UTC au lieu de l'instant | 0 | 0 | 0 | **0** | 511 | 511 | 402 | **1 424** |
| mutation décalage de la ligne IGNORÉ | **84** | 0 | 0 | **84** | 0 | 510 | 511 | **1 021** |
| mutation `now.hour` naïf | **84** | 0 | **12** | **96** | 0 | 510 | 511 | **1 021** |

**2 mutations sur 4 rendent ZÉRO faux négatif sur ce panel** : `<=` au lieu de
`<`, et « date UTC au lieu de l'instant ».

**Mais AUCUNE n'est invisible sur les DEUX compteurs** : chacune déplace soit
les faux négatifs, soit les excès (21 et 1 424 contre 0 pour la règle
retenue). **Corollaire pour le test à écrire : il doit épingler LES DEUX
chiffres.** Un test qui n'épingle que les faux négatifs, comme celui du
2026-10-14, laisse passer 2 mutations sur 4.

C'est la leçon du 14/10 retournée dans l'autre sens : là-bas un panel trop
étroit cachait une mutation ; ici c'est un COMPTEUR trop étroit qui la
cacherait.

### M4.e La mutation la plus dangereuse, place par place

| mutation | New York | Tokyo | Sydney | invisible sans Sydney ? |
|---|---|---|---|---|
| `<=` au lieu de `<` | FN 0 / excès 7 | FN 0 / excès 7 | FN 0 / excès 7 | non |
| date UTC au lieu de l'instant | FN 0 / excès 511 | FN 0 / excès 511 | FN 0 / excès 402 | non |
| décalage de la ligne IGNORÉ | **FN 84** / excès 0 | FN 0 / excès 510 | FN 0 / excès 511 | non |
| `now.hour` naïf | **FN 84** / excès 0 | FN 0 / excès 510 | **FN 12** / excès 511 | non |

**Aucune des quatre n'est invisible sans Sydney** — ce qui est un résultat
différent de celui du 2026-10-14, où la mutation « date UTC » n'était vue que
par Sydney. La raison est mesurable : la règle horaire compare des INSTANTS et
non des DATES, donc une mutation qui passe en date UTC déplace 1 424 excès
sur les trois places à la fois, pas seulement sur celle dont la séance
traverse minuit UTC.

**Sydney reste néanmoins nécessaire** : elle est la seule place à faire
rougir `now.hour` naïf en faux négatif (12) en plus de New York, et c'est elle
qui a montré que la date locale et la date UTC d'une même barre diffèrent
(barre `10:00+11:00` = `23:00Z` la veille).

### M4.f Élargissement du panel : pas d'UNE MINUTE

| règle | pas 5 min : FN / excès | pas 1 min : FN / excès |
|---|---|---|
| RETENUE | 0 / 0 | **0 / 0** |
| `<=` au lieu de `<` | 0 / 21 | **0 / 21** |
| date UTC | 0 / 1 424 | 0 / **7 040** |
| décalage ignoré | 84 / 1 021 | **420** / 5 053 |
| `now.hour` naïf | 96 / 1 021 | **480** / 5 053 |

2 601 instants au pas d'une minute. La règle retenue reste à **0 / 0**. La
mutation `<=` reste à exactement **21 excès** — un instant par barre
(7 barres × 3 places), quel que soit le pas : c'est bien la frontière du seau
qu'elle déplace, pas un artefact d'échantillonnage.

### M4.g Ce qui ne peut PAS être vérifié aujourd'hui (samedi)

1. **qu'une barre horaire EN COURS bouge réellement entre deux lectures** —
   l'analogue horaire de la sonde de figeage du 2026-10-14 ;
2. **à quel INSTANT la source fige la barre horaire après la fin de son
   seau.** La fenêtre « fin de seau → figeage » reste **SANS BORNE SUPÉRIEURE
   MESURÉE**, exactement comme celle du quotidien. **C'est la mesure manquante
   la plus décisive** : si ce délai dépassait l'heure, la règle candidate
   rendrait des faux négatifs sur TOUTES les barres et pas seulement sur les
   séances écourtées, et tout M4.b s'effondrerait ;
3. que la dernière barre d'une séance EN COURS porte bien l'heure que M4.a lit
   sur des séances CLOSES — autrement dit, qu'une barre partielle apparaisse
   dès le début de son seau et non à sa fin ;
4. l'amplitude intra-seau réelle d'une barre horaire en cours, qui borne
   l'erreur qu'un consommateur avale en lisant `data[-1]` ;
5. la durée RÉELLE de la dernière barre d'une séance écourtée (M4.c), qui
   décide si le faux négatif existe en pratique.

À tirer un **jour de bourse**, et pour (5) un **jour de bourse écourtée** :
prochaines occurrences connues du panel, Thanksgiving et la veille de Noël.

---

## M5 — le cache (`cache`)

### M5.a Le chemin FMP actuel : ni date, ni heure, TTL 300 s

Lu dans `app/services/fmp.py:get_historical_chart` : namespace
`intraday_{interval}`, TTL `ohlcv_intraday`.

- `CACHE_TTL["ohlcv_intraday"]` = **300 s** (5 min) ;
- clé réelle : `fmp:INTRADAY_1HOUR:MPWR` — **ni date, ni heure**.

**Exposition chiffrée.** Une entrée écrite à T est servie jusqu'à T+300 s. Une
barre horaire dure 3 600 s, donc une entrée écrite pendant une barre en cours
la fige au plus 300 s, soit **8,3 % de la durée du seau**.

**À la frontière d'une heure**, le pire cas est l'écriture juste avant la fin
du seau : l'entrée survit alors jusqu'à 300 s DANS le seau suivant, et c'est
l'avant-dernière barre qui est servie comme dernière. La clé ne tournant pas à
la frontière, rien ne distingue les deux cas.

**Observable aujourd'hui : NON.** Les deux routes servies rendent
`source: "none"`, `data: []` — aucune entrée n'est écrite sous ce namespace.
**L'exposition est RÉELLE dans le code et DORMANTE en production.**

### M5.b Le chemin yfinance tel quel : les clés RÉELLES, construites

Horloge injectée `2026-10-14T14:00:00Z` (10:00 à New York) ;
`last_closed_session_date()` rend **`2026-10-13`**.

| interval | `auto_adjust` | namespace construit | TTL |
|---|---|---|---:|
| `1d` | True | `history_v2_730d_1d_session_2026-10-13` | 86 400 (`ohlcv_daily`) |
| `1d` | False | `history_730d_1d_raw_session_2026-10-13` | 86 400 (`ohlcv_daily`) |
| **`1h`** | **True** | **`history_v2_730d_1h_session_2026-10-13`** | **86 400 (`ohlcv_daily`)** |
| **`1h`** | **False** | **`history_730d_1h_raw_session_2026-10-13`** | **86 400 (`ohlcv_daily`)** |
| `1wk` | True | `history_v2_730d_1wk_session_2026-10-13` | 86 400 (`ohlcv_periodic`) |
| `1wk` | False | `history_730d_1wk_raw_session_2026-10-13` | 86 400 (`ohlcv_periodic`) |

**La clé ne tourne qu'à la frontière de SÉANCE, jamais à l'heure.** Mesuré en
faisant varier l'horloge sur 36 heures par pas de 2 h : **1 seule rotation**,
à `2026-10-14 20:00Z`, soit 16:00 à New York.

Donc : **une série horaire fetchée à 10:00 à New York est servie sous la même
clé jusqu'à 16:00 le même jour**, et le TTL de 86 400 s ne la fait pas expirer
avant — la clé change d'abord. Une série fetchée à 16:01 est servie jusqu'à
16:00 le lendemain, soit **24 heures sur une barre d'une heure**.

**Et un détail qui n'est pas anodin : `auto_adjust` est dans le namespace pour
rien en horaire.** M6.a mesure que les deux séries sont identiques au bit
près, donc les deux clés porteraient le même contenu.

### M5.c La CONTAGION, chiffrée sur une séance réelle

MPWR, séance du 2026-10-16, 7 barres horaires. Chaque ligne simule un fetch à
la fin du n-ième seau, servi ensuite sans rotation de clé.

| barres servies | barres MANQUANTES | dernière barre servie | vraie dernière | clôture servie | vraie clôture | écart |
|---:|---:|---|---|---:|---:|---:|
| 1 | **6** | 09:30 | 15:30 | 1 232,4449 | 1 210,7100 | **+1,80 %** |
| 2 | 5 | 10:30 | 15:30 | 1 238,0800 | 1 210,7100 | **+2,26 %** |
| 3 | 4 | 11:30 | 15:30 | 1 236,4750 | 1 210,7100 | +2,13 % |
| 4 | 3 | 12:30 | 15:30 | 1 227,0200 | 1 210,7100 | +1,35 % |
| 5 | 2 | 13:30 | 15:30 | 1 224,8450 | 1 210,7100 | +1,17 % |
| 6 | 1 | 14:30 | 15:30 | 1 226,9000 | 1 210,7100 | +1,34 % |
| 7 | 0 | 15:30 | 15:30 | 1 210,7100 | 1 210,7100 | 0,00 % |

**Pire écart de la dernière barre servie : +2,26 %**, et **6 barres
manquantes** au pire cas. À mettre en regard des deux doctrines du 14/10, qui
écartaient `/watchlist` et `/valuation-bands` de 5,79 % sur le même titre au
même instant : l'ordre de grandeur est le même.

**Ce chiffre est une borne INFÉRIEURE**, et il faut le dire : il compare des
clôtures de barres FINALES entre elles. L'erreur réelle inclut en plus le
mouvement INTRA-barre de la barre figée, non mesurable un samedi (M4.g).

### M5.d TTL court SEUL contre HEURE dans la clé

| option | figeage MAX d'une barre | barres périmées (pire cas) | fetchs/jour (pire cas) |
|---|---:|---:|---:|
| **aujourd'hui** : TTL 86 400 s, clé à la SÉANCE | 86 400 s | 6 | 1 |
| A : TTL 300 s, clé à la SÉANCE | 300 s | 6 | **288** |
| B : TTL 3 600 s, clé à la SÉANCE | 3 600 s | 6 | 24 |
| **C : TTL 86 400 s, clé à l'HEURE** | 3 600 s | **0** | **7** |
| D : TTL 3 600 s, clé à l'HEURE | 3 600 s | **0** | 7 |

**La contre-intuition du 11/10 NE se transporte PAS telle quelle, et le chiffre
le dit.** Sur le quotidien, raccourcir le TTL ne pouvait pas aider parce que la
granularité de la clé (la SÉANCE) est plus GROSSIÈRE que la granularité du
défaut (la bougie du jour) : on refigeait toujours sous la même clé — c'est la
colonne « barres périmées = 6 » des options A et B, qui ne descend pas d'un
cran quand le TTL tombe de 86 400 à 300 s, au prix de **288 fetchs/jour**.

En horaire, mettre l'**HEURE** dans la clé rend la clé **aussi fine que le
seau** : la barre de 10:00 ne peut plus être servie sous la clé de 11:00, quel
que soit le TTL. C'est exactement ce que #163 a fait en mettant la SÉANCE dans
la clé de la série quotidienne, un cran plus bas.

**Surcoût réseau de l'option C : 7 fetchs par séance et par symbole au lieu de
1, soit +6 fetchs/jour/symbole.** À comparer aux **+0,8 fetch/jour** de #163 :
**l'ordre de grandeur n'est pas le même**, et c'est l'arbitrage à rendre, pas
une conclusion de cette sonde. Sur les 11 symboles servis du dépôt, c'est
+66 fetchs/jour.

**Distinction à garder, celle de #163 :** `last_closed_session_date` en
BORDURE détruit de la donnée, en CLÉ elle ne fait que planifier un re-fetch.
Mettre l'heure dans la clé relève du second cas — aucune donnée perdue, un
re-fetch par heure.

---

## M6 — les effets de bord (`bords`)

### M6.a `1h` hors de `REBUILT_INTERVALS` : le cas RIO.L (GBp)

- `REBUILT_INTERVALS` = `['1d', '1mo', '1wk']` — `1h` n'y est pas ;
- `TIMEFRAME_TO_INTERVAL` = `{'1day': '1d', '1week': '1wk', '1month': '1mo'}`
  — aucune entrée horaire : **la route ne peut même pas atteindre `1h` par ce
  chemin** ;
- devise lue dans `history_metadata` : **GBp** ;
- **6 538 barres** servies, 2023-11-28T08:00+00:00 → 2026-10-16T16:00+01:00 ;
- **6 détachements NON NULS portés par la série horaire** :
  `2024-03-07T08:00` 203,76999 · `2024-08-15T08:00` 134,22 ·
  `2025-03-06T08:00` 175,9875 · `2025-08-14T08:00` 108,58 ·
  `2026-03-05T08:00` 191,77051 · `2026-08-13T08:00` 156,6618 — tous attachés à
  la barre d'OUVERTURE du jour de détachement ;
- splits non nuls : **0** ;
- barres comparées entre `auto_adjust=True` et `False` : **6 538**, dont
  **0 avec une clôture différente**, écart maximal **0,000000 %**.

**Ni l'une ni l'autre des deux branches du brief.** La série horaire porte ses
détachements, et pourtant **`auto_adjust` est SANS EFFET sur l'intervalle
horaire**. Il n'y a pas de défaut ×100 parce qu'il n'y a aucun ajustement.

Trois conséquences :

1. **l'horaire est un PRIX, le `1day` servi est un RENDEMENT TOTAL
   reconstruit** — écart médian 0,73 % (MPWR), 1,13 % (6525.T), **4,22 %
   (BHP.AX)**, jusqu'à 8,93 % (M4.a). Les servir sous le même
   `family: "ohlcv"` et le même nom de champ `Close` sans le dire reproduirait
   la classe de défaut que `docs/pence-total-return.md` a fermée ;
2. **le correctif du dépôt EST applicable si on le décide** : les `Dividends`
   sont présents sur la ligne horaire, et `rebuild_adjusted_records` n'a
   besoin que d'un coupon et de la clôture qui le précède. Ce n'est pas un
   empêchement technique, c'est un arbitrage non rendu ;
3. le `_raw` du namespace ne protège rien en horaire (M5.b).

### M6.b `/ohlcv` n'écrit dans AUCUN cache de payload

Lecture du source de `_route` et de `get_ohlcv` par `inspect.getsource`, pas
grep du fichier :

| motif cherché | présent ? |
|---|---|
| `cache.get` dans `_route` | non |
| `cache.set` dans `_route` | non |
| `build_key` dans `_route` | non |
| `cache.get` dans `get_ohlcv` | non |
| `cache.set` dans `get_ohlcv` | non |
| `build_key` dans `get_ohlcv` | non |
| `SHAPE_VERSION` dans `get_ohlcv` | non |

**Aucun cache de payload.** Les seuls caches du chemin sont ceux des SERVICES
(`FMPService._get`, `YFinanceService._get_or_fetch`), sous leurs namespaces
propres.

**Donc, explicitement : AUCUN bump de version de forme n'est dû** par un ajout
de bloc `partial_candles` ni par une jambe horaire. La règle du dépôt ne
s'applique qu'aux payloads cachés, et il n'existe d'ailleurs aucune constante
`*_SHAPE_VERSION` pour cette famille.

### M6.c Ce que `partial_candles` fait VRAIMENT sur `1h`

**Section corrigée le 2026-10-17 :** sa prose affirmait « sur une série NON
VIDE elle **LÈVE** », ce que son propre tableau contredisait. La levée dépend du
NOM DE LA COLONNE, pas du remplissage. Et un cas manquait — le plus courant.

**Cinq entrées, mesurées sur la VRAIE série figée pour les deux dernières**
(154 barres, MPWR `1mo`), pas sur une ligne fabriquée :

| entrée | sortie |
|---|---|
| série VIDE | bloc complet, `bucket: null`, **texte de la règle CALENDAIRE**, `first_unavailable_reason: "serie_vide"` |
| **ligne intraday RÉELLE** (clé `Datetime`) | bloc complet, `bucket: null`, **texte de la règle CALENDAIRE**, `first_unavailable_reason: "profondeur absolue (max, ytd)…"`, `last: null` — **AUCUNE levée** |
| ligne à clé `Date` | **`ValueError: intervalle sans seau : 1h`** |
| **vraie série horaire, `period=max`** (profondeur absolue) | identique à la ligne 2 : aucune levée, `bucket: null`, règle calendaire, `unit: "date ISO 8601"` sur une série d'INSTANTS |
| **vraie série horaire, `period=1mo`** — **le cas courant** | aucune levée, et **`first`, `last`, `first_unavailable_reason`, `last_unavailable_reason` TOUS LES QUATRE à `null`** |

**Ces cinq sorties sont celles de la BASE `main@06e82bc`.** C'est la seule
sous-mesure de ce rapport dont la sortie DÉPEND du code en place : rejouée sur
un arbre où le lot est appliqué, elle rend un bloc corrigé
(`bucket: "seau de 60 minutes, ancré sur l'ouverture de la séance"`,
`unit: "instant ISO 8601, décalage recopié de la ligne"`,
`first_unavailable_reason: "intraday_sans_seau_a_tronquer"`), vérifié le
2026-10-17 sur les deux états. Les sept autres sous-mesures ne lisent que la
source et leurs propres fonctions : elles sont insensibles à l'état de `app/`.

**Le cas du milieu est le plus grave, et c'est celui qui arriverait en vrai.**
Passer la vraie série horaire à `partial_candles("1h")` **ne lève pas** : elle
rend silencieusement un bloc qui **nomme la règle hebdomadaire/mensuelle** et
met tout à `null`, parce que `_row_day` ne trouve pas `Date` et rend `None`.

Un bloc qui annonce une règle qui ne s'applique pas est exactement ce que le
dépôt proscrit — et il serait indiscernable d'un bloc correct dont la série
n'aurait rien à signaler. **Ajouter `1h` à la route sans toucher ce module
servirait donc un faux vert, pas une erreur.**

Et la cinquième ligne du tableau est la pire : avec une profondeur **relative**,
le bloc porte **deux `null` sans leur raison**, alors que
`last_unavailable_reason` a été ajouté par #166 précisément pour que deux `null`
ne soient pas indiscernables. **Le refus actuel dépend du NOM DE LA COLONNE,
c'est un accident et pas une garde** — et il était armé pour ce lot précis.

### M6.d Le VOLUME NUL de la première barre de séance

Effet de bord non prévu par le brief. Compté sur toute la profondeur servie.

| symbole | place | séances | 1re barre à V=0 | part | dernière barre à V=0 |
|---|---|---:|---:|---:|---:|
| MPWR | New York | 730 | **0** | 0,0 % | 2 |
| AAPL | New York | 730 | **0** | 0,0 % | 1 |
| 6525.T | Tokyo | 484 | **397** | **82,0 %** | 14 |
| RIO.L | Londres | 730 | **456** | **62,5 %** | 19 |
| AIXA.DE | Francfort | 730 | **680** | **93,2 %** | 3 |
| BHP.AX | Sydney | 729 | **665** | **91,2 %** | 44 |

**Zéro sur les deux lignes américaines, massif partout ailleurs.** Un volume
de 0 sur la barre d'ouverture d'une séance qui a coté (amplitude `H−L` réelle,
cf. M1.e) n'est pas une mesure, c'est une **ABSENCE** — et le dépôt a une
doctrine pour ça : `null` n'est jamais `0`.

Conséquences :

- la somme des volumes horaires d'une séance ne retrouve PAS le volume
  quotidien sur ces lignes : 0/501, 0/484 et 1/508 séances concordantes
  (M4.a) ;
- un consommateur qui pondère par le volume (VWAP horaire, profil de volume)
  perd la barre d'ouverture, souvent l'une des plus chargées ;
- **rien, dans la ligne servie, ne distingue ce zéro d'un vrai zéro.**

**Et le même zéro apparaît au bord GAUCHE de la FENÊTRE demandée.** Mesuré sur
BHP.AX : la barre `2026-09-16T15:00:00+10:00` porte `Volume: 0` quand elle est
la PREMIÈRE de la fenêtre `1mo`, et `Volume: 477782` quand la même barre est
servie au milieu de la fenêtre `730d`. **La même barre, deux volumes, selon la
profondeur demandée** — et c'est ce qui explique les +5 octets du contrôle de
découpe de M2.d.

C'est l'équivalent horaire de la première bougie tronquée que
`partial_candles.first` nomme en hebdomadaire, sauf qu'ici ce n'est pas le
seau qui est coupé : c'est le VOLUME qui est perdu. Un bloc horaire qui
voudrait nommer son bord gauche aurait donc quelque chose à dire, contrairement
à ce qu'on écrirait d'instinct pour un intervalle sans agrégation.

### M6.e Le TÉMOIN quotidien, et ce que la dernière barre horaire N'EST PAS

Section **ajoutée le 2026-10-17** : M6.a concluait « `auto_adjust` est sans
effet en horaire » sans jamais mesurer le même titre, la même fenêtre, en
QUOTIDIEN. Sans ce témoin, la phrase n'est pas lisible.

| mesure (RIO.L, `730d`) | résultat |
|---|---|
| clôtures déplacées par `auto_adjust`, **horaire** | **0** sur 6 538, écart max **0,000000 %** |
| clôtures déplacées par `auto_adjust`, **quotidien** | **683 sur 729**, écart max **0,1743 %** |

Même source, même fenêtre, même titre : **un seul des deux intervalles bouge.**
L'écart maximal très faible du quotidien (0,17 %) est lui-même la signature du
défaut GBp ×100 que `docs/pence-total-return.md` documente — un ajustement
amputé de 99 % de son effet.

Et l'écart entre les deux grandeurs qu'on pourrait croire égales, 729 séances :

| dernière barre horaire (brute) comparée à | médiane | p95 | max |
|---|---:|---:|---:|
| la clôture quotidienne **BRUTE** | **0,1030 %** | 0,3111 % | 1,1817 % |
| la clôture quotidienne **AJUSTÉE** (ce que `/ohlcv` sert) | **0,1320 %** | 0,3551 % | 1,1612 % |

**Deux causes empilées** — la barre de clôture (enchère) absente de la série
horaire, ET l'ajustement — **et c'est la première qui domine** : l'ajustement
n'ajoute que ~0,03 point de médiane.

**Réserve obligatoire** : cette répartition n'est **pas transportable** sur une
ligne non sous-unitaire, l'effet d'ajustement étant artificiellement petit sur
RIO.L. À remesurer ailleurs avant d'en tirer quoi que ce soit.

---

## M7 — le PAS intra-séance (`pas`)

Sous-mesure **ajoutée le 2026-10-17**. Elle ne mesure pas la règle : elle mesure
la **prémisse** qui la rend sûre. Panel des six lignes, `period=60d` — la seule
profondeur que les six acceptent sur les deux intervalles (`730d` est refusé sur
`6525.T`, M1.d). Barres groupées par **date LOCALE de la place**.

### M7.a Le pas, par intervalle et par ligne

| intervalle | symbole | barres | séances | pas intra-séance | pas MODAL | pas MAX | **pas > seau** | barres/séance |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `1h` | MPWR | 420 | 60 | 360 | 60 min | 60 min | **0** | 7 |
| `1h` | AAPL | 420 | 60 | 360 | 60 min | 60 min | **0** | 7 |
| `1h` | `6525.T` | 413 | 59 | 354 | 60 min | 60 min | **0** | 7 |
| `1h` | RIO.L | 540 | 60 | 480 | 60 min | 60 min | **0** | 9 |
| `1h` | AIXA.DE | 540 | 60 | 480 | 60 min | 60 min | **0** | 9 |
| `1h` | BHP.AX | 420 | 60 | 360 | 60 min | 60 min | **0** | 7 |
| **`1h` TOTAL** | | | **359** | **2 394** | 60 min | **60 min** | **0** | |
| `4h` | MPWR | 120 | 60 | 60 | 240 min | 240 min | **0** | 2 |
| `4h` | AAPL | 120 | 60 | 60 | 240 min | 240 min | **0** | 2 |
| `4h` | `6525.T` | 118 | 59 | 59 | 240 min | 240 min | **0** | 2 |
| `4h` | RIO.L | 180 | 60 | 120 | 240 min | 240 min | **0** | 3 |
| `4h` | AIXA.DE | 180 | 60 | 120 | 240 min | 240 min | **0** | 3 |
| `4h` | BHP.AX | 120 | 60 | 60 | 240 min | 240 min | **0** | 2 |
| **`4h` TOTAL** | | | **359** | **479** | 240 min | **240 min** | **0** | |

**Le pas intra-séance ne dépasse jamais la durée du seau : 2 394 pas en `1h`,
479 en `4h`, 359 séances chaque fois, ZÉRO dépassement.** Donc la dernière barre d'une séance commence
forcément moins d'une durée de seau avant la cloche — sinon la grille aurait émis
une barre de plus DANS la séance. **Le faux négatif est structurellement
impossible et l'excès est borné par la durée du seau.** Le nombre de barres par
séance est **constant** par place, ce qui est la même propriété vue autrement.

### M7.b Le pas ENTRE séances

Il n'entre dans aucun compte de la règle ; il est mesuré parce que c'est lui qui
invalide le critère de vérité le plus tentant (M7.c). Pas modal nocturne : 960 à
1 080 min en `1h`, 960 à 1 200 min en `4h`. Pires cas mesurés :

| intervalle | symbole | pas MAX | couple |
|---|---|---:|---|
| `1h` | `6525.T` | **8 280 min** | `2026-09-18T15:00+09:00` → `2026-09-24T09:00+09:00` |
| `4h` | `6525.T` | **8 400 min** | `2026-09-18T13:00+09:00` → `2026-09-24T09:00+09:00` |
| `1h` | MPWR / AAPL | 5 400 min | `2026-09-04T15:30-04:00` → `2026-09-08T09:30-04:00` |
| `1h` | RIO.L | 5 280 min | `2026-08-28T16:00+01:00` → `2026-09-01T08:00+01:00` |

Un week-end long vaut déjà 5 400 min ; **cinq jours et demi de fermeture à Tokyo
en valent 8 280.**

### M7.c Le PIÈGE DE MÉTHODE, chiffré

Critère éprouvé : « la barre bouge encore tant que la barre SUIVANTE n'existe
pas », pris pour vérité **sur la série à plat**, nuits et week-ends compris.
12 instants par couple de barres consécutives, les trois places de M4.

| intervalle | place | couples | **faux négatifs** | part | retard MAX |
|---|---|---:|---:|---:|---:|
| `1h` | New York | 5 028 | **649** | 12,9 % | 5 340 min |
| `1h` | Tokyo | 4 944 | **638** | 12,9 % | **8 220 min** |
| `1h` | Sydney | 5 028 | **649** | 12,9 % | 3 900 min |
| `4h` | New York | 1 428 | **555** | 38,9 % | 5 280 min |
| `4h` | Tokyo | 1 404 | **549** | 39,1 % | 8 160 min |
| `4h` | Sydney | 1 428 | **553** | 38,7 % | 3 840 min |
| **TOTAL** | | **19 260** | **3 593** | 18,7 % | **8 220 min** |

**Ces faux négatifs sont TOUS un artefact du critère, pas un défaut de la
règle** : après la cloche, la barre suivante n'existe pas pendant des heures et
la barre est finale depuis longtemps. C'est pour cette raison que M4.b et M8.b
groupent les barres **par séance** et font **VARIER** la borne de la dernière
barre. Une sonde qui appliquerait ce critère à plat condamnerait la règle
retenue, avec des chiffres d'apparence accablante.

### M7.d La TAUTOLOGIE, nommée

Sur une barre intra-séance, le pas vaut la durée du seau (M7.a) et la règle lit
cette même durée : **l'accord est vrai par construction.**

| intervalle | place | barres | accord TAUTOLOGIQUE | barres à RISQUE | part à risque |
|---|---|---:|---:|---:|---:|
| `1h` | New York | 420 | 360 | **60** | 14,29 % |
| `1h` | Tokyo | 413 | 354 | **59** | 14,29 % |
| `1h` | Sydney | 420 | 360 | **60** | 14,29 % |
| `4h` | New York | 120 | 60 | **60** | 50,00 % |
| `4h` | Tokyo | 118 | 59 | **59** | 50,00 % |
| `4h` | Sydney | 120 | 60 | **60** | 50,00 % |

**Un « 0 faux négatif » mesuré sur les barres intra-séance ne prouve rien.** La
seule barre où la règle peut se tromper est la DERNIÈRE de chaque séance —
exactement celle qu'un appelant lit en `data[-1]`, et la seule dont la vraie fin
n'est pas dans la série.

---

## M8 — la règle sur un seau de 4 h (`seau4h`)

Sous-mesure **ajoutée le 2026-10-17** : la dernière section de ce rapport la
listait comme « non mesuré, hors périmètre ». Même règle, même méthode, mêmes
places, **autre durée de seau** — et c'est la MÊME fonction, dont la durée est
un paramètre (`_regles_duree`), parce qu'une règle réécrite pour un second cas
n'est plus la même règle.

### M8.a Ce que la série `4h` porte

| place | symbole | barres | séances | barres/séance | 1re barre | dernière barre | décalage |
|---|---|---:|---:|---:|---|---|---|
| New York | MPWR | 120 | 60 | 2 | 09:30 | 13:30 | `-04:00` |
| Tokyo | `6525.T` | 118 | 59 | 2 | 09:00 | 13:00 | `+09:00` |
| Sydney | BHP.AX | 120 | 60 | 2 | 10:00 | 14:00 | `+11:00` |

### M8.b La règle candidate, trois bornes de dernière barre

363 instants injectés (pas de 5 min, de 2 h avant la première barre à 4 h après
la dernière), **438 couples (barre, instant)**. La vraie fin de la dernière barre
n'étant pas connue sans table d'heures de clôture, elle est FAITE VARIER.

| borne de la dernière barre | faux négatifs | excès | lecture |
|---|---:|---:|---|
| **240 min** (seau plein) | **0** | **0** | la règle lit exactement la vérité |
| **150 min** (ÉCOURTÉE — le cas réel de New York, 13:30 → cloche 16:00) | **0** | **54** | une séance écourtée produit un **EXCÈS**, jamais un faux négatif |
| **360 min** (PLUS longue qu'un seau) | **3** | 0 | le seul cas qui produise un faux négatif, et il contredirait M7.a |

Le deuxième cas est le résultat le plus utile du lot : **le risque va dans le
sens inverse de celui qu'on pouvait craindre.**

### M8.c Les MUTATIONS, avec les DEUX compteurs

Dernière barre comptée à 240 min.

| règle | FN NY | excès NY | FN Tokyo | excès Tokyo | FN Sydney | excès Sydney | FN total | excès total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **RETENUE** `maintenant < début + 4 h` | 0 | 0 | 0 | 0 | 0 | 0 | **0** | **0** |
| mutation `<=` au lieu de `<` | 0 | 2 | 0 | 2 | 0 | 2 | **0** | **6** |
| mutation date UTC au lieu de l'instant | 0 | 50 | 0 | 50 | **36** | 1 | **36** | **101** |
| mutation décalage de la ligne IGNORÉ | **96** | 0 | 0 | 50 | 0 | 50 | **96** | **100** |
| mutation `now.hour` naïf | **96** | 0 | 0 | 50 | **12** | 50 | **108** | **100** |

**Deux écarts avec M4.d, et ils vont tous les deux contre l'intuition :**

1. **sur 4 h, UNE seule mutation sur 4 reste muette en faux négatifs** (`<=`),
   contre deux sur le seau d'une heure. Le test doit donc épingler les **deux**
   compteurs — conclusion identique, marge différente ;
2. **la dépendance au PANEL revient** : la mutation « date UTC » devient rouge en
   faux négatifs **sur Sydney seulement** (36), la place dont la séance traverse
   minuit UTC. M4.e concluait qu'aucune mutation n'était invisible sans Sydney
   **sur le seau d'une heure** ; ce n'est plus vrai à 4 h. **La leçon du 14/10 et
   celle du 17/10 s'appliquent ensemble, pas l'une à la place de l'autre.**

### M8.d Ce que M8 ne mesure pas

La durée **réelle** de la dernière barre d'une séance de 4 h (elle demande
l'heure de clôture, que le dépôt refuse de tabuler — les trois bornes de M8.b
l'encadrent sans la mesurer) ; l'instant de **figeage** d'une barre de 4 h (même
trou que pour le quotidien, et le plus grave) ; l'écart contre un 4 h **coté**
(FMP muet, M3.f) ; une barre de 4 h **en cours** (samedi).

---

## Les trois arbitrages, et les faits qui les tranchent

Ce document ne décide pas. Il donne de quoi décider.

### (i) Jambe yfinance dans `ROUTING_POLICY` / `try_sources_chain`, ou branche directe ?

Faits :

- la famille `ohlcv` a DÉJÀ un plan de routing avec **yfinance EN TÊTE** :
  `_US_ROUTING["ohlcv"] = ["yfinance", "fmp", "twelvedata"]`,
  `_INTL_ROUTING["ohlcv"] = ["yfinance", "twelvedata"]` ;
- `try_sources` pose `source` **au succès constaté**, donc une jambe horaire
  passée par `_route` ne peut pas mentir : c'est la propriété que
  `tests/test_source_never_lies.py` verrouille, et ce test cite EXACTEMENT les
  deux appels intraday comme ses cas d'origine ;
- `YFinanceService.get_history` accepte déjà `1h` **et** `4h` sans
  modification (M1.a, M3.a) ;
- mais `_route` lève 404 / 503 à l'échec total, là où la branche intraday rend
  aujourd'hui **200 + `data: []` + `source: "none"`** (vérifié en production
  aujourd'hui). Passer par `_route` CHANGE donc le contrat d'erreur de
  `1hour`/`4hour` ;
- et les deux autres sources du plan ne savent pas servir l'horaire :
  `fmp.get_historical_chart` refuse tout intervalle hors `1hour`/`4hour` (donc
  il faut lui passer le vocabulaire de la route, pas celui de yfinance), et
  `twelvedata.get_time_series` est câblé en `1day` dans la route.

Ce que cela veut dire concrètement : la branche `1week`/`1month` existante ne
passe PAS par `_route`, et sa docstring dit pourquoi — « laisser la chaîne
tenter FMP sur une granularité qu'il ne sert pas rendrait un `source`
menteur ». Cet argument ne tient PLUS pour l'horaire, puisque FMP sert
`1hour`/`4hour` par contrat (même s'il est muet aujourd'hui). L'arbitrage porte
donc sur le CONTRAT D'ERREUR, pas sur la véracité de `source`.

### (ii) `1hour` gagne-t-il un bloc `partial_candles` ?

Faits POUR :

- la règle candidate rend **0 faux négatif et 0 excès** sur 1 785 couples et
  trois places, et **0/0** encore au pas d'une minute (M4.b, M4.f) — **mais lire
  ce 0/0 comme une preuve est une erreur, et M7.d la nomme** : sur 85,7 % des
  barres l'accord est vrai par construction. **Ce qui rend la règle sûre est la
  PRÉMISSE de M7.a** (pas intra-séance ≤ durée du seau, 0 dépassement sur
  2 394 pas), pas le compte de M4.b ;
- elle ne demande **aucune table d'heures de clôture** : le décalage est sur la
  ligne (M1.d), et la fin du seau est l'horodatage de la barre suivante — à
  condition de ne PAS appliquer ce critère par-dessus la nuit (M7.c) ;
- l'excès est borné à 60 min contre 8-9 h/jour pour la règle quotidienne
  (M4.b) ;
- le bloc coûte **610 octets**, constant (M2.b), contre 659 pour celui de #166 ;
- il y a quelque chose à dire sur le bord GAUCHE aussi, ce qu'on n'attendait
  pas : le volume nul de la première barre (M6.d).

Faits CONTRE, ou à régler d'abord :

- **`partial_candles("1h")` ne lève PAS sur une vraie ligne intraday : elle
  sert silencieusement le texte de la règle CALENDAIRE avec tout à `null`**
  (M6.c). C'est un faux vert, et il doit être fermé AVANT tout ajout de bloc ;
- `_row_day`, `_row_offset` et `_offset_suffix` sont aveugles à `Datetime`
  (M1.a) : trois fonctions à ouvrir, pas une ;
- le risque de faux négatif sur les séances ÉCOURTÉES n'est pas éliminé :
  7/730 séances à New York, 11/729 à Sydney, 14/484 à Tokyo (M4.c), et leur
  durée réelle de dernière barre n'est pas mesurable sans heure de clôture ;
- **la mesure la plus décisive manque** : l'instant de figeage de la barre
  horaire chez la source (M4.g n° 2). S'il dépassait l'heure, la règle
  rendrait des faux négatifs partout.

Et si le bloc est ajouté, **DEUX TEXTES SERVIS DEVIENNENT FAUX**, tous deux
vérifiés aujourd'hui :

- OpenAPI, `app/routes/ticker.py`, description du paramètre `timeframe` :
  « `1hour` et `4hour` ne portent aucun bloc : leur seau n'est pas une séance
  et cette règle n'y a pas été mesurée » ;
- MCP, `app/mcp_tools_ticker.py` (lignes 986 et 1014), description de
  `ticker_ohlcv` : « `1hour` et `4hour` sont FMP-seul, sans repli » et
  « `1hour` et `4hour` NE PORTENT AUCUN BLOC : leur seau n'est pas une séance,
  et cette règle n'y a pas été mesurée. On ne promet pas ce qu'on ne sert
  pas ».

**La première phrase MCP devient fausse dès qu'une jambe yfinance est
câblée, indépendamment du bloc.** Les deux sont des GARANTIES et non de la
documentation, et `tests/test_mcp_ticker_tools.py` les traite comme telles.

### (iii) `4hour` : jambe yfinance, agrégation depuis 1 h, ou FMP-seul assumé ?

Le fait qui tranche : **`4h` est servi par yfinance ET il est EXACTEMENT
l'agrégation de son propre `1h`** — 0 écart OHLC sur 40 champs, 0 écart de
volume sur 10 seaux (M3.c), ancré sur l'ouverture de séance (M3.b).

Donc :

- **jambe yfinance** : coût nul en code, `get_history(symbol, interval="4h")`
  suffit. Aucune décision d'ancrage à prendre : la source l'a prise, et c'est
  celle qu'aurait prise l'agrégation ;
- **agrégation depuis 1 h** : quatre modifications de `ohlcv_intervals`
  (`BUCKET_RULES`, `bucket_start`/`bucket_end` en instants, regroupement
  autrement que par `_row_day`, lecture de `Datetime`) pour un résultat
  mesuré IDENTIQUE. Il n'y a aucune raison mesurée de la préférer ;
- **FMP-seul assumé et NOMMÉ** : c'est l'état actuel, et il sert
  `data: []` sur tous les titres mesurés. Le nommer voudrait dire corriger la
  description MCP, qui dit déjà « FMP-seul, sans repli » — elle est VRAIE
  aujourd'hui.

Deux réserves à porter dans la décision :

- `240m` est muet : si un jour le vocabulaire change, `4h` est le seul
  orthographe qui marche (M3.a) ;
- une barre de 4 h sur une séance de 6 h 30 est tronquée à 2 h 30, et rien ne
  le dit dans la ligne (M3.b). **Cette réserve est LEVÉE depuis M8** : la règle
  candidate a été mesurée sur le seau de 4 h, et la troncature de la dernière
  barre ne produit pas un faux négatif mais un **excès** (0 FN / 54 excès à
  150 min, M8.b). Ce qui reste ouvert est la durée RÉELLE de cette barre, qui
  demande une heure de clôture.

---

## Ce que ce rapport N'A PAS mesuré, et pourquoi

| non mesuré | pourquoi |
|---|---|
| le mouvement réel d'une barre horaire en cours | samedi, places fermées — M4.g n° 1 |
| l'instant de figeage de la barre horaire chez la source | idem, et **c'est le trou le plus grave** : il décide de la validité de M4.b — M4.g n° 2 |
| l'amplitude intra-seau d'une barre horaire en cours | idem — M4.g n° 4 |
| la durée réelle de la dernière barre d'une séance écourtée | demande une séance écourtée EN COURS — M4.c, M4.g n° 5 |
| l'écart entre un 4 h agrégé et un 4 h **coté** | FMP est muet sur les deux granularités intraday, vérifié sur les routes servies — M3.f. **NON MESURABLE aujourd'hui**, aucun chiffre de substitution servi |
| le comportement du cache Redis réel sur une entrée horaire | pas de `REDIS_URL` en local ; M5 construit les CLÉS en appelant les fonctions du dépôt et chiffre l'exposition par l'horloge, jamais par observation |
| ~~la règle candidate appliquée à un seau de **4 h**~~ | **MESURÉE le 2026-10-17, M8** : 0 FN / 0 excès à seau plein, 0 FN / 54 excès sur une dernière barre écourtée, et 1 mutation sur 4 seulement reste muette en faux négatifs |
| l'instant de figeage d'une barre de **4 h** | même trou que pour l'horaire, et il décide de la validité de M8.b — M8.d |
| la durée réelle de la dernière barre d'un seau de 4 h | demande l'heure de clôture de la place, que le dépôt refuse de tabuler. Les trois bornes de M8.b l'encadrent sans la mesurer |
| le poids d'une jambe horaire sur la latence de la route | aucun appel n'a été chronométré ; la sonde mesure des octets et des règles, pas des temps |
| l'effet d'un changement d'heure en direct sur le décalage servi | la série en porte deux (`-05:00` → `-04:00`, `+00:00` → `+01:00`), mais aucun n'a été observé pendant qu'il se produisait |

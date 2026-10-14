# Phase 0 — la bougie du jour sur le timeframe par défaut de `/ohlcv`

`CLAUDE.md` n'est pas versionné : **ce fichier porte les MESURES**, la décision
qu'elles justifient est dans `docs/ohlcv-bougie-quotidienne.md`.

Toutes les mesures ci-dessous sont rejouables :

```
python -m scripts.measure_ohlcv_daily_partial_candle calendrier --out <f> [--json <f>]
python -m scripts.measure_ohlcv_daily_partial_candle regle      --out <f> [--json <f>]
python -m scripts.measure_ohlcv_daily_partial_candle servi      --out <f> [--json <f>]
python -m scripts.measure_ohlcv_daily_partial_candle amplitude  --out <f> [--json <f>]
python -m scripts.measure_ohlcv_daily_partial_candle fige       --out <f> --tours 25 --attente 60
```

**Deux de ces cinq mesures ne disent rien un jour de fermeture.** `amplitude` et
`fige` ont été prises le **mercredi 2026-10-14 à partir de 17:02 à New York**,
62 minutes après la cloche. Le lot précédent avait été vérifié un dimanche ;
c'est ce qui a motivé de remesurer avant de choisir un chantier.

---

## §1. L'état de départ, sur les payloads SERVIS et non sur le source

Appels MCP réels le 2026-10-14, 21:0x UTC.

`/ticker/MPWR/ohlcv?period=1mo&timeframe=1day` — clés du corps :

```
source · data · symbol · family
```

`/ticker/MPWR/ohlcv?period=1y&timeframe=1month` — clés du corps :

```
source · data · symbol · family · partial_candles · adjustment_rule
```

Et le bloc du mensuel nomme bien son seau :

```json
"partial_candles": {
  "interval": "1mo", "bucket": "mois civil", "as_of": "2026-10-14",
  "last": {"date": "2026-10-01T00:00:00-04:00", "bucket_start": "2026-10-01",
           "bucket_end": "2026-10-31", "reason": "seau_calendaire_en_cours"}
}
```

**Répartition mesurée : 3 intervalles sur 5 sans aucun bloc** — `1day`
(défaut), `1hour`, `4hour`.

Et l'appel direct lève, ce qui prouve que l'absence n'était pas un oubli :

```
>>> partial_candles(rows, "1d", window_start=date(2026, 9, 14))
ValueError: intervalle sans seau : 1d
>>> BUCKET_RULES
{'1wk': 'semaine ISO, ouverte le lundi', '1mo': 'mois civil'}
```

### Un indice que la barre du jour n'est pas consolidée

Volumes servis sur MPWR, `1day`, `1mo` — les barres antérieures finissent toutes
par deux zéros, celle du jour non :

```
2026-10-08  848100      2026-10-12  869800
2026-10-09  433700      2026-10-13  730800
2026-10-14  1121135   <-- la barre du jour
```

---

## §2. Pourquoi le remède évident est pire que le mal (`calendrier`)

Règle de `partial_candles` : `end = bucket_end(jour, intervalle)`, bougie nommée
si `end > horloge_UTC`. Pour un seau d'un jour, `bucket_end(jour) == jour`.

| heure New York | état RÉEL de la barre | ce que la règle calendaire dit |
|---|---|---|
| 09:35 | EN MOUVEMENT | **déclarée COMPLÈTE** |
| 12:00 | EN MOUVEMENT | **déclarée COMPLÈTE** |
| 15:59 | EN MOUVEMENT | **déclarée COMPLÈTE** |
| 17:05 | finale | déclarée complète (juste, par accident) |

Balayage complet : **13 instants de séance, 0 nommé.** La règle ne nommerait la
bougie du 14 que si l'horloge UTC était encore au 13, donc avant l'ouverture.

**Conséquence : ajouter `"1d"` à `BUCKET_RULES` servirait un faux négatif pendant
les 6 h 30 de chaque séance.** C'est pire que l'absence de bloc, parce qu'un
bloc qui dit « rien de partiel » se lit comme une garantie quand une absence se
voit.

---

## §3. La règle retenue, et le FAUX NÉGATIF qu'on cherche (`regle`)

```
date locale de la place = (maintenant UTC + décalage de la ligne).date()
si la date de la dernière ligne == cette date  ->  NOMMÉE en cours
```

Le décalage n'est pas déduit : il est **servi**. Vérifié sur les deux payloads
réels — `2026-10-14T00:00:00-04:00` sur MPWR (XNAS) et
`2026-10-14T00:00:00+09:00` sur `6525.T` (XJPX).

48 instants (pas de 30 min sur la journée UTC du 2026-10-14), trois places. Les
heures d'ouverture/clôture servent à **juger** la règle, jamais à la calculer.

| place | décalage servi | justes | excès prudents | **faux négatifs** |
|---|---|---|---|---|
| New York | −04:00 | 32 | 16 (8,0 h/jour) | **0** |
| Tokyo | +09:00 | 30 | 18 (9,0 h/jour) | **0** |
| Sydney | +11:00 | 32 | 16 (8,0 h/jour) | **0** |

### §3.1 — SYDNEY EST LÀ POUR UNE RAISON DE MÉTHODE, et c'est la mesure la plus utile du lot

La mutation qui vide la règle de son sens est de comparer la date de la ligne à
la date **UTC** au lieu de la date **locale**. Mesuré, place par place, le nombre
de faux négatifs qu'elle produit :

| place | faux négatifs sous mutation |
|---|---|
| New York | **0** |
| Tokyo | **0** |
| Sydney | **2** |

**Avec New York et Tokyo seuls, le test serait resté VERT sous une mutation qui
supprime exactement ce qu'il prétend protéger** — leurs séances tiennent dans
une même journée UTC, donc les deux dates coïncident tout du long. L'ASX ouvre à
10:00 AEDT, soit **23:00 UTC la veille** : sa séance traverse minuit UTC, et
c'est la seule des trois qui distingue les deux dates pendant qu'une barre
bouge.

La mutation posée dans le code de production rougit en nommant les instants :

```
AssertionError: ['Sydney 2026-10-14T23:00:00+00:00 (local 2026-10-15T10:00:00+00:00), ligne 2026-10-15',
                 'Sydney 2026-10-14T23:30:00+00:00 (local 2026-10-15T10:30:00+00:00), ligne 2026-10-15']
AssertionError: ('New York', 8, 16)
AssertionError: ('Tokyo', 36, 18)
```

Mutation retirée : **16 passed**.

---

## §4. Ce que les textes RÉELLEMENT servis promettaient (`servi`)

Lu dans l'OpenAPI construit par FastAPI et dans `list_tools()`, jamais par un
grep du source.

**Avant le lot** — description du paramètre `timeframe`, 708 caractères :

> Deux réserves MESURÉES, et elles ne sont pas des détails : (1) la dernière
> bougie est la période EN COURS, servie comme une période pleine par la
> source — le bloc `partial_candles` la nomme ;

Aucun délimiteur. C'est la description du paramètre qui **énumère les cinq
intervalles**. Promesse non bornée → **fausse sur trois d'entre eux**.

**Description MCP `ticker_ohlcv`, 3 388 caractères** — la même phrase, mais à
l'intérieur d'un bloc explicitement fermé (« LES BOUGIES HEBDOMADAIRES ET
MENSUELLES … FIN DU BLOC HEBDO »), avec un exemple `1month`.

> **CORRECTION D'UNE AFFIRMATION DE DÉPART.** Le candidat avait été inscrit en
> mémoire comme « un TEXTE SERVI FAUX ». La mesure le restreint : **faux dans
> l'OpenAPI, ambigu-mais-défendable dans le MCP**. Un seul des deux textes
> servis mentait vraiment.

**Après le lot** : OpenAPI **1 293** caractères, MCP **5 125** caractères, et
les quatre contrôles passent — `1day` nommé, intraday exclu nommément des deux
côtés. Outils MCP réellement enregistrés : **80** (compteur global, non épinglé
par ce lot : il mesure le travail des autres chantiers).

---

## §5. Ce que la barre du jour peut encore bouger (`amplitude`)

`High − Low` de la bougie du 2026-10-14, en % de sa clôture. **Borne
INFÉRIEURE** de l'erreur possible : en séance, `Close` vaut le dernier print,
quelque part dans cet intervalle.

| titre | Open | High | Low | Close | amplitude | % clôture |
|---|---|---|---|---|---|---|
| MPWR | 1 295,0000 | 1 300,7600 | 1 234,3600 | 1 243,1100 | **66,4000** | **5,34 %** |
| RS | 398,7900 | 408,3150 | 398,8000 | 407,0700 | 9,5150 | 2,34 % |
| KEX | 138,6700 | 139,2700 | 136,7850 | 137,8300 | 2,4850 | **1,80 %** |
| ARDX | 3,1000 | 3,2460 | 3,0600 | 3,1900 | 0,1860 | **5,83 %** |
| TTAN | 70,3400 | 72,9200 | 70,1100 | 72,6900 | 2,8100 | 3,87 % |
| 6525.T | 9 130 | 9 280 | 8 850 | 8 918 | 430,0000 | 4,82 % |

---

## §6. La barre est-elle figée après la cloche ? (`fige`)

25 lectures **hors cache** (yfinance en direct), 6 titres, une par minute, de
**21:04:31 à 21:28:46 UTC** — soit **17:04:31 à 17:28:46 à New York**, donc de
T+64 à T+88 minutes après la cloche. 24 comparaisons champ par champ.

**Résultat : zéro mouvement**, 0 sur 24 comparaisons pour chacun des six
titres — les cinq américains et le témoin `6525.T` (séance de Tokyo fermée
depuis des heures) — sur `Open`, `High`, `Low`, `Close` ni `Volume`.

> **PIÈGE D'OUTILLAGE, rencontré sur cette mesure même.** `grep -c 'BOUGE'` sur
> la trace rend **1** et pourtant la barre n'a pas bougé : le mot est dans le
> TITRE du bilan (« nombre de tours où la barre a BOUGÉ »). Un compteur de
> motif qui attrape son propre en-tête est de la même famille que le
> `grep -cE "^FAILED"` qui sort en code 1 pour prouver une absence. Lire le
> bilan, pas le compte de motif.

Ce que cela établit, et surtout ce que cela **n'établit pas** :

- la barre du jour est bien figée à T+64 min ;
- **la fenêtre réellement ouverte entre 16:00:00 et le figeage n'est PAS
  mesurée.** Elle reste bornée par le bas à **3 s** (le dernier print régulier
  mesuré à 16:00:03 sur EOG, cf. `_MARKET_CLOSE_LOCAL`) et **sans borne
  supérieure connue**. La sonde est faite pour être tirée entre 15:50 et 16:40 à
  New York ; ça n'a pas été fait ici, et l'affirmer serait un chiffre inventé.

---

## §7. Les consommateurs

`useTickerOHLCV` n'envoie aucun `timeframe` : les quatre appels du front portent
sur le **défaut**.

| fichier | ce qu'il fait de la dernière ligne |
|---|---|
| `overview/PriceChart.jsx:31` | dernier point du graphique |
| `prices/PricesChart.jsx:91` | dernier point du graphique |
| `prices/PerformanceTable.jsx:18` | `calculatePeriodPerformance` → `priceEnd = data[data.length-1].close` |
| `prices/TechnicalStats.jsx:9` | `calculateATR(ohlcv, 14)` |

`src/utils/technicalIndicators.js:115-126` :

```js
const last = data[data.length - 1];
const priceEnd = last.close;
const changePercent = change / priceStart;
```

Donc en séance, **toutes** les lignes du tableau de performance se calculent
contre une extrémité mobile. Le front n'est pas modifié par ce lot ; il a
désormais de quoi le dire.

---

## §8. Aucun bump de version de forme, et la vérification qui l'autorise

`/ohlcv` n'expose pas de `shape_version`, et `_route` (`app/routes/ticker.py`)
**n'écrit dans aucun cache** — vérifié dans le code, pas supposé. Ce qui est
caché est la SÉRIE (`CACHE_TTL["ohlcv_daily"] = 86400`, namespace
`history_…_session_<date>` depuis back #163). Le bloc ajouté est reconstruit à
chaque appel depuis cette série : aucune entrée de cache ne peut porter
l'ancienne forme. La doctrine du bump protège un cache ; il n'y en a pas ici.

**Et le résidu que back #163 assume est exactement ce que ce lot nomme.** La
docstring de `history_namespace` le dit depuis le 11/10 : « sur une place
asiatique, la première lecture après la rotation peut tomber à l'OUVERTURE de
Tokyo et y capturer une bougie d'une minute, servie jusqu'à la rotation
suivante. Mesuré : 2 couples (profil, symbole) sur 65. » #163 fait rotationner
la clé **à la frontière de séance** ; il ne promet rien **pendant** la séance.
Ce lot ne change pas ce comportement — il le **nomme dans le payload**.

---

## §9. Comptes de tests

| | résultat |
|---|---|
| `tests/test_ohlcv_daily_partial_candle.py` | **16 passed** |
| les douze familles voisines ENSEMBLE | **372 passed, 0 failed** |

Les douze : `ohlcv_daily_partial_candle`, `ohlcv_intervals`, `mcp_ticker_tools`,
`mcp_data_tools`, `mcp_socle`, `mcp_payload_ceiling`, `mcp_watchlist_tools`,
`source_never_lies`, `history_cache_session`, `watchlist_partial_candle`,
`pence_total_return`, `ticker_volatility`.

**Couplage sémantique vérifié avant d'écrire le texte** —
`tests/test_mcp_ticker_tools.py` épingle quatre fragments de cette même
description (`DÉPASSE LE PLAFOND`, `period=1y`, `IGNORÉ`, `206 099`) dans deux
tests d'un AUTRE fichier. Les réécrire sans les garder aurait rougi la suite
loin de sa cause — la leçon #163/#162, appliquée cette fois **avant** le merge.

---

## §10. Le bloc ne déplace AUCUNE borne de transport

Le plafond MCP est de **204 800 octets**, et la borne de `1day` est à **3 ans**
(pire cas mesuré 157 426 octets, `docs/phase0/ohlcv-weekly-monthly.md`). Un bloc
ajouté sur le timeframe le plus volumineux pourrait donc déplacer cette borne.
Mesuré :

| | octets |
|---|---|
| bloc `partial_candles` `1d`, bougie NOMMÉE (le plus gros) | **659** |
| bloc `partial_candles` `1d`, rien de partiel | 527 |
| pire cas `1day` à 3 ans, avant | 157 426 |
| pire cas `1day` à 3 ans, après | **158 085** |
| **marge restante sous le plafond** | **46 715** |

**La borne de 3 ans ne bouge pas**, et aucun refus `payload_too_large` ne change
de seuil. Vérifié plutôt que supposé : c'est exactement le genre d'effet qu'un
diff ne montre pas.

# D53 — Les sept indices de volatilité Cboe lus sur les clôtures quotidiennes

## 0. Le constat (2026-11-27, 18:10 UTC)

`markets_volatility` sert les sept indices en `source_unavailable` :
`delayed_quotes/quotes/_<S>.json` redirige vers `cdn-api.cboe.com`, qui refuse en
403 « Sorry, you have been blocked ». Un refus d'accès ne se contourne pas. La
question : les fichiers publics `us_indices/daily_prices/<S>_History.csv`, à côté
de celui du SKEW déjà servi, peuvent-ils porter les sept indices en **clôtures** ?

## 1. Critères, écrits avant la mesure

| n° | critère | s'il tombe |
|---|---|---|
| C1 | 7 fichiers sur 7 en HTTP 200, en-tête `DATE,OPEN,HIGH,LOW,CLOSE` ou `DATE,<symbole>` | l'indice concerné reste `unavailable` |
| C2 | sur les 260 dernières lignes de chacun : dates `MM/JJ/AAAA` lisibles, sans doublon, clôture numérique | idem |
| C3 | la dernière ligne à une séance `XCBF` close est la dernière séance close ou la précédente | servie quand même avec SA date, et le retard est écrit ici |
| C4 | les lignes datées d'un jour qui n'est PAS une séance `XCBF` close sont comptées | règle fixée d'avance : elles ne sont jamais servies comme clôture |
| C5 | témoin indépendant (`^VIX` quotidien, MCP `ticker_ohlcv`) à la même date : écart ≤ 0,05 point sur les 5 dernières séances communes | le VIX ne se sert pas |
| C6 | les 7 lectures à froid tiennent en 20 s ; le bloc `indices` servi pèse moins de 5 Ko | revoir le découpage |

Rejouable : `python -m scripts.measure_vix_clotures --fetch` fige les dernières
lignes dans `vix-clotures-brut.json` (sortie 3 sans rien écrire si le fichier VIX
ne se lit pas) ; sans `--fetch`, le script relit ce gel et rend C1-C4 et C6.

## 2. Mesuré le 2026-11-27 à 18:25 UTC (poste, `curl_cffi` Chrome 124)

| fichier | en-tête | lignes | octets | dernière ligne | `Last-Modified` |
|---|---|---|---|---|---|
| VIX | `DATE,OPEN,HIGH,LOW,CLOSE` | 9 325 | 475 318 | 26/11 (hors séance) | 27/11 11:30 UTC |
| VIX9D | idem | 3 998 | 203 090 | 25/11 | 25/11 22:31 UTC |
| VIX3M | idem | 4 324 | 220 549 | 25/11 | 25/11 22:31 UTC |
| VIX6M | idem | 4 756 | 242 581 | 25/11 | 25/11 22:31 UTC |
| VVIX | `DATE,VVIX` | 5 155 | 109 715 | 25/11 | 25/11 22:31 UTC |
| SKEW | `DATE,SKEW` | 9 278 | 204 126 | 25/11 | 26/11 02:11 UTC |
| VIX1D | `DATE,OPEN,HIGH,LOW,CLOSE` | 1 139 | 56 796 | 25/11 | 25/11 22:31 UTC |

- **C1** tenu 7/7. **C2** tenu 7/7 (260 lignes : 0 illisible, 0 doublon, ordre croissant).
- **C3** tenu : à la lecture, la dernière séance close est le 27/11 (séance écourtée,
  close dix minutes plus tôt), la précédente le 25/11 — c'est ce que portent les
  sept fichiers. Publication observée pour le 25/11 : 1 h 16 après la clôture
  (six fichiers), 5 h pour le SKEW. **Une seule lecture** : ce délai n'est pas une règle.
- **C4** : le VIX porte une ligne au **26/11** (Thanksgiving, pas de séance `XCBF`),
  les six autres non. Règle écrite : elle n'est pas servie comme clôture. Le VIX
  sert donc le 25/11 (28,29) et non 26,80.
- **C5** tenu : écart 0,00 sur les 5 dates communes (le témoin porte lui aussi le 26/11).
- **C6** tenu : 1,29 s pour les sept à froid. Les fichiers pèsent jusqu'à 475 Ko :
  seules les 300 dernières lignes lues entrent en cache.

## 3. Ce qui en découle

Chaque indice sert sa **clôture** datée (`session_date`), la variation contre la
ligne de séance précédente (`prev_session_date`), `value_kind: "daily_close"`, et
**aucune heure** : les fichiers n'en portent pas. Forme `v2`. Un seul fichier SKEW
nourrit l'indice et l'historique annuel : 9 requêtes à froid au lieu de 10.

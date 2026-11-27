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

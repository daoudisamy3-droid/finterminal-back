# D112 — Devises : une cotation datée du dimanche matin

Mesuré le **dimanche 2026-12-06 à 07:27 UTC**, depuis le pilote local, sur les
dix paires de `YAHOO_FOREX` (cotation officielle et barres d'une heure sur un
mois : quatre week-ends complets, du 06/11 au 30/11). Rejouable :

    python -m scripts.measure_devises_dimanche --fetch   # relit Yahoo, fige le JSON
    python -m scripts.measure_devises_dimanche           # relit le gel

Gel : `docs/phase0/devises-dimanche.json`. Les critères sont dans l'en-tête du
script, commités (`6029ea1`) avant la première lecture ; l'amendement qui les
suit a été écrit **après**, et c'est dit.

## Ce qui est mesuré

| | résultat |
|---|---|
| fuseau servi par Yahoo | `Europe/London`, 10 / 10 |
| S1 cotations datées d'un dimanche | **1 / 10** : `GBPUSD=X`, 1,2988 à 02:48:12 UTC, soit **21:48 le samedi à New York**, avant la réouverture |
| S1 cotations datées d'un samedi | 5 / 10 (`USDCAD`, `AUDUSD`, `NZDUSD`, `EURJPY`, `EURCHF`), déjà écartées par D103 |
| S3 écart de la cotation de dimanche à T' (vendredi, barre de 21:00 UTC) | **+0,005 %** (1,2988 contre 1,29874) |
| S2 une barre dans l'heure qui suit la réouverture (dimanche 17:00 New York) | **0 / 40** week-ends × paires : la première barre de la semaine est toujours celle du **lundi 00:00 UTC** |
| barres entre la clôture du vendredi et la réouverture | 0 à 2 par week-end, toutes le **vendredi** 22:00 et 23:00 UTC (déjà connues de D103) |
| S2' barres datées d'un samedi ou d'un dimanche à Londres | **0 / 40** |

## Critère d'origine : S2 échoue, et pourquoi

S2 voulait voir la réouverture du dimanche dans les barres de Yahoo. Elle n'y est
pas : sur quarante week-ends, Yahoo ne publie aucune barre entre le dimanche
17:00 et le dimanche 19:00 à New York. S2 ne dit donc rien de l'heure de
réouverture du marché ; il dit que cette source ne la montre pas.

## Amendement (écrit après lecture)

S2' : zéro barre datée d'un samedi ou d'un dimanche (heure de Londres) sur chaque
week-end et chaque paire. **Passe, 0 / 40.** La cotation de `GBPUSD` du dimanche
matin n'appartient à aucune séance que la source publie ; comme la cotation du
samedi (D103), sa date est fausse, et son cours ne l'est que d'un cheveu ce
jour-là, sans que rien ne dise d'avance quelle paire déraillera la semaine
suivante.

## Règle appliquée

- cotation officielle datée d'un dimanche et horodatée **avant 17:00 à New
  York** : même traitement qu'un samedi (D103) — écartée, nommée dans
  `discarded_quote` avec la date du dimanche, cours = T', variation `null`,
  `weekend_quote_discarded` ; les lignes du week-end sont retirées de la courbe ;
- à partir de 17:00 à New York le dimanche, rien ne change (test à 22:00:00 UTC) ;
- caches `markets` `v5` et `portfolio/macro_context` `v5`.

Vérifié en direct par le service après le code (dimanche, vers 07:45 UTC) :
`GBP/USD` sert 1,29874 daté du 04/12 à 21:00 UTC, variation `null`,
`discarded_quote` daté du 06/12 ; la courbe finit sur 1,29712 puis 1,29874 (le
dimanche n'y compte plus comme une séance). Les neuf autres paires sont
identiques à ce que servait la production à 07:30 UTC.

## Ce que ça ne fait pas

- la fenêtre du dimanche **22:00 à 00:00 UTC** (marché rouvert, aucune barre
  Yahoo) n'est pas mesurée : à relever un dimanche soir après 22:00 UTC par
  `python -m scripts.measure_devises_dimanche --fetch` ; les cotations de cette
  fenêtre restent servies telles quelles ;
- les cotations du **vendredi après 17:00** à New York (`EUR/USD` à 22:29 UTC
  ce jour-là) ne sont pas visées : datées du vendredi, leur écart à T' n'est
  pas mesuré ici ;
- le taux du portefeuille (`portfolio_fx_eurusd`) lit une autre route : il
  servait 1,0829543 daté du vendredi 22:29 UTC, pas de cotation de week-end ce
  matin ;
- le repli TwelveData et `ticker_ohlcv` ne sont pas visés (comme D103).

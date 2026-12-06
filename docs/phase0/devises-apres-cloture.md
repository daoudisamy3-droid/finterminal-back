# D115 — Devises : une cotation du vendredi soir, après la clôture hebdomadaire

Mesuré le **dimanche 2026-12-06 à 12:50 UTC**, depuis le pilote local, sur les
dix paires de `YAHOO_FOREX` (cotation officielle, barres d'une heure sur un
mois : quatre vendredis complets, du 06/11 au 27/11 ; et `.info` de
`EURUSD=X`, la cotation du portefeuille). Rejouable :

    python -m scripts.measure_devises_apres_cloture --fetch   # relit Yahoo, fige le JSON
    python -m scripts.measure_devises_apres_cloture           # relit le gel

Gel : `docs/phase0/devises-apres-cloture.json`. Les critères sont dans l'en-tête
du script, commités et poussés (`5c5e7a6`) avant la première lecture ; aucun
amendement.

## Ce qui est mesuré

| critère | résultat | verdict |
|---|---|---|
| A1 points publiés après le vendredi 17:00 à New York, écart à T' | **40** points sur 37 paires-semaines sur 40 (22:00 et 23:00 UTC) ; **19 / 40 à \|écart\| ≥ 0,02 %**, jusqu'à **0,0875 %** (`EURGBP` le 06/11, `NZDUSD` le 27/11) | passe |
| A2 cotations officielles datées d'un vendredi, à partir de 17:00 | **2 / 10** : `EURUSD` 1,083 à 22:29:10 UTC (−0,0066 % de T' 1,08307), `EURGBP` 0,8336 à 22:28 (+0,0024 % de T') | passe |
| B semaine (lundi à jeudi) : clôture de 17:00 contre la dernière barre du jour à Londres (23:00) | médiane de \|écart\| de **0,023 à 0,062 %** ; **10 / 10** paires ≥ 0,02 % | passe |
| P portefeuille : `.info` de `EURUSD=X` contre T' | 1,0829543 à 22:29:10 UTC, **−0,0108 %** | échoue (< 0,02 %) |

`USDJPY` et `USDCHF` sont datées du vendredi **21:59** UTC (16:59 à New York),
avant la clôture : non visées. Les six autres sont datées du week-end, déjà
écartées par D103 et D112.

## Règle appliquée (A1 et A2 passent)

- **change seulement** (`instrument_type: CURRENCY`, la seule famille mesurée) :
  une cotation datée d'un vendredi et horodatée **à partir de 17:00 à New
  York** suit la règle du samedi (D103) — écartée, nommée dans
  `discarded_quote` avec la date du vendredi, cours = T' (dernière barre d'une
  heure commencée avant 17:00), variation `null`, `weekend_quote_discarded` ;
- avant 17:00, rien ne change (test à 21:59:59 UTC) ; un jeudi soir non plus ;
- un contrat à terme ou un indice garde sa cotation du vendredi : non mesurés ;
- cache `markets` `v6`. `portfolio/macro_context` ne lit ni paire ni change :
  pas de changement de version.

Vérifié en direct par le service après le code (dimanche vers 13:10 UTC, sans
cache) : `EUR/USD` sert 1,0830716 daté du 04/12 à 21:00 UTC, variation `null`,
`discarded_quote` 1,083 daté du 04/12 ; `EUR/GBP` 0,83358 de même. Les huit
autres paires servent ce que servait la règle de D112.

## Ce que ça ne fait pas

- **la ligne du jour en semaine** (B passe) : de 17:00 à New York à minuit à
  Londres, la cotation officielle remplace la ligne du jour, alors que les
  jours précédents sont pris à 17:00 ; le marché y est ouvert, le cours servi
  reste le spot. Ligne à part de la file (D116) ;
- **le portefeuille** (P échoue) : `portfolio_fx_eurusd` garde la cotation
  `.info` du vendredi 22:29 UTC, à 0,011 % de T', sous le seuil fixé. Repris
  par D119, dont les lectures du dimanche passent le seuil
  (`change-portefeuille-weekend.md`) ;
- le repli TwelveData et `ticker_ohlcv` ne sont pas visés (comme D103, D112).

# D59 — Marchés : variations fausses et cours de la veille

Mesuré le **2026-11-28 vers 02:10 UTC** (samedi, toutes places fermées), depuis
le pilote local, sur les **32 symboles** des trois instantanés (13 indices,
10 paires, 9 matières premières). Rejouable :

    python -m scripts.measure_marches_variation --fetch   # relit Yahoo, fige le JSON
    python -m scripts.measure_marches_variation           # relit le gel

Gel : `docs/phase0/marches-variation.json` (cinq dernières lignes brutes de
`history(period="1y")`, `history_metadata`, `.info`, par symbole).

## Critères fixés avant la lecture

- **C1** cours en retard : dernière clôture non `NaN` ≠ `regularMarketPrice` de `.info` (> 0,05 %).
- **C2** veille fausse : avant-dernière clôture non `NaN` ≠ `regularMarketPreviousClose` (> 0,05 %).
- **C3** séance absente : dernière ligne antérieure à la date de `regularMarketTime` dans le fuseau de la place.
- **R1** règle candidate : cours et veille lus dans `history_metadata`, retenue si elle s'accorde à `.info` à 0,05 % sur chaque symbole.

## Résultat

| | symboles touchés |
|---|---|
| C1 cours en retard | **14 / 32** |
| C2 veille fausse | **17 / 32** |
| C3 séance absente | **7 / 32** |
| R1 retenue | **oui, 32 / 32** |

Trois causes distinctes, toutes dans l'historique quotidien de Yahoo :

1. **Séance du jour absente (7 indices hors États-Unis)** : `^FCHI`, `^GDAXI`,
   `^FTSE`, `^STOXX50E`, `^N225`, `^HSI` s'arrêtent au 26 ; `^KS11` a une ligne
   du 27 en `NaN`, que le code écartait. `^GDAXI` servait 25 215,52 (+2,08 %,
   la séance du 26) pour 25 441,24 (+0,90 %) à la cotation.
2. **Jour férié sans ligne (8 matières premières sur 9)** : aucune ligne le 26
   (Thanksgiving), donc l'avant-dernière ligne est le 25. `BZ=F` : −3,98 %
   (contre 94,61 du 25) pour **+0,22 %** (contre 90,64 du 26) ; `NG=F` +6,79 %
   pour −4,57 %. `CL=F` s'accordait : sa veille officielle (83,68) est la clôture
   du 25. Le changement d'échéance, soupçonné par la ligne D59, n'est **pas**
   la cause mesurée ici.
3. **Barre du jour non arrêtée (paires de change)** : la ligne du 27 de
   `EURUSD=X` vaut 1,09721, la cotation 1,09385 ; +0,02 % servi pour −0,33 %.

## Règle retenue (R1)

`history_metadata` porte `regularMarketPrice`, `previousClose`,
`regularMarketTime` et `exchangeTimezoneName`, égaux à `.info` sur 32 symboles
sur 32. **Coût nul** : `fast_info.currency`, que le code lisait déjà, appelle
`get_history_metadata()`, qui télécharge cette requête `5d`/`1h` (yfinance
0.2.66, `scrapers/history.py:537`).

- le cours officiel **remplace** la ligne de sa séance (date locale de la
  place) ou **s'y ajoute** ; la série (5 jours, 1 mois, YTD, 52 semaines,
  sparkline) finit donc au cours servi ;
- la variation se calcule contre `previousClose` seulement ; absente, `null`
  avec `change_unavailable_reason` ;
- `price_date` (date locale) et `price_time` (UTC) disent de quand date le cours.

Vérifié après le code, contre Yahoo, par le service lui-même : **32 / 32** à
moins de 0,02 point de la variation de la cotation, cours égal.

## Ce que ça ne fait pas

- `get_yahoo_quote` (historique 5 jours, `closes[-2]`), lu par
  `/portfolio/macro-context`, garde le même raccourci : non touché ici, à
  prendre en ligne à part.
- Le repli TwelveData ne porte pas `price_date` (clés absentes, pas fabriquées).

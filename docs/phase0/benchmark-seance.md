# D91 — Le portefeuille de vendredi comparé à l'indice de jeudi

Mesuré le **2026-12-05 entre 03:53 et 03:57 UTC** (samedi, toutes places
fermées), depuis le pilote local. Rejouable :

    python -m scripts.measure_benchmark_seance --fetch   # relit Yahoo, fige le JSON
    python -m scripts.measure_benchmark_seance           # relit les gels

Gels : `docs/phase0/benchmark-seance.json` (dix séances quotidiennes et
métadonnées de cotation de `ISDW.L` et des cinq symboles du portefeuille) et
`docs/phase0/benchmark-seance-servi.json` (champs recopiés du MCP :
`portfolio_benchmark` v3, `ticker_quote("ISDW.L")`, `price_priced_at` de
`portfolio_summary`).

## Critères fixés avant la lecture

- **C1** les points reportés du payload servi sont des jours sans séance XLON,
  sauf ceux que la règle de D90 nomme en retard.
- **C2** sur le gel, la ligne d'`ISDW.L` du jour de valorisation n'a pas de
  clôture alors que XLON a coté (le défaut est reproduit).
- **C3** la cotation officielle de l'indice est datée (heure de Londres) du jour
  de valorisation, et postérieure à la clôture **publiée** de XLON ce jour-là.
- **C4** sur chaque symbole dont la ligne quotidienne de la date de cotation a
  une clôture, la cotation officielle lui est égale à 0,05 % près.
- **C5** chaque ligne du portefeuille est valorisée par une cotation datée du
  jour de valorisation.

## Résultat : les cinq tiennent

| | mesure |
|---|---|
| C1 | 5 points reportés : **4 fériés** de Londres (06/04, 04/05, 25/05, 31/08) et **1 retard** (04/12) |
| C2 | ligne du 04/12 : `close: null`, XLON a coté |
| C3 | 64,23 à **16:35:17 UTC**, clôture publiée XLON **16:30 UTC** |
| C4 | RIO, EOG, TMDX, TTAN : cotation = clôture, écart **0,00000 %** ; ISDW.L et AIXA.DE non jugés (ligne du 04 encore sans clôture) |
| C5 | les six lignes valorisées au 04/12 (16:35 UTC pour Francfort, 21:00 UTC pour New York) |

Ce qu'en tirait le payload servi :

| | indice | écart portefeuille − indice |
|---|---|---|
| servi (clôture du 03/12 reportée) | 310,72 € | **12,04 €** |
| cotation officielle du 04/12 | 305,81 € | **16,95 €** |

Le taux de change de la valeur terminale (1,08295) est relu dans le payload,
pas supposé.

Les places européennes sont en retard, pas New York : à 03:54 UTC, les quatre
lignes américaines avaient leur clôture du 04 ; `ISDW.L` et `AIXA.DE` non.

## Décision

**Comparer les deux côtés au prix du même jour, par la cotation officielle.**
Le côté portefeuille est déjà aux cotations du 04 (C5) : le ramener à la
dernière séance commune obligerait à abandonner la valeur terminale de
`/summary`, que le benchmark lit au lieu de la recalculer. Côté indice, la
cotation n'est retenue que si elle :

1. est un prix de marché horodaté (`regularMarketPrice`), jamais le repli
   `previousClose` qui date la veille ;
2. est datée du jour de valorisation ;
3. est postérieure à la clôture **publiée** de XLON ce jour-là
   (`exchange_calendars`, séances écourtées comprises).

Elle ne remplace jamais une clôture que la série a écrite. Faute de cotation
recevable, la clôture de la veille reste reportée et le payload le dit :
`session_check.close_behind: true` ; un férié de Londres sort
`exchange_had_session: false`, `close_behind: false`.

## Ce que ça ne fait pas

- `portfolio_performance` compare toujours un TWR au 04 à un indice plat ce
  jour-là (`coverage.pending_tail_sessions: 1`) : ligne D91-2 de la file.
- La règle C4 est mesurée sur quatre titres américains et une séance ; la
  cotation de Londres elle-même n'a pas pu être recoupée à sa clôture écrite
  (la ligne était vide). À relire quand Yahoo l'aura écrite :
  `python -m scripts.measure_benchmark_seance --fetch`, ligne `ISDW.L` de C4.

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
  jour-là (`coverage.pending_tail_sessions: 1`) : ligne D91-2 de la file,
  traitée ci-dessous.

## D91-2 — la performance, relue le 2026-12-05 à 06:16 UTC

Au MCP (`portfolio_performance` v4, `portfolio_history`, `ticker_ohlcv`,
`ticker_quote`), samedi, toutes places fermées :

| | servi |
|---|---|
| `as_of` | 2026-12-04 |
| TWR du portefeuille | 35,48 % |
| TWR de l'indice | 17,42 % (`carried_forward_sessions` 5) |
| `active_gap_pp` | **18,06** |
| `coverage.pending_tail_sessions` / `relative.pending_tail_sessions` | 1 / 1 |
| point du 04/12 de la courbe | `stale_lines: ["AIXA", "AIXA.DE"]` |
| ligne du 04/12, `AIXA.DE` / `ISDW.L` | `Close: null`, volume 730 107 / 17 076 |
| cotation officielle, `AIXA.DE` / `ISDW.L` | 28,68 (−2,81 %) à 16:35:11 / 64,23 (−1,58 %) à 16:35:17 |

**Le retard est des deux côtés.** Contrairement à `/benchmark`, dont le côté
portefeuille est la valeur de `/summary` aux cotations du jour, la performance
compose des CLÔTURES des deux côtés : le 04, elle prenait la séance des lignes
américaines, Xetra reporté (AIXA et AIXA.DE, environ un quart du portefeuille),
contre un indice entièrement reporté.

Prendre la cotation officielle pour l'indice seul ôterait le −1,58 % de
l'indice et garderait le report d'AIXA (−2,81 %) : le biais changerait de
côté sans disparaître. Pour la porter des deux côtés, il faudrait la porter
dans la courbe de `/history`, que le pont et la contribution relisent et
vérifient : un autre chantier.

**Décision** : la comparaison entière (TWR, indice, pont, contribution)
s'arrête à la dernière séance où ni une ligne ni l'indice n'attend sa
clôture, au calendrier publié de sa place (`settled_session`). Le 04/12 en
sort ; il revient de lui-même dès que la source l'écrit. Un férié n'est pas
un retard ; un trou au milieu de la série de l'indice (une clôture
postérieure existe) non plus ; une place que le dépôt ne tabule pas
(Londres pour une ligne) est nommée dans `lines_not_checked` et ne retire
rien. Forme v5 : `session_check`, et `as_of` qui peut reculer.

Ce que ça coûte : pendant le retard, la performance ne montre pas la séance
des lignes américaines du 04 (déjà écrite). C'est le prix de deux TWR
comparables ; le XIRR de `money_weighted`, lui, reste aux cotations du jour.
- La règle C4 est mesurée sur quatre titres américains et une séance ; la
  cotation de Londres elle-même n'a pas pu être recoupée à sa clôture écrite
  (la ligne était vide). À relire quand Yahoo l'aura écrite :
  `python -m scripts.measure_benchmark_seance --fetch`, ligne `ISDW.L` de C4.

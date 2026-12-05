# Phase 0 de D99 — le consensus des titres suivis

Protocole écrit **avant** toute lecture de Yahoo.

## Point de départ (MCP, 2026-12-05)

- `ticker_estimate_revisions` : `series: []`, `no_capture_in_window` sur `NAVN`
  (10 j), `ARDX` (10 j), `MPWR` (5 j).
- Liste suivie (`watchlist`, 15:27 UTC), 7 titres : `NAVN`, `6525.T`, `RS`,
  `MPWR`, `KEX`, `ARDX`, `TTAN`.
- Positions ouvertes (`portfolio_summary`) : `RIO`, `AIXA`, `EOG`, `TMDX`,
  `AIXA.DE`, `TTAN`.
- Passage du job `estimates` du 04/12 (`/health`) : 22:00:25 → 22:00:43, 18 s.

## Règle du doublon, fixée avant lecture

La liste des positions reste exactement ce qu'elle est (y compris la double
capture `AIXA` / `AIXA.DE` qui existe déjà). Un titre suivi ne s'ajoute que si
son **symbole de cotation** (`resolve_quote_ticker`) n'est pas déjà celui d'une
position ni d'un titre suivi déjà ajouté. `TTAN`, détenu et suivi, n'est donc
capturé qu'une fois ; un `AIXA` suivi pendant qu'`AIXA.DE` est détenu, aucune.

## Critères

| | critère | seuil |
|---|---|---|
| C1 | titres ajoutés qui rendent au moins une ligne (`status: ok`) par le chemin du job (`fetch_yfinance_payload` + `rows_from_yfinance`) | au moins 1 ; chaque titre non servi est nommé avec son statut et reste une ligne de capture, jamais une valeur |
| C2 | identité : `symbol_matches` sur chaque ligne écrite | aucune ligne `false` |
| C3 | durée ajoutée au passage (somme des lectures des titres ajoutés) | ≤ 60 s |
| C4 | appels FMP ajoutés | 0 (la jambe FMP n'est pas touchée ; prouvé par test) |

C1 ou C2 manqué : pas de code, la ligne passe `BLOQUÉ`. C3 manqué : le coût est
écrit et la ligne se redécoupe.

## Résultat (lu le 2026-12-05 à 15:27 UTC, `scripts/measure_consensus_suivis.py`, gel `consensus-suivis.json`)

Ajoutés : `6525.T`, `ARDX`, `KEX`, `MPWR`, `NAVN`, `RS`.

- C1 : **6 sur 6 servis**, deux exercices chacun (7 à 15 analystes).
- C2 : aucune identité fausse.
- C3 : **4,9 s** lues depuis le poste, sur un passage de 18 s en production.
- C4 : la jambe FMP reçoit la même liste (test hors réseau).

Ce que la mesure ne dit pas : le coût d une liste suivie pleine (100 titres,
plafond de la route). Au rythme mesuré (0,4 à 2,5 s par titre) il se compte en
minutes, dans les 2 h qui séparent 22:00 de minuit UTC.

# D143-2 — les mouvements du jour montrent-ils une veille américaine non divisée ?

## Critères, écrits le 2026-12-11 vers 13:35 UTC, avant toute lecture du jour

Panel : les regroupements américains du calendrier (`markets_splits_calendar`,
lu au MCP à 13:08 UTC) datés du 11/12 : `BLNK` (1 pour 30), `CETX` (1 pour 6),
`CYPH` (1 pour 10), `JDZG` (1 pour 20), `MYSZ` (1 pour 2). Réserve, si moins de
cinq lignes sont jugées : celles du 14/12 (`HESAY`, `RYET`, `VRAX`, `ZCMD`),
lues le 14/12 après l'ouverture.

Lecture : `ticker_quote` au MCP (D143-1 en ligne), après l'ouverture de New York
(14:30 UTC).

- **Ligne jugée** : `priced_at` ≥ 14:30 UTC le jour de la division, et
  `previous_close_check.status` vaut `split_adjusted` ou
  `previous_close_not_split_adjusted` avec `split_day` de ce jour.
- **Un seul** `previous_close_not_split_adjusted` : la règle R1 s'applique aux
  lignes de `markets_movers` qui ont une division au calendrier.
- **Zéro sur cinq lignes jugées au moins** : la ligne se ferme sans code.
- **Moins de cinq lignes jugées** : pas de verdict, la réserve du 14/12 complète.
- Garde contre un « zéro » par aveuglement : une ligne `no_recent_split` ou
  `unverifiable` dont la variation servie vaut le rapport de la division à 10
  points près est comptée comme un cas manqué, et la ligne ne se ferme pas.

## Lectures


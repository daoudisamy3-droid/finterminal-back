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

`ticker_quote` au MCP, le 2026-12-11 vers 14:41 UTC, onze minutes après
l'ouverture (`market_state` `REGULAR` partout).

| titre | cours | veille servie | variation | rapport lu par la source | statut |
|---|---|---|---|---|---|
| `BLNK` | 5,6052 | 5,994 | −6,49 % | 1 pour 30 | `split_adjusted` |
| `CETX` | 2,015 | 1,992 | +1,15 % | 1 pour 6 | `split_adjusted` |
| `CYPH` | 11,03 | 11,80 | −6,53 % | 1 pour 10 | `split_adjusted` |
| `JDZG` | 1,61 | 1,44 | +11,64 % | 1 pour 20 | `split_adjusted` |
| `MYSZ` | 1,75 | 1,87885 | −6,86 % | 1 pour 2,65 | `split_adjusted` |

## Verdict

**Cinq lignes jugées sur cinq, zéro veille non divisée : D143-2 se ferme sans
code.** La garde contre l'aveuglement ne se déclenche pas (aucun `no_recent_split`
ni `unverifiable`).

`MYSZ` : le calendrier annonçait 1 pour 2, le plan de divisions de la source dit
0,377 (1 pour 2,65). Sa veille servie, 1,87885, est la clôture du 10/12 de sa
propre série quotidienne (`ticker_ohlcv`, 1,8788) : la variation est cohérente.
Lequel des deux rapports est le bon n'est pas cherché ici.

**Limite** : cinq regroupements d'un seul jour, aucune division américaine dans le
sens inverse. Le défaut de D143-0 a été vu au Vietnam, à Istanbul et en Inde, pas
aux États-Unis ; `ticker_quote` garde sa garde sur toutes les places.


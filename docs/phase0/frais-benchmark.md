# D38 — les frais annoncés par la comparaison à l'ETF halal

Lu au MCP le 2026-11-27 à 05:12 UTC ; rejouable par
`python scripts/measure_frais_benchmark.py`.

| | phrase servie par `portfolio_benchmark` | `portfolio_summary.totals` |
|---|---|---|
| frais | 11,99 € | 13,99 € |
| acheté brut | 327,94 € | 419,38 € |
| part | 3,66 % | 3,33 % |

La phrase était une chaîne de `CAVEATS`, écrite par `#70` (2026-08-23).

**Décision** : les trois nombres viennent de `summary["totals"]`, que le service
lisait déjà pour la valeur finale — aucun second calcul des frais. Un total
`null` (change inconnu) retire les chiffres et garde la réserve.

**Pas de changement de forme** : mêmes champs, 4 réserves, `shape_version` reste
`v3` ; le payload est reconstruit à chaque appel, aucune clé de cache à bumper.

**Cherché au passage** : aucune autre phrase servie ne porte un montant du
compte. Deux notes figent un nombre qui n'en est pas un : le rapport net/brut
d'AIXTRON (73,2 %, une retenue allemande) et la part des dix premières lignes de
l'ETF (36,43 %, `benchmark_composition`) — celle-ci peut vieillir avec le fonds,
non vérifiée ici.

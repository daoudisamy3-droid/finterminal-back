# R25 — l'écart à la moyenne 5 ans du pétrole, recoupé

Mesuré le 2026-11-28. `EIA_API_KEY` est posée en production :
`energy_petroleum_status` (MCP) sert le bloc `seasonal` en `ok` sur sept séries,
alors que la file disait encore la ligne en attente de la clé.

Rejouer : `python -m scripts.measure_eia_saisonnier` (hors réseau, sur le gel) ;
`--fetch` retélécharge. Sources sans clé : les trois CSV du rapport
(`ir.eia.gov/wpsr/`) et l'historique hebdomadaire public de chaque série
(`www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=<série>&f=W`).

## Résultat : 7 séries sur 7, les trois critères

| série | moyenne servie | recalculée | observations |
|---|---|---|---|
| brut commercial (M bbl) | 432,5422 | 432,5422 | 264 / 264 |
| Cushing (M bbl) | 25,1331 | 25,1331 | 264 / 264 |
| essence (M bbl) | 212,4648 | 212,4648 | 264 / 264 |
| distillats (M bbl) | 113,6007 | 113,6007 | 264 / 264 |
| production (kb/j) | 12 804,2 | 12 804,2 | 264 / 264 |
| importations nettes de brut (kb/j) | 2 381,8 | 2 381,8 | 264 / 264 |
| raffinage (%) | 90,63 | 90,63 | 264 / 264 |

La valeur courante du rapport égale aussi, à la même date (2026-11-20), celle de
l'historique public : unités et facteur 1 000 sont justes. Les noms de route v2
(`petroleum/stoc/wstk`, `petroleum/sum/sndw`) sont donc vérifiés.

## Limites

- Les valeurs servies sont recopiées d'une réponse MCP arrivée en ligne
  (`eia-saisonnier-servi.json`).
- La règle de moyenne n'est pas rejugée : elle moyenne les deux ou trois relevés
  à ± 7 jours de la date, par année, puis les cinq années. Le commentaire du code
  disait « un relevé par année » : faux, corrigé. La règle servie (`method`) était
  déjà juste.
- **L'écran n'affiche pas ces chiffres** : le front lit `value`, que ce bloc ne
  porte pas (`five_year_average`, `deviation`, `deviation_pct`). Ligne F29.

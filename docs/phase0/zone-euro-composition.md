# D55 — la zone euro lue par le tableau de bord

Mesuré le 2026-11-27 à 21:50 UTC, à la BCE, depuis le poste. Rejouable :
`python -m scripts.measure_zone_euro_composition`, gel dans
`zone-euro-composition.json`.

| code | PIB (glissement annuel) | chômage |
|---|---|---|
| `I8` | 1996-Q1 → 2024-Q1 | 404 |
| `I9` (lu jusqu'ici, 20 pays) | 1996-Q1 → **2026-Q1** (0,49) | 2000-01 → 2026-09 (6,6) |
| `I10` (21 pays) | 1996-Q1 → **2026-Q3** (1,30) | 2000-01 → 2026-09 (6,5) |
| `U2` (composition changeante) | 404 | 1995-01 → 2026-09 (6,5) |

La BCE nomme les codes dans `TITLE_COMPL` des séries de chômage : « Euro area
20 (fixed composition) as of 1 January 2023 », « Euro area 21 (fixed
composition) as of 1 January 2026 ». Les séries de PIB ne le portent pas.

**Retenu : `I10` pour les deux.** Même profondeur d'historique que `I9`, aucune
période perdue, et les deux indicateurs d'activité parlent de la même zone.
`U2` suivrait seul les élargissements, mais il n'existe pas pour le PIB sous
cette clé, et son historique de chômage change de périmètre en route (jusqu'à
0,6 point d'écart avec `I9`).

`I10` n'est pas une révision de `I9` : sur les 121 trimestres communs, le PIB
diffère de 0,04 point en moyenne et 0,29 au plus ; le chômage de 0,06 en
moyenne et 0,3 au plus. Les valeurs passées affichées bougent donc aussi.

**Ce que ça ne ferme pas** : au prochain élargissement, `I10` se figera comme
`I9`. Rien ne le détecte ; la date servie à côté de la valeur est le seul signe.

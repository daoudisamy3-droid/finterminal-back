# D101 — l'âge des listes d'exclusion : la plus récente ou la plus ancienne ?

Rejouable : `python -m scripts.measure_exclusions_fraicheur` (hors réseau, gel
`exclusions-fraicheur.json`). La première lecture date de l'ajout de la ligne
(2026-12-05, ~16:11 UTC) : les critères ci-dessous sont écrits après elle.

## 1. Mesure (MCP, 2026-12-05 ~17:20 UTC)

| grandeur | valeur |
|---|---|
| `health.freshness.exclusions` | `snapshot_date` 2026-12-05, `age_days` 0, `stale` false (seuil 10 j) |
| âge par `max(last_checked_on)` | 0 j — c'est la valeur servie |
| âge par `min(last_checked_on)` | **27 j** |
| source au-delà du seuil | `ohchr` seule, vérifiée le 2026-11-08, `unreachable` (403) |
| six autres sources | vérifiées le 2026-12-05 |
| `exclusions_check.coverage` | 7 sur 7, `verdict_is_complete` true, aucune date |
| passage du job | `failed`, code 1 |

Sources retirées du code : aucune. `git log -p` sur `exclusion_sources.py` ne
montre que les sept ajouts de `#178`. La lecture filtre quand même sur
`SOURCE_KEYS` : une ligne d'état restée en base après un retrait ne daterait pas
le bloc pour toujours. La table de production elle-même n'est pas lisible d'ici.

## 2. Ce qui est décidé

- Le bloc `/health` prend la date de la source la **moins** récemment vérifiée,
  et nomme les sources au-delà du seuil (`sources_overdue`).
- Une source du code sans aucune date de vérification : nommée
  (`sources_never_checked`), et le bloc ne se dit pas frais (`stale: null`,
  `source_never_checked`) tant qu'aucune autre ne le rend déjà périmé.
- `coverage` de `exclusions_check` gagne `sources_not_reverified`.
  `verdict_is_complete` et la liste servie ne changent pas.
- Le planificateur garde `max` : il répond à « le job a-t-il tourné ? ».

## 3. Ce que ça déplace

`stale` passe de `false` à `true` tant que l'OHCHR répond 403. Pas d'alerte de
plus au surveillant : le passage étant `failed`, il sort déjà `PASSAGE EN ÉCHEC`,
lu avant la péremption.

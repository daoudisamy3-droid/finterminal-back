# Mesure — le `min` d'`universe`, et qui peut le rajeunir (2026-11-09)

`python -m scripts.measure_universe_min_tranche`, lecture seule, provenance `financedatabase`.

**Tranche entretenue la plus vieille : 2026-08-02**, 99 jours — c'est elle que `/health` sert en `slices.oldest`, donc elle qui portera le rouge.
**4 ligne(s)** portent `github_commit_never_updated` : `/health` les range déjà dans `abandoned_slices`, hors du `min` servi.
**Sur les seules lignes confirmées par la dernière ingestion : 2026-10-06**, 34 jours (121600 lignes).

**4225 lignes** réparties sur 3 tranche(s) ne sont JAMAIS confirmées par une ingestion : l'amont ne les publie plus, donc aucun `refresh_universe` ne les atteint.

| tranche | source | lignes | jamais confirmées | dernière confirmation | places | âge (j) |
|---|---|---:|---:|---|---:|---:|
| 2026-06-02 | `github_commit_never_updated` | 4 | 4 | — | 3 | 160 |
| 2026-08-02 | `github_commit` | 2785 | 2785 | — | 46 | 99 |
| 2026-08-07 | `github_commit` | 263 | 263 | — | 10 | 94 |
| 2026-09-13 | `github_commit` | 1177 | 1177 | — | 2 | 57 |
| 2026-10-06 | `github_commit` | 2 | 0 | 2026-11-08 | 2 | 34 |
| 2026-10-09 | `github_commit` | 404 | 354 | 2026-10-11 | 20 | 31 |
| 2026-10-10 | `github_commit` | 1048 | 1017 | 2026-10-11 | 22 | 30 |
| 2026-10-11 | `github_commit` | 1036 | 0 | 2026-11-08 | 35 | 29 |
| 2026-10-12 | `github_commit` | 68 | 0 | 2026-11-08 | 3 | 28 |
| 2026-10-13 | `github_commit` | 24341 | 0 | 2026-11-08 | 46 | 27 |
| 2026-10-20 | `github_commit` | 9493 | 0 | 2026-11-08 | 12 | 20 |
| 2026-10-25 | `github_commit` | 1599 | 0 | 2026-11-08 | 1 | 15 |
| 2026-11-08 | `github_commit` | 86081 | 0 | 2026-11-08 | 19 | 1 |

## La tranche du 2026-08-02, par place

| place | lignes | jamais confirmées |
|---|---:|---:|
| VIE | 459 | 459 |
| MIL | 334 | 334 |
| LSE | 224 | 224 |
| CPH | 193 | 193 |
| PNK | 166 | 166 |
| NYQ | 119 | 119 |
| NZE | 105 | 105 |
| SGO | 102 | 102 |
| MEX | 97 | 97 |
| TLV | 96 | 96 |
| JNB | 84 | 84 |
| AMS | 78 | 78 |
| PAR | 76 | 76 |
| MUN | 67 | 67 |
| BER | 66 | 66 |
| SAO | 59 | 59 |
| NSE | 51 | 51 |
| BUE | 49 | 49 |
| ASX | 47 | 47 |
| BRU | 44 | 44 |
| KSC | 38 | 38 |
| LIS | 35 | 35 |
| CCS | 34 | 34 |
| VAN | 20 | 20 |
| STU | 18 | 18 |
| FRA | 17 | 17 |
| TWO | 16 | 16 |
| DUS | 12 | 12 |
| HKG | 9 | 9 |
| TOR | 8 | 8 |
| SHZ | 7 | 7 |
| IOB | 6 | 6 |
| ATH | 6 | 6 |
| AQS | 5 | 5 |
| STO | 5 | 5 |
| HEL | 5 | 5 |
| SHH | 4 | 4 |
| NGM | 4 | 4 |
| GER | 4 | 4 |
| SES | 4 | 4 |
| NCM | 3 | 3 |
| CNQ | 3 | 3 |
| PRA | 2 | 2 |
| EBS | 2 | 2 |
| NEO | 1 | 1 |
| TLO | 1 | 1 |

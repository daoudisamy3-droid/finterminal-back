# Prime de risque implicite du S&P 500 — classeur mensuel de Damodaran, novembre 2026

- **URL** : <https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx>
- **Téléchargé le** : 2026-11-21 vers 05:45 UTC, depuis le poste (HTTP 200, 47 651 octets)
- **SHA-256** : `dbada71c8bcd309c8199c49540d17c9d943cf238e29a7effb7aef508829b6288`
- **Date que le document se donne** : dernière ligne de la feuille `Last 12 months data` au **2026-11-01**
- **Lu par** : `python -m scripts.measure_equity_risk_premium --file <classeur>` — recoupement des
  deux feuilles passé (mois présent dans `Historical ERP`, S&P 500 concordant à moins d'un point).
- Le classeur n'est pas déposé : il est republié chaque mois sous la même adresse, et seules les lignes
  ci-dessous sont utilisées.

## Transcription de la feuille `Last 12 months data` (seuls passages utilisés)

| Date | S&P 500 | 10-year US Treasury | ERP |
|---|---|---|---|
| 2025-11-01 | 6 840,2 | 4,11 % | 3,95 % |
| 2025-12-01 | 6 849 | 4,02 % | 3,99 % |
| 2026-01-01 | 6 846 | 4,18 % | 4,23 % |
| 2026-02-01 | 6 939 | 4,26 % | 4,25 % |
| 2026-03-01 | 6 879 | 3,95 % | 4,37 % |
| 2026-04-01 | 6 528 | 4,32 % | 4,77 % |
| 2026-05-01 | 7 209 | 4,40 % | 4,36 % |
| 2026-06-01 | 7 580 | 4,44 % | 4,31 % |
| 2026-07-01 | 7 499 | 4,45 % | 4,20 % |
| 2026-08-01 | 7 490 | 4,74 % | 4,23 % |
| 2026-09-01 | 7 686 | 4,75 % | 4,09 % |
| 2026-10-01 | 7 652 | 5,29 % | 3,70 % |
| **2026-11-01** | **7 580** | **4,94 %** | **3,79 %** |

La ligne du 2026-09-01 est **identique** à celle lue le 2026-09-18 et servie jusqu'ici
(4,09 %, 7 686, 4,75 %) : aucune révision rétroactive, seul le mois courant manquait.

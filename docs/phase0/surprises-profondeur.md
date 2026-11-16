# Phase 0 — R17 : la profondeur de l'historique des surprises

Mesuré le 2026-11-16 par le pilote local. Rejouable (réseau requis) :
`python -m scripts.measure_surprises_profondeur` (sortie
`docs/phase0/surprises-profondeur.json`).

## 1. Le symptôme, sur le payload servi

`ticker_earnings_surprises("EOG")` (MCP, 2026-11-16) : 24 lignes, de 2021-02-25
à 2027-02-23 — six ans. La route passe par `get_earnings_dates`, qui lisait la
**propriété** `Ticker.earnings_dates`, laquelle ne demande que 12 trimestres.

## 2. Ce que rend `get_earnings_dates(limit=40)`

| titre | lignes `limit=12` | lignes `limit=40` | plus ancienne |
|---|---|---|---|
| EOG | 25 | **50** | 2014-11-04 |
| NVO | 25 | **50** | 2009-01-29 |
| AIXA.DE | 25 | **50** | 2014-10-28 |
| AAPL | 25 | **50** | 2014-10-20 |
| CRWD | 25 | 31 | 2019-07-18 (introduction en bourse) |
| RIO | 12 | 12 | 2002-01-31 (Yahoo ne sert que 12 dates, clairsemées) |

Les lignes à venir (BPA publié `null`) restent distinguées du publié : EOG, 49
publiés sur 50.

## 3. `earnings_history`

Quatre lignes pour EOG, zéro pour RIO : plus court que la source ci-dessus et
déjà contenu dans celle-ci (mêmes BPA réels et estimés, EOG 2026-09-30 : 4,87
contre 4,45). **Écarté** : rien à y gagner.

## 4. Décision

`get_earnings_dates` passe à `limit=40` (`EARNINGS_DATES_LIMIT`). Forme du
payload inchangée, seule la profondeur change ; la clé de cache
`earnings_dates_v2` n'est pas renommée (les entrées de 25 lignes expirent sous
24 h). RIO reste à 12 dates : limite de la source, rien n'est fabriqué.

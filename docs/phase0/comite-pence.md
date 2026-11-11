# Phase 0 du lot 11c-2b — la reconstruction pence tranche-t-elle un verdict ?

Mesuré le 2026-11-11 à 00:10 UTC, par le MCP FinTerminal (`ticker_ohlcv`,
`1day`, RIO.L), seule sortie réseau de la session. Points figés :
`docs/phase0/comite-pence.json`. Rejouer : `python -m scripts.measure_comite_pence`
(sortie 0 : les trois tiennent).

## La question

Le comité tranche un rendement total par le RAPPORT de deux clôtures
(`committee_resolution.resolve_total_return`). Sur une ligne cotée en
sous-unité, la série servie est RECONSTRUITE (`rebuilt_from_close_and_dividends`),
et la garde de 11c-2a la refusait tant que ce rapport n'était pas mesuré.

## Ce que le payload dit, et ce qu'il ne dit pas

`source: "yfinance"`, bloc `adjustment_rule` avec `minor_unit_applies: true`,
mais **pas de `applied`** sur `1day` : la route ne connaît pas la devise de
cotation dans sa réponse. Conséquence pour le passage : la règle se lit sur la
devise de `get_info`, et **une devise absente refuse le verdict** (sinon la
règle par défaut écrirait `source_adj_close` sur une série reconstruite).

## Les trois mesures

| propriété | mesure | résultat |
|---|---|---|
| fenêtre | 7 séances figées, lues dans `6mo` (1er point 2026-05-11, 1 coupon) et `1y` (1er point 2025-11-10, 2 coupons) | **0 différence au bit près** ; rendement total 2026-07-15 → 2026-10-15 : **+0,772795 %** dans les deux |
| futur | coupon fictif de 200 p le 2026-11-09, après la fin, sur la vraie `total_return_levels` | rapport **1,007874717626** avant et après |
| unité | clôture servie la veille du détachement (2026-08-12) : 7 368,3382 ; coupon 156,6618 p | clôture brute impliquée **7 525,0000 p** (un cours rond) ; le défaut de la source aurait donné 7 369,8725 |

Le coupon antérieur du 2026-03-05 (191,77 p), présent dans `1y` seulement, ne
déplace aucun niveau postérieur : c'est ce qui rend la fenêtre sans effet.

## Ce que ça tranche

La règle `rebuilt_from_close_and_dividends` s'ouvre dans la garde
(`committee_verdicts.ACCEPTED_ADJUSTMENT_RULES`). `dividend_unadjusted_close`
(intraday) reste refusée : elle n'ajuste aucun dividende.

## Limites

- un seul titre en GBp ; ZAc et ILA suivent la même fonction mais n'ont pas été
  relus ici ;
- 7 points figés sur ~128 séances communes, pas la série entière.

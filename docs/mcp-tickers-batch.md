# Lot 4 — `tickers_batch`, un outil ticker sur plusieurs symboles

Décision prise le 2026-11-09 sur la Phase 0 du lot 0
(`docs/phase0/equipe-fonds.md` §1 et §2, `docs/phase0/equipe-fonds-mesures.json`).

## Ce qui est tranché

- **Un seul outil, paramétré par le nom de l'outil ticker** (`tool`, `symbols`).
  Chaque élément de `results` est la réponse INCHANGÉE de l'outil nommé : sa
  description reste le contrat. Trente-trois jumeaux `*_batch` auraient recopié
  trente-trois descriptions.
- **Un plafond de titres PAR OUTIL**, `min(204 800 // pire_cas, 10)`, où
  `pire_cas` est le plus lourd de deux chiffres : le pire poids d'UN titre sur
  le panel de dix (Phase 0, 2026-10-25) et le pire cas que la description de
  l'outil écrit déjà, quand il est plus lourd.
- **Borné à 10** : le panel compte dix titres. Au-delà, le plafond serait une
  extrapolation (`ticker_analyst_grades` « tiendrait » 2 844 titres).
- **Refus avant tout appel**, jamais de troncature : outil non mesuré ou tenant
  moins de deux titres (`tool_not_batchable`), liste vide (`no_symbols`), liste
  trop longue (`too_many_symbols`). Un ensemble qui dépasse malgré tout le
  plafond est refusé en entier (`payload_too_large`).
- **Séquentiel**, comme la mesure du comité (46,7 s à chaud pour 370 appels).
  Un parallélisme changerait la pression sur les quotas amont sans mesure.
- **Paramètres par défaut** de l'outil, toujours.

## Ce que la vérification a trouvé, et qu'aucun test ne voyait

Le panel de dix titres n'a pas vu les plus longs historiques. Trois
descriptions du dépôt documentent un pire cas au défaut plus lourd que lui :

| outil | panel | description | plafond au panel | plafond retenu |
|---|---:|---:|---:|---:|
| `ticker_quality` | 74 518 o | 169 Ko | 2 | **1 → refusé** |
| `ticker_shareholder_returns` | 31 712 o | 54 Ko | 6 | **3** |
| `ticker_valuation_bands` | 28 649 o | 39 Ko | 7 | **5** |

Le refus global aurait arrêté un lot trop lourd, mais le plafond annoncé
aurait été faux. Un test vérifie que chaque chiffre repris est encore écrit
dans la description d'où il vient.

## Plafonds servis

10 pour 22 outils ; 9 `short_interest` ; 7 `risk_metrics`,
`ownership_filings` (26 Ko depuis `block_changes`, R16-1b) ; 5
`valuation_bands`, `fundamentals`, `dcf`, `estimate_revisions`,
`analyst_actions` ; 3 `shareholder_returns`, `implied_volatility` ; 2
`fundamentals_long`. Refusés : `ohlcv`, `filings`, `insiders`, `quality`,
`filings_search`.

## Ce que ça ne fait pas

- aucun paramètre par titre (période, horizon, échéance) ;
- aucun parallélisme ;
- aucun calcul sur les réponses : pas de comparaison, pas de classement.

# Phase 0 — ce que rend un outil quand aucune source ne répond (D67)

Mesuré le 2026-11-28 vers 16:10 UTC au MCP de production, sur `ZZZZQQ`
(symbole inexistant).

| outil | réponse |
|---|---|
| `ticker_dividends_splits` | **404** « Ticker ZZZZQQ introuvable » |
| `ticker_fundamentals` | 200, **`source: "yfinance"`**, `income`, `balance_sheet`, `cashflow` = `{}` |
| `ticker_earnings_surprises` | 200, **`source: "yfinance"`**, `data: []` |
| `ticker_holders` | 200, **`source: "yfinance"`**, listes vides, valeurs `null` |
| `ticker_quote` | 200, `source: "none"`, `data: []` (la phrase partagée est juste) |

Sources en panne, sur les vraies routes avec des doublures qui lèvent
(`tests/test_reponse_sans_source.py`, rejouable) : `fundamentals`,
`dividends-splits` et `earnings-surprises` rendent **503**, **404** quand les
sources disent le ticker introuvable. Elles passent par `try_sources`, qui lève ;
les autres familles de l'avertissement passent par `try_sources_chain` (ou, pour
`analyst-grades`, par leur propre `except`), qui rend 200 vide.

## Ce que ça a tranché

La phrase « Rend 200 avec `data` vide quand aucune source ne répond » était
fausse sur **quatre** descriptions, pas une. Elles disent maintenant leur propre
contrat. La phrase partagée ne dit plus que `ticker_profile` et `ticker_peers`
sont les « seuls » à rendre un 404 : `ticker_dividends_splits` en rend un.

## Trouvé au passage, non traité (D68)

`app/services/holders.py` : `_fetch_yfinance_block` avale les exceptions, puis
`get_holders` met le payload en cache sans condition pour `CACHE_TTL["holders"]`.
Une panne de Yahoo serait donc servie comme des listes vides pendant tout ce
délai. Lu dans le code, non observé en production.

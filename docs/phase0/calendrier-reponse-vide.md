# D87 — « aucune date annoncée » servi comme une panne

Mesuré le 2026-12-04.

## Ce que la production sert (MCP, vers 14:52 UTC)

| appel | réponse |
|---|---|
| `watchlist_calendar`, ligne `ARDX` | `single_source`, `single_source_cause: other_route_unavailable` ; route `earnings_calendar` en `source: none`, `unavailable_reason: source_unavailable`, `skipped_sources: {}` ; l'autre route (yfinance) date 2027-02-18 |
| `ticker_earnings_calendar("ARDX")` | `source: none`, `data: []` |
| `ticker_earnings_calendar("KEX")` | `source: finnhub`, deux dates (2027-01-27, 2027-04-28) |

## La chaîne, hors réseau (`python -m scripts.measure_calendrier_reponse_vide`)

Vrai `FinnhubClient` derrière un transport simulé, vraie chaîne, vrai
`route_outcome`. Critère fixé avant lecture : réponse vide et erreur sortent sous
deux raisons différentes. Avant correctif, code de sortie 1 :

| scénario | source | raison | attendu |
|---|---|---|---|
| Finnhub liste vide, FMP refuse | `none` | `source_unavailable` | **`not_published`** |
| Finnhub liste vide, FMP absent | `none` | `source_unavailable` | **`not_published`** |
| Finnhub liste vide, FMP vide | `fmp` | `not_published` | `not_published` |
| Finnhub HTTP 500, FMP refuse | `none` | `source_unavailable` | `source_unavailable` |
| Finnhub HTTP 429, FMP refuse | `none` | `source_unavailable` | `source_unavailable` |
| Finnhub clé absente, FMP refuse | `none` | `source_unavailable` | `source_unavailable` |
| Finnhub 200 sans `earningsCalendar`, FMP refuse | `none` | `source_unavailable` | `source_unavailable` |

2 écarts sur 7 : `calendar_route_sources` changeait la liste vide en `None`
(`or None`) pour passer à FMP, et la réponse se perdait si FMP ne rendait rien.
Après correctif : 0 écart, code de sortie 0.

## La décision

La source qui a répondu vide rend `EmptyAnswer([])` : `try_sources_chain` essaie
la suivante, et ne revient à cette réponse que si aucune ne fait mieux. La route
`/earnings-calendar` de la fiche **change aussi** (même chaîne) : dans ce cas
elle sert `source: finnhub`, `data: []` au lieu de `source: none`. Le front lit
les lignes et non la source (`extractNextEarningsV2`, `useEarningsFallback`) :
lu dans le code, son affichage ne bouge pas.

## Non mesuré

Que Finnhub réponde **vide** pour `ARDX` plutôt qu'en erreur : pas de clé sur le
poste, et la production sert les deux cas sous la même étiquette. C'est la
relecture au MCP après déploiement qui le dira : `ARDX` passe en
`other_route_not_published` si la réponse est vide, reste en
`other_route_unavailable` si Finnhub est en erreur — et ce serait alors juste.
Le cache Finnhub dure 1 h.

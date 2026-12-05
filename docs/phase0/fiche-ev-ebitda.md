# D93 — EV/EBITDA sur la fiche synthèse quand l'EBITDA est négatif

Mesuré le 2026-12-05 vers 09:40 UTC au MCP (`ticker_ratios`), sur les positions
ouvertes et la watchlist. Gel : `fiche-ev-ebitda.json` ; rejouer :
`python -m scripts.measure_fiche_ev_ebitda`.

| | titres |
|---|---|
| lus | 12 |
| EBITDA servi nul ou négatif | 3 (`TTAN`, `NAVN`, `ARDX`) |
| dont multiple servi quand même | 3 sur 3 (−121,06 ; −44,045 ; −26,122) |
| multiple négatif sur EBITDA positif | 0 |

## Décision

La fiche rend `valuation.ev_ebitda` à `null` avec `non_positive_ebitda` quand
`data.amounts.ebitda` **servi** est nul ou négatif. EBITDA non servi : rien ne
change. La retenue de devise (D13) garde sa raison. `ticker_ratios` est
inchangé : la fiche choisit, elle ne réécrit pas l'outil.

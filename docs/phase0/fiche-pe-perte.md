# D95 — P/E vide sur la fiche synthèse d'une société en perte

Mesuré le 2026-12-05 vers 11:45 UTC au MCP (`ticker_ratios`) sur les positions
ouvertes, la watchlist et le premier pair de chacun. Gel :
`fiche-pe-perte.json` ; rejouer : `python -m scripts.measure_fiche_pe_perte`.

Règle fixée avant lecture (ligne D95) : P/E absent **et** marge nette ≤ 0 →
`non_positive_earnings` ; marge absente ou positive → raison inchangée.

| | titres |
|---|---|
| lus | 22 |
| P/E absent | 6 (`TTAN`, `NAVN`, `ARDX`, `AXGN`, `BGL`, `OLMA`) |
| dont marge nette ≤ 0 | 6 sur 6 |
| dont marge positive ou absente | 0 |
| P/E servi avec une marge ≤ 0 | 0 |

## Limite

`BGL` et `OLMA` sont à une marge de **0** exactement (sans chiffre d'affaires
publié par la source) ; leur EBITDA servi est négatif (−18,1 M $ et −252,3 M $),
la raison est juste sur ces deux cas. Une société sans chiffre d'affaires mais
bénéficiaire sans P/E servi serait mal nommée : aucune dans ce gel.

## Décision

La fiche rend `valuation.pe_trailing` avec `non_positive_earnings` dans le cas
de la règle. Aucune valeur changée. La retenue de devise (D13) garde sa raison.
`pe_forward` n'est pas touché. `ticker_ratios` est inchangé. `shape_version` 4.
La fiche n'a pas de cache propre : aucune clé à relever.

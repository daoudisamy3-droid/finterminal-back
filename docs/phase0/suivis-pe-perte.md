# D96 — P/E vide dans les titres suivis pour une société en perte

Mesuré le 2026-12-05 à 12:33 UTC sur le relevé `.info` de yfinance (celui que
`get_quote_snapshot` met en cache), poste local, panel de D95. Gel :
`suivis-pe-perte.json` ; rejouer : `python -m scripts.measure_suivis_pe_perte`
(`--fetch` pour relire la source).

Règle de départ (ligne D96) : celle de D95 — P/E absent **et** perte établie ;
`not_published` conservé quand elle ne l'est pas. La preuve est choisie ici.

| | titres |
|---|---|
| lus | 21 (`AIXA`, forme du portefeuille, illisible sans résolution ; `AIXA.DE` lu) |
| P/E absent | 6 (`TTAN`, `NAVN`, `ARDX`, `AXGN`, `BGL`, `OLMA`) |
| dont `trailingEps` ≤ 0 | 6 sur 6 (−0,23 à −2,40) |
| dont `profitMargins` ≤ 0 | 6 sur 6, dont `BGL` et `OLMA` à **0** exactement |
| P/E servi avec un BPA ou une marge ≤ 0 | 0 |

## Décision

La preuve est `trailingEps` : c'est le dénominateur du ratio. La marge de D95
tombe juste sur ce panel mais vaut 0 sur les deux titres sans revenu (limite
nommée par `fiche-pe-perte.md`). P/E absent et BPA servi ≤ 0 →
`non_positive_earnings` ; BPA absent ou positif → `not_published`. Aucune valeur
changée. `shape_version` `v3`. Aucune clé de cache à relever : la raison se
déduit du blob brut à chaque requête.

## Ce que ça ne fait pas

La fiche synthèse (D95) garde sa preuve par la marge : elle relit
`ticker_ratios`, qui ne sert pas le BPA. Aucun désaccord entre les deux preuves
sur les 21 titres. L'écran Watchlist du front ne connaît pas la raison neuve :
il écrit « raison non servie » jusqu'à F69.

# D98 — la source des parts détenues sur la fiche synthèse

Mesuré le 2026-12-05 par le MCP (`ticker_tear_sheet` v5 et `ticker_holders`),
gel `source-actionnaires.json`, rejoué par
`python -m scripts.measure_source_actionnaires`.

| titre | enveloppe de `ticker_holders` | source écrite sur la fiche | source du champ (`aggregate.sources`) |
|---|---|---|---|
| `EOG` | `sec_bulk` | `sec_bulk` (2 cases) | `yfinance` (2 cases) |
| `TTAN` | `sec_bulk` | `sec_bulk` (2 cases) | `yfinance` (2 cases) |
| `AIXA.DE` | `yfinance` | `yfinance` (2 cases) | `yfinance` (2 cases) |

**4 cases fausses sur 6**, toutes sur les titres américains : l'enveloppe nomme
la source du SIGNAL (la variation du nombre d'institutions, jeux 13F de la
SEC), pas celle des deux pourcentages, lus chez Yahoo.

**Tranché** : les concepts `institutions_pct` et `insiders_pct` prennent la
source de leur champ. Un champ absent n'a pas de source (`null`), règle de
`holders.build_payload`. `tools.ticker_holders.source` reste celle de
l'enveloppe. Aucun champ ajouté ni retiré : `shape_version` reste 5.

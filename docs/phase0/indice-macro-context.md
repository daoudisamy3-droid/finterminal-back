# D39 — trois lignes détenues sur six sans indice de comparaison

Mesuré le 2026-11-27 (05:21 UTC). Rejouer :
`python -m scripts.measure_indice_macro_context` (hors réseau, sur
`indice-macro-context.json`) ; `--freeze` relit `market` chez Yahoo.

## Constat

`portfolio_macro_context` rendait `index_ref: null` sur `TMDX`, `AIXA.DE` et
`TTAN`. La route ne lisait que `PORTFOLIO_INDEX_MAPPING`, tenu à la main.
`ticker_risk_metrics("AIXA.DE")` servait au même moment `^GDAXI`
(`portfolio_mapping`, clé `AIXA`).

## Ce que la règle existante donne

| ligne | `market` | liste seule | règle de `risk-metrics` |
|---|---|---|---|
| `RIO` | `us_market` | `^FTSE` | `^FTSE` (`portfolio_mapping`) |
| `AIXA` | `de_market` | `^GDAXI` | `^GDAXI` (`portfolio_mapping`) |
| `EOG` | `us_market` | `^GSPC` | `^GSPC` (`portfolio_mapping`) |
| `TMDX` | `us_market` | — | `^GSPC` (`market_rule`) |
| `AIXA.DE` | `de_market` | — | `^GDAXI` (`portfolio_mapping`) |
| `TTAN` | `us_market` | — | `^GSPC` (`market_rule`) |

Les trois indices déjà servis ne changent pas ; les trois absents sortent.

## Ce qui est fait

La route appelle `select_benchmark`, la fonction de `risk-metrics`, sur le
symbole de cotation. `market` n'est demandé que pour une ligne absente de la
liste. La réponse porte `index_selection`. `market` illisible ou non tabulé :
`index_ref: null`. Clé de cache `v2`.

## Limites

- Les matières premières restent la liste manuelle : aucune règle publiée ne les
  attribue.
- `RIO` reste face au FTSE 100 (choix manuel antérieur), non rouvert ici.

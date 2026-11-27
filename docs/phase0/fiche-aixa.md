# D51 — la fiche d'une ligne détenue sous sa forme portefeuille

## Mesuré au MCP le 2026-11-27 (17:05 puis 17:20 UTC)

- `ticker_profile("AIXA")` : 404 « Ticker AIXA introuvable » ; `ticker_ohlcv`,
  `ticker_volatility` et `ticker_tear_sheet` de même.
- `ticker_tear_sheet("AIXA.DE")` : 24 concepts servis sur 26, huit outils en 200.
- `ticker_halal_status("AIXA")` : 200, `never_verified` — rangé sous la forme
  saisie.

La cause est celle de `identite_symbole.md` §3.3 : la table de `ticker_mapping`
existe, les routes de la fiche ne la suivaient pas.

## Relevé des routes `/ticker/{symbol}/…`

- **Traduites** (cotation, FMP / yfinance / TwelveData / Finnhub, ou la table
  `universe` pour les pairs) : la liste `MARKET_FAMILIES` de
  `app/quote_symbol.py`.
- **Forme détenue** : ce qui est rangé en base (`halal`, `estimate-revisions`,
  qui lit déjà les deux formes, `islamic-funds`, qui lit l'ISIN saisi,
  `presented-statements`, `revenue-segments`, `tenk-sections`,
  `fails-to-deliver`) et les documents SEC / FINRA (`governance` et
  `earnings-documents` portent en plus un bloc rangé en base).

Un test exige que toute route soit dans une des deux listes.

## Ce que ce lot ne fait pas

- Les documents SEC / FINRA de `AIXA` répondent comme avant.
- Aucune règle de suffixe : une autre ligne européenne saisie sans son suffixe
  s'ajoute à la table à la main.
- Le portefeuille sert deux lignes du même ISIN, `AIXA` et `AIXA.DE`
  (`portfolio_summary`, `concentration.by_isin.merged`) : `transactions` n'est
  pas touchée.

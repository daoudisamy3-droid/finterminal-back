# Inventaire de l'existant

Fichier GÉNÉRÉ par `python -m scripts.inventory` — ne pas l'éditer.
La prochaine exécution d'un travail se lit sur `/api/v1/health`.

| Famille | Nombre |
|---|---|
| Routes HTTP | 159 |
| Outils MCP (`list_tools()`) | 138 |
| Modules de `app/services/` | 180 |
| Travaux planifiés (`app/services/scheduled_refresh.py`) | 20 |
| Tables (`app/db/models.py`) | 43 |
| Modules sans fiche de décision (`docs/*.md`) | 103 |

## Routes HTTP

| Chemin | Méthode | Module |
|---|---|---|
| `/` | GET | `app.main` |
| `/api/v1/agenda` | GET | `app.routes.agenda` |
| `/api/v1/exclusions/check` | GET | `app.routes.exclusions` |
| `/api/v1/exclusions/sources` | GET | `app.routes.exclusions` |
| `/api/v1/exclusions` | GET | `app.routes.exclusions` |
| `/api/v1/fund/book` | GET | `app.routes.fund` |
| `/api/v1/fund/committee/ranking` | GET | `app.routes.fund` |
| `/api/v1/fund/committee/scores` | GET | `app.routes.fund` |
| `/api/v1/fund/committee` | GET | `app.routes.fund` |
| `/api/v1/fund/proposals` | GET | `app.routes.fund` |
| `/api/v1/fund/scorecard` | GET | `app.routes.fund` |
| `/api/v1/goal/simulate` | GET | `app.routes.goal` |
| `/api/v1/health` | GET | `app.routes.health` |
| `/api/v1/macro/cftc/positioning` | GET | `app.routes.macro` |
| `/api/v1/macro/commodities/pink-sheet/definitions` | GET | `app.routes.macro` |
| `/api/v1/macro/commodities/pink-sheet/series` | GET | `app.routes.macro` |
| `/api/v1/macro/commodities/pink-sheet` | GET | `app.routes.macro` |
| `/api/v1/macro/energy/gas-storage` | GET | `app.routes.macro` |
| `/api/v1/macro/energy/petroleum` | GET | `app.routes.macro` |
| `/api/v1/macro/eu/curve` | GET | `app.routes.macro` |
| `/api/v1/macro/eu/dashboard` | GET | `app.routes.macro` |
| `/api/v1/macro/eu/series/{series_key}` | GET | `app.routes.macro` |
| `/api/v1/macro/fomc/meetings/{meeting_date}` | GET | `app.routes.macro` |
| `/api/v1/macro/fomc/meetings` | GET | `app.routes.macro` |
| `/api/v1/macro/geopolitical-risk` | GET | `app.routes.macro` |
| `/api/v1/macro/portwatch/chokepoints` | GET | `app.routes.macro` |
| `/api/v1/macro/portwatch/ports/{port_id}` | GET | `app.routes.macro` |
| `/api/v1/macro/primary-dealers/positions` | GET | `app.routes.macro` |
| `/api/v1/macro/soma/holdings` | GET | `app.routes.macro` |
| `/api/v1/macro/us/calendar` | GET | `app.routes.macro` |
| `/api/v1/macro/us/curve` | GET | `app.routes.macro` |
| `/api/v1/macro/us/dashboard` | GET | `app.routes.macro` |
| `/api/v1/macro/us/extended` | GET | `app.routes.macro` |
| `/api/v1/macro/us/gdpnow` | GET | `app.routes.macro` |
| `/api/v1/macro/us/net-liquidity` | GET | `app.routes.macro` |
| `/api/v1/macro/us/regime/inflation-liquidity` | GET | `app.routes.macro` |
| `/api/v1/macro/us/regime/stress` | GET | `app.routes.macro` |
| `/api/v1/macro/us/revisions/{series_key}` | GET | `app.routes.macro` |
| `/api/v1/macro/us/series/search` | GET | `app.routes.macro` |
| `/api/v1/macro/us/series/{series_key}` | GET | `app.routes.macro` |
| `/api/v1/markets/commodities` | GET | `app.routes.markets` |
| `/api/v1/markets/forex` | GET | `app.routes.markets` |
| `/api/v1/markets/indices` | GET | `app.routes.markets` |
| `/api/v1/markets/industries/{key}` | GET | `app.routes.discovery` |
| `/api/v1/markets/ipo-calendar` | GET | `app.routes.markets` |
| `/api/v1/markets/movers` | GET | `app.routes.discovery` |
| `/api/v1/markets/news` | GET | `app.routes.markets` |
| `/api/v1/markets/sector-fundamentals` | GET | `app.routes.discovery` |
| `/api/v1/markets/sector-performance` | GET | `app.routes.discovery` |
| `/api/v1/markets/sectors/{key}` | GET | `app.routes.discovery` |
| `/api/v1/markets/sectors` | GET | `app.routes.discovery` |
| `/api/v1/markets/sessions` | GET | `app.routes.markets` |
| `/api/v1/markets/splits-calendar` | GET | `app.routes.markets` |
| `/api/v1/markets/valuation-history` | GET | `app.routes.discovery` |
| `/api/v1/markets/volatility` | GET | `app.routes.markets` |
| `/api/v1/morning-note` | GET | `app.routes.morning` |
| `/api/v1/portfolio/benchmark/composition` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/benchmark/sector-gaps` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/benchmark` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/capital-gains` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/dca/projection` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/dca/target` | PUT | `app.routes.portfolio` |
| `/api/v1/portfolio/dca` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/dividends/by-country` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/dividends/calendar` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/dividends/unrecorded` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/fx/eurusd` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/halal-etf-costs` | GET | `app.routes.halal_etf_costs` |
| `/api/v1/portfolio/history` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/import` | POST | `app.routes.portfolio` |
| `/api/v1/portfolio/isin/{isin}` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/macro-context` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/order-ticket` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/performance` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/risk` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/sizing` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/stress/historical` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/summary` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/tax-sheet` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/transactions/bulk` | POST | `app.routes.portfolio` |
| `/api/v1/portfolio/transactions/{tx_id}` | DELETE | `app.routes.portfolio` |
| `/api/v1/portfolio/transactions/{tx_id}` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/transactions/{tx_id}` | PUT | `app.routes.portfolio` |
| `/api/v1/portfolio/transactions` | GET | `app.routes.portfolio` |
| `/api/v1/portfolio/transactions` | POST | `app.routes.portfolio` |
| `/api/v1/portfolio/watchlist/calendar` | GET | `app.routes.watchlist` |
| `/api/v1/portfolio/watchlist/chart` | GET | `app.routes.watchlist` |
| `/api/v1/portfolio/watchlist/filings` | GET | `app.routes.watchlist` |
| `/api/v1/portfolio/watchlist/metrics` | GET | `app.routes.watchlist` |
| `/api/v1/portfolio/watchlist/{symbol}` | DELETE | `app.routes.watchlist` |
| `/api/v1/portfolio/watchlist` | GET | `app.routes.watchlist` |
| `/api/v1/portfolio/watchlist` | POST | `app.routes.watchlist` |
| `/api/v1/research/signals/{acronym}` | GET | `app.routes.research` |
| `/api/v1/research/signals` | GET | `app.routes.research` |
| `/api/v1/screener/global/options` | GET | `app.routes.screener_global` |
| `/api/v1/screener/global` | GET | `app.routes.screener_global` |
| `/api/v1/screener/insider-cluster-buys` | GET | `app.routes.screener` |
| `/api/v1/screener/options` | GET | `app.routes.screener` |
| `/api/v1/screener` | GET | `app.routes.screener` |
| `/api/v1/search` | GET | `app.routes.discovery` |
| `/api/v1/short-positions/aggregated` | GET | `app.routes.short_positions` |
| `/api/v1/ticker/{symbol}/all` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/also-viewed` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/analyst-actions` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/analyst-estimates` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/analyst-grades` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/calendar-dates` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/comment-letters` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/cost-of-capital` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/dcf` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/dividends-splits` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/earnings-calendar` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/earnings-documents` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/earnings-surprises` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/equity-valuation` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/estimate-revisions` | GET | `app.routes.estimate_revisions` |
| `/api/v1/ticker/{symbol}/fails-to-deliver` | GET | `app.routes.fails_to_deliver` |
| `/api/v1/ticker/{symbol}/filing-alerts` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/filings/search` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/filings` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/fundamentals/long` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/fundamentals/quarters` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/fundamentals/ttm` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/fundamentals` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/governance` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/growth-estimates` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/halal` | GET | `app.routes.halal` |
| `/api/v1/ticker/{symbol}/holders` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/implied-volatility` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/insiders` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/intraday-volatility` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/islamic-funds` | GET | `app.routes.islamic_funds` |
| `/api/v1/ticker/{symbol}/news` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/off-exchange` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/ohlcv` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/ownership-filings` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/peers` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/presented-statements` | GET | `app.routes.presented_statements` |
| `/api/v1/ticker/{symbol}/price-target` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/profile` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/quality` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/quote` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/ratios` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/recommendations` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/relative-valuation` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/revenue-segments` | GET | `app.routes.revenue_segments` |
| `/api/v1/ticker/{symbol}/risk-metrics` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/shareholder-returns` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/short-interest` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/short-volume` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/tear-sheet` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/technicals` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/tenk-sections` | GET | `app.routes.tenk_sections` |
| `/api/v1/ticker/{symbol}/valuation-bands` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/volatility-cones` | GET | `app.routes.ticker` |
| `/api/v1/ticker/{symbol}/volatility` | GET | `app.routes.ticker` |
| `/authorize/consent` | GET | `app.routes.oauth_consent` |
| `/authorize/consent` | POST | `app.routes.oauth_consent` |
| `/health` | GET | `app.main` |

## Outils MCP (`list_tools()`)

| Outil | Module |
|---|---|
| `agenda` | `app.mcp_tools_data` |
| `cftc_positioning` | `app.mcp_tools_data` |
| `commodities_pink_sheet_definitions` | `app.mcp_tools_data` |
| `commodities_pink_sheet_series` | `app.mcp_tools_data` |
| `commodities_pink_sheet` | `app.mcp_tools_data` |
| `energy_gas_storage` | `app.mcp_tools_data` |
| `energy_petroleum_status` | `app.mcp_tools_data` |
| `exclusions_check` | `app.mcp_tools_data` |
| `exclusions_list` | `app.mcp_tools_data` |
| `exclusions_sources` | `app.mcp_tools_data` |
| `fund_book` | `app.mcp_tools_data` |
| `fund_committee_ranking` | `app.mcp_tools_data` |
| `fund_committee_scores` | `app.mcp_tools_data` |
| `fund_committee` | `app.mcp_tools_data` |
| `fund_proposals` | `app.mcp_tools_data` |
| `fund_scorecard` | `app.mcp_tools_data` |
| `goal_simulator` | `app.mcp_tools_data` |
| `health` | `app.mcp_server` |
| `macro_calendar` | `app.mcp_tools_data` |
| `macro_chokepoints` | `app.mcp_tools_data` |
| `macro_eu_curve` | `app.mcp_tools_data` |
| `macro_eu_dashboard` | `app.mcp_tools_data` |
| `macro_eu_series` | `app.mcp_tools_data` |
| `macro_fed_holdings` | `app.mcp_tools_data` |
| `macro_fomc_documents` | `app.mcp_tools_data` |
| `macro_fomc_meetings` | `app.mcp_tools_data` |
| `macro_geopolitical_risk` | `app.mcp_tools_data` |
| `macro_port_traffic` | `app.mcp_tools_data` |
| `macro_primary_dealers` | `app.mcp_tools_data` |
| `macro_regime_inflation_liquidity` | `app.mcp_tools_data` |
| `macro_regime_stress` | `app.mcp_tools_data` |
| `macro_us_curve` | `app.mcp_tools_data` |
| `macro_us_dashboard` | `app.mcp_tools_data` |
| `macro_us_extended` | `app.mcp_tools_data` |
| `macro_us_gdpnow` | `app.mcp_tools_data` |
| `macro_us_net_liquidity` | `app.mcp_tools_data` |
| `macro_us_revisions` | `app.mcp_tools_data` |
| `macro_us_search` | `app.mcp_tools_data` |
| `macro_us_series` | `app.mcp_tools_data` |
| `markets_commodities` | `app.mcp_tools_data` |
| `markets_forex` | `app.mcp_tools_data` |
| `markets_indices` | `app.mcp_tools_data` |
| `markets_industry` | `app.mcp_tools_data` |
| `markets_ipo_calendar` | `app.mcp_tools_data` |
| `markets_movers` | `app.mcp_tools_data` |
| `markets_sector_fundamentals` | `app.mcp_tools_data` |
| `markets_sector_performance` | `app.mcp_tools_data` |
| `markets_sector` | `app.mcp_tools_data` |
| `markets_sectors` | `app.mcp_tools_data` |
| `markets_sessions` | `app.mcp_tools_data` |
| `markets_splits_calendar` | `app.mcp_tools_data` |
| `markets_valuation_history` | `app.mcp_tools_data` |
| `markets_volatility` | `app.mcp_tools_data` |
| `portfolio_benchmark` | `app.mcp_tools_data` |
| `portfolio_capital_gains` | `app.mcp_tools_data` |
| `portfolio_dca_projection` | `app.mcp_tools_data` |
| `portfolio_dca` | `app.mcp_tools_data` |
| `portfolio_dividends_by_country` | `app.mcp_tools_data` |
| `portfolio_dividends_calendar` | `app.mcp_tools_data` |
| `portfolio_fx_eurusd` | `app.mcp_tools_data` |
| `portfolio_halal_etf_costs` | `app.mcp_tools_data` |
| `portfolio_historical_stress` | `app.mcp_tools_data` |
| `portfolio_history` | `app.mcp_tools_data` |
| `portfolio_macro_context` | `app.mcp_tools_data` |
| `portfolio_missing_dividends` | `app.mcp_tools_data` |
| `portfolio_order_ticket` | `app.mcp_tools_data` |
| `portfolio_performance` | `app.mcp_tools_data` |
| `portfolio_risk` | `app.mcp_tools_data` |
| `portfolio_sizing` | `app.mcp_tools_data` |
| `portfolio_summary` | `app.mcp_tools_data` |
| `portfolio_tax_sheet` | `app.mcp_tools_data` |
| `portfolio_transactions` | `app.mcp_tools_data` |
| `research_signal` | `app.mcp_tools_data` |
| `research_signals` | `app.mcp_tools_data` |
| `screener_global_options` | `app.mcp_tools_data` |
| `screener_global` | `app.mcp_tools_data` |
| `screener_insider_cluster_buys` | `app.mcp_tools_data` |
| `screener_options` | `app.mcp_tools_data` |
| `screener` | `app.mcp_tools_data` |
| `short_positions_intl` | `app.mcp_tools_data` |
| `symbol_search` | `app.mcp_tools_data` |
| `ticker_also_viewed` | `app.mcp_tools_ticker` |
| `ticker_analyst_actions` | `app.mcp_tools_ticker` |
| `ticker_analyst_estimates` | `app.mcp_tools_ticker` |
| `ticker_analyst_grades` | `app.mcp_tools_ticker` |
| `ticker_calendar_dates` | `app.mcp_tools_ticker` |
| `ticker_comment_letters` | `app.mcp_tools_ticker` |
| `ticker_cost_of_capital` | `app.mcp_tools_ticker` |
| `ticker_dcf` | `app.mcp_tools_ticker` |
| `ticker_dividends_splits` | `app.mcp_tools_ticker` |
| `ticker_earnings_calendar` | `app.mcp_tools_ticker` |
| `ticker_earnings_documents` | `app.mcp_tools_ticker` |
| `ticker_earnings_surprises` | `app.mcp_tools_ticker` |
| `ticker_equity_valuation` | `app.mcp_tools_ticker` |
| `ticker_estimate_revisions` | `app.mcp_tools_ticker` |
| `ticker_fails_to_deliver` | `app.mcp_tools_ticker` |
| `ticker_filing_alerts` | `app.mcp_tools_ticker` |
| `ticker_filings_search` | `app.mcp_tools_ticker` |
| `ticker_filings` | `app.mcp_tools_ticker` |
| `ticker_fundamentals_long` | `app.mcp_tools_ticker` |
| `ticker_fundamentals` | `app.mcp_tools_ticker` |
| `ticker_governance` | `app.mcp_tools_ticker` |
| `ticker_growth_estimates` | `app.mcp_tools_ticker` |
| `ticker_halal_status` | `app.mcp_tools_ticker` |
| `ticker_holders` | `app.mcp_tools_ticker` |
| `ticker_implied_volatility` | `app.mcp_tools_ticker` |
| `ticker_insiders` | `app.mcp_tools_ticker` |
| `ticker_intraday_volatility` | `app.mcp_tools_ticker` |
| `ticker_islamic_funds` | `app.mcp_tools_ticker` |
| `ticker_news` | `app.mcp_tools_ticker` |
| `ticker_off_exchange_volume` | `app.mcp_tools_ticker` |
| `ticker_ohlcv` | `app.mcp_tools_ticker` |
| `ticker_ownership_filings` | `app.mcp_tools_ticker` |
| `ticker_peers` | `app.mcp_tools_ticker` |
| `ticker_presented_statements` | `app.mcp_tools_ticker` |
| `ticker_price_target` | `app.mcp_tools_ticker` |
| `ticker_profile` | `app.mcp_tools_ticker` |
| `ticker_quality` | `app.mcp_tools_ticker` |
| `ticker_quote` | `app.mcp_tools_ticker` |
| `ticker_ratios` | `app.mcp_tools_ticker` |
| `ticker_recommendations` | `app.mcp_tools_ticker` |
| `ticker_relative_valuation` | `app.mcp_tools_ticker` |
| `ticker_revenue_segments` | `app.mcp_tools_ticker` |
| `ticker_risk_metrics` | `app.mcp_tools_ticker` |
| `ticker_shareholder_returns` | `app.mcp_tools_ticker` |
| `ticker_short_interest` | `app.mcp_tools_ticker` |
| `ticker_short_volume` | `app.mcp_tools_ticker` |
| `ticker_tear_sheet` | `app.mcp_tools_ticker` |
| `ticker_technicals` | `app.mcp_tools_ticker` |
| `ticker_tenk_sections` | `app.mcp_tools_ticker` |
| `ticker_valuation_bands` | `app.mcp_tools_ticker` |
| `ticker_volatility_cones` | `app.mcp_tools_ticker` |
| `ticker_volatility` | `app.mcp_tools_ticker` |
| `tickers_batch` | `app.mcp_tools_batch` |
| `watchlist_calendar` | `app.mcp_tools_data` |
| `watchlist_filings` | `app.mcp_tools_data` |
| `watchlist_metrics` | `app.mcp_tools_data` |
| `watchlist` | `app.mcp_tools_data` |

## Modules de `app/services/`

| Module |
|---|
| `app.services.active_contribution` |
| `app.services.agenda` |
| `app.services.alfred_revisions` |
| `app.services.also_viewed` |
| `app.services.analysts` |
| `app.services.atlantafed` |
| `app.services.atm_program` |
| `app.services.audit_trail` |
| `app.services.auditor` |
| `app.services.b3_listed` |
| `app.services.b3_market_cap` |
| `app.services.b3_universe` |
| `app.services.backtest_family` |
| `app.services.benchmark_composition` |
| `app.services.bundesbank` |
| `app.services.calendar_dates` |
| `app.services.canonical_json` |
| `app.services.capital_gains` |
| `app.services.cboe` |
| `app.services.cftc` |
| `app.services.cik_resolution` |
| `app.services.closing_quote` |
| `app.services.comment_letters` |
| `app.services.committee_claims` |
| `app.services.committee_draws` |
| `app.services.committee_pass` |
| `app.services.committee_ranking` |
| `app.services.committee_reading` |
| `app.services.committee_resolution` |
| `app.services.committee_risks` |
| `app.services.committee_scoring` |
| `app.services.committee_verdicts` |
| `app.services.compliance_override` |
| `app.services.cot_positioning` |
| `app.services.cvm_facts` |
| `app.services.dca_projection` |
| `app.services.dcf` |
| `app.services.discovery_metrics` |
| `app.services.dividend_calendar` |
| `app.services.dividend_reconciliation` |
| `app.services.dividends_by_country` |
| `app.services.earnings_documents` |
| `app.services.earnings_routes` |
| `app.services.ecb` |
| `app.services.edgar` |
| `app.services.edgar_smart_money` |
| `app.services.eia` |
| `app.services.eia_energy` |
| `app.services.equity_models` |
| `app.services.estimate_revisions` |
| `app.services.estimates_snapshot` |
| `app.services.eur_equivalent` |
| `app.services.euro_curve` |
| `app.services.euro_curve_service` |
| `app.services.exchange_sessions` |
| `app.services.exclusion_ingest` |
| `app.services.exclusion_sources` |
| `app.services.exclusions` |
| `app.services.fails_to_deliver` |
| `app.services.fama_french` |
| `app.services.fee_schedule` |
| `app.services.filing_alerts` |
| `app.services.filings_search` |
| `app.services.financial_metrics` |
| `app.services.finnhub` |
| `app.services.finra` |
| `app.services.fmp` |
| `app.services.fomc` |
| `app.services.foreign_reports` |
| `app.services.fred` |
| `app.services.fred_search` |
| `app.services.fund_book` |
| `app.services.fund_journal` |
| `app.services.fund_limits` |
| `app.services.fund_scorecard` |
| `app.services.fx` |
| `app.services.gdpnow` |
| `app.services.goal_simulator` |
| `app.services.governance` |
| `app.services.gpr` |
| `app.services.halal_etf_costs` |
| `app.services.halal_status` |
| `app.services.holders` |
| `app.services.info_amounts` |
| `app.services.intraday_volatility` |
| `app.services.isin_ticker` |
| `app.services.islamic_funds` |
| `app.services.listing_metadata` |
| `app.services.macro_enrichment` |
| `app.services.macro_extended` |
| `app.services.macro_inflation_liquidity` |
| `app.services.macro_prewarm` |
| `app.services.macro_regime` |
| `app.services.market_news` |
| `app.services.market_session` |
| `app.services.markets_enrichment` |
| `app.services.mcp_call_log` |
| `app.services.meeting_votes` |
| `app.services.mirr` |
| `app.services.morning_note` |
| `app.services.multpl` |
| `app.services.news_name_search` |
| `app.services.normalize` |
| `app.services.nyfed` |
| `app.services.oauth_provider` |
| `app.services.off_exchange` |
| `app.services.ohlcv_intervals` |
| `app.services.option_chain` |
| `app.services.order_ticket` |
| `app.services.ownership` |
| `app.services.peer_selection` |
| `app.services.performance_bridge` |
| `app.services.pink_sheet` |
| `app.services.portfolio_benchmark` |
| `app.services.portfolio_cash` |
| `app.services.portfolio_dca` |
| `app.services.portfolio_engine` |
| `app.services.portfolio_history` |
| `app.services.portfolio_import` |
| `app.services.portfolio_performance` |
| `app.services.portfolio_service` |
| `app.services.portfolio_stress` |
| `app.services.portwatch` |
| `app.services.presented_statements` |
| `app.services.primary_dealers` |
| `app.services.proxy_contests` |
| `app.services.quality` |
| `app.services.quality_scores` |
| `app.services.rate_limiter` |
| `app.services.ratio_currency` |
| `app.services.reg_sho_daily` |
| `app.services.relative_valuation` |
| `app.services.relative_value` |
| `app.services.research_signals` |
| `app.services.revenue_segments` |
| `app.services.risk` |
| `app.services.risk_metrics` |
| `app.services.scheduled_refresh` |
| `app.services.sec_entity` |
| `app.services.sec_exchange` |
| `app.services.sec_frames` |
| `app.services.sector_distribution` |
| `app.services.sector_performance` |
| `app.services.shelf_registration` |
| `app.services.short_interest` |
| `app.services.short_positions_intl` |
| `app.services.soma` |
| `app.services.split_previous_close` |
| `app.services.split_series` |
| `app.services.spread_edge` |
| `app.services.tax_sheet` |
| `app.services.tear_sheet` |
| `app.services.technicals` |
| `app.services.tenk_sections` |
| `app.services.thirteenf` |
| `app.services.ticker_mapping` |
| `app.services.total_return` |
| `app.services.transactions_contract` |
| `app.services.truncated_history` |
| `app.services.twelvedata` |
| `app.services.valuation` |
| `app.services.var_backtest` |
| `app.services.vix_structure` |
| `app.services.volatility_cones` |
| `app.services.volatility_sizing` |
| `app.services.watchlist` |
| `app.services.watchlist_calendar` |
| `app.services.watchlist_chart` |
| `app.services.watchlist_filings` |
| `app.services.watchlist_metrics` |
| `app.services.worldbank` |
| `app.services.xbrl_facts` |
| `app.services.xbrl_quarters` |
| `app.services.xirr` |
| `app.services.yahoo_discovery` |
| `app.services.yahoo_global_screener` |
| `app.services.yahoo_splits` |
| `app.services.yf_fundamentals` |
| `app.services.yf_ttm` |
| `app.services.yfinance_service` |

## Travaux planifiés (`app/services/scheduled_refresh.py`)

| Travail | Jeu | Cron (UTC) | Où |
|---|---|---|---|
| `estimates` | `analyst_estimates_capture` | `0 22 * * *` | railway |
| `discovery_market` | `discovery_metrics_market` | `0 23 * * 1-5` | railway |
| `b3_market_cap` | `discovery_metrics_market_bvmf` | `30 21 * * 1-5` | railway |
| `universe` | `universe` | `0 1 1 1,4,7,10 *` | railway |
| `thirteenf` | `thirteenf_breadth` | `0 2 12 3,6,9,12 *` | railway |
| `quarterly_bulk` | `financial_metrics` | — | workstation |
| `cvm_bresil` | `cvm_financial_metrics` | `0 3 1 6,12 *` | railway |
| `b3_universe` | `universe_b3_listed` | `0 2 1 * *` | railway |
| `fund_valuation` | `fund_valuation` | `30 23 * * 1-5` | railway |
| `exclusions` | `exclusions` | `0 4 * * 6` | railway |
| `discovery_insiders` | `discovery_metrics_insiders` | `0 5 * * 0` | railway |
| `macro_regime_stress` | `macro_regime_stress` | `0 5 * * 5` | railway |
| `presented_statements` | `presented_statements` | `0 4 * * 0` | railway |
| `fails_to_deliver` | `fails_to_deliver` | `0 5 * * 3` | railway |
| `proxy_contests` | `proxy_contests` | `0 5 * * 4` | railway |
| `foreign_reports` | `foreign_reports` | `0 5 * * 2` | railway |
| `revenue_segments` | `revenue_segments` | `0 5 * * 1` | railway |
| `tenk_sections` | `tenk_sections` | `0 5 * * 6` | railway |
| `watchdog` | `watchdog` | `0 6 * * *` | railway |
| `watchdog_witness` | `watchdog_witness` | `0 12 * * *` | railway |

## Tables (`app/db/models.py`)

| Table | Classe |
|---|---|
| `analyst_estimates_capture` | `AnalystEstimatesCapture` |
| `analyst_estimates_snapshot` | `AnalystEstimatesSnapshot` |
| `audit_chain` | `AuditChain` |
| `committee_claim_draw` | `CommitteeClaimDraw` |
| `committee_claim_risk` | `CommitteeClaimRisk` |
| `committee_claim` | `CommitteeClaim` |
| `committee_draw` | `CommitteeDraw` |
| `committee_risk` | `CommitteeRisk` |
| `committee_verdict` | `CommitteeVerdict` |
| `compliance_override_approval` | `ComplianceOverrideApproval` |
| `compliance_override_use` | `ComplianceOverrideUse` |
| `compliance_override` | `ComplianceOverride` |
| `cvm_financial_metrics` | `CvmFinancialMetrics` |
| `discovery_metrics` | `DiscoveryMetrics` |
| `exclusion_entry` | `ExclusionEntry` |
| `exclusion_match` | `ExclusionMatch` |
| `exclusion_source_state` | `ExclusionSourceState` |
| `fails_to_deliver_files` | `FailsToDeliverFile` |
| `fails_to_deliver` | `FailsToDeliver` |
| `financial_metrics` | `FinancialMetrics` |
| `foreign_report_checks` | `ForeignReportCheck` |
| `foreign_reports` | `ForeignReport` |
| `fund_position` | `FundPosition` |
| `fund_proposal` | `FundProposal` |
| `fund_valuation` | `FundValuation` |
| `halal_status_history` | `HalalStatusHistory` |
| `halal_status` | `HalalStatus` |
| `macro_regime_stress` | `MacroRegimeStress` |
| `mcp_call_log` | `McpCallLog` |
| `oauth_authorization_codes` | `OAuthAuthorizationCode` |
| `oauth_tokens` | `OAuthToken` |
| `portfolio_settings` | `PortfolioSettings` |
| `presented_statements` | `PresentedStatements` |
| `proxy_contest_checks` | `ProxyContestCheck` |
| `proxy_contest_filings` | `ProxyContestFiling` |
| `revenue_segments` | `RevenueSegments` |
| `scheduler_runs` | `SchedulerRun` |
| `tenk_section_checks` | `TenKSectionCheck` |
| `tenk_sections` | `TenKSection` |
| `thirteenf_breadth` | `ThirteenFBreadth` |
| `transactions` | `Transaction` |
| `universe` | `Universe` |
| `watchlist` | `WatchlistItem` |

## Modules sans fiche de décision (`docs/*.md`)

| Module | Mesures écrites (`docs/phase0/`) |
|---|---|
| `app.routes.estimate_revisions` | — |
| `app.routes.exclusions` | — |
| `app.routes.fails_to_deliver` | `docs/phase0/fails-to-deliver.md` |
| `app.routes.goal` | `docs/phase0/simulateur-objectif.md` |
| `app.routes.halal` | `docs/phase0/halal_status_manuel.md`, `docs/phase0/watchlist.md` |
| `app.routes.halal_etf_costs` | `docs/phase0/etf-halal-frais.md` |
| `app.routes.islamic_funds` | `docs/phase0/fonds-islamiques.md` |
| `app.routes.oauth_consent` | — |
| `app.routes.presented_statements` | — |
| `app.routes.research` | `docs/phase0/parallele-signaux-litterature.md` |
| `app.routes.revenue_segments` | `docs/phase0/segments-revenus.md` |
| `app.routes.tenk_sections` | — |
| `app.services.active_contribution` | `docs/phase0/contribution-ecart.md` |
| `app.services.alfred_revisions` | `docs/phase0/alfred-revisions.md` |
| `app.services.also_viewed` | `docs/phase0/pairs-alternatifs.md` |
| `app.services.atlantafed` | — |
| `app.services.atm_program` | `docs/phase0/dilution-atm.md` |
| `app.services.auditor` | `docs/phase0/auditeur.md` |
| `app.services.backtest_family` | `docs/phase0/backtest-famille.md`, `docs/phase0/backtest-passage.md`, `docs/phase0/parallele-veille-depots.md` |
| `app.services.canonical_json` | `docs/phase0/dossier-rapports.md`, `docs/phase0/dossier-transport.md` |
| `app.services.capital_gains` | `docs/phase0/plus-values-2074.md` |
| `app.services.cboe` | `docs/phase0/vix-structure.md` |
| `app.services.closing_quote` | `docs/phase0/veille-sans-cours.md` |
| `app.services.comment_letters` | `docs/phase0/lettres-commentaires.md` |
| `app.services.compliance_override` | — |
| `app.services.dca_projection` | `docs/phase0/projection-versements.md` |
| `app.services.dividend_reconciliation` | `docs/phase0/bloc_c_corrections.md`, `docs/phase0/saisie-fraicheur.md` |
| `app.services.dividends_by_country` | `docs/phase0/dividendes-pays.md` |
| `app.services.earnings_documents` | `docs/phase0/communique-sans-rapport.md`, `docs/phase0/resultats-coupe.md`, `docs/phase0/resultats-documents.md`, `docs/phase0/resultats-texte.md` |
| `app.services.edgar_smart_money` | `docs/phase0/achats-plan.md`, `docs/phase0/achats-sans-prix.md`, `docs/phase0/phase0_finra_short.md`, `docs/phase0/rapport_finra_short.md`, `docs/phase0/retrait-multidevise.md`, `docs/phase0/smart-money-10b5-1.md`, `docs/phase0/ventes-doublees.md`, `docs/phase0/ventes-vides.md` |
| `app.services.equity_models` | `docs/phase0/ddm-residual-income.md`, `docs/phase0/multiples-justifies.md` |
| `app.services.estimate_revisions` | `docs/phase0/estimates_snapshot_phase0.md` |
| `app.services.estimates_snapshot` | `docs/phase0/estimates_snapshot_phase0.md` |
| `app.services.eur_equivalent` | `docs/phase0/equivalent-euro.md` |
| `app.services.exchange_sessions` | `docs/phase0/seances-places.md` |
| `app.services.exclusion_ingest` | — |
| `app.services.exclusion_sources` | `docs/phase0/equipe-fonds.md`, `docs/phase0/exclusions-fraicheur.md`, `docs/phase0/liste-exclusion-ethique.md` |
| `app.services.fails_to_deliver` | `docs/phase0/fails-to-deliver.md` |
| `app.services.fama_french` | `docs/phase0/sic-fama-french.md` |
| `app.services.fee_schedule` | `docs/phase0/cout-complet-ordre.md` |
| `app.services.filings_search` | `docs/phase0/recherche-filtree.md` |
| `app.services.financial_metrics` | `docs/phase0/debrief_roadmap.md` |
| `app.services.finra` | `docs/phase0/cik-cinq-familles.md`, `docs/phase0/debrief_roadmap.md`, `docs/phase0/phase0_finra_short.md`, `docs/phase0/rapport_finra_short.md`, `docs/phase0/volumes-hors-bourse.md` |
| `app.services.fomc` | `docs/phase0/fomc-documents.md` |
| `app.services.foreign_reports` | — |
| `app.services.fund_book` | `docs/phase0/reference-livre-eur.md` |
| `app.services.fund_journal` | `docs/phase0/equipe-fonds.md` |
| `app.services.fund_limits` | `docs/phase0/porte-limites.md` |
| `app.services.fund_scorecard` | `docs/phase0/portefeuille-fictif-note.md` |
| `app.services.fx` | `docs/phase0/b3-univers-capitalisation.md`, `docs/phase0/bloc_c_corrections.md`, `docs/phase0/bresil-b3-univers-capitalisation.md`, `docs/phase0/change-historique.md`, `docs/phase0/change-portefeuille-weekend.md`, `docs/phase0/debrief_roadmap.md`, `docs/phase0/devise-dcf.md`, `docs/phase0/equivalent-euro.md`, `docs/phase0/fx-courant.md`, `docs/phase0/pence-total-return.md`, `docs/phase0/phase0_mcp.md`, `docs/phase0/phase0_portefeuille.md`, `docs/phase0/yfinance-pandas3-bascule.md` |
| `app.services.goal_simulator` | `docs/phase0/simulateur-objectif.md` |
| `app.services.governance` | `docs/phase0/cik-cinq-familles.md`, `docs/phase0/circulaire-gouvernance.md`, `docs/phase0/votes-assemblee.md` |
| `app.services.halal_etf_costs` | `docs/phase0/etf-halal-frais.md` |
| `app.services.halal_status` | `docs/phase0/halal_status_manuel.md` |
| `app.services.info_amounts` | `docs/phase0/info-normalisees.md` |
| `app.services.intraday_volatility` | `docs/phase0/volatilite-horaire.md` |
| `app.services.isin_ticker` | `docs/phase0/isin-ticker.md` |
| `app.services.islamic_funds` | `docs/phase0/fonds-islamiques-fenetre.md`, `docs/phase0/fonds-islamiques.md` |
| `app.services.listing_metadata` | `docs/phase0/metadonnees-cotation.md` |
| `app.services.macro_enrichment` | `docs/phase0/regime-croissance.md` |
| `app.services.macro_inflation_liquidity` | `docs/phase0/regime-inflation-liquidite.md` |
| `app.services.market_session` | `docs/phase0/fiche-ordre.md`, `docs/phase0/seances-places.md` |
| `app.services.mcp_call_log` | `docs/phase0/journal-mcp.md` |
| `app.services.meeting_votes` | `docs/phase0/votes-assemblee.md` |
| `app.services.mirr` | `docs/phase0/portfolio-mirr.md` |
| `app.services.news_name_search` | `docs/phase0/actualites-hors-us-nom-long.md`, `docs/phase0/actualites-hors-us.md` |
| `app.services.normalize` | `docs/phase0/base-52-semaines.md`, `docs/phase0/debrief_roadmap.md`, `docs/phase0/rappel-volatils.md`, `docs/phase0/watchlist-secteurs-calendrier.md` |
| `app.services.nyfed` | `docs/phase0/primary-dealers.md` |
| `app.services.off_exchange` | `docs/phase0/volumes-hors-bourse.md` |
| `app.services.order_ticket` | `docs/phase0/cout-complet-ordre.md`, `docs/phase0/fiche-ordre.md` |
| `app.services.performance_bridge` | `docs/phase0/pont-performance.md` |
| `app.services.portfolio_benchmark` | `docs/phase0/benchmark-seance.md`, `docs/phase0/bloc_c_corrections.md`, `docs/phase0/currency-conversion.md` |
| `app.services.portfolio_dca` | `docs/phase0/currency-conversion.md`, `docs/phase0/retrait-multidevise.md` |
| `app.services.portfolio_import` | `docs/phase0/debrief_roadmap.md`, `docs/phase0/devise-dcf.md`, `docs/phase0/phase0_mcp.md`, `docs/phase0/phase0_portefeuille.md` |
| `app.services.portwatch` | `docs/phase0/portwatch.md` |
| `app.services.presented_statements` | `docs/phase0/etats-presentes-faits.md`, `docs/phase0/etats-presentes-signe.md`, `docs/phase0/etats-presentes.md` |
| `app.services.primary_dealers` | `docs/phase0/primary-dealers.md` |
| `app.services.proxy_contests` | — |
| `app.services.ratio_currency` | `docs/phase0/ratios-devises.md` |
| `app.services.revenue_segments` | `docs/phase0/segments-revenus.md` |
| `app.services.sec_entity` | `docs/phase0/profil-sec.md` |
| `app.services.sec_exchange` | `docs/phase0/place-cotation-sec.md` |
| `app.services.sector_performance` | `docs/phase0/performances-sectorielles.md` |
| `app.services.shelf_registration` | `docs/phase0/dilution.md` |
| `app.services.short_interest` | `docs/phase0/cik-cinq-familles.md`, `docs/phase0/estimates_snapshot_phase0.md`, `docs/phase0/phase0_finra_short.md`, `docs/phase0/rapport_finra_short.md` |
| `app.services.soma` | `docs/phase0/soma.md` |
| `app.services.split_previous_close` | `docs/phase0/division-veille.md` |
| `app.services.split_series` | `docs/phase0/division-serie.md` |
| `app.services.spread_edge` | `docs/phase0/edge-fenetre-mesure.md`, `docs/phase0/edge-fenetre.md`, `docs/phase0/fiche-ordre.md` |
| `app.services.tax_sheet` | `docs/phase0/fiche-fiscale.md` |
| `app.services.tear_sheet` | `docs/phase0/fiche-synthese.md`, `docs/phase0/part-dirigeants.md` |
| `app.services.technicals` | `docs/phase0/indicateurs-techniques.md` |
| `app.services.tenk_sections` | `docs/phase0/sections-10k.md` |
| `app.services.thirteenf` | `docs/phase0/estimates_snapshot_phase0.md`, `docs/phase0/phase0_finra_short.md`, `docs/phase0/rapport_finra_short.md` |
| `app.services.ticker_mapping` | `docs/phase0/debrief_roadmap.md`, `docs/phase0/halal_status_manuel.md`, `docs/phase0/identite_symbole.md`, `docs/phase0/phase0_portefeuille.md`, `docs/phase0/watchlist.md` |
| `app.services.transactions_contract` | `docs/phase0/contrat-transactions.md` |
| `app.services.truncated_history` | `docs/phase0/division-historique.md` |
| `app.services.var_backtest` | `docs/phase0/var-backtest.md` |
| `app.services.vix_structure` | `docs/phase0/vix-clotures.md`, `docs/phase0/vix-structure.md` |
| `app.services.volatility_sizing` | `docs/phase0/taille-volatilite-mesure.md`, `docs/phase0/taille-volatilite.md` |
| `app.services.watchlist_filings` | `docs/phase0/depots-watchlist.md` |
| `app.services.xbrl_quarters` | `docs/phase0/trimestres-neuf-mois-coalesce.md`, `docs/phase0/trimestres-pont-entre-tags.md`, `docs/phase0/trimestriels-10q-apparies.md`, `docs/phase0/trimestriels-10q-taille.md`, `docs/phase0/trimestriels-10q.md` |
| `app.services.yahoo_splits` | `docs/phase0/splits-a-venir.md` |

## Écritures laissées hors de la planification

- `set_halal_status` — Saisie HUMAINE et sourcée. Le verdict vient des yeux du product owner, jamais d'un calcul ni d'un agent — c'est pour cette raison qu'il n'existe ni endpoint ni outil MCP d'écriture. Un cron ici fabriquerait un verdict de conformité religieuse sans personne derrière.
- `transactions_backup` — Sauvegarde MANUELLE hebdomadaire, par décision documentée (`CLAUDE.md`, section « Sauvegarde de `transactions` »). C'est la seule table non reconstructible du dépôt : sa copie doit sortir du périmètre Railway, donc être prise par un humain, sur son poste.

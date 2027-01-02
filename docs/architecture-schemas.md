# Schémas d'architecture — trois niveaux

Fichier GÉNÉRÉ par `python -m scripts.architecture_schemas` — ne pas l'éditer.
Les nombres viennent du code et se relisent dans `docs/inventaire.md`. Ce
n'est pas un schéma de déploiement vérifié : que le service d'un travail
existe sur Railway se lit sur `/api/v1/health`, jamais ici.

## 1. Contexte

```mermaid
flowchart LR
    navigateur["Navigateur<br/>(dépôt front, SPA)"]
    client_mcp["claude.ai ou CLI<br/>(outils MCP)"]
    terminal["FinTerminal back<br/>203 routes, 175 outils MCP"]
    sources["Sources tierces<br/>39 hôtes cités dans le code"]
    base[("Postgres")]
    cache[("Redis")]
    navigateur -->|HTTP + clé partagée| terminal
    client_mcp -->|/mcp| terminal
    terminal -->|lit à la requête| sources
    terminal --> base
    terminal --> cache
```

## 2. Conteneurs

```mermaid
flowchart LR
    web["Service web<br/>uvicorn : routes + MCP"]
    base[("Postgres")]
    cache[("Redis")]
    web --> base
    web --> cache
    subgraph cron["Travaux planifiés (où = railway : un service cron ; sinon lancé à la main sur le poste)"]
        j_estimates["estimates<br/>analyst_estimates_capture<br/>0 22 * * * · railway"]
        j_discovery_market["discovery_market<br/>discovery_metrics_market<br/>0 23 * * 1-5 · railway"]
        j_b3_market_cap["b3_market_cap<br/>discovery_metrics_market_bvmf<br/>30 21 * * 1-5 · railway"]
        j_universe["universe<br/>universe<br/>0 1 1 1,4,7,10 * · railway"]
        j_thirteenf["thirteenf<br/>thirteenf_breadth<br/>0 2 12 3,6,9,12 * · railway"]
        j_quarterly_bulk["quarterly_bulk<br/>financial_metrics<br/>à la main · workstation"]
        j_cvm_bresil["cvm_bresil<br/>cvm_financial_metrics<br/>0 3 1 6,12 * · railway"]
        j_b3_universe["b3_universe<br/>universe_b3_listed<br/>0 2 1 * * · railway"]
        j_fund_valuation["fund_valuation<br/>fund_valuation<br/>30 23 * * 1-5 · railway"]
        j_exclusions["exclusions<br/>exclusions<br/>0 4 * * 6 · railway"]
        j_discovery_insiders["discovery_insiders<br/>discovery_metrics_insiders<br/>0 5 * * 0 · railway"]
        j_macro_regime_stress["macro_regime_stress<br/>macro_regime_stress<br/>0 5 * * 5 · railway"]
        j_presented_statements["presented_statements<br/>presented_statements<br/>0 4 * * 0 · railway"]
        j_fails_to_deliver["fails_to_deliver<br/>fails_to_deliver<br/>0 5 * * 3 · railway"]
        j_proxy_contests["proxy_contests<br/>proxy_contests<br/>0 5 * * 4 · railway"]
        j_foreign_reports["foreign_reports<br/>foreign_reports<br/>0 5 * * 2 · railway"]
        j_revenue_segments["revenue_segments<br/>revenue_segments<br/>0 5 * * 1 · railway"]
        j_tenk_sections["tenk_sections<br/>tenk_sections<br/>0 5 * * 6 · railway"]
        j_valuation_multiples["valuation_multiples<br/>valuation_multiples_capture<br/>40 22 * * 1-5 · railway"]
        j_eurostat["eurostat<br/>eurostat_observations<br/>30 10 * * * · railway"]
        j_treasury_fiscal["treasury_fiscal<br/>treasury_fiscal<br/>30 10 * * * · railway"]
        j_bis["bis<br/>bis<br/>20 7 * * * · railway"]
        j_worldbank_wdi["worldbank_wdi<br/>worldbank_wdi<br/>30 4 * * 3 · railway"]
        j_imf_fiscal["imf_fiscal<br/>imf_fiscal<br/>30 4 * * 2 · railway"]
        j_ofr["ofr<br/>ofr_observations<br/>0 16 * * 1-5 · railway"]
        j_sector_markets["sector_markets<br/>sector_constituent_snapshot<br/>15 18 * * 0-5 · railway"]
        j_insider_lines["insider_lines<br/>insider_form345_lines<br/>30 5 * * 0 · railway"]
        j_watchdog["watchdog<br/>watchdog<br/>0 6 * * * · railway"]
        j_watchdog_witness["watchdog_witness<br/>watchdog_witness<br/>0 12 * * * · railway"]
    end
    j_estimates --> base
    j_discovery_market --> base
    j_b3_market_cap --> base
    j_universe --> base
    j_thirteenf --> base
    j_quarterly_bulk --> base
    j_cvm_bresil --> base
    j_b3_universe --> base
    j_fund_valuation --> base
    j_exclusions --> base
    j_discovery_insiders --> base
    j_macro_regime_stress --> base
    j_presented_statements --> base
    j_fails_to_deliver --> base
    j_proxy_contests --> base
    j_foreign_reports --> base
    j_revenue_segments --> base
    j_tenk_sections --> base
    j_valuation_multiples --> base
    j_eurostat --> base
    j_treasury_fiscal --> base
    j_bis --> base
    j_worldbank_wdi --> base
    j_imf_fiscal --> base
    j_ofr --> base
    j_sector_markets --> base
    j_insider_lines --> base
    j_watchdog --> base
    j_watchdog_witness --> base
    j_watchdog -.->|lit /health| web
    j_watchdog_witness -.->|lit /health| web
```

## 3. Composants

```mermaid
flowchart TB
    services["app/services/<br/>237 modules : calcul pur et un client par source"]
    subgraph routes["app/routes/ : routes par module"]
        r_app_main["app.main<br/>2 routes"]
        r_app_routes_agenda["app.routes.agenda<br/>1 routes"]
        r_app_routes_auth["app.routes.auth<br/>2 routes"]
        r_app_routes_climat_oni["app.routes.climat_oni<br/>1 routes"]
        r_app_routes_discovery["app.routes.discovery<br/>18 routes"]
        r_app_routes_eia_coal["app.routes.eia_coal<br/>2 routes"]
        r_app_routes_estimate_revisions["app.routes.estimate_revisions<br/>1 routes"]
        r_app_routes_etats_petrole_gaz["app.routes.etats_petrole_gaz<br/>2 routes"]
        r_app_routes_exclusions["app.routes.exclusions<br/>3 routes"]
        r_app_routes_fails_to_deliver["app.routes.fails_to_deliver<br/>1 routes"]
        r_app_routes_fao_food_prices["app.routes.fao_food_prices<br/>1 routes"]
        r_app_routes_faostat_production["app.routes.faostat_production<br/>1 routes"]
        r_app_routes_fund["app.routes.fund<br/>7 routes"]
        r_app_routes_futures_curve["app.routes.futures_curve<br/>1 routes"]
        r_app_routes_goal["app.routes.goal<br/>1 routes"]
        r_app_routes_halal["app.routes.halal<br/>1 routes"]
        r_app_routes_halal_etf_costs["app.routes.halal_etf_costs<br/>1 routes"]
        r_app_routes_health["app.routes.health<br/>1 routes"]
        r_app_routes_imf_fiscal["app.routes.imf_fiscal<br/>6 routes"]
        r_app_routes_islamic_funds["app.routes.islamic_funds<br/>1 routes"]
        r_app_routes_macro["app.routes.macro<br/>34 routes"]
        r_app_routes_macro_bis["app.routes.macro_bis<br/>2 routes"]
        r_app_routes_markets["app.routes.markets<br/>9 routes"]
        r_app_routes_morning["app.routes.morning<br/>1 routes"]
        r_app_routes_oauth_consent["app.routes.oauth_consent<br/>2 routes"]
        r_app_routes_offexchange_short_share["app.routes.offexchange_short_share<br/>1 routes"]
        r_app_routes_portfolio["app.routes.portfolio<br/>29 routes"]
        r_app_routes_presented_statements["app.routes.presented_statements<br/>1 routes"]
        r_app_routes_research["app.routes.research<br/>2 routes"]
        r_app_routes_revenue_segments["app.routes.revenue_segments<br/>1 routes"]
        r_app_routes_screener["app.routes.screener<br/>3 routes"]
        r_app_routes_screener_global["app.routes.screener_global<br/>2 routes"]
        r_app_routes_shariah_ratios["app.routes.shariah_ratios<br/>1 routes"]
        r_app_routes_short_positions["app.routes.short_positions<br/>1 routes"]
        r_app_routes_tenk_sections["app.routes.tenk_sections<br/>1 routes"]
        r_app_routes_ticker["app.routes.ticker<br/>50 routes"]
        r_app_routes_treasury["app.routes.treasury<br/>1 routes"]
        r_app_routes_usgs_minerals["app.routes.usgs_minerals<br/>1 routes"]
        r_app_routes_watchlist["app.routes.watchlist<br/>7 routes"]
    end
    subgraph mcp["Outils MCP : outils par module"]
        m_app_mcp_server["app.mcp_server<br/>1 outils"]
        m_app_mcp_tools_batch["app.mcp_tools_batch<br/>1 outils"]
        m_app_mcp_tools_data["app.mcp_tools_data<br/>116 outils"]
        m_app_mcp_tools_ticker["app.mcp_tools_ticker<br/>57 outils"]
    end
    subgraph db["Postgres : tables"]
        t_analyst_estimates_capture["analyst_estimates_capture"]
        t_analyst_estimates_snapshot["analyst_estimates_snapshot"]
        t_audit_chain["audit_chain"]
        t_bis_observations["bis_observations"]
        t_bis_series["bis_series"]
        t_climat_oni["climat_oni"]
        t_climat_oni_series["climat_oni_series"]
        t_committee_claim["committee_claim"]
        t_committee_claim_draw["committee_claim_draw"]
        t_committee_claim_risk["committee_claim_risk"]
        t_committee_draw["committee_draw"]
        t_committee_risk["committee_risk"]
        t_committee_verdict["committee_verdict"]
        t_compliance_override["compliance_override"]
        t_compliance_override_approval["compliance_override_approval"]
        t_compliance_override_use["compliance_override_use"]
        t_cvm_financial_metrics["cvm_financial_metrics"]
        t_decision_log["decision_log"]
        t_discovery_metrics["discovery_metrics"]
        t_eia_coal_series["eia_coal_series"]
        t_eia_coal_values["eia_coal_values"]
        t_eurostat_observations["eurostat_observations"]
        t_exclusion_entry["exclusion_entry"]
        t_exclusion_match["exclusion_match"]
        t_exclusion_source_state["exclusion_source_state"]
        t_fails_to_deliver["fails_to_deliver"]
        t_fails_to_deliver_files["fails_to_deliver_files"]
        t_fao_food_price["fao_food_price"]
        t_fao_food_price_series["fao_food_price_series"]
        t_faostat_production["faostat_production"]
        t_faostat_production_file["faostat_production_file"]
        t_financial_metrics["financial_metrics"]
        t_foreign_report_checks["foreign_report_checks"]
        t_foreign_reports["foreign_reports"]
        t_fund_close_check["fund_close_check"]
        t_fund_position["fund_position"]
        t_fund_proposal["fund_proposal"]
        t_fund_refusal["fund_refusal"]
        t_fund_valuation["fund_valuation"]
        t_futures_curve_closes["futures_curve_closes"]
        t_halal_status["halal_status"]
        t_halal_status_history["halal_status_history"]
        t_imf_fiscal_breaks["imf_fiscal_breaks"]
        t_imf_fiscal_flags["imf_fiscal_flags"]
        t_imf_fiscal_series["imf_fiscal_series"]
        t_imf_fiscal_values["imf_fiscal_values"]
        t_insider_form345_lines["insider_form345_lines"]
        t_instrument_reference["instrument_reference"]
        t_macro_regime_stress["macro_regime_stress"]
        t_mcp_call_log["mcp_call_log"]
        t_oauth_authorization_codes["oauth_authorization_codes"]
        t_oauth_tokens["oauth_tokens"]
        t_offexchange_short_share["offexchange_short_share"]
        t_ofr_observations["ofr_observations"]
        t_portfolio_settings["portfolio_settings"]
        t_presented_statements["presented_statements"]
        t_proxy_contest_checks["proxy_contest_checks"]
        t_proxy_contest_filings["proxy_contest_filings"]
        t_revenue_segments["revenue_segments"]
        t_scheduler_runs["scheduler_runs"]
        t_sector_constituent_snapshot["sector_constituent_snapshot"]
        t_source_call_hours["source_call_hours"]
        t_tenk_section_checks["tenk_section_checks"]
        t_tenk_sections["tenk_sections"]
        t_thirteenf_breadth["thirteenf_breadth"]
        t_transactions["transactions"]
        t_treasury_fiscal_values["treasury_fiscal_values"]
        t_universe["universe"]
        t_usgs_mcs_editions["usgs_mcs_editions"]
        t_usgs_mcs_values["usgs_mcs_values"]
        t_valuation_multiples_capture["valuation_multiples_capture"]
        t_watchlist["watchlist"]
        t_worldbank_indicator_values["worldbank_indicator_values"]
        t_yahoo_line_watch["yahoo_line_watch"]
    end
    routes --> services
    mcp -->|rappel ASGI vers les routes| routes
    services --> db
```

## Hôtes externes cités par `app/services/`

Une citation dans le code, pas une source servie : certains sont des
documents ou des pages de méthodologie.

- `afsc.org`
- `api.stlouisfed.org`
- `api.twelvedata.com`
- `api.worldbank.org`
- `bulks-faostat.fao.org`
- `cdn.finra.org`
- `data-api.ecb.europa.eu`
- `data.bis.org`
- `data.ecb.europa.eu`
- `data.sec.gov`
- `datacatalog.worldbank.org`
- `ec.europa.eu`
- `en.wikipedia.org`
- `fc.yahoo.com`
- `finnhub.io`
- `github.com`
- `huggingface.co`
- `mba.tuck.dartmouth.edu`
- `pages.stern.nyu.edu`
- `query1.finance.yahoo.com`
- `query2.finance.yahoo.com`
- `sanctionslist.fcdo.gov.uk`
- `sanctionslistservice.ofac.treas.gov`
- `scsanctions.un.org`
- `sistemaswebb3-listados.b3.com.br`
- `webgate.ec.europa.eu`
- `www.cpc.ncep.noaa.gov`
- `www.eia.gov`
- `www.fao.org`
- `www.fca.org.uk`
- `www.finanstilsynet.dk`
- `www.imf.org`
- `www.klp.no`
- `www.msci.com`
- `www.ohchr.org`
- `www.sciencebase.gov`
- `www.sec.gov`
- `www.w3.org`
- `www.weather.gov`

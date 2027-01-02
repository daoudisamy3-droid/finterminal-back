# R137 — l'inventaire des travaux planifiés

Dérivé de `app.services.scheduled_refresh` et de `config.FRESHNESS_MAX_AGE_DAYS`, croisé avec le bloc `freshness` du MCP `health` lu le 2026-12-30T23:58:38Z (`docs/phase0/inventaire-travaux-health.json`). Rejouable : `.venv/Scripts/python -m scripts.measure_inventaire_travaux`. Lecture seule.

**38 jeux surveillés, dont 26 avec un cron Railway.** Critère (règle 3 de la doctrine) : cadence ou décision écrite, seuil, surveillant → **0 trou(s)** à ce relevé.

## Un jeu par ligne

| Jeu | Travail | Cron (UTC) | Écart max | Seuil | Âge | Dernier passage | Attendu constaté | Décision écrite |
|---|---|---|---|---|---|---|---|---|
| `analyst_estimates_capture` | estimates | 0 22 * * * | 1 j | 3 j | 0 | ok 2026-12-30T22:03 | True | — |
| `bis` | bis | 20 7 * * * | 1 j | 3 j | 0 | ok 2026-12-30T07:20 | True | — |
| `climat_oni` | — | — | — | 3 j | — | — | — | seconde etape de `bis` (`scripts.refresh_climat_oni`) |
| `cvm_financial_metrics` | cvm_bresil | 0 3 1 6,12 * | 183 j | 200 j | 102 | skipped 2026-12-01T03:00 | True | — |
| `discovery_metrics_insiders` | discovery_insiders | 0 5 * * 0 | 7 j | 10 j | 3 | ok 2026-12-27T05:03 | True | — |
| `discovery_metrics_market` | discovery_market | 0 23 * * 1-5 | 3 j | 4 j | 0 | ok 2026-12-30T23:03 | True | — |
| `discovery_metrics_market_bvmf` | b3_market_cap | 30 21 * * 1-5 | 3 j | 4 j | 1 | ok 2026-12-29T21:33 | False | — |
| `eia_coal` | — | — | — | 10 j | — | — | — | seconde etape de `worldbank_wdi` (`scripts.refresh_eia_coal`) |
| `eurostat_observations` | eurostat | 30 10 * * * | 1 j | 4 j | 0 | ok 2026-12-30T10:33 | True | — |
| `exclusions` | exclusions | 0 4 * * 6 | 7 j | 10 j | 52 ⚠ | failed 2026-12-26T04:02 | True | — |
| `fails_to_deliver` | fails_to_deliver | 0 5 * * 3 | 7 j | 10 j | 0 | ok 2026-12-30T05:01 | True | — |
| `fao_food_prices` | — | — | — | 3 j | — | — | — | seconde etape de `bis` (`scripts.refresh_fao_food_prices`) |
| `faostat_production` | — | — | — | 3 j | — | — | — | seconde etape de `bis` (`scripts.refresh_faostat_production`) |
| `financial_metrics` | quarterly_bulk | — | — | 120 j | 3 | — | — | manuel, sur le workstation, au moins tous les 60 j |
| `foreign_reports` | foreign_reports | 0 5 * * 2 | 7 j | 10 j | 1 | ok 2026-12-29T05:02 | True | — |
| `fund_close_check` | — | — | — | 4 j | no_rows | — | — | seconde etape de `fund_valuation` (`scripts.check_fund_closes`) |
| `fund_valuation` | fund_valuation | 30 23 * * 1-5 | 3 j | 4 j | no_rows | ok 2026-12-30T23:32 | True | — |
| `futures_curve` | — | — | — | 5 j | — | — | — | seconde etape de `valuation_multiples` (`scripts.refresh_futures_curve`) |
| `imf_fiscal` | imf_fiscal | 30 4 * * 2 | 7 j | 10 j | — | — | — | — |
| `insider_form345_lines` | insider_lines | 30 5 * * 0 | 7 j | 10 j | no_rows | — | — | — |
| `macro_regime_stress` | macro_regime_stress | 0 5 * * 5 | 7 j | 10 j | 5 | ok 2026-12-25T05:01 | True | — |
| `offexchange_short_share` | — | — | — | 4 j | 0 | — | — | seconde etape de `discovery_market` (`scripts.refresh_offexchange_short_share`) |
| `ofr_observations` | ofr | 0 16 * * 1-5 | 3 j | 4 j | 0 | ok 2026-12-30T16:02 | True | — |
| `presented_statements` | presented_statements | 0 4 * * 0 | 7 j | 10 j | 3 | ok 2026-12-27T04:04 | True | — |
| `proxy_contests` | proxy_contests | 0 5 * * 4 | 7 j | 10 j | 6 | ok 2026-12-24T05:04 | True | — |
| `revenue_segments` | revenue_segments | 0 5 * * 1 | 7 j | 10 j | 2 | ok 2026-12-28T05:02 | True | — |
| `sector_constituent_snapshot` | sector_markets | 15 18 * * 0-5 | 2 j | 5 j | 0 | ok 2026-12-30T18:18 | True | — |
| `source_call_hours` | — | — | — | 1 j | — | — | — | ecrit par le service API a chaque heure pleine (`app/services/source_call_hours.py`) |
| `tenk_sections` | tenk_sections | 0 5 * * 6 | 7 j | 10 j | 4 | ok 2026-12-26T05:01 | True | — |
| `thirteenf_breadth` | thirteenf | 0 2 12 3,6,9,12 * | 92 j | 165 j | 14 | ok 2026-12-12T02:01 | True | — |
| `transactions_entry` | — | — | — | 21 j | 112 ⚠ | — | — | saisie humaine : aucun cron n'a de sens |
| `treasury_fiscal` | treasury_fiscal | 30 10 * * * | 1 j | 7 j | 0 | ok 2026-12-30T10:33 | True | — |
| `universe` | universe | 0 1 1 1,4,7,10 * | 92 j | 100 j | 150 ⚠ | ok 2026-12-28T19:23 | True | — |
| `universe_b3_listed` | b3_universe | 0 2 1 * * | 31 j | 45 j | 29 | ok 2026-12-01T02:03 | True | — |
| `usgs_minerals` | — | — | — | 10 j | — | — | — | seconde etape de `worldbank_wdi` (`scripts.refresh_usgs_minerals`) |
| `valuation_multiples_capture` | valuation_multiples | 40 22 * * 1-5 | 3 j | 5 j | 0 | ok 2026-12-30T22:42 | True | — |
| `worldbank_wdi` | worldbank_wdi | 30 4 * * 3 | 7 j | 10 j | 2 | skipped 2026-12-30T04:33 | True | — |
| `yahoo_line_watch` | — | — | — | 3 j | 0 | — | — | seconde etape de `estimates` (`scripts.watch_yahoo_lines`) |

## Les surveillants

* `watchdog` (`0 6 * * *`) : attendu constaté = True ; dernier passage ok le 2026-12-30T06:02:10Z, code de sortie 1 — ALERTE | 2 a signaler, 1 arriere(s) amont, 3 indecidable(s), 26 sain(s)
* `watchdog_witness` (`0 12 * * *`) : attendu constaté = True ; dernier passage ok le 2026-12-30T12:00:15Z, code de sortie 0

**Ce que fait le surveillant en cas d'échec** (`scripts/check_schedules.py`) : il sort en code 1 quand un jeu est périmé, jamais lancé, ou qu'un passage attendu manque ou a échoué ; le service Railway passe alors au rouge. L'arriéré amont sort en 0, compté et nommé. Le témoin de 12:00 UTC rougit si le surveillant s'est tu. **Aucun code d'`app/` ni des scripts de travaux n'envoie de message** (recherche `telegram|smtplib|webhook` : seuls `scripts/check_services.py` et `scripts/report_output.py` en parlent, et l'envoi appartient au pilote du poste) : un service rouge ne prévient personne qui ne regarde pas Railway.

## Ce que ce relevé trouve

* `climat_oni` : absent du gel de `health` (R151, entre apres le gel ; seconde etape de bis), a relire au MCP apres deploiement
* `eia_coal` : absent du gel de `health` (R149-5b, entre apres le gel ; seconde etape de worldbank_wdi), a relire au MCP apres deploiement
* `fao_food_prices` : absent du gel de `health` (R152, entre apres le gel ; troisieme etape de bis), a relire au MCP apres deploiement
* `faostat_production` : absent du gel de `health` (R154, entre apres le gel ; quatrieme etape de bis), a relire au MCP apres deploiement
* `futures_curve` : absent du gel de `health` (R171, entre apres le gel ; seconde etape de valuation_multiples), a relire au MCP apres deploiement
* `imf_fiscal` : absent du gel de `health` (R149-1, entre apres le gel ; son service cron reste a creer), a relire au MCP apres deploiement
* `source_call_hours` : absent du gel de `health` (D310-2a, entre apres le gel), a relire au MCP apres deploiement
* `usgs_minerals` : absent du gel de `health` (R162, entre apres le gel ; troisieme etape de worldbank_wdi), a relire au MCP apres deploiement
* `discovery_metrics_market_bvmf` : le passage attendu n'est PAS constate (dernier : 2026-12-29T21:33:53Z)
* `exclusions` : dernier passage en ECHEC (code 1, 2026-12-26T04:02:34Z), age 52 j pour un seuil de 10 j
* `exclusions` : perime (52 j > 10 j)
* `insider_form345_lines` : aucune ligne servie et aucun passage journalise (travail declare le 2026-12-29 : normal tant que le premier passage attendu n'a pas eu lieu)
* `transactions_entry` : perime (112 j > 21 j)
* `universe` : perime (150 j > 100 j)

## Décisions qui ne sont pas à l'agent

* **Une alerte qui sorte de Railway** (courriel, Telegram) : aujourd'hui seul un service rouge dans l'interface signale une panne. Un jeton Railway en lecture ou un envoi sortant est une décision de Daoudi : ticket `arbitrage`.
* Aucun trou n'est comblé dans ce lot ; ils sont nommés ci-dessus.

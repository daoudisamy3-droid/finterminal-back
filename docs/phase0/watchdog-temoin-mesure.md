# Mesure — le témoin de journalisation du surveillant (dette D4)

`python -m scripts.measure_watchdog_temoin`, lecture seule, 2026-11-09T21:43:56+00:00.

**Témoin GLOBAL** (`min(started_at)` toutes lignes confondues) : **2026-09-19 00:27:10.215295+00:00**, sur **131** exécutions enregistrées.

## Le témoin par jeu

| jeu | première exécution | dernière | exécutions |
|---|---|---|---:|
| `thirteenf_breadth` | 2026-09-19 00:27:10.215295+00:00 | 2026-09-19 00:40:35.557345+00:00 | 2 |
| `universe` | 2026-09-19 00:30:30.213344+00:00 | 2026-10-11 08:36:22.227376+00:00 | 9 |
| `discovery_metrics_market` | 2026-09-19 08:18:57.546306+00:00 | 2026-11-06 23:04:35.882938+00:00 | 36 |
| `analyst_estimates_capture` | 2026-09-19 22:03:02.714727+00:00 | 2026-11-08 22:04:32.908696+00:00 | 51 |
| `universe_b3_listed` | 2026-10-03 21:38:30.645842+00:00 | 2026-11-01 02:01:35.203315+00:00 | 2 |
| `discovery_metrics_market_bvmf` | 2026-10-05 21:30:51.031375+00:00 | 2026-11-06 21:30:30.007025+00:00 | 25 |
| `fund_valuation` | 2026-11-02 23:33:50.403169+00:00 | 2026-11-06 23:31:04.977317+00:00 | 5 |
| `exclusions` | 2026-11-08 17:43:45.621915+00:00 | 2026-11-08 17:43:45.621915+00:00 | 1 |

## Ce que le verdict devient avec un témoin par jeu

| jeu | cron | dernier passage attendu | servi aujourd'hui | avec un témoin par jeu | exécutions |
|---|---|---|---|---|---:|
| `analyst_estimates_capture` | `0 22 * * *` | 2026-11-08T22:00:00+00:00 | **True** | **True** | 51 |
| `cvm_financial_metrics` | `0 3 1 6,12 *` | 2026-06-01T03:00:00+00:00 | **None** | **None** | 0 |
| `discovery_metrics_market` | `0 23 * * 1-5` | 2026-11-06T23:00:00+00:00 | **True** | **True** | 36 |
| `discovery_metrics_market_bvmf` | `30 21 * * 1-5` | 2026-11-09T21:30:00+00:00 | **False** | **False** | 25 |
| `exclusions` | `0 4 * * 6` | 2026-11-07T04:00:00+00:00 | **True** | **True** | 1 |
| `fund_valuation` | `30 23 * * 1-5` | 2026-11-06T23:30:00+00:00 | **True** | **True** | 5 |
| `thirteenf_breadth` | `0 2 12 3,6,9,12 *` | 2026-09-12T02:00:00+00:00 | **True** | **True** | 2 |
| `universe` | `0 1 1 1,4,7,10 *` | 2026-10-01T01:00:00+00:00 | **True** | **True** | 9 |
| `universe_b3_listed` | `0 2 1 * *` | 2026-11-01T02:00:00+00:00 | **True** | **True** | 2 |

**Verdicts qui changeraient : 0.**

**Jeux planifiés sans AUCUNE exécution enregistrée : 1** — `cvm_financial_metrics`. Ce sont eux que la troisième entrée doit couvrir : avec un témoin par jeu seul, ils resteraient `null` pour toujours, c'est-à-dire muets.

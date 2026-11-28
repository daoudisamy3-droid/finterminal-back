# D61 — la « clôture » d'une barre quotidienne `EURUSD=X` est une ouverture

Mesuré le 2026-11-28 à 05:51-05:52 UTC (samedi, marché fermé), sonde rejouable :
`python -m scripts.measure_fx_courant`.

| lecture | valeur |
|---|---|
| clôture de la barre du 27/11 (`history(period="5d")`) | 1,097213 |
| ouverture de la même barre | 1,096960 |
| dernière heure cotée le 27 (`interval="1h"`, 22:00 UTC) | 1,093853 |
| `info.regularMarketPrice` | 1,093853 |
| écart clôture de barre / prix courant | **0,307 %** |

Sur 260 séances (un an) :

| écart absolu de la clôture de barre | médiane | maximum |
|---|---|---|
| avec l'ouverture de la **même** journée | 0,0081 % | 0,047 % |
| avec l'ouverture du **lendemain** | 0,1913 % | 1,2765 % |

**Ce que ça tranche** : `/portfolio/fx/eurusd` servait cette clôture comme « taux
du jour », pendant que `/portfolio/summary` valorisait à `regularMarketPrice`.
La route lit désormais le même relevé que la synthèse, avec son heure.

**Ce que ça ne tranche pas** : `get_eurusd_daily_series` (courbe de valeur,
performance) et `get_eurusd_rate_at_date` (change d'une saisie) lisent la même
clôture de barre, donc le cours du début de journée. Changer de convention
déplace la courbe et le change des saisies futures : ligne D62-0 de la file.

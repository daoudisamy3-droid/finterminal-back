# Macro étendue — mesures du 2026-09-17

Mesures qui justifient `docs/macro-extended.md`. Branche
`feat/macro-extended`, base `main` (19249d3). Sorties complètes écrites dans
des fichiers puis lues, jamais tronquées entre la mesure et la lecture.

## 0. Ce qui n'a PAS pu être mesuré

- **L'API FRED avec clé** : toujours aucune `FRED_API_KEY` sur le poste
  (`docs/phase0/macro-history.md` §0). Tout ce qui suit sur FRED vient de
  l'export public **sans clé** (`fred.stlouisfed.org/graph/fredgraph.csv`,
  mêmes séries, mêmes valeurs) et des **fiches séries**
  (`fred.stlouisfed.org/series/{id}`, pour l'unité, la fréquence et la date
  de mise à jour).
- **La réponse exacte de `fred/releases/dates`** : forme reprise de la
  documentation FRED. Les DATES de la fixture de test, elles, sont mesurées
  sur le calendrier public (`/releases/calendar?rid=…`). À vérifier au
  premier appel réel : que `realtime_start`/`realtime_end` bornent bien les
  dates futures rendues avec `include_release_dates_with_no_data=true`.
- La route de production (`/api/v1/macro/us/series/{key}`) ne connaît que
  les 14 clés historiques : elle n'a servi à rien ici.

## 1. Séries FRED : toutes vérifiées vivantes

Script : `measure_fred.py` (scratchpad), une requête fiche + une requête CSV
par série (`cosd=2023-01-01`), 0,4 s entre séries. Les 66 séries candidates
répondent 200 sur les deux. « Manquants » = valeurs vides dans l'export (jours
fériés), servies `"."` par l'API.

#### rates

| clé | série | dernier point | valeur | unité (fiche FRED) | fréquence | fiche mise à jour | points depuis 2023 (manquants) |
|---|---|---|---|---|---|---|---|
| `TREASURY_1M` | `DGS1MO` | 2026-09-15 | 3.93 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_3M` | `DGS3MO` | 2026-09-15 | 4.11 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_6M` | `DGS6MO` | 2026-09-15 | 4.17 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_1Y` | `DGS1` | 2026-09-15 | 4.39 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_2Y` | `DGS2` | 2026-09-15 | 4.67 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_3Y` | `DGS3` | 2026-09-15 | 4.76 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_5Y` | `DGS5` | 2026-09-15 | 4.83 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_7Y` | `DGS7` | 2026-09-15 | 4.91 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_10Y` | `DGS10` | 2026-09-15 | 5.00 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_20Y` | `DGS20` | 2026-09-15 | 5.40 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TREASURY_30Y` | `DGS30` | 2026-09-15 | 5.36 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `SPREAD_10Y_2Y` | `T10Y2Y` | 2026-09-16 | 0.27 | Percent | Daily | Sep 16, 2026 | 967 (40) |
| `SPREAD_10Y_3M` | `T10Y3M` | 2026-09-16 | 0.87 | Percent | Daily | Sep 16, 2026 | 967 (40) |
| `EFFR` | `EFFR` | 2026-09-16 | 3.63 | Percent | Daily | Sep 17, 2026 | 967 (37) |
| `SOFR` | `SOFR` | 2026-09-16 | 3.62 | Percent | Daily | Sep 17, 2026 | 967 (42) |
| `IORB` | `IORB` | 2026-09-17 | 3.90 | Percent | Daily | Sep 16, 2026 | 1356 (0) |
| `FED_TARGET_UPPER` | `DFEDTARU` | 2026-09-16 | 3.75 | Percent | Daily | Sep 16, 2026 | 1355 (0) |
| `FED_TARGET_LOWER` | `DFEDTARL` | 2026-09-16 | 3.50 | Percent | Daily | Sep 16, 2026 | 1355 (0) |

#### real_rates

| clé | série | dernier point | valeur | unité (fiche FRED) | fréquence | fiche mise à jour | points depuis 2023 (manquants) |
|---|---|---|---|---|---|---|---|
| `TIPS_5Y` | `DFII5` | 2026-09-15 | 2.42 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TIPS_10Y` | `DFII10` | 2026-09-15 | 2.62 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `TIPS_30Y` | `DFII30` | 2026-09-15 | 3.07 | Percent | Daily | Sep 16, 2026 | 966 (40) |
| `BREAKEVEN_5Y` | `T5YIE` | 2026-09-16 | 2.35 | Percent | Daily | Sep 16, 2026 | 967 (40) |
| `BREAKEVEN_10Y` | `T10YIE` | 2026-09-16 | 2.33 | Percent | Daily | Sep 16, 2026 | 967 (40) |
| `FORWARD_INFLATION_5Y5Y` | `T5YIFR` | 2026-09-16 | 2.31 | Percent | Daily | Sep 16, 2026 | 967 (40) |

#### credit

| clé | série | dernier point | valeur | unité (fiche FRED) | fréquence | fiche mise à jour | points depuis 2023 (manquants) |
|---|---|---|---|---|---|---|---|
| `IG_OAS` | `BAMLC0A0CM` | 2026-09-16 | 0.78 | Percent | Daily | Sep 17, 2026 | 795 (9) |
| `BBB_OAS` | `BAMLC0A4CBBB` | 2026-09-16 | 0.96 | Percent | Daily | Sep 17, 2026 | 795 (8) |
| `HIGH_YIELD_SPREAD` | `BAMLH0A0HYM2` | 2026-09-16 | 2.70 | Percent | Daily | Sep 17, 2026 | 795 (8) |
| `CCC_OAS` | `BAMLH0A3HYC` | 2026-09-16 | 10.76 | Percent | Daily | Sep 17, 2026 | 795 (8) |
| `EM_CORP_OAS` | `BAMLEMCBPIOAS` | 2026-09-16 | 1.34 | Percent | Daily | Sep 17, 2026 | 795 (8) |
| `EURO_HY_OAS` | `BAMLHE00EHYIOAS` | 2026-09-16 | 2.74 | Percent | Daily | Sep 17, 2026 | 795 (8) |
| `MOODYS_AAA` | `DAAA` | 2026-09-15 | 6.04 | Percent | Daily | Sep 16, 2026 | 966 (42) |
| `MOODYS_BAA` | `DBAA` | 2026-09-15 | 6.48 | Percent | Daily | Sep 16, 2026 | 966 (42) |
| `AAA_SPREAD_10Y` | `AAA10Y` | 2026-09-15 | 1.04 | Percent | Daily | Sep 16, 2026 | 966 (42) |
| `BAA_SPREAD_10Y` | `BAA10Y` | 2026-09-15 | 1.48 | Percent | Daily | Sep 16, 2026 | 966 (42) |
| `SLOOS_CI_LARGE` | `DRTSCILM` | 2026-07-01 | 0.0 | Percent | Quarterly | Aug 3, 2026 | 15 (0) |
| `SLOOS_CI_SMALL` | `DRTSCIS` | 2026-07-01 | 1.8 | Percent | Quarterly | Aug 3, 2026 | 15 (0) |

#### liquidity

| clé | série | dernier point | valeur | unité (fiche FRED) | fréquence | fiche mise à jour | points depuis 2023 (manquants) |
|---|---|---|---|---|---|---|---|
| `FED_BALANCE_SHEET` | `WALCL` | 2026-09-09 | 6740619 | Millions of U.S. Dollars | Weekly | Sep 10, 2026 | 193 (0) |
| `TGA_WEDNESDAY` | `WDTGAL` | 2026-09-09 | 843705 | Millions of U.S. Dollars | Weekly | Sep 10, 2026 | 193 (0) |
| `TGA_WEEKLY_AVG` | `WTREGEN` | 2026-09-09 | 883335 | Millions of U.S. Dollars | Weekly | Sep 10, 2026 | 193 (0) |
| `RRP_ON` | `RRPONTSYD` | 2026-09-16 | 5.375 | Billions of US Dollars | Daily | Sep 16, 2026 | 967 (42) |
| `RESERVES` | `WRESBAL` | 2026-09-09 | 2991310 | Millions of U.S. Dollars | Weekly | Sep 10, 2026 | 193 (0) |

#### cycle

| clé | série | dernier point | valeur | unité (fiche FRED) | fréquence | fiche mise à jour | points depuis 2023 (manquants) |
|---|---|---|---|---|---|---|---|
| `SAHM_RULE` | `SAHMREALTIME` | 2026-08-01 | -0.07 | Percentage Points | Monthly | Sep 4, 2026 | 44 (1) |
| `RECESSION_PROBABILITY` | `RECPROUSM156N` | 2026-07-01 | 0.76 | Percent | Monthly | Sep 1, 2026 | 43 (0) |
| `NBER_RECESSION` | `USREC` | 2026-08-01 | 0 | +1 or 0 | Monthly | Sep 1, 2026 | 44 (0) |
| `INITIAL_CLAIMS` | `ICSA` | 2026-09-12 | 196000 | Number | Weekly | Sep 17, 2026 | 193 (0) |
| `CONTINUING_CLAIMS` | `CCSA` | 2026-09-05 | 1730000 | Number | Weekly | Sep 17, 2026 | 192 (0) |
| `NONFARM_PAYROLLS` | `PAYEMS` | 2026-08-01 | 159075 | Thousands of Persons | Monthly | Sep 4, 2026 | 44 (0) |
| `JOB_OPENINGS` | `JTSJOL` | 2026-07-01 | 7271 | Level in Thousands | Monthly | Sep 1, 2026 | 43 (0) |
| `QUITS_RATE` | `JTSQUR` | 2026-07-01 | 1.9 | Rate | Monthly | Sep 1, 2026 | 43 (0) |
| `INDUSTRIAL_PRODUCTION` | `INDPRO` | 2026-07-01 | 102.9939 | Index 2017=100 | Monthly | Aug 18, 2026 | 43 (0) |
| `CAPACITY_UTILIZATION` | `TCU` | 2026-07-01 | 76.2878 | Percent | Monthly | Aug 18, 2026 | 43 (0) |
| `CORE_CAPEX_ORDERS` | `NEWORDER` | 2026-07-01 | 85716 | Millions of Dollars | Monthly | Sep 2, 2026 | 43 (0) |
| `CONSUMER_SENTIMENT` | `UMCSENT` | 2026-07-01 | 55.2 | Index 1966:Q1=100 | Monthly | Aug 28, 2026 | 43 (0) |
| `OECD_LEADING_INDICATOR` | `USALOLITOAASTSAM` | 2026-08-01 | 100.9562496043390 | Index | Monthly | Sep 15, 2026 | 44 (0) |

#### stress

| clé | série | dernier point | valeur | unité (fiche FRED) | fréquence | fiche mise à jour | points depuis 2023 (manquants) |
|---|---|---|---|---|---|---|---|
| `NFCI` | `NFCI` | 2026-09-11 | -0.560 | Index | Weekly | Sep 16, 2026 | 193 (0) |
| `ANFCI` | `ANFCI` | 2026-09-11 | -0.582 | Index | Weekly | Sep 16, 2026 | 193 (0) |
| `STLFSI` | `STLFSI4` | 2026-09-11 | -0.8477 | Index | Weekly | Sep 16, 2026 | 193 (0) |
| `VIX` | `VIXCLS` | 2026-09-16 | 17.71 | Index | Daily | Sep 17, 2026 | 967 (10) |

#### commodities

| clé | série | dernier point | valeur | unité (fiche FRED) | fréquence | fiche mise à jour | points depuis 2023 (manquants) |
|---|---|---|---|---|---|---|---|
| `WTI_SPOT` | `DCOILWTICO` | 2026-09-15 | 107.02 | Dollars per Barrel | Daily | Sep 16, 2026 | 966 (44) |
| `BRENT_SPOT` | `DCOILBRENTEU` | 2026-09-15 | 130.80 | Dollars per Barrel | Daily | Sep 16, 2026 | 966 (30) |
| `HENRY_HUB_SPOT` | `DHHNGSP` | 2026-09-15 | 2.97 | Dollars per Million BTU | Daily | Sep 16, 2026 | 966 (43) |
| `COPPER_PRICE` | `PCOPPUSDM` | 2026-07-01 | 13542.820869565219 | U.S. Dollars per Metric Ton | Monthly | Aug 17, 2026 | 43 (0) |
| `IRON_ORE_PRICE` | `PIORECRUSDM` | 2026-07-01 | 101.59565217391300 | U.S. Dollars per Metric Ton | Monthly | Aug 17, 2026 | 43 (0) |

#### écartées (mesurées, non servies)

| série | dernier point | fiche mise à jour | raison |
|---|---|---|---|
| `USSLIND` | 2020-02-01 (1.72) | Apr 14, 2020 | arrêtée |
| `DFF` | 2026-09-15 (3.63) | Sep 16, 2026 | doublon d'EFFR, week-ends remplis |
| `GDPNOW` | 2026-07-01 (5.1028, trimestre en cours) | Sep 16, 2026 | vivante mais **prévision de modèle** : écartée (doctrine cat. 10) |

Lecture :

- **Les séries ICE BofA commencent toutes au 2023-09-18**, alors que la
  requête demandait 2023-01-01 : c'est la limite de 3 ans annoncée par FRED
  depuis avril 2026 (licence ICE). Elle frappe AUSSI la clé historique
  `HIGH_YIELD_SPREAD` (`BAMLH0A0HYM2`), servie depuis toujours sans le dire.
  Les six séries portent désormais une `note`.
- **Fréquences et unités mesurées** : `WALCL`, `WDTGAL`, `WTREGEN`, `WRESBAL`
  en **millions** de dollars, hebdomadaires ; `RRPONTSYD` en **milliards**,
  quotidienne. `IORB`, `DFEDTARU`/`DFEDTARL` et `DFF` sont quotidiennes
  **calendaires** (0 manquant, week-ends compris) ; `EFFR` et `SOFR` suivent
  les jours ouvrés de la NY Fed.
- `WTREGEN` est une **moyenne de semaine** (titre FRED : « Week Average »),
  `WDTGAL` le **niveau du mercredi** du même compte, comme `WALCL`.
- `USALOLITOAASTSAM` (OCDE) est vivant : 2026-08 = 100,956, fiche mise à jour
  le 2026-09-15. `USSLIND` est bien arrêtée (dernier point 2020-02).
- `DRTSCILM` et `DRTSCIS` (SLOOS) sont trimestrielles : dernier point
  2026-07-01 (0,0 et 1,8).

## 2. Liquidité nette : alignement et unités

Script : `measure_liq.py`, historique depuis 2021.

| mesure | valeur |
|---|---|
| dates de `WALCL` | 297, **toutes un mercredi** |
| dates de `WDTGAL` et `WTREGEN` | identiques à celles de `WALCL` |
| mercredis sans `RRPONTSYD` | **3** : 2024-06-19, 2024-12-25, 2025-01-01 (fériés) |
| écart `WTREGEN` vs `WDTGAL` dans le calcul | médiane **23,3 Md$**, p90 61,9 Md$, max **215,8 Md$** (294 semaines) |
| liquidité nette au 2026-09-09 (`WDTGAL`) | 6 740 619 − 843 705 − 432 = **5 896 482 M$** |
| même date avec `WTREGEN` | 5 856 852 M$ (−39,6 Md$) |

Erreur d'unité, chiffrée au 2023-01-04 (`WALCL` 8 507 429, `WDTGAL`
379 620, `RRPONTSYD` 2 229,542 Md$) : 5 898 267 M$ avec conversion,
8 125 579 M$ sans — **2,23 billions de dollars** d'écart. Au 2026-09-09
l'ON RRP ne vaut plus que 0,432 Md$ : l'erreur y serait invisible (432 M$),
c'est exactement pourquoi elle doit être verrouillée par un test sur une date
où elle se voit.

Historique complet (script dédié, export intégral) :

| année | mercredis alignés / mercredis |
|---|---|
| 2003 | 4 / 53 |
| 2004–2006 | 0 / 52 chaque année |
| 2008 | 13 / 53 |
| 2009–2010 | 0 / 52 |
| 2013 | 16 / 52 |
| 2014–2026 | 50 à 53 / 52-53 |

`RRPONTSYD` : 6 159 lignes depuis 2003-02-07, **2 832 vides** (jours sans
opération avant la facilité permanente), 73 zéros explicites. D'où la borne
2014-01-01 de `/net-liquidity`.

## 3. BCE : le HICP figé

Script : `measure_hicp*.py`, `Accept: application/json`.

| requête | résultat |
|---|---|
| `ICP/M..N.000000.4.ANR?lastNObservations=1` | 35 séries (tous pays), **toutes à 2025-12** (GB à 2020-11) |
| `ICP/M.U2.N..4.ANR?lastNObservations=1` | 476 séries, **0** postérieure à 2025 |
| `ICP/M.U2.N.000000.4.ANR?startPeriod=2026-01` | 200, **0 octet** |
| liste des flux (`/dataflow/ECB`) | un flux **`HICP`** (« Indices of Consumer Prices », DSD `ECB_ICP3`) à côté d'`ICP` |
| structure `HICP` | FREQ, REF_AREA, ADJUSTMENT, ICP_ITEM, DATA_PROVIDER, ICP_SUFFIX |
| `HICP/M.U2.N...ANR?lastNObservations=1` | 473 séries vivantes ; `M.U2.N.000000.4D0.ANR` = **3,2 au 2026-08** |
| `HICP/M.U2.N.000000.4D0.ANR?startPeriod=1990-01` | 200, 66 602 o, 0,43 s, **427 obs, 1991-01 → 2026-08** |
| titre | « HICP Inflation rate - Total - Annual rate of change », unité « Percentage change » |
| ancienne `ICP…4.ANR` | 348 obs, 1997-01 → 2025-12 |
| recouvrement | 348 mois communs, **25 diffèrent de 0,1 point** (rebasage), aucun de plus ; 2025-12 : 1,9 → 2,0 |
| `lastNObservations=400` sur la nouvelle | 200, 62 795 o, 0,50 s |

Derniers points servis : 2026-01 1,7 · 02 1,9 · 03 2,6 · 04 3,0 · 05 3,2 ·
06 2,8 · 07 2,9 · 08 3,2.

## 4. Calendrier de publications

Identifiants de release lus sur les fiches séries (lien `releases/calendar?rid=`) :

| publication | rid | séries témoins |
|---|---|---|
| Consumer Price Index | 10 | CPIAUCSL |
| Producer Price Index | 46 | PPIFIS |
| Employment Situation | 50 | PAYEMS, UNRATE |
| Gross Domestic Product | 53 | A191RL1Q225SBEA |
| Personal Income and Outlays | 54 | PCEPI |
| Advance Monthly Sales for Retail and Food Services | 9 | RSAFS |
| Job Openings and Labor Turnover Survey | 192 | JTSJOL |
| Unemployment Insurance Weekly Claims Report | 180 | ICSA |
| G.17 Industrial Production and Capacity Utilization | 13 | INDPRO |
| Surveys of Consumers | 91 | UMCSENT |
| New Residential Construction | 27 | HOUST |
| H.4.1 Factors Affecting Reserve Balances | 20 | WALCL (non suivie : hebdomadaire, bruit) |
| H.15 Selected Interest Rates | 18 | DGS10, FEDFUNDS (non suivie : quotidienne) |

Prochaines dates mesurées sur le calendrier public (fenêtre 2026-09-17 →
2026-11-30) : CPI 10-14 et 11-10 ; PPI 10-15, 11-13 ; emploi 10-02, 11-06 ;
PIB et PCE 09-30, 10-29, 11-25 ; ventes de détail 10-15, 11-17 ; JOLTS 09-29,
11-03 ; G.17 09-18, 10-16, 11-17 ; Michigan 09-25, 10-23, 11-20 ; mises en
chantier 09-17, 09-24, 10-20, 10-27, 11-18, 11-25 ; inscriptions au chômage
chaque jeudi.

- **« FOMC Press Release » (rid 101) apparaît CHAQUE JOUR** du 2026-09-17 au
  2026-09-23 (et au-delà) : c'est un flux de données, pas le calendrier des
  réunions. Écartée.
- **Le calendrier de septembre 2026 compte 870 entrées** (18 pages de 50),
  toutes publications confondues : les séries quotidiennes y publient chaque
  jour. `releases/dates` rend 1 000 lignes par appel → 90 jours tiennent en
  3 pages.
- Les heures (7:30, 9:00…) sont sur le calendrier web, **pas** dans l'API.

## 5. Coût FRED à froid et tailles

Script : `measure_cold.py` — client FRED réel, **limiteur réglé comme en
production** (1,5 req/s, rafale 20), transport simulé sans latence sur les
fixtures réelles : le temps mesuré est l'attente imposée par le limiteur.

| scénario | appels | attente |
|---|---|---|
| 7 groupes, séquentiel | **63** | **28,7 s** |
| 7 groupes, en parallèle | 63 | 28,7 s |
| `rates` seul | 18 | 0,0 s |
| `real_rates` seul | 6 | 0,0 s |
| `credit` seul | 12 | 0,0 s |
| `liquidity` seul | 5 | 0,0 s |
| `cycle` seul | 13 | 0,0 s |
| `stress` seul | 4 | 0,0 s |
| `commodities` seul | 5 | 0,0 s |
| courbe seule, à froid | 14 | 0,0 s |
| tableau de bord historique puis `rates` | 28 | 5,4 s |
| tout, à chaud | **0** | — |

63 = 58 séries étendues + 5 clés historiques (DGS2, DGS10, DGS30, T10Y2Y,
BAMLH0A0HYM2) dont l'entrée de cache est **partagée** avec le tableau de bord
historique (même clé : `limit=400`, mêmes paramètres). La courbe relit les
entrées du groupe `rates` et `real_rates` : 0 appel quand ils sont chauds.
Le relais MCP coupe à 30 s : d'où l'outil limité à 3 groupes (pire cas
18 + 13 + 12 = 43 appels, (43 − 20) / 1,5 ≈ 15 s).

Débit en régime : ~35 séries quotidiennes × 4 (TTL 6 h) + ~9 hebdomadaires
× 2 (12 h) + ~19 mensuelles/trimestrielles × 1 (24 h) ≈ **175 appels par
jour**, contre un plafond de 120 par minute.

Tailles servies (fixtures réelles) :

| réponse | octets |
|---|---|
| `/us/extended` (7 groupes) | **131 197** |
| groupe `rates` | 41 049 |
| `credit` | 25 115 |
| `liquidity` | 16 581 |
| `cycle` | 15 601 |
| `real_rates` | 13 798 |
| `stress` | 9 719 |
| `commodities` | 9 573 |
| `/us/curve` | 2 522 |
| `/us/calendar?days=90` | 7 250 |
| `/cftc/positioning` (9 contrats) | < 20 000 |

Sans échantillonnage hebdomadaire de l'historique court, le groupe `rates`
porterait 18 × ~250 points quotidiens × ~42 o ≈ 190 Ko à lui seul.
`/us/net-liquidity` depuis 2014 : ~660 points × ~110 o ≈ 73 Ko (estimé, la
fixture ne couvre que deux ans).

## 6. CFTC Commitments of Traders

Scripts : `measure_cftc*.py`. API Socrata, **sans en-tête d'authentification**.

| jeu | id | dernier rapport | `Last-Modified` | latence |
|---|---|---|---|---|
| Legacy, futures seuls | `6dca-aqww` | 2026-09-08 | Fri, 11 Sep 2026 19:30:08 GMT | 4,05 s (1er appel) |
| **Disaggregated, futures seuls** | **`72hh-3qpy`** | 2026-09-08 | Fri, 11 Sep 2026 19:30:10 GMT | 0,48 s |
| **TFF, futures seuls** | **`gpe5-46if`** | 2026-09-08 | Fri, 11 Sep 2026 19:30:10 GMT | 1,45 s |
| Legacy combiné | `jun7-fc8e` | 2026-09-08 | idem | 0,46 s |
| Disaggregated combiné | `kh3c-gbw2` | 2026-09-08 | idem | 0,90 s |
| TFF combiné | `yw9f-hn96` | 2026-09-08 | idem | 0,42 s |

Fraîcheur : rapport daté du **mardi 2026-09-08**, jeu mis à jour le
**vendredi 2026-09-11 à 15:30 ET**. Au 2026-09-17, la donnée a 9 jours.

Codes de contrats (rapport du 2026-09-08) :

| clé | code | nom CFTC | intérêt ouvert | rapport servi |
|---|---|---|---|---|
| ES | `13874A` | E-MINI S&P 500 - CHICAGO MERCANTILE EXCHANGE | 2 071 836 | TFF |
| NQ | `209742` | NASDAQ MINI - CHICAGO MERCANTILE EXCHANGE | 295 151 | TFF |
| ZN | `043602` | UST 10Y NOTE - CHICAGO BOARD OF TRADE | 5 225 295 | TFF |
| 6E | `099741` | EURO FX - CHICAGO MERCANTILE EXCHANGE | 942 464 | TFF |
| CL | `067651` | WTI-PHYSICAL - NEW YORK MERCANTILE EXCHANGE | 1 939 911 | Disaggregated |
| NG | `023651` | NAT GAS NYME - NEW YORK MERCANTILE EXCHANGE | 1 823 243 | Disaggregated |
| GC | `088691` | GOLD - COMMODITY EXCHANGE INC. | 411 227 | Disaggregated |
| SI | `084691` | SILVER - COMMODITY EXCHANGE INC. | 103 250 | Disaggregated |
| HG | `085692` | COPPER- #1 - COMMODITY EXCHANGE INC. | 297 491 | Disaggregated |

Pièges de nommage : le WTI NYMEX s'appelle « WTI-PHYSICAL » (une recherche
sur « CRUDE OIL, LIGHT SWEET » tombe sur le contrat d'ICE Europe, `067411`) ;
le gaz Henry Hub NYMEX s'appelle « NAT GAS NYME » (une recherche sur
« NATURAL GAS » ne rend rien) ; `20974+` est le Nasdaq **consolidé** (E-mini
+ micro), `13874U` le micro S&P. Les variantes non retenues : `043607`
(Ultra 10Y), `088695` (micro or), `209747` (micro Nasdaq).

**Pourquoi pas le Legacy sur les financiers**, mesuré sur ES au 2026-09-08 :

| découpage | long | short | net |
|---|---|---|---|
| Legacy non-commercial | 251 864 | 327 900 | −76 036 |
| Legacy commercial | 1 506 039 | 1 556 056 | −50 017 |
| TFF gérants d'actifs | 1 153 305 | 240 944 | **+912 361** |
| TFF fonds à levier | 155 517 | 496 621 | **−341 104** |
| TFF dealers | 213 184 | 898 526 | −685 342 |

Les 1,15 million de contrats longs des gérants d'actifs dépassent tout le
long « non-commercial » : ils sont rangés en « commercial » dans le Legacy.

Historique groupé (requête `in(...)` par jeu, depuis 2023-06-01, `$select`
réduit aux champs lus) :

| jeu | HTTP | taille | durée | lignes |
|---|---|---|---|---|
| Disaggregated (5 contrats) | 200 | 333 982 o | 0,76 s | 855 (171 par contrat) |
| TFF (4 contrats) | 200 | 313 636 o | 0,63 s | 684 (171 par contrat) |

- **Aucun trou** : 171 rapports par contrat du 2023-06-06 au 2026-09-08.
- **Écarts de 6 et 8 jours** : 4 par contrat — rapports datés du **lundi**
  2023-07-03 et 2025-11-10. La règle « consécutif = 7 jours » est fausse ;
  retenue : 5 à 9 jours.
- **Les champs `change_in_*` de la CFTC concordent** avec la différence des
  nets consécutifs sur **170 couples sur 170** (écarts de 6/8 jours compris),
  pour chacun des 9 contrats. La variation servie est recalculée.
- Code inconnu : 200 `[]`. SoQL invalide : **400** `query.compiler.malformed`.

Positionnement au 2026-09-08, fenêtre de 3 ans (157 rapports) :

| contrat | catégorie | net | percentile 3 ans | min / max de la fenêtre |
|---|---|---|---|---|
| ES | fonds à levier | −341 104 | 49,0 | −515 520 / −188 500 |
| NQ | fonds à levier | −31 872 | 59,2 | −89 125 / 17 619 |
| ZN | fonds à levier | −1 938 754 | 45,9 | −2 534 616 / −1 066 372 |
| 6E | fonds à levier | −33 285 | 14,0 | −65 198 / 56 107 |
| CL | managed money | 111 731 | 58,0 | −38 154 / 301 660 |
| NG | managed money | −96 742 | 22,9 | −160 729 / 108 350 |
| GC | managed money | 134 972 | 55,4 | −26 767 / 219 029 |
| SI | managed money | 14 386 | 35,0 | −8 983 / 49 488 |
| HG | managed money | 82 154 | **100,0** | −43 928 / 82 154 |

Le cuivre est au plus haut de ses trois ans : le percentile vaut 100, jamais
plus, parce que le rapport courant est dans la fenêtre.

## 7. Suite de tests

`python -m pytest -m "not network" -q -p no:cacheprovider`, sortie complète
dans un fichier : **1916 passed, 151 skipped, 10 deselected, 6 warnings**
(base : 1837 passed, 151 skipped, 10 deselected, 6 warnings ; +79 tests).

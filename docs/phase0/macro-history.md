# Historique macro long et libellés — mesures du 2026-09-16

Mesures qui justifient `docs/macro-history.md`. Branche
`fix/macro-history-labels`. Sorties complètes écrites dans un fichier puis
lues, jamais tronquées entre la mesure et la lecture.

## 0. Ce qui n'a PAS pu être mesuré : l'API FRED avec clé

Le `.env` local ne contient que `DATABASE_URL` et `SEC_EDGAR_USER_AGENT` :
**aucune `FRED_API_KEY`**. La clé de production n'a pas été récupérée
(elle serait passée en clair dans une sortie de commande). Conséquences :

- les appels `series/observations` sans clé répondent tous **HTTP 400** :
  `"Bad Request.  The value for variable api_key is not a 32 character
  alpha-numeric lower-case string."` — c'est cette mesure qui fait qu'un 400
  mentionnant `api_key` reste une **panne** dans `FredClient._get`, et
  n'est pas relayé en 422 ;
- la profondeur et la forme ont été vérifiées par l'export **sans clé**
  `fred.stlouisfed.org/graph/fredgraph.csv`, qui sert les mêmes séries et les
  mêmes transformations (`transformation=pc1`) ;
- **le message exact de FRED sur une fréquence plus haute que celle de la
  série** (`frequency=d` sur `CPIAUCSL`) n'est pas mesuré. Le code relaie en
  422 tout 400 dont le message ne mentionne pas `api_key` ; à confirmer au
  premier appel réel avec la clé (point ouvert).

## 1. Avant : ce que la production sert

Commande : outil MCP `macro_us_series(series_key="TREASURY_10Y")` (lecture
seule, production), 2026-09-16.

| mesure | valeur |
|---|---|
| observations | **120** |
| première date | 2026-03-31 |
| dernière date | 2026-09-14 |
| profondeur | **~5,5 mois** |
| valeurs `"."` (jours fériés) | 5 sur 120 |
| poids d'une observation JSON | ~95 octets (`realtime_start`, `realtime_end`, `date`, `value`) |

## 2. FRED, sans clé (`fredgraph.csv`)

Script : `measure2.py` (scratchpad de session), `httpx.get` direct.

| requête | HTTP | taille | durée | résultat |
|---|---|---|---|---|
| `id=DGS10&cosd=2000-01-01` | 200 | 110 327 o | 0,68 s | **6 966 lignes**, 2000-01-03 (6,58) → 2026-09-14 (4,97) |
| `id=CPIAUCSL&transformation=pc1&cosd=2024-01-01` | 200 | 631 o | 0,60 s | 32 lignes, colonne `CPIAUCSL_PC1`, 2024-01 (3,08834) → 2026-08 (3,35302) |
| `id=DTWEXBGS&cosd=2026-08-01` | 200 | 618 o | 0,52 s | 29 lignes, dernier point 2026-09-11 = 118,2126 |

Lecture :

- **DGS10 depuis 2000 = ~7 000 observations.** Au format JSON de l'API
  (~95 o par observation), cela fait **~660 Ko** : au-dessus du plafond MCP de
  200 Ko. D'où l'avertissement dans la description de `macro_us_series` et le
  `narrow_with` qui suggère `frequency=m`. En mensuel, 27 ans ≈ 320 points
  ≈ 30 Ko.
- **`pc1` est bien un glissement annuel en %** calculé par FRED (3,35 % en
  août 2026), là où la série de niveau vaut ~330.
- **`DTWEXBGS` vaut ~118**, base janvier 2006 = 100. L'ICE DXY, base mars
  1973 = 100, cote dans une tout autre zone : afficher la première sous le nom
  de la seconde est une erreur de lecture garantie.

## 3. BCE (SDMX, sans clé)

Même script. En-tête `Accept: application/json`.

| requête | HTTP | taille | durée | résultat |
|---|---|---|---|---|
| `FM/D.U2.EUR.4F.KR.DFR.LEV?lastNObservations=5` | 200 | 4 398 o | 0,64 s | **répond** ; 2026-09-16 = **2,50** ; `TITLE` = « Deposit facility - date of changes (raw data) - Level » |
| `FM/D.U2.EUR.4F.KR.MRR_FR.LEV?lastNObservations=5` | 200 | 4 500 o | 0,47 s | 2026-09-16 = **2,65** (DFR + 15 pb) |
| DFR `?startPeriod=1999-01-01` | 200 | **1 469 824 o** | 1,03 s | **10 121 obs**, 1999-01-01 (2,00) → 2026-09-16 (2,50) — quotidien calendaire |
| DFR `?startPeriod=2020-01-01&lastNObservations=10` | 200 | 5 113 o | 0,49 s | **10 obs seulement** (2026-09-07 → 2026-09-16) |
| HICP `?startPeriod=2000-01` | 200 | 48 493 o | 0,52 s | 312 obs, 2000-01 → **2025-12** |
| HICP `?startPeriod=2000-01-01` | 200 | 48 493 o | 0,92 s | identique : le format jour est accepté sur une série mensuelle |
| PIB `?startPeriod=2000-01-01` | 200 | 20 798 o | 1,50 s | 105 obs, 2000-Q1 → 2026-Q1 |
| DFR `?startPeriod=zzz` | **400** | 12 174 o | 0,33 s | page HTML d'erreur |
| DFR `?startPeriod=2030-01-01` | **400** | 12 174 o | 0,36 s | page HTML d'erreur |

Lecture :

- **La DFR répond**, sous la clé attendue. C'est elle que sert désormais
  `ECB_MAIN_RATE`.
- **`startPeriod` + `lastNObservations` se combinent en « les N derniers
  après la date »**. Transmettre la limite par défaut (120) avec une date de
  début rendrait donc les 120 derniers points et ignorerait la date. La route
  n'envoie `lastNObservations` avec un `start_period` que si `limit` est
  explicitement demandé.
- **Une date future ou illisible rend un 400 HTML**, que le client traduit en
  `None`, donc en `source: "none"`. La route refuse ces valeurs en 422 avant
  l'appel.
- **~145 octets par observation en SDMX brut** (1 469 824 / 10 121) : environ
  1 300 observations tiennent dans les 200 Ko du MCP. La DFR quotidienne
  complète est refusée par le transport ; la description de
  `macro_eu_series` le dit.
- **Constat hors périmètre** : le HICP (`ICP.M.U2.N.000000.4.ANR`) s'arrête
  à **2025-12** alors que la date du jour est 2026-09-16. Neuf mois sans
  publication sur une série mensuelle : la clé est probablement remplacée
  côté BCE. Non traité ici, signalé comme point ouvert.

## 4. Suite de tests

`python -m pytest -m "not network" -q -p no:cacheprovider`, sortie complète
dans un fichier : **1563 passed, 151 skipped, 10 deselected** (base
annoncée : 1501 passed ; +62 tests).

# Macro étendue — groupes FRED, courbe, liquidité nette, calendrier, CFTC

**Branche** : `feat/macro-extended`. **Base** : `main` (19249d3).
**Mesures** : `docs/phase0/macro-extended.md`.
**Audit d'origine** : `AUDIT_DATA.md` §2.7, §2.8, synthèse #11 ;
`docs/phase0/debrief_roadmap.md` (CFTC COT « à prendre » ; SPF/FOMC et
courbes GSW/Svensson écartés).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence.

Hors périmètre : EIA (lot suivant).

---

## 1. Le registre FRED passe de 14 à 72 clés

`app/services/macro_extended.py` porte une ligne par série ajoutée
(`SeriesSpec`) : identifiant, libellé servi, **unité et fréquence mesurées
sur la fiche FRED**, groupe, nature (taux ou niveau), note. `FredClient`
en dérive `SERIES`, `LABELS` et `NOTES` : une seule source de vérité.

- **`/macro/us/series/{key}` connaît les 72 clés** et sert en plus `unit`,
  `frequency` et `note` (`null` pour les clés historiques non décrites).
  Tout le contrat d'historique de la PR #99 s'applique.
- **Le tableau de bord historique ne change pas** : il itère sur
  `CORE_SERIES` (les 14 clés d'avant), pas sur `SERIES`. Sans cette
  séparation, `/macro/us/dashboard` aurait gonflé à 72 séries et 72 appels.
  Forme inchangée, donc pas de bump de `DASHBOARD_CACHE_VERSION` (reste `v2`).
- Le `Literal` de l'outil `macro_us_series` liste les 72 clés ; le test qui
  le compare à `FredClient.SERIES` reste la garde.

### Séries retenues (58 nouvelles)

| groupe | clés |
|---|---|
| `rates` | `TREASURY_1M/3M/6M/1Y/3Y/5Y/7Y/20Y`, `SPREAD_10Y_3M`, `EFFR`, `SOFR`, `IORB`, `FED_TARGET_UPPER/LOWER` (+ historiques `TREASURY_2Y/10Y/30Y`, `SPREAD_10Y_2Y`) |
| `real_rates` | `TIPS_5Y/10Y/30Y`, `BREAKEVEN_5Y/10Y`, `FORWARD_INFLATION_5Y5Y` |
| `credit` | `IG_OAS`, `BBB_OAS`, `CCC_OAS`, `EM_CORP_OAS`, `EURO_HY_OAS`, `MOODYS_AAA/BAA`, `AAA_SPREAD_10Y`, `BAA_SPREAD_10Y`, `SLOOS_CI_LARGE/SMALL` (+ `HIGH_YIELD_SPREAD`) |
| `liquidity` | `FED_BALANCE_SHEET`, `TGA_WEDNESDAY`, `TGA_WEEKLY_AVG`, `RRP_ON`, `RESERVES` (+ `net_liquidity` calculée) |
| `cycle` | `SAHM_RULE`, `RECESSION_PROBABILITY`, `NBER_RECESSION`, `INITIAL_CLAIMS`, `CONTINUING_CLAIMS`, `NONFARM_PAYROLLS`, `JOB_OPENINGS`, `QUITS_RATE`, `INDUSTRIAL_PRODUCTION`, `CAPACITY_UTILIZATION`, `CORE_CAPEX_ORDERS`, `CONSUMER_SENTIMENT`, `OECD_LEADING_INDICATOR` |
| `stress` | `NFCI`, `ANFCI`, `STLFSI`, `VIX` |
| `commodities` | `WTI_SPOT`, `BRENT_SPOT`, `HENRY_HUB_SPOT`, `COPPER_PRICE`, `IRON_ORE_PRICE` |

### Séries écartées

| série | raison (mesurée) |
|---|---|
| `USSLIND` | arrêtée : dernier point 2020-02, fiche figée au 2020-04-14. Remplacée par `USALOLITOAASTSAM` (OCDE), vivant au 2026-08. |
| `GDPNOW` | vivante, mais c'est l'**estimation d'un modèle** pour un trimestre non publié, donc une prévision. La doctrine (`debrief_roadmap.md`, cat. 10) écarte les prévisions. **Exception prise le 2026-11-17, voir ci-dessous** — et toujours hors de `EXTENDED_SERIES`. |
| `DFF` | doublon d'`EFFR` avec week-ends remplis par report. `EFFR` (NY Fed) est sur les mêmes jours ouvrés que `SOFR`. |

### GDPNow : l'exception du 2026-11-17

**Décision de Daoudi** (`#309`, 2026-11-17 00:00 UTC) : servir l'estimation en
temps réel « même si ça vient de prévisions de modèle », **si une
revérification conclut que c'est une bonne idée**. Elle l'a conclu
(`docs/phase0/gdpnow.md`, critères fixés avant la mesure) : hors 2020, erreur
absolue moyenne **0,61 point** sur 57 trimestres contre **1,51** pour « comme
le trimestre d'avant », signe juste **96,5 %** du temps.

Les bornes de l'exception, qui ne s'étend à aucune autre prévision (les
perspectives de l'EIA, R25, restent à poser à Daoudi) :

1. **Étiquetée** : `kind: "model_estimate"` dans le payload, une route ou un
   bloc à part, **jamais une ligne de `EXTENDED_SERIES`** ni d'un groupe de
   séries publiées.
2. **Datée** : la date de l'estimation (`last_updated` de FRED, ou la date
   du classeur de l'Atlanta Fed), jamais l'heure de lecture.
3. **Avec son erreur** : l'erreur mesurée **au délai de l'estimation
   affichée** — à plus de 60 jours de la publication elle est de 1,30 point,
   à moins de 30 jours de 0,67 (§5.4 de la Phase 0) — et la cible dite : la
   première estimation du BEA, elle-même révisée de 0,95 point en moyenne.
4. **Aucun seuil, aucun régime, aucune « récession annoncée »** tirés de
   l'estimation ; elle n'entre pas dans `app/services/macro_regime.py`.

### La licence ICE, dite partout où elle mord

Depuis avril 2026 FRED ne diffuse que **3 ans** des séries ICE BofA. Mesuré :
l'export commence au 2023-09-18 quelle que soit la date demandée — y compris
pour la clé historique `HIGH_YIELD_SPREAD`, qui le taisait. Les six séries
portent `note` (dans les indicateurs de groupe et dans `/series`) ; les
descriptions de `macro_us_series` et `macro_us_extended` le disent.

## 2. `GET /api/v1/macro/us/extended?groups=…`

Sept groupes, chacun servi **comme le tableau de bord historique** (`value`,
`date`, `value_{3mo,6mo,1y}_ago`, `change_*_abs`, `change_*_pct`,
`history_12mo`, `series_id`, `label`) plus `unit`, `frequency`,
`history_sampling` et `note`.

Enveloppe `{source, data, cached}` ; `data = {groupe: {label, status,
indicators}}`, `status` ∈ `ok | partial | unavailable`.

- **Historique court échantillonné à la semaine pour les séries
  quotidiennes** (`history_sampling: "weekly_last"`) : 18 séries × ~250
  points quotidiens auraient porté le groupe `rates` à ~190 Ko. Mesuré :
  41 Ko ; les 7 groupes : 131 Ko.
- **`change_*_pct` à `null` sur les taux et spreads** (`rate_like`), comme
  avant : la variation d'un taux se lit en points.
- **Dégradation** : une série en panne sort à `null`, le groupe passe
  `partial`. Clé FRED absente → tous les groupes `unavailable` avec
  `unavailable_reason: "fred_key_missing"`, `source: "none"`, **aucun
  appel**. Un groupe `unavailable` n'est pas caché.
- `groups` : liste séparée par des virgules, casse libre, doublons retirés ;
  valeur inconnue → **422** avant tout appel.

### Cache et TTL

| niveau | clé | TTL |
|---|---|---|
| série | `fred:OBSERVATIONS:V2:{id}:400:…` (inchangée) | selon la fréquence mesurée : `macro` 6 h (quotidienne), `macro_weekly` 12 h, `macro_monthly` 24 h (mensuelle et trimestrielle) |
| groupe | `fred:EXTENDED:V1:{groupe}` | celui de sa série la plus rapide (`group_ttl_key`) |
| courbe | `fred:CURVE:V1:{date|LATEST}` | 6 h |
| calendrier | `fred:RELEASE_DATES:V1:{début}:{fin}:{page}` | `macro_calendar` 12 h |

Le TTL n'entre pas dans la clé des observations : le groupe `rates` et le
tableau de bord historique **partagent** leurs entrées sur DGS2, DGS10, DGS30,
T10Y2Y et BAMLH0A0HYM2. Aucune clé existante n'a changé de TTL, donc aucun
bump (la règle du namespace de `earnings_v2` ne s'applique pas).

`EXTENDED_CACHE_VERSION = "v1"` (`app/services/fred.py`) protège les trois
payloads étendus cachés.

### Budget FRED — mesuré, et c'est lui qui a dessiné l'outil MCP

| scénario à froid | appels | attente imposée par `FRED_LIMITER` |
|---|---|---|
| les 7 groupes | **63** | **28,7 s** |
| un groupe | 4 à 18 | 0 s |
| courbe | 14 (0 si `rates`/`real_rates` chauds) | 0 s |
| à chaud | 0 | — |

Le limiteur (1,5 req/s, rafale 20) n'a pas été touché : son pire cas sur
60 s (110) est la seule chose qui tienne le plafond de 120/min. Conséquences :

- **Le front doit charger la macro étendue groupe par groupe**, pas en un
  appel. Un appel « tout » à froid dépasse les 20 s du front.
- **L'outil MCP exige 1 à 3 groupes** : le relais interne coupe à 30 s ;
  trois groupes coûtent au pire 43 appels (~15 s).
- En régime : ~175 appels FRED par jour.

## 3. Liquidité nette

`WALCL − WDTGAL − RRPONTSYD × 1 000`, en **millions de dollars**, servie dans
le groupe `liquidity` (`indicators.net_liquidity`) et en série longue par
`GET /api/v1/macro/us/net-liquidity?observation_start=…`.

- **Dates alignées** : un point par mercredi où les TROIS valeurs existent
  (`WALCL` et `WDTGAL` sont des niveaux du mercredi ; `RRPONTSYD` est lue au
  même mercredi). Un mercredi incomplet est écarté et listé dans
  `dates_skipped` — **jamais** de report de la veille (3 cas depuis 2021, des
  jours fériés).
- **Unités** : `RRPONTSYD` est en milliards, les deux autres en millions.
  Sans conversion, le 2023-01-04 aurait servi 8 125 579 M$ au lieu de
  5 898 267 M$. Un test verrouille ce cas.
- **`WDTGAL` et non `WTREGEN`** : `WTREGEN` est une moyenne de semaine.
  Mélanger une moyenne et un niveau déplace le résultat de 23 Md$ en médiane,
  216 Md$ au pire. `WTREGEN` reste servie (`TGA_WEEKLY_AVG`), hors calcul.
- Chaque point porte ses trois composantes : la soustraction se vérifie.
- **Série longue bornée au 2014-01-01** (422 avant) : avant la facilité ON RRP
  permanente, `RRPONTSYD` est vide les jours sans opération (0 mercredi
  aligné sur 52 en 2004-2006) et `null ≠ 0` interdit d'y lire zéro. Défaut :
  deux ans. Trois appels à froid.

## 4. `GET /api/v1/macro/us/curve?date=…`

Courbe nominale (1M, 3M, 6M, 1Y, 2Y, 3Y, 5Y, 7Y, 10Y, 20Y, 30Y) et réelle
(TIPS 5/10/30) à `as_of`, et deux comparaisons, `1m_ago` et `1y_ago`.
Décidé parce que c'est la lecture la plus demandée d'une courbe et qu'elle
ne coûte **rien** de plus quand `rates` est chaud. Pas d'interpolation
(GSW/Svensson restent écartés) : des points cotés, rien d'autre.

- **Une courbe = une séance** : la date est lue sur le 10 ans (continu depuis
  1962), puis chaque maturité est prise **à cette date exacte**. Maturité
  absente → `null` + `missing_tenors` ; jamais la valeur d'une autre séance.
  (Le 1 mois n'existe qu'après 2001, le 20 ans a un trou 1987-1993, le 30 ans
  2002-2006.)
- `spreads.10Y_2Y` et `10Y_3M` sont recalculés sur la courbe servie.
- Avec `date` : fenêtre [date − 13 mois, date] par maturité, 14 appels à
  froid. Date future ou avant 1962-01-02 → 422.

## 5. `GET /api/v1/macro/us/calendar?days=…`

Prochaines publications de 11 releases FRED suivies (CPI 10, PPI 46,
emploi 50, PIB 53, PCE 54, ventes de détail 9, JOLTS 192, inscriptions au
chômage 180, G.17 13, Michigan 91, mises en chantier 27 ; identifiants
mesurés), triées, avec `days_ahead`.

- `fred/releases/dates`, `include_release_dates_with_no_data=true` (sinon
  FRED exclut précisément les dates futures), fenêtre en
  `realtime_start`/`realtime_end`, pagination par 1 000, **3 pages au plus**
  (~870 lignes par mois toutes releases confondues). Au-delà :
  `truncated: true`.
- `days` : 1 à 90, défaut 30 ; hors bornes → 422.
- **FOMC écarté** : la release « FOMC Press Release » apparaît chaque jour
  du calendrier FRED. Les réunions du FOMC ne sont pas servies.
- **Pas d'heure** : l'API FRED n'en donne pas (le calendrier web, si).
- Clé absente → `source: "none"`, `releases: []`, sans appel.
- **Non vérifié contre l'API réelle** (pas de clé) : forme documentée, dates
  de la fixture mesurées sur le calendrier public. Premier point à contrôler
  au déploiement.

## 6. BCE : le HICP figé à 2025-12

Tout le flux `ICP` (`ICP.M.*.N.000000.4.ANR`, 35 pays) s'arrête à 2025-12.
La BCE publie désormais le flux **`HICP`** (DSD `ECB_ICP3`) :
`HICP.M.U2.N.000000.4D0.ANR`, même mesure (glissement annuel, zone euro à
composition variable, Eurostat), 1991-01 → **2026-08 (3,2 %)**. Recouvrement
de 348 mois : 25 écarts de 0,1 point (rebasage), aucun au-delà.

- `EcbClient.SERIES["HICP"]` pointe sur la nouvelle série, libellé précisé.
  `_split_series` coupe au premier point : le flux `HICP` est lu sans autre
  changement de code.
- **Bump `DASHBOARD_CACHE_VERSION` v2 → v3** (`app/services/ecb.py`) : un
  tableau de bord caché aurait servi l'inflation de décembre 2025. Les clés
  par série portaient déjà l'identifiant SDMX complet (PR #99) : elles
  s'invalident seules.

## 7. `GET /api/v1/macro/cftc/positioning?contracts=…`

Nouvelle source : API Socrata de la CFTC (`publicreporting.cftc.gov`), sans
clé. `app/services/cftc.py` (client) et `app/services/cot_positioning.py`
(logique pure).

### Architecture

- `CftcClient` sur `app.state.cftc`, ouvert et fermé dans `lifespan`.
- **`CFTC_LIMITER`** propre (1 req/s, rafale 4) — jamais `SEC_LIMITER` ni
  `FINRA_LIMITER`.
- **Ne lève jamais** : timeout, HTTP ≠ 200, corps non-liste → `None` +
  warning. Un rapport en panne met ses seuls contrats en `unavailable`
  (`report_unreachable`) ; les deux en panne → `source: "none"`.
- `CFTC_APP_TOKEN` optionnel, envoyé en `X-App-Token`, jamais journalisé ;
  le boot logge `cftc=anonyme|jeton`.
- **2 requêtes** pour les 9 contrats (une par rapport, filtre `in(...)` et
  date côté serveur, `$select` réduit), cachées 6 h
  (`cftc:COT:V1:{rapport}:{codes}:{début}`, TTL `cftc_cot`). 6 h et non
  7 jours : publication le vendredi, même raisonnement que `short_interest`.

### Contrats et rapports

| clé | code CFTC | rapport | catégorie servie |
|---|---|---|---|
| ES | `13874A` | TFF, futures seuls | `leveraged_funds` (+ `secondary` : `asset_managers`) |
| NQ | `209742` | TFF | idem |
| ZN | `043602` | TFF | idem |
| 6E | `099741` | TFF | idem |
| CL | `067651` | Disaggregated, futures seuls | `managed_money` |
| NG | `023651` | Disaggregated | idem |
| GC | `088691` | Disaggregated | idem |
| SI | `084691` | Disaggregated | idem |
| HG | `085692` | Disaggregated | idem |

**Un rapport par contrat, nommé dans le payload.** Legacy écarté : sur le
E-mini S&P 500, les 1,15 million de contrats longs des gérants d'actifs
dépassent tout le long « non-commercial » — ils sont classés « commercial ».
Le net non-commercial (−76 036) ne dit ni ce que font les fonds indiciels
(+912 361) ni ce que font les fonds à levier (−341 104). Disaggregated pour
les matières : il isole les gérants (CTA, fonds) des swap dealers que le
Legacy range avec les producteurs.

### Payload par contrat

`report_date` (mardi), `typical_release_date` (vendredi), `data_age_days`,
`long`, `short`, `net`, `net_change_1w`, `open_interest`,
`net_pct_open_interest`, `percentile_3y`, `window_3y` (rapports, bornes
min/max), et `dataset_last_modified` (en-tête Socrata réel) par rapport.

- **`net_change_1w`** recalculé entre deux rapports distants de **5 à 9
  jours** — la CFTC date certains rapports du lundi (6 et 8 jours mesurés).
  Au-delà : `null` + `previous_report_missing`. Mesuré : il concorde avec les
  champs `change_in_*` de la CFTC sur 170 couples sur 170.
- **`percentile_3y`** = part des rapports des 3 dernières années dont le net
  est ≤ au net actuel (le courant inclus : 100 = plus haut de la fenêtre,
  cas du cuivre au 2026-09-08). Moins de 150 rapports → `null` +
  `insufficient_history`.
- **Aucun verdict**, aucun mot « extrême » : c'est un quatrième vocabulaire,
  une mesure de position.
- `contracts` : liste séparée par des virgules, casse libre ; inconnu → 422.

## 8. MCP : 52 → 57 outils

| outil | route |
|---|---|
| `macro_us_extended(groups)` | `/macro/us/extended` — **1 à 3 groupes, obligatoire** |
| `macro_us_curve(date?)` | `/macro/us/curve` |
| `macro_us_net_liquidity(observation_start?)` | `/macro/us/net-liquidity` |
| `macro_calendar(days?)` | `/macro/us/calendar` |
| `cftc_positioning(contracts?)` | `/macro/cftc/positioning` |

Répartition : `health` 1 + ticker 29 + data **27**. Compteurs épinglés mis à
jour dans les quatre fichiers (`test_mcp_socle.py`,
`test_mcp_ticker_tools.py`, `test_mcp_data_tools.py`,
`test_portfolio_dca.py`). `MacroGroup` et `CotContract` sont des `Literal`
comparés par test à `GROUP_IDS` et `CONTRACT_KEYS`. Aucun `from __future__`
ajouté. Tailles : 131 Ko pour les 7 groupes (l'outil n'en sert que 3 au
plus), 41 Ko pour le plus gros groupe, < 20 Ko pour le COT, ~73 Ko pour la
liquidité nette depuis 2014.

## 9. Changements front suggérés (finterminal-front)

Aucun n'est bloquant : `/macro/us/dashboard` et `/macro/eu/dashboard` ne
changent pas de forme.

1. **Nouvelles sections Macro**, une requête par section
   (`/macro/us/extended?groups=<un groupe>`), chargées au défilement ou
   l'une après l'autre — jamais les sept en parallèle à froid :
   - « Courbe des taux » : graphique `/macro/us/curve` (trois courbes :
     aujourd'hui, −1 mois, −1 an ; TIPS en pointillé), tuiles EFFR / SOFR /
     IORB / fourchette cible ;
   - « Taux réels et inflation anticipée » ;
   - « Crédit » : spreads IG/BBB/HY/CCC, avec la mention de la licence ICE
     (`note`) sous les graphiques longs ;
   - « Liquidité Fed » : `net_liquidity` en tête (unité **millions**, à
     afficher en milliers de milliards), composantes, lien vers la série
     longue `/macro/us/net-liquidity` ;
   - « Cycle », « Stress financier », « Matières premières ».
   Afficher `history_sampling` n'est pas nécessaire, mais les sparklines
   quotidiennes sont hebdomadaires : ne pas les étiqueter « quotidien ».
2. **Calendrier** : panneau « Prochaines publications » (`/macro/us/calendar`),
   date + `label` + « dans N jours », sans heure.
3. **Positionnement** : tableau `/macro/cftc/positioning` — net, variation,
   jauge 0-100 du `percentile_3y`, catégorie servie en petit, et **l'âge de
   la donnée** (`report_date`, `data_age_days`) visible. Pas de couleur
   « signal ». Sur la page portefeuille, rattacher CL/NG/GC/SI/HG au bloc
   `commodities` de `/portfolio/macro-context` par `yahoo_symbol`.
4. **Zone euro** : rien à faire, `hicp` redevient à jour (2026-08) dès le
   premier chargement après déploiement.

## 10. Points ouverts

- **API FRED avec clé non mesurée** (toujours pas de clé locale) : vérifier au
  déploiement `fred/releases/dates` (bornage des dates futures par
  `realtime_*`, forme) et le coût réel à froid (latence réseau en plus des
  28,7 s d'attente du limiteur).
- **Préchauffage** : rien ne chauffe les groupes ; le premier visiteur après
  expiration paie. Une tâche de fond qui relit un groupe par minute serait la
  vraie réponse — hors périmètre.
- **`GDPNOW`** : tranché le 2026-11-17 (exception étiquetée, §1 « GDPNow :
  l'exception du 2026-11-17 ») ; servi par R24-1.
- **`/health`** ne liste pas la CFTC (ni FINRA) dans `sources`.
- **Réunions du FOMC** : aucune source mesurée ici ; le calendrier FRED ne les
  porte pas proprement.
- **EIA** : lot suivant, point de branchement commun avec le COT
  (`yahoo_symbol`).

# Eurostat — inflation et activité par pays — mesure du 2026-12-28

Lot **P24** (Atlas des pays). Écran proposé : **Macro > Inflation et activité**.
Appels réels faits le 2026-12-28 vers 13 h 30 (heure de Paris), User-Agent `FinTerminal-measure`, aucune clé.

## En une phrase

**À brancher, mais pas avec `prc_hicp_manr` : ce jeu est FIGÉ à 2025-12.** L'inflation vivante est dans
`prc_hicp_minr` (filtre `coicop18=TOTAL`, `unit=RCH_A`), à jour jusqu'à **2026-11**. Les trois autres
jeux (chômage, PIB, production industrielle) sont vivants. Ce qu'Eurostat ajoute au BCE déjà servi :
**le détail par pays** (38 à 46 zones selon le jeu) et **la production industrielle européenne**, que
FinTerminal ne sert nulle part aujourd'hui.

---

## 1. Ce qui est déjà servi (clone `finterminal-audit/file`, lecture seule)

**Aucun client Eurostat dans `app/`.** Le seul mot « Eurostat » du code est un libellé :
`app/services/ecb.py:127`. Le reste vit dans `docs/` (veille et mesures).

Ce que la BCE sert déjà, **zone euro seulement, une valeur par indicateur** (`app/services/ecb.py:91-120`) :

| Clé servie | Série BCE | Ligne |
|---|---|---|
| `HICP` | `HICP.M.U2.N.000000.4D0.ANR` — inflation zone euro, glissement annuel (flux `HICP` depuis le 2026-09-17, l'ancien flux `ICP` s'arrête à 2025-12) | `ecb.py:99-105` |
| `GDP_EUR` | `MNA.Q.Y.I10.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.LR.GY` — PIB réel zone euro à 21, glissement annuel | `ecb.py:106-114` |
| `UNEMPLOYMENT_EUR` | `LFSI.M.I10.S.UNEHRT.TOTAL0.15_74.T` — chômage zone euro à 21 | `ecb.py:116` |
| `ECB_MAIN_RATE`, `ECB_MRR`, `EURIBOR_3M`, `ESTR` | taux | `ecb.py:94-120` |

- Routes : `GET /api/v1/macro/eu/dashboard` (`app/routes/macro.py:397`) et `GET /api/v1/macro/eu/series/{series_key}` (`app/routes/macro.py:422`), toutes deux `source: "ecb"`.
- Outils MCP : `macro_eu_dashboard` (`app/mcp_tools_data.py:1522`) et `macro_eu_series` (`app/mcp_tools_data.py:1530`), clés figées en `Literal` (`app/mcp_tools_data.py:116-119`) : les sept clés ci-dessus, **aucune clé par pays**.
- **Production industrielle : seulement les États-Unis** (FRED `INDPRO`, `app/services/macro_extended.py:258`). Rien pour l'Europe.

Ce que disent les docs :
- `docs/parallele/lots.md:525-546` (section P24) : « la page Macro couvre surtout les États-Unis et la zone euro (FRED, BCE) … **Aucune fiche par pays** » (`lots.md:532-533`) ; Eurostat cité parmi les « producteurs officiels — à vérifier » (`lots.md:542`).
- `docs/parallele/veille/P25-eurostat.md` : Eurostat déjà **mesuré et RETENU le 2026-12-15**, mais pour les finances publiques (dette `gov_10dd_edpt1`, dépenses `gov_10a_exp`) — pas pour l'inflation ni l'activité.
- `docs/parallele/veille/P24-DECISION-DBNOMICS.md:70-90` : décision « un client par producteur, Eurostat = un parseur JSON-stat, DBnomics hors du chemin de la donnée ».
- `docs/phase0/contrat-sources-pays.md:153-186` : contrat de parsage JSON-stat déjà écrit, avec le piège des trous (voir § 5).

**Une nuance qui compte pour le verdict** : le flux `HICP` de la BCE porte AUSSI les pays. Mesuré aujourd'hui :
`https://data-api.ecb.europa.eu/service/data/HICP/M.FR.N.000000.4D0.ANR?lastNObservations=3&format=csvdata` → 200,
`text/csv`, 1 283 octets, France 2026-09 = 3,4 ; 2026-10 = 3,7 ; **2026-11 = 3,1** — exactement les chiffres d'Eurostat.
FinTerminal ne l'interroge que pour `U2`.

---

## 2. Mesure réelle

### Le piège d'abord : `prc_hicp_manr` est mort

| | |
|---|---|
| URL | `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_manr?format=JSON&lang=EN&geo=FR&geo=DE&geo=IT&geo=ES&geo=EA20&geo=EA&geo=EU27_2020&coicop=CP00&unit=RCH_A` |
| Réponse | **200**, `application/json`, 40 892 octets, 0,53 s |
| Titre lu dans le fichier | « HICP - monthly data (annual rate of change) **(1997-2025)** » |
| `updated` | **2026-02-06** |
| Bornes | 1997-01 → **2025-12** (France 2025-12 = 0,7 %) |

Le catalogue Eurostat (`/catalogue/toc/txt`, 200, 2 031 362 octets) confirme : toute la famille `prc_hicp_manr / midx / mmor / mv12r / fp / cann…` porte « (…-2025) ». Le remplaçant est **`prc_hicp_minr`** (« HICP - ECOICOP ver.2 - indices and rates of change, monthly data »), 1996-01 → 2026-11. Même rupture que celle que la BCE a vécue sur son flux `ICP` (`ecb.py:99-104`).

### Les quatre jeux vivants

| Jeu | URL exacte (filtrée) | HTTP | content-type | Taille | Première période | Dernière période | Fréq. | `updated` | Délai mesuré |
|---|---|---|---|---|---|---|---|---|---|
| Inflation `prc_hicp_minr` | `…/data/prc_hicp_minr?format=JSON&lang=EN&geo=FR&geo=DE&geo=IT&geo=ES&geo=EA20&geo=EA21&geo=EA&geo=EU27_2020&coicop18=TOTAL&unit=RCH_A` | 200 | `application/json` | 49 276 o | 1997-01 (pays, `EA`) ; 2000-12 (`EA20`, `EA21`) | **2026-11** | mensuelle | 2026-12-17 | 17 jours après la fin du mois ; donnée la plus fraîche = 28 jours d'âge aujourd'hui |
| Chômage `une_rt_m` | `…/data/une_rt_m?format=JSON&lang=EN&geo=FR&geo=DE&geo=IT&geo=ES&geo=EA20&geo=EA&geo=EU27_2020&s_adj=SA&age=TOTAL&sex=T&unit=PC_ACT` | 200 | `application/json` | 48 250 o | 1983-01 (FR, IT) ; 1986-04 (ES) ; 1991-01 (DE) ; 2000-01 (UE27) | **2026-10** | mensuelle | 2026-12-22 | 52 jours après la fin du mois |
| PIB `namq_10_gdp` | `…/data/namq_10_gdp?format=JSON&lang=EN&geo=FR&geo=DE&geo=IT&geo=ES&geo=EA20&geo=EA&geo=EU27_2020&unit=CLV_PCH_SM&s_adj=SCA&na_item=B1GQ` | 200 | `application/json` | 20 201 o | 1981-Q1 (FR) ; 1992-Q1 (DE) ; 1996-Q1 (ES, zones) ; 1997-Q1 (IT) | **2026-Q3** | trimestrielle | 2026-12-23 | 84 jours après la fin du trimestre (version détaillée ; l'estimation rapide n'est pas mesurée) |
| Production industrielle `sts_inpr_m` | `…/data/sts_inpr_m?format=JSON&lang=EN&geo=FR&geo=DE&geo=IT&geo=ES&geo=EA20&geo=EA&geo=EU27_2020&indic_bt=PRD&nace_r2=B-D&s_adj=SCA&unit=I21` | 200 | `application/json` | 74 506 o | 1990-01 (FR, IT) ; 1991-01 (DE, zones) ; 1992-01 (ES) | **2026-10** | mensuelle | 2026-12-17 | 47 jours après la fin du mois |

`…` = `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0`. Temps de réponse : 0,1 à 0,6 s.

### Valeurs réelles lues dans les fichiers (3 par jeu)

| Jeu | Pays | Période | Valeur | Unité (libellé du fichier) |
|---|---|---|---|---|
| `prc_hicp_minr` | France | 2026-11 | **3,1** | Annual rate of change (%) |
| `prc_hicp_minr` | Italie | 2026-10 | **5,6** | idem |
| `prc_hicp_minr` | Zone euro `EA21` | 2026-11 | **3,7** (mais `EA20` = **3,6**) | idem |
| `une_rt_m` | France | 2026-10 | **8,3** | Percentage of population in the labour force, CVS |
| `une_rt_m` | Espagne | 2026-10 | **10,3** | idem |
| `une_rt_m` | Allemagne | 2026-10 | **4,1** | idem |
| `namq_10_gdp` | France | 2026-Q3 | **−0,2** | Chain linked volumes, % change vs same period previous year, CVS-CJO |
| `namq_10_gdp` | Espagne | 2026-Q3 | **2,7** | idem |
| `namq_10_gdp` | Zone euro `EA20` | 2026-Q3 | **1,3** | idem |
| `sts_inpr_m` | Allemagne | 2026-10 | **89,4** | Index, 2021=100, CVS-CJO, industrie hors construction (B-D) |
| `sts_inpr_m` | France | 2026-10 | **103,6** | idem |
| `sts_inpr_m` | Italie | 2026-10 | **94,4** | idem |

Recoupement : France inflation 2026-11 = 3,1 chez Eurostat **et** à la BCE (flux `HICP`). Zone euro 2026-10 = 4,0, cohérent avec la valeur citée par D49 (`docs/chantiers.md:821`).

### Les codes de zone ne sont pas les mêmes d'un jeu à l'autre (mesuré)

| Jeu | `EA` | `EA20` | `EA21` | `EU27_2020` |
|---|---|---|---|---|
| `prc_hicp_minr` | oui | oui | oui | oui |
| `une_rt_m` | **absent** | **absent** | oui (profondeur non mesurée) | oui |
| `namq_10_gdp` | oui | oui | oui | oui |
| `sts_inpr_m` | **absent** | oui | oui | oui |

Seul `EA21` est présent partout. `EA20` et `EA21` diffèrent déjà (inflation 2026-11 : 3,6 contre 3,7).

### SDMX (même données, autre format)

`https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/une_rt_m/M.SA.TOTAL.PC_ACT.T.FR?startPeriod=2026-08`
→ 200, `application/vnd.sdmx.genericdata+xml;version=2.1`, 1 397 octets ; même URL avec `&format=SDMX-CSV` → 200,
`application/vnd.sdmx.data+csv;version=1.0.0`, 321 octets, 3 lignes : France 2026-08 = 8,2 ; 2026-09 = 8,3 ; 2026-10 = 8,3,
colonne `LAST UPDATE` = 22/12/26. Le SDMX-CSV est le plus simple à lire (une ligne par observation, pas de piège d'index).

### Quotas et limites

- **Aucune clé, aucune limite de débit écrite** dans le guide de l'API
  (`https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access/api-detailed-guidelines/api-statistics`, 200, lu : aucune occurrence de « rate limit », « quota », « 429 »).
- Seule limite documentée : **les grosses extractions passent en asynchrone**. Citation : « API can determine if the response can be returned immediately or asynchronously. In case of an asynchronous response, API will return … `{"warning":{"status":413, "label":"ASYNCHRONOUS_RESPONSE. Your request will be treated asynchronously. Please try again later."}}` API Statistics will not notify the user when the file is ready, the request must be made again to check its status. »
- Mesuré : `sts_inpr_m` **sans aucun filtre** → 200, `application/json`, **311 406 383 octets en 84 s**, pas de 413. Le seuil asynchrone n'a donc pas été atteint : **non mesuré**.
- Une vingtaine d'appels d'affilée aujourd'hui : aucun refus.

### Licence

Lue sur `https://ec.europa.eu/eurostat/web/main/help/copyright-notice` (200, 175 247 octets) :

> « Reuse of statistical data, metadata, publications, and other dissemination tools published on this website for commercial or non-commercial purposes is authorised provided the source is acknowledged. The reuse policy of the European Commission is implemented by the Decision of 12 December 2011 … »

> « … you can re-use the content provided you acknowledge the source and indicate any changes you have made. »

À servir avec la donnée : **« Source : Eurostat »** et la mention de toute transformation. Usage commercial autorisé. Aucun produit payant caché, aucune clé.

---

## 3. Volume pour Postgres

**Séries « tête » (celles de l'écran), tous pays, tout l'historique** — mesuré par quatre appels filtrés sans filtre de pays :

| Jeu | Zones | Valeurs | Octets JSON |
|---|---|---|---|
| `prc_hicp_minr` (TOTAL, RCH_A) | 46 | 14 251 | 187 346 |
| `une_rt_m` (SA, TOTAL, T, PC_ACT) | 38 | 14 981 | 199 012 |
| `namq_10_gdp` (B1GQ, CLV_PCH_SM, SCA) | 44 | 5 208 | 70 252 |
| `sts_inpr_m` (PRD, B-D, SCA, I21) | 42 | 13 791 | 230 048 |
| **Total** | | **48 231** | 0,69 Mo |

À ~60-100 octets par ligne en base avec index (ordre de grandeur, non mesuré en Postgres) : **3 à 5 Mo**. Ajouter l'indice (`I25`) et les autres unités de l'inflation multiplie au plus par 5.

**Jeux complets** (colonne « values » du catalogue Eurostat) : `prc_hicp_minr` 22 673 877 + `une_rt_m` 761 732 + `namq_10_gdp` 8 458 464 + `sts_inpr_m` 12 912 346 = **44,8 millions de valeurs**, soit **~3 à 4 Go** en base (estimation, non mesurée). Inutile : l'inflation détaillée compte 555 postes de consommation et 5 unités par pays.

Les 46 zones de l'inflation : 27 pays de l'UE + AL, CH, GE, IS, ME, MK, NO, RS, TR, UK, US, XK + agrégats EA, EA19, EA20, EA21, EEA, EU, EU27_2020.

---

## 4. Verdict : **à brancher** (lot P24, écran Macro > Inflation et activité)

**Ce que ça ajoute au BCE déjà servi :**
1. **Les pays.** La BCE servie = zone euro seule (`ecb.py:105-116`). Eurostat donne inflation, chômage, PIB et production industrielle pour 38 à 46 zones, dont la France, l'Allemagne, l'Italie, l'Espagne, mais aussi le Royaume-Uni, la Suisse, la Norvège, la Turquie, les États-Unis (inflation).
2. **La production industrielle européenne** : absente de FinTerminal (seul `INDPRO` américain, `macro_extended.py:258`).
3. **La profondeur pays** : chômage France et Italie depuis 1983, PIB France depuis 1981.
4. **La date de mise à jour de la donnée** (`updated` dans chaque réponse), contrairement à un agrégateur.

**Ce que ça n'ajoute pas :** la zone euro elle-même (même série que la BCE, mêmes chiffres), ni de fraîcheur (la BCE a la France à 2026-11 aussi).

**Alternative moins chère pour l'inflation seule :** étendre la clé BCE déjà branchée à `HICP.M.{pays}.N.000000.4D0.ANR` (mesuré, France = 3,1 en 2026-11) — zéro parseur neuf. Mais pour chômage, PIB et production industrielle par pays et hors zone euro, Eurostat reste la source naturelle, et son parseur JSON-stat est déjà prévu par la décision P24 (`P24-DECISION-DBNOMICS.md:90`).

## 5. Pièges à coder

1. **Ne pas utiliser `prc_hicp_manr`** (figé à 2025-12). Utiliser `prc_hicp_minr`, dimension **`coicop18`** (et non plus `coicop`), code `TOTAL` (et non plus `CP00`).
2. **Codes de zone différents selon le jeu** : `EA21` est le seul commun aux quatre ; `EA20 ≠ EA21`.
3. **Trous dans `value`** : une période absente n'est pas `null`, elle manque du dictionnaire ; il faut indexer par `str(position)` calculée avec les pas des dimensions, jamais zipper (`docs/phase0/contrat-sources-pays.md:177-186`). Le SDMX-CSV évite ce piège.
4. **Drapeaux de statut** dans `status` (`p` provisoire, `b` rupture de série, `d` définition différente, `i` voir métadonnées) : à garder avec chaque valeur.
5. Indice de production industrielle en base **2021 = 100** : unité à afficher.
6. Ce jeu a déjà changé de structure (`prc_hicp_minr` : dernière modification de structure le 01/12/2026 d'après le catalogue) : surveiller l'âge de la dernière période et faire rougir si elle vieillit.

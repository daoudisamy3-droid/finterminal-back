# Phase 0 — Bulk screener financier (companyfacts.zip)

**Chantier 5.** Étude de coûts, lecture seule. Aucune ingestion en prod : le zip
reste en scratchpad, et les tables de mesure Postgres étaient **temporaires**
(schéma de session, détruites à la déconnexion).

Mesures du 2026-08-18, sur le bulk SEC `Last-Modified: 2026-08-18 05:48 GMT`.

---

## 1. Le bulk : coûts mesurés

| | mesuré |
|---|---|
| Téléchargement | **1,41 Go** (1 406 423 557 octets) en **90,4 s**, 15,6 Mo/s, un seul GET |
| Entrées | **20 237** émetteurs |
| **Décompressé total** | **19,27 Go** (ratio de compression 13,7×) |
| Ouverture + lecture de l'index central | **0,08 s** |
| Taille par émetteur (JSON décompressé) | médiane 466 Ko · p90 2,8 Mo · p99 5,0 Mo · max 9,2 Mo · moyenne 952 Ko |

**Conséquence structurante : on ne décompresse jamais le zip en entier.**
19,27 Go sur disque est exclu. `zipfile` lit l'index central en 0,08 s et permet
d'extraire une entrée par CIK à la demande — c'est ce que fait le prototype de
mesure, et ce que fera le script d'ingestion.

L'URL est `https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip`.
Un seul fichier, donc un seul passage sous `SEC_LIMITER` — ce n'est pas du crawl.

---

## 2. Périmètre réel — plus étroit que « ~7 000 » ne le suggère

| | |
|---|---|
| CIK dans le bulk | 20 237 |
| Tickers dans `company_tickers.json` | 10 387 (7 994 CIK distincts) |
| Univers total / vivant | 112 611 / 102 208 |
| Univers vivant **US** (MIC whitelist) | 9 497 |
| … résolus en CIK | 7 092 (74,7 %) |
| **… présents dans le bulk** | **6 909** (72,7 % de l'univers US vivant) |

**6 909 émetteurs, soit 34,1 % du zip — les deux tiers ne seront jamais lus.**

Les 25,3 % non résolus en CIK sont des warrants, units et actions préférentielles
(`KSMTU`, `BSLKW`, `NBJ PR A`, `GFGDR`, `EVGOW`…) : ce ne sont pas des sociétés
déposant sous leur propre CIK. C'est le comportement correct, pas une perte de
couverture.

> ⚠️ **`universe` n'a pas de colonne `cik`.** La table est clé sur `symbol`, le
> bulk est clé sur CIK. La jointure passe aujourd'hui par `company_tickers.json`.
> Il faut soit ajouter `cik` à `universe`, soit le porter dans la nouvelle table.
> Voir l'arbitrage en §4.

---

## 3. Parse sur un échantillon de 200 émetteurs du périmètre

**100 % parsés sans exception**, avec le module partagé `app.services.xbrl_facts`
**sans aucune adaptation**. C'est le point du chantier : un seul algorithme pour
`/fundamentals/long` et pour le bulk.

| étape | total (200) | médiane |
|---|---|---|
| lecture + décompression zip | 0,9 s | 3 ms |
| `json.loads` | **3,4 s** | 12 ms |
| `extract_fundamentals` | **0,2 s** | 1 ms |
| **total** | **5,1 s** | |

**Extrapolation à 6 909 émetteurs : ~2,9 min.**

Le coût est dans `json.loads`, pas dans l'algorithme de parse — 353 Mo
décompressés pour 200 émetteurs, soit **~12 Go streamés** sur le périmètre
complet (jamais stockés).

### Couverture des 12 concepts (sur 200 émetteurs du périmètre)

| concept | couverture |
|---|---|
| `net_income` | 83,0 % |
| `operating_cash_flow` | 83,0 % |
| `assets` | 78,5 % |
| `stockholders_equity` | 78,5 % |
| `cash_and_equivalents` | 78,0 % |
| `shares_outstanding_basic` | 78,0 % |
| `revenues` | 72,5 % |
| `capex` | 68,5 % |
| `liabilities` | 67,5 % |
| `operating_income` | 67,5 % |
| `long_term_debt` | 50,5 % |
| `gross_profit` | **35,0 %** |

Profondeur : **médiane 12 ans**, min 1, max 25.

### Taxonomies dans le périmètre

183 `us-gaap`, 6 `ifrs-full`, 5 `ffd`, 2 `cef`, 4 indéterminées.

**8,5 % du périmètre n'est pas us-gaap** et sortira tous ratios à `null`. Ces
émetteurs sont **comptés et servis**, jamais exclus silencieusement.

---

## 4. Architecture — mesures des deux options

Tables **temporaires** réelles sur le Postgres Railway, `pg_total_relation_size`
mesuré après `ANALYZE`, sur 137 émetteurs us-gaap puis extrapolé (×50,4).

| | **A — séries stockées** | **B — ratios pré-calculés** |
|---|---|---|
| Lignes mesurées | 14 089 | 137 |
| Lignes/émetteur | 103 | 1 |
| **Lignes extrapolées** | **710 518** | **6 909** |
| **Taille mesurée** | 2,65 Mo | 0,164 Mo |
| **Taille extrapolée (table + index)** | **133 Mo** | **8,3 Mo** |
| Écriture DB | 18 s | 0,2 s |
| Ingestion totale | ~5 min | ~5 min |
| Rapport | **16×** | — |

### Contexte Railway

La base fait **205 Mo aujourd'hui** :

| table | taille |
|---|---|
| `universe` | 192,3 Mo |
| `thirteenf_breadth` | 4,7 Mo |
| `transactions` | 0,0 Mo |

Option A ajouterait **+65 %** à la base. Option B, **+4 %**.

### Débit d'écriture

**38 447 lignes/s** mesurées par lots de 5 000 (`executemany` sur le proxy
Railway). L'écriture n'est le goulot d'aucune des deux options — 710 518 lignes
s'écrivent en 18 s.

### Recommandation : **option B**

Trois arguments, dont un que le brief n'anticipait pas.

1. **Le « recalcul complet à chaque refresh » n'est pas un coût.** L'ingestion
   entière tient en ~5 minutes, en manuel. Le supposé inconvénient de B est
   chiffré à zéro.

2. **A casse la performance du screener.** Filtrer « ROE > 15 % » sur des séries
   impose de joindre deux lignes par émetteur et de calculer à la volée sur
   710 518 lignes, à chaque requête, sur une expression non indexable. B rend
   chaque ratio en colonne indexée : `WHERE roe > 15` est un parcours d'index.

3. **Stocker les séries serait redondant.** `/fundamentals/long` sert déjà la
   série complète par ticker, à la demande, depuis le même module. A dupliquerait
   en base ce qu'un endpoint calcule déjà.

**Nuance proposée** : stocker dans la même ligne les **entrées brutes du dernier
exercice** (`revenues`, `net_income`, `stockholders_equity`, `assets`) à côté des
ratios. Coût marginal nul, et un ratio affiché devient justifiable sans second
appel. Plus `cik` dans la table, ce qui évite de toucher `universe`.

---

## 5. Ratios v1 — formules et couverture mesurée

Couverture sur **367 émetteurs us-gaap** de l'échantillon. Toutes les formules en
`Decimal`, dénominateur `> 0` strict, exercice de référence = le plus récent où
`net_income` existe.

| ratio | formule | couverture |
|---|---|---|
| `roa` | `net_income / assets × 100` | **79,3 %** |
| `net_margin` | `net_income / revenues × 100` | **68,7 %** |
| `roe` | `net_income / stockholders_equity × 100` | **65,9 %** |
| `revenue_cagr_3y` | `(rev[y] / rev[y−3])^(1/3) − 1` | **61,9 %** |
| `operating_margin` | `operating_income / revenues × 100` | **58,0 %** |
| `revenue_cagr_5y` | `(rev[y] / rev[y−5])^(1/5) − 1` | **50,7 %** |
| `lt_debt_to_equity` | `long_term_debt / stockholders_equity` | **35,4 %** |
| `net_income_cagr_3y` | `(ni[y] / ni[y−3])^(1/3) − 1` | **34,1 %** |

**88,0 % des émetteurs us-gaap ont au moins un ratio.**

### `current_ratio` — possible, mais demande d'étendre le module partagé

`AssetsCurrent` et `LiabilitiesCurrent` ne sont **pas** dans `CONCEPTS`. Sondés
directement dans le bulk, ils couvrent **60,5 % chacun, exactement le même
ensemble d'émetteurs** — les banques et assureurs publient un bilan non classé et
n'ont pas de notion « courant / non courant ».

Les ajouter à `CONCEPTS` profiterait aussi à `/fundamentals/long`. **À arbitrer.**

### Écarté de v1

`gross_margin` : `gross_profit` ne couvre que **35 %** des émetteurs (les
financières, REIT et énergie ne publient pas de marge brute). Candidat v2.

Aucun ratio nécessitant le prix (P/E, P/B) — hors scope, comme spécifié.

---

## 6. Les pièges, vérifiés

### a. Equity négative — 12,8 %

Sur les 367 émetteurs us-gaap, **47 ont une `stockholders_equity` ≤ 0 au dernier
exercice** (18,5 % de ceux qui en publient une). Un ROE calculé dessus donnerait
un pourcentage de signe arbitraire et économiquement faux.

**Règle : `stockholders_equity > 0` strict, sinon `roe = null` et
`lt_debt_to_equity = null`.** Jamais 0, jamais un signe inversé.

### b. CAGR — les DEUX bornes doivent être > 0, pas seulement la base

Ma première formule ne testait que la base. Un émetteur passé du bénéfice à la
perte donne `end < 0`, et `(x)**(1/3)` sur un négatif rend un **nombre complexe**
en Python — pas une exception, une valeur silencieusement fausse qui aurait
traversé jusqu'en base.

C'est ce qui explique l'écart mesuré : `net_income_cagr_3y` à **34,1 %** contre
`revenue_cagr_3y` à **61,9 %**. Le résultat net est fréquemment négatif à l'une
des deux bornes.

### c. Exercices décalés — 14,6 %

Le dernier exercice clôture en **décembre pour 85,4 %** des émetteurs, mais
s'étale sur dix autres mois pour le reste :

| mois de clôture | part |
|---|---|
| 12 | 85,4 % |
| 03 | 3,2 % |
| 08 | 2,5 % |
| 06 | 1,9 % |
| 09 | 1,9 % |
| 01 | 1,3 % |
| 02 | 1,3 % |
| 05, 07, 10, 11 | 0,6 % chacun |

Deux émetteurs comparés côte à côte peuvent porter des périodes distantes de
**11 mois**. **`fiscal_period_end` doit être stocké et affiché par ligne** — pas
seulement l'année.

### d. Fraîcheur — le lag 10-K est réel

| dernier exercice | part |
|---|---|
| 2026 | 5,0 % |
| 2025 | 79,5 % |
| 2024 | 0,5 % |
| 2023 | 0,5 % |
| 2018 | 0,5 % |
| 2013 | 0,5 % |

Des traînards jusqu'à 2013. `fiscal_period_end` + `snapshot_date` couvrent aussi
ce besoin : l'affichage doit dater chaque ligne.

### e. Restatements — le bulk est identique à companyfacts individuel

Vérifié sur AAPL, MSFT et JPM, bulk contre `data.sec.gov/api/xbrl/companyfacts` :

| | AAPL | MSFT | JPM |
|---|---|---|---|
| tags us-gaap (bulk / api) | 503 / 503 | 562 / 562 | 918 / 918 |
| lignes `NetIncomeLoss` | 338 / 338 | 340 / 340 | 241 / 241 |
| périodes republiées avec une valeur différente | 5 / 5 | 11 / 11 | 13 / 13 |
| **concepts identiques en sortie** | **12/12** | **12/12** | **12/12** |
| plage d'années | 2006-2025 | 2007-2026 | 2006-2025 |

**La dédup du module gère le bulk sans une ligne de changement.** Les
restatements y sont présents avec la même structure (`filed` multiples pour une
même période), et la dédup intra-tag par `filed` le plus récent produit
exactement le même résultat sur les deux sources.

---

## 7. Points à arbitrer

1. **Option B validée ?** (ratios pré-calculés + entrées brutes du dernier
   exercice + `cik` dans la table)
2. **`current_ratio`** : on étend `CONCEPTS` avec `AssetsCurrent` /
   `LiabilitiesCurrent` (60,5 %, bénéfice partagé avec `/fundamentals/long`), ou
   on reporte en v2 ?
3. **La liste des 8 ratios** telle quelle, ou retraits / ajouts ?
4. **Nom de la table** : proposition `financial_metrics`, alimentée par
   `scripts/refresh_bulk_facts.py` en manuel, pattern `refresh_13f.py`.

---

## Annexe — scripts de mesure

Tous en scratchpad, hors du repo :

| script | objet |
|---|---|
| `m1_meta.py` | métadonnées du zip |
| `m2_scope.py` | périmètre univers × CIK × bulk |
| `m3_parse.py` | coût de parse + couverture des concepts |
| `m4_ratios.py` | couverture des ratios + dimensionnement |
| `m5_restate.py` | bulk vs companyfacts individuel |
| `m6_pgsize.py` | taille Postgres réelle (tables temporaires) |

Échantillonnage reproductible : `random.seed(20260818)`.

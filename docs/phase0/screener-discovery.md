# Phase 0 — rendre l'univers CHERCHABLE : mesures

Toutes les mesures du 2026-09-18, sur la base de production **en lecture
seule** et sur les jeux publics de la SEC. Décision :
`docs/screener-discovery.md`.

Les couvertures sont relevées par `python -m scripts.refresh_discovery_metrics
--stage … --dry-run --dump <dir>`, qui calcule tout et **n'écrit nulle part**.
Le drapeau existe pour ça : mesurer une ingestion sur la base de production
sans y toucher.

---

## 1. Ce que l'univers contient vraiment

Base de production, univers ingéré le 2026-09-06, `financial_metrics` ingérée
les 2026-08-18 et 2026-09-07.

| | |
|---|---:|
| lignes de `universe` | 112 671 |
| lignes vivantes | 102 268 |
| **périmètre US par défaut du screener** (vivant, MIC dans la whitelist) | **9 557** |
| lignes de `financial_metrics` | 6 985 |
| CIK distincts dans `financial_metrics` | **5 763** |
| lignes avec au moins un ratio | 5 470 |

**6 985 symboles pour 5 763 CIK.** L'écart — 1 222 lignes — est le nombre de
secondes cotations du même émetteur (doubles classes, préférentielles, bons de
souscription, units). Il n'avait jamais été relevé, et c'est lui qui explique
le troisième refus de capitalisation (§3).

### Couverture des ratios existants (`financial_metrics`)

| colonne | émetteurs | part du périmètre |
|---|---:|---:|
| `net_income` (brut) | 5 480 | 78,5 % |
| `roa` | 5 465 | 78,2 % |
| `assets` | 5 465 | 78,2 % |
| `stockholders_equity` | 5 425 | 77,7 % |
| `roe` | 4 662 | 66,7 % |
| `current_ratio` | 4 332 | 62,0 % |
| `net_margin` | 4 295 | 61,5 % |
| `revenue_cagr_3y` | 3 846 | 55,1 % |
| `operating_margin` | 3 631 | 52,0 % |
| `revenue_cagr_5y` | 3 344 | 47,9 % |
| `lt_debt_to_equity` | 2 513 | 36,0 % |
| `net_income_cagr_3y` | 2 115 | 30,3 % |

Taxonomies : `us-gaap` 6 294, `ifrs-full` 424, aucune 118, `ffd` 83, `cef` 65,
`srt` 1.

### `universe.market_cap` — le premier obstacle, chiffré

Colonne `character varying`. Sur le périmètre US par défaut :

| catégorie | lignes | dont une ligne de `financial_metrics` |
|---|---:|---:|
| Nano Cap | 3 044 | 2 166 |
| Small Cap | 2 058 | 1 550 |
| Mid Cap | 1 288 | 1 171 |
| Micro Cap | 1 273 | 966 |
| Large Cap | 1 007 | 948 |
| *(aucune)* | 797 | 99 |
| Mega Cap | 90 | 85 |

Six libellés, aucune borne chiffrée publiée par le dataset. **« Entre 2 et
10 Md$ » n'est pas exprimable.**

### La catégorie confrontée au montant calculé

Une fois la capitalisation calculée (§3), la comparaison est sans appel :

| catégorie | n | minimum | médiane | maximum |
|---|---:|---:|---:|---:|
| Mega Cap | 81 | 46,2 Md$ | 337 Md$ | 11 264 Md$ |
| Large Cap | 924 | 2 088 $ | 26,0 Md$ | 37 561 Md$ |
| Mid Cap | 1 131 | 293 264 $ | 4,21 Md$ | 3 083 Md$ |
| Small Cap | 1 432 | 3 319 $ | 817 M$ | 48,4 Md$ |
| Micro Cap | 909 | 16 $ | 130 M$ | 654 Md$ |
| Nano Cap | 1 373 | 6 $ | 11,5 M$ | 894 Md$ |

*(mesuré avant les quatre gardes du §3 ; les maxima aberrants sont exactement
ce qu'elles corrigent)*

**Le test décisif** : pour répondre « entre 2 et 10 Md$ » en utilisant la
catégorie « Mid Cap », on obtiendrait 1 288 lignes, dont 1 131 avec un montant
calculable, dont **913 seulement (81 %) sont réellement dans la bande**. Les
218 autres vont de 0,3 M$ à 3 083 Md$. Le montant calculé, lui, rend **1 241
émetteurs**, répartis sur six catégories différentes (Mid Cap 913, Small Cap
162, Large Cap 92, Nano Cap 36, sans catégorie 22, Micro Cap 16).

---

## 2. Le budget réseau — ce qui était possible et ce qui ne l'était pas

### Les cadres SEC `frames` : un concept, tout le marché, une requête

| cadre | temps | poids | sociétés | dont dans le périmètre |
|---|---:|---:|---:|---:|
| `dei/EntityCommonStockSharesOutstanding/CY2026Q2I` | 0,75 s | 584 Ko | 4 412 | 3 393 (58,9 %) |
| `dei/…/CY2026Q1I` | 0,68 s | — | 4 612 | 3 488 (60,5 %) |
| `us-gaap/CommonStockSharesOutstanding/CY2026Q2I` | 0,64 s | 496 Ko | 3 743 | 2 871 (49,8 %) |
| `us-gaap/…/CY2025Q4I` | 0,67 s | 590 Ko | 4 461 | 3 326 (57,7 %) |
| **union des quatre** | — | — | — | **3 979 (69,0 %)** |

Trois cadres `dei` suffisent : ils apportent 4 412 + 530 + 702 = **5 644**
sociétés, et le reste vient des concepts XBRL du bulk.

### Les cours : par lots, sinon rien

Mesuré sur 600 symboles réels tirés du périmètre, yfinance :

| taille de lot | temps | appels | couverture | extrapolé à 6 985 |
|---:|---:|---:|---:|---:|
| 100 | 36,1 s | 6 | 98,7 % | 420 s |
| 200 | 17,8 s | 3 | 98,7 % | 207 s |
| **300** | **14,4 s** | **2** | **98,7 %** | **168 s** |

En pratique, sur le périmètre complet avec `period=1y` et `actions=True` :
**261 s, 6 979 cours sur 6 985 (99,9 %)**.

**Une seule requête sert trois besoins.** `period=1y, actions=True` rend, dans
la même réponse : le dernier cours, les splits des douze mois (indispensables
au facteur de capitalisation) et les dividendes des douze mois (le rendement).
Le rendement du dividende n'a donc coûté **aucun appel de plus**.

### Les jeux structurés SEC

| jeu | poids | temps | contenu utile |
|---|---:|---:|---|
| Financial Statement Data Sets `2026q2` | 60,4 Mo | 3,8 s | `sub.txt` **2,3 Mo** (`num.txt` en fait 600) |
| idem `2026q1` | 85,3 Mo | — | 5 572 CIK |
| idem `2025q4` | 65,8 Mo | — | 5 608 CIK |
| Insider Transactions `2026q1` | **13,9 Mo** | 1,3 s | `NONDERIV_TRANS.tsv` 11,5 Mo |
| Insider Transactions `2026q2`, `2026q3` | — | — | **HTTP 404, non publiés** |

`sub.txt` se lit en **0,08 s** depuis l'archive sans l'extraire.

---

## 3. La capitalisation — résultat et refus

Étape `market`, périmètre complet, avec `--archive` :

| | |
|---|---:|
| durée totale | **531 s** (268 s de lecture d'archive + 261 s de cours + 3 s de cadres) |
| émetteurs avec un cours | 6 979 (99,9 %) |
| émetteurs avec un nombre d'actions | 5 932 (84,9 %) |
| — base `dei_cover_page` | 4 877 |
| — base `xbrl_period_end` | 539 |
| — base `xbrl_diluted_average` | 516 |
| facteur de splits ≠ 1 | **278 (4,0 %)** |
| émetteurs avec un rendement de dividende | 2 579 (36,9 %) |

Dates de cours obtenues : 4 987 au 2026-09-18, 1 552 au 17, 209 au 16, 51 au
15 — l'écart est celui des titres peu liquides, et `price_date` le dit par
ligne.

### Distribution de la capitalisation calculée (avant gardes, 5 930 émetteurs)

| quantile | valeur |
|---|---:|
| p1 | 24 098 $ |
| p10 | 6,13 M$ |
| p25 | 77,3 M$ |
| **p50** | **814 M$** |
| p75 | 5,10 Md$ |
| p90 | 26,2 Md$ |
| p99 | 354 Md$ |

| bande | émetteurs |
|---|---:|
| < 50 M$ | 1 286 |
| 50-300 M$ | 968 |
| 300 M$ – 2 Md$ | 1 399 |
| **2 – 10 Md$** | **1 241** |
| 10 – 200 Md$ | 930 |
| > 200 Md$ | 106 |

### Les quatre chiffres faux et plausibles

Classement par capitalisation décroissante **avant** les gardes :

| symbole | calculé | cause |
|---|---:|---|
| VIK | 37 561 Md$ | ADR, déposant 20-F |
| BBD | 36 491 Md$ | idem |
| BBDO | 34 164 Md$ | idem + second ticker du CIK de BBD |
| LTM | 29 443 Md$ | idem |
| TSM | 11 264 Md$ | ADR 1 pour 5 |
| BAC-PL | 8 741 Md$ | préférentielle à 1 250 $ × actions ordinaires |
| BSAC | 6 402 Md$ | ADR |
| NVDA | 5 337 Md$ | **juste** |
| AAPL | 4 920 Md$ | **juste** |
| GOOGL / GOOG | 4 327 / 4 275 Md$ | juste, mais **compté deux fois** |
| WFC-PL | 3 381 Md$ | préférentielle |

Les quatre gardes, et ce qu'elles écartent :

| statut | règle | ce qu'elle attrape |
|---|---|---|
| `non_common_share_ticker` | `app.routing.is_us_ticker` (`^[A-Z]{1,5}$`) | `BAC-PL`, `WFC-PL`, `BRK.B` |
| `foreign_private_issuer_adr_ratio_unknown` | forme du dernier point d'actions hors `DOMESTIC_ANNUAL_FORMS` | VIK, BBD, BBDO, LTM, TSM, BSAC, BCH |
| `secondary_ticker_of_the_same_cik` | symbole le plus court du CIK, départage alphabétique | `GOOGL`, `HQWWW` |
| `share_basis_unverified` | forme du dépôt inconnue (pas d'archive) | toute ligne jamais qualifiée |

Résultat après gardes : voir §7.

---

## 4. Les scores de qualité — le coût, mesuré avant de décider

500 émetteurs réels tirés au hasard de `companyfacts.zip` (graine fixée), lus
depuis l'archive sans l'extraire.

| étape | total | par émetteur | extrapolé à 6 985 |
|---|---:|---:|---:|
| lecture de l'entrée du ZIP | 2,2 s | 4,5 ms | 31 s |
| `xbrl_facts.extract_fundamentals` | 14,6 s | 29,2 ms | 204 s |
| `financial_metrics.compute_metrics` | 0,1 s | 0,13 ms | 1 s |
| **`quality_scores.compute_quality(years=1)`** | **0,3 s** | **0,54 ms** | **4 s** |

**+4 s sur 236 s, soit +1,6 %.** Le coût n'était pas le calcul, c'était la
lecture des companyfacts — que l'ingestion fait déjà.

Sur l'échantillon de 500 (429 avec un exercice de référence), sans bloc de
marché :

| score | calculable | part |
|---|---:|---:|
| Piotroski (au moins un critère) | 353 | 82,3 % |
| Sloan (flux) | 352 | 82,1 % |
| DuPont 3 facteurs | 294 | 68,5 % |
| **Altman Z″** | 272 | 63,4 % |
| DuPont 5 facteurs | 127 | 29,6 % |
| ROIC | 62 | 14,5 % |
| Beneish | 28 | 6,5 % |
| **Altman Z d'origine** | **0** | **0,0 %** |
| Piotroski complet (9/9) | 0 | 0,0 % |

Sur le périmètre COMPLET (étape `bulk`, 6 985 émetteurs, **332 s**, 0
illisible) :

| colonne | émetteurs | part |
|---|---:|---:|
| `piotroski` | 4 897 | 70,1 % |
| `altman_z2` | 3 755 | 53,8 % |
| `total_debt` (USD) | 2 884 | 41,3 % |
| `roic` | 890 | 12,7 % |
| `beneish_m` | 392 | 5,6 % |
| dette écartée pour devise non USD | 227 | — |

**Le Z d'origine à 0 % est la mesure qui décide.** Il exige un cours daté à
sept jours de la clôture, un SIC 2000-3999 et un déposant domestique. Une
colonne toujours nulle n'est pas un filtre — d'où le Z″ (1995) en filtre, et
le Z d'origine laissé à `/quality`, titre par titre.

**Le Piotroski complet à 0 % sans bloc de marché** vient du critère
« n'a pas émis d'actions », qui exige un plan de splits. Le score reste servi
en `partial`, avec `criteria_evaluated` : **6 sur 7 n'est pas 6 sur 9**.

---

## 5. Les achats groupés d'initiés

Jeu `2026q1`, 13,9 Mo, lu et agrégé en **1,5 s**.

| | |
|---|---:|
| dépôts | 69 259 |
| transactions non dérivées | 103 733 |
| émetteurs avec ≥ 1 achat de marché | 1 129 |
| — dans le périmètre du screener | **929** |
| fenêtre de dépôt | **2026-01-02 → 2026-03-31** |

Répartition des codes de transaction :

| code | sens | occurrences |
|---|---|---:|
| `F` | retenue d'actions pour l'impôt | 27 019 |
| `A` | attribution | 24 690 |
| `S` | vente | 22 822 |
| `M` | exercice d'option | 16 300 |
| **`P`** | **achat sur le marché** | **5 935** |
| `D` | disposition à l'émetteur | 2 246 |
| `J` | autre | 1 997 |
| `G` | donation | 1 435 |

Achats groupés, tout le marché :

| seuil | émetteurs (jointure par CIK) | (jointure par symbole) |
|---|---:|---:|
| ≥ 2 initiés distincts | **504** | 469 |
| ≥ 3 | **294** | 266 |
| ≥ 4 | — | 153 |
| ≥ 5 | — | 92 |

**La jointure par CIK fait MONTER la couverture** (+35 émetteurs à deux
acheteurs) parce qu'elle récupère les dépôts dont le symbole déclaré est une
sentinelle.

### Le piège du symbole déclaré

`ISSUERTRADINGSYMBOL` vaut littéralement :

| valeur | dépôts | ce que ça donnait en tête de classement |
|---|---:|---|
| `NONE` | **141** | 141 initiés acheteurs, **1,04 Md$** |
| `N/A` | **34** | 34 initiés, 388 M$ |

Ce ne sont pas des chaînes vides. Un filtre qui ne teste que la vacuité les
laisse passer, et le premier titre de la famille de découverte s'appelle
« NONE ».

### La fraîcheur, et elle n'est pas négociable

`2026q2` et `2026q3` rendent **404** au 2026-09-18. Le jeu le plus récent
couvre donc des dépôts vieux de cinq à huit mois. La fenêtre est stockée par
ligne et servie en tête du payload.

---

## 6. Le SIC — et l'archive dont on ne lit qu'un fichier

`sub.txt` des Financial Statement Data Sets porte `cik`, `name`, **`sic`**,
`countryba`, `countryinc`, `fye`, `form`. Trois trimestres unis, **15 s** :

| jeu | poids | CIK | nouveaux |
|---|---:|---:|---:|
| `2026q2` | 60,4 Mo | 5 994 | 5 994 |
| `2026q1` | 85,3 Mo | 5 572 | 633 |
| `2025q4` | 65,8 Mo | 5 608 | 264 |
| **total périmètre** | | | **6 352 / 6 985 = 90,9 %** |

Un seul trimestre couvre déjà 4 766 CIK (82,7 %) ; le troisième n'ajoute que
264 émetteurs — au-delà, le rendement s'effondre.

Codes SIC les plus fréquents du périmètre : `2834` préparations
pharmaceutiques (460), `6770` blank checks (248), `7372` logiciels
préemballés (199), `6798` REIT (175), `6022` banques commerciales (150).
**69 divisions de deux chiffres distinctes.**

`6770` est un code de commodité de la SEC qui tombe dans la division H
(finance) : c'est pourquoi `sic_division` rend `null` plutôt qu'une division
voisine pour un code hors des bornes du manuel de 1987.

---

## 7. Résultat de l'étape `market` APRÈS les quatre gardes

Étape `market` rejouée avec les quatre gardes, périmètre complet, **519 s** :

| statut | émetteurs | part |
|---|---:|---:|
| **`computed`** | **3 919** | **56,1 %** |
| `foreign_private_issuer_adr_ratio_unknown` | 1 021 | 14,6 % |
| `secondary_ticker_of_the_same_cik` | 1 020 | 14,6 % |
| `share_count_unavailable` | 624 | 8,9 % |
| `non_common_share_ticker` | 218 | 3,1 % |
| `share_basis_unverified` | 178 | 2,5 % |
| `price_unavailable` | 5 | 0,1 % |

**Le classement par capitalisation décroissante est devenu juste.** Avant :
VIK, BBD, BBDO, LTM, TSM, BAC-PL, BSAC. Après :

| rang | symbole | capitalisation |
|---:|---|---:|
| 1 | NVDA | 5 337 Md$ |
| 2 | AAPL | 4 892 Md$ |
| 3 | GOOG | 4 243 Md$ |
| 4 | MSFT | 3 668 Md$ |
| 5 | AMZN | 2 730 Md$ |
| 6 | META | 1 739 Md$ |
| 7 | AVGO | 1 716 Md$ |
| 8 | TSLA | 1 443 Md$ |

Bandes, après gardes (3 919 émetteurs, médiane **1,03 Md$**) :

| bande | émetteurs |
|---|---:|
| < 50 M$ | 644 |
| 50-300 M$ | 679 |
| 300 M$ – 2 Md$ | 1 005 |
| **2 – 10 Md$** | **900** |
| 10 – 200 Md$ | 634 |
| > 200 Md$ | 57 |

**Le prix payé est réel et il est nommé** : on passe de 5 930 capitalisations
dont plusieurs fausses de deux ordres de grandeur à **3 919 capitalisations
dont aucune n'est aberrante**, et chaque absence porte sa raison. C'est
l'arbitrage du dépôt, appliqué une fois de plus : *null honnête plutôt que
chiffre voisin* — sauf qu'ici le « chiffre voisin » était 37 561 Md$.

### Le rendement du dividende, avant et après recalage des splits

**56 émetteurs** ont à la fois des dividendes et des splits dans la fenêtre,
donc des coupons à ramener dans la base d'aujourd'hui.

| | avant | après |
|---|---:|---:|
| rendements > 50 % | 13 | **9** |
| maximum | **13 340 %** (GMEX) | **903 %** (ELME) |
| médiane | 3,44 % | 3,42 % |

Les neuf qui restent sont **réels** : ELME 903 %, AIV 226 %, NLOP 183 % — des
distributions de liquidation de foncières, sans aucun split. Les écrêter
serait l'heuristique d'invraisemblance que le dépôt proscrit, celle-là même
qui laisse vivre le ROE de 649 % de HALO. `max_dividend_yield` est le levier
de l'appelant.

### La forme du dépôt est lue sur le point d'ACTIONS, pas ailleurs

`latest_share_form` cherche la forme sur les deux concepts d'actions et **pas**
sur les autres concepts, alors qu'un repli général récupérerait 178 lignes
`share_basis_unverified`. La raison est la question posée : « ce nombre
d'actions-ci est-il un compte d'actions ordinaires d'un déposant
domestique ? ». La forme du dépôt qui porte **le résultat net** ne répond pas à
cette question ; elle y ressemble seulement.

Cas mesurés :

| émetteur | forme lue | verdict |
|---|---|---|
| ABEV (Ambev) | `20-F` | refusé, ADR |
| AEM (Agnico Eagle) | `40-F` | refusé, ADR |
| AER (AerCap) | `20-F` | refusé, ADR |
| KO, CVX, PFE | `10-K` | calculé |
| XOM | aucune | `share_basis_unverified` |

**XOM est un cas pré-existant, pas une régression** : `financial_metrics` le
porte sous le CIK **2115436**, une immatriculation sans aucun fait XBRL, et
tous ses ratios sont déjà `null` en production. La capitalisation hérite du
même trou, pour la même cause.

**AKTX est le résidu connu** : Akari Therapeutics dépose en `10-K` depuis peu
(ses faits portent `10-K` et `20-F`) mais son titre coté reste un ADR. Il sort
à 872 Md$, ce qui est faux. La forme du dépôt ne suffit pas à reconnaître un
ADR chez un ancien déposant privé étranger — c'est le point ouvert n° 2 de la
décision.

---

## 8. L'ordre `CREATE TABLE`, pour une base sans application

`init_db` appelle `Base.metadata.create_all` : **le déploiement crée la table
tout seul.** L'ordre ci-dessous n'est là que pour une base administrée à la
main ou un rôle Postgres sans droit DDL au boot. Il est obtenu par
`CreateTable(DiscoveryMetrics.__table__).compile(dialect=postgresql.dialect())`,
donc il ne peut pas diverger du modèle :

```sql
CREATE TABLE discovery_metrics (
	symbol VARCHAR NOT NULL,
	cik INTEGER,
	price FLOAT,
	price_date DATE,
	price_currency VARCHAR,
	shares_outstanding FLOAT,
	shares_as_of DATE,
	shares_basis VARCHAR,
	split_factor_since_shares FLOAT,
	market_cap FLOAT,
	market_cap_status VARCHAR,
	dividend_ttm_per_share FLOAT,
	dividend_yield FLOAT,
	market_snapshot_date DATE,
	quality_fiscal_year INTEGER,
	piotroski FLOAT,
	piotroski_criteria_evaluated INTEGER,
	altman_z2 FLOAT,
	roic FLOAT,
	dupont_roe FLOAT,
	beneish_m FLOAT,
	total_debt FLOAT,
	total_debt_currency VARCHAR,
	bulk_snapshot_date DATE,
	sic INTEGER,
	sic_description VARCHAR,
	sic_division VARCHAR,
	country_incorporation VARCHAR,
	classification_snapshot_date DATE,
	insider_buyers INTEGER,
	insider_buy_transactions INTEGER,
	insider_buy_value FLOAT,
	insider_window_start DATE,
	insider_window_end DATE,
	insider_dataset VARCHAR,
	insider_snapshot_date DATE,
	PRIMARY KEY (symbol)
);
CREATE INDEX ix_discovery_metrics_altman_z2 ON discovery_metrics (altman_z2);
CREATE INDEX ix_discovery_metrics_cik ON discovery_metrics (cik);
CREATE INDEX ix_discovery_metrics_country_incorporation ON discovery_metrics (country_incorporation);
CREATE INDEX ix_discovery_metrics_dividend_yield ON discovery_metrics (dividend_yield);
CREATE INDEX ix_discovery_metrics_insider_buyers ON discovery_metrics (insider_buyers);
CREATE INDEX ix_discovery_metrics_market_cap ON discovery_metrics (market_cap);
CREATE INDEX ix_discovery_metrics_market_cap_status ON discovery_metrics (market_cap_status);
CREATE INDEX ix_discovery_metrics_piotroski ON discovery_metrics (piotroski);
CREATE INDEX ix_discovery_metrics_roic ON discovery_metrics (roic);
CREATE INDEX ix_discovery_metrics_sic ON discovery_metrics (sic);
CREATE INDEX ix_discovery_metrics_sic_division ON discovery_metrics (sic_division);
```

# Phase 0 — scores de qualité fondamentale (mesures du 2026-09-17)

Mesures qui justifient `app/services/quality_scores.py`, les cinq postes
ajoutés à `xbrl_facts` (v5) et `/ticker/{symbol}/quality`. La décision est
dans `docs/quality-scores.md`. Ce document ne se réécrit pas : une mesure se
date.

## 0. Méthode

- **Bulk** : la même archive que la v4, `companyfacts.zip` du 2026-09-16
  (`Last-Modified: Wed, 16 Sep 2026 04:31:38 GMT`, 1 408 993 016 octets),
  **relue en local, aucune requête SEC**. Même périmètre : les CIK de
  `company_tickers.json` dont un ticker passe `^[A-Z]{1,5}$` — **7 007
  émetteurs**, dont **6 199** avec un résultat net en `us-gaap` (5 616) ou
  `ifrs-full` (583). Parcours sur 6 processus, ~3 min.
- **Exercice de référence** : le plus récent portant un résultat net (la
  règle de `financial_metrics.reference_year`). Les couvertures ci-dessous
  sont mesurées à cet exercice.
- **Bilan classé** : au moins un point `assets_current` ou
  `liabilities_current` dans l'historique — 4 721 us-gaap (84,1 %), 526
  ifrs-full (90,2 %).
- **Panel avec prix** : les 40 émetteurs US du panel v4 (XOM exclu, même
  raison ; BRK-B écarté par la regex de la gate), companyfacts relus depuis
  les fichiers du panel v4 ; `submissions` (SIC) demandé à la SEC — **40
  requêtes par passe via `SEC_LIMITER`**, deux passes (80 requêtes : la
  première a échoué à l'écriture de son fichier de résultats, après les
  requêtes),
  User-Agent du dépôt, 0 réponse 429 ; clôtures, splits et devise chez
  yfinance. Plus 4 appels bout en bout (AAPL, CAT, RIO, JPM : 4 companyfacts
  et 4 submissions, même limiteur).
- Le bulk ne connaît ni le SIC ni les prix : le Z d'origine n'y est pas
  mesuré (§5), et le critère d'émission d'actions du Piotroski y est évalué
  avec un plan de splits vide (couverture des entrées, pas des splits).

## 1. Concepts candidats et non-régression

### 1.1 Couverture à l'exercice de référence

| candidat | tag us-gaap | tag ifrs-full | us-gaap (tous / classés) | ifrs-full (tous / classés) | retenu |
|---|---|---|---:|---:|---|
| bénéfices non distribués | `RetainedEarningsAccumulatedDeficit` | `RetainedEarnings` | 96,1 % / 98,2 % | 81,1 % / 82,1 % | **oui** |
| immobilisations nettes | `PropertyPlantAndEquipmentNet` | `PropertyPlantAndEquipment` | 73,9 % / 77,7 % | 79,2 % / 81,3 % | **oui** |
| idem avec droits d'utilisation | `PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAsset…` | — | 10,0 % / 11,1 % | — | non, plus large |
| SG&A | `SellingGeneralAndAdministrativeExpense` | idem | 32,3 % / 37,2 % | 29,2 % / 31,0 % | **oui** (seule entrée de SGAI) |
| G&A | `GeneralAndAdministrativeExpense` | `AdministrativeExpense` | 52,8 % / 56,8 % | 27,4 % / 25,5 % | non, composante |
| impôt sur le résultat à payer | `AccruedIncomeTaxesCurrent` | `CurrentTaxLiabilitiesCurrent` | 17,8 % / 21,0 % | 44,1 % / 46,5 % | **oui** (seule entrée de ΔTP) |
| taxes à payer (toutes) | `TaxesPayableCurrent` | `CurrentTaxLiabilities` | 16,5 % / 19,3 % | 22,1 % / 17,7 % | non, plus large |
| actions en circulation à la clôture | `CommonStockSharesOutstanding` | `NumberOfSharesOutstanding` | 74,1 % / 74,0 % | 30,0 % / 30,1 % | **oui** |
| coût des ventes | `CostOfRevenue`, `CostOfGoodsAndServicesSold` | `CostOfSales` | 52,4 % / 61,5 % | 58,0 % / 63,0 % | non (cf. 1.2) |
| résultat des activités poursuivies | `IncomeLossFromContinuingOperations` | `ProfitLossFromContinuingOperations` | 9,8 % / 10,7 % | 20,9 % / 20,6 % | non (cf. 1.2) |
| passif + fonds propres | `LiabilitiesAndStockholdersEquity` | `EquityAndLiabilities` | 98,6 % / 99,8 % | 90,2 % / 90,1 % | non (cf. 1.2) |

Pour mémoire, sur les mêmes émetteurs : `gross_profit` 43,6 % / 51,5 %,
`liabilities` 88,8 % / 87,0 %, `operating_income` 81,3 % / 92,9 %,
`long_term_debt` 47,6 % / 48,5 %, `debt_current` 5,8 % / 6,7 % (us-gaap).

### 1.2 Trois refus

- **Coût des ventes** : il permettrait une marge brute « chiffre d'affaires −
  coût des ventes » chez les émetteurs qui ne publient pas `GrossProfit`
  (coût des ventes publié chez 52,4 % des us-gaap, marge brute chez
  43,6 %). C'est reconstruire un sous-total que l'émetteur a
  choisi de ne pas présenter — la doctrine d'`assets_current`. Refusé.
- **Résultat des activités poursuivies** (entrée d'origine du TATA de
  Beneish) : 9,8 %. Le TATA prend le résultat net part du groupe, écart
  documenté plutôt que variable à 10 %.
- **Passif + fonds propres** : il ferait « passif total = total − fonds
  propres » chez les 11 % qui ne taguent pas `Liabilities` (EOG, KO, INTC).
  Identité comptable, mais total non publié, et le choix des fonds propres
  (part du groupe ou minoritaires compris) changerait le chiffre. Refusé.

### 1.3 Un tag par chaîne

Aucun des cinq retenus n'a de second tag : chacun a un voisin plus large
(ou une composante) qu'on ne veut pas servir à sa place. Aucun n'apparaît
dans la chaîne d'un concept existant (vérifié par test).

### 1.4 Non-régression v4 → v5

`extract_fundamentals` v4 (`dbb8df9`) et v5 comparés sur les **7 007**
émetteurs, mêmes fichiers : **0 émetteur** dont la taxonomie, la devise ou
l'une des 30 séries v4 (valeur, année, tag, taxonomie, dépôt) change.

## 2. Dette courante : trois concepts, aucune somme

### 2.1 Les composantes ne s'additionnent pas

us-gaap, couples (dépôt, exercice) où `DebtCurrent`, `LongTermDebtCurrent` et
`ShortTermBorrowings` sont tous publiés : **741**.

| relation | couples |
|---|---:|
| LTC + STB = total (à 0,5 %) | 436 (58,8 %) |
| LTC + STB < total (composante manquante, papier commercial…) | 138 (18,6 %) |
| **LTC + STB > total** (recouvrement) | **167 (22,5 %)** |

Total et une seule composante : `LongTermDebtCurrent` = total dans 1 170
couples sur 2 187 (53,5 %), `ShortTermBorrowings` = total dans 241 sur 664
(36,3 %).

ifrs-full, couples portant `Borrowings`, `LongtermBorrowings`,
`ShorttermBorrowings` et `CurrentPortionOfLongtermBorrowings` : **472**.
LT + ST = total **158** fois ; LT + ST + échéances = total **155** fois. Le
sens de `ShorttermBorrowings` est donc partagé à parts égales entre « tous
les emprunts courants » (RIO) et « hors échéances du long terme » (Eni).
Quand le total courant IFRS existe avec les deux composantes : ST +
échéances = total 135 fois sur 226, ST seul = total 11 fois.

→ **Aucune somme.** Deux composantes sans total : `null`.

### 2.2 Ce que coûte une composante seule

Émetteurs dont l'exercice de référence porte le total ET une seule
composante : capital investi du ROIC calculé des deux façons.

| composante | n | écart relatif médian | p75 | p95 | > 5 % | écart nul |
|---|---:|---:|---:|---:|---:|---:|
| us-gaap `long_term_debt_current` | 107 | 0,0 % | 0,64 % | 18,8 % | 13,1 % | 57,0 % |
| us-gaap `short_term_borrowings` | 17 | 0,01 % | 0,85 % | 27,0 % | 17,6 % | 47,1 % |
| ifrs `long_term_debt_current` | 15 | 0,0 % | 0,62 % | 11,3 % | 13,3 % | 73,3 % |
| ifrs `short_term_borrowings` | 28 | 0,0 % | 14,5 % | 28,4 % | 28,6 % | 53,6 % |

→ **Composante seule retenue, comme borne basse nommée**
(`current_debt_basis`). La refuser ferait tomber le ROIC de 761 à 160
émetteurs us-gaap pour un écart nul dans plus de la moitié des cas.

### 2.3 Base de la dette courante des ROIC servis

| base | us-gaap | ifrs-full |
|---|---:|---:|
| `debt_current` | 160 | 73 |
| `long_term_debt_current_only` | 565 | 22 |
| `short_term_borrowings_only` | 36 | 24 |

## 3. Taux d'impôt effectif

`income_tax / pretax_income` à l'exercice de référence, résultat avant impôt
strictement positif :

| | n | p1 | p5 | p25 | médiane | p75 | p95 | p99 | < 0 | > 40 % | > 50 % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| us-gaap | 2 376 | −189,6 % | −8,6 % | 13,8 % | 21,5 % | 26,0 % | 51,9 % | 218,9 % | 7,6 % | 7,4 % | 5,2 % |
| ifrs-full | 302 | −79,4 % | −9,6 % | 13,9 % | 22,4 % | 29,5 % | 68,2 % | 201,1 % | 8,3 % | 10,9 % | 9,3 % |

→ **Bornes [0 ; 50 %]** : le plancher neutralise les produits d'impôt, le
plafond laisse passer les taux légaux élevés (les p75 plafonnent à 26-30 %)
et coupe les queues à 200 %. Taux borné chez 109 ROIC us-gaap et 26 ifrs-full
servis ou gardés.

## 4. Couverture et distribution, à l'exercice de référence

### 4.1 us-gaap (5 616 émetteurs)

| score | servi | `missing_inputs` | `undefined` | `not_applicable` |
|---|---:|---:|---:|---:|
| DuPont 3 | **3 786 (67,4 %)** | 1 082 | 748 | 0 |
| DuPont 5 | 1 536 (27,4 %) | 1 369 | 1 997 | 714 |
| ROIC | 761 (13,6 %) | 3 460 | 500 | 895 |
| Piotroski (≥ 1 critère) | 4 676 (83,3 %) — dont 739 complets | 45 | — | 895 |
| Altman Z″ | **3 699 (65,9 %)** | 1 012 | 10 | 895 |
| Beneish | 364 (6,5 %) | 4 343 | 14 | 895 |
| Sloan flux | **4 636 (82,5 %)** | 72 | 13 | 895 |
| Sloan bilan | 388 (6,9 %) | 4 331 | 2 | 895 |

Causes principales :

- DuPont 3 : `revenues` absent (1 025), fonds propres ≤ 0 (672 — la garde du
  screener, 760 émetteurs y étaient mesurés), chiffre d'affaires ≤ 0 (76).
- DuPont 5 : résultat avant impôt ou opérationnel ≤ 0 (1 453) — les
  émetteurs en perte, pour qui seul le 3 facteurs a un sens.
- ROIC : aucune dette courante publiée (2 716), deux composantes sans total
  (240), dette LT absente (2 441 mentions), résultat avant impôt ≤ 0 (482).
- Beneish, entrées manquantes : `sga` (5 942 mentions), `long_term_debt`
  (4 854), `gross_profit` (4 605), `accounts_receivable` (3 321), D&A
  (2 847), `ppe_net` (2 086). Variables manquantes chez les bilans classés :
  SGAI 65,6 %, GMI 54,8 %, LVGI 54,5 %, DEPI 41,7 %, DSRI 39,3 %, AQI 26,7 %,
  SGI 18,5 %, TATA 1,0 %.
- Sloan bilan : `income_taxes_payable` (7 419 mentions), dette courante
  (5 869).

Piotroski, critères évalués (tous émetteurs) : 0 → 940 (dont 895 non
classés), 1-3 → 53, 4 → 132, 5 → 281, 6 → 587, 7 → 1 263, **8 → 1 621**,
**9 → 739**. Par critère, chez les bilans classés : ROA 98,3 %, CFO 98,1 %,
ΔROA 91,0 %, accruals 98,1 %, **levier 44,4 %** (dette LT absente),
liquidité 95,9 %, émission d'actions 66,0 %, **marge brute 48,7 %**, rotation
80,2 %.

Distributions :

| score | n | p1 | p5 | p25 | médiane | p75 | p95 | p99 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| DuPont 3 (ROE) | 3 786 | −10,19 | −2,27 | −0,276 | 0,033 | 0,132 | 0,402 | 1,407 |
| ROIC | 761 | −0,064 | 0,009 | 0,056 | 0,100 | 0,177 | 0,499 | 1,265 |
| Piotroski | 4 676 | 1 | 1 | 2 | 4 | 5 | 7 | 8 |
| Altman Z″ | 3 699 | −2 693 | −213 | −11,5 | 0,03 | 3,77 | 12,6 | 35,1 |
| Beneish | 364 | −5,59 | −3,99 | −2,86 | −2,58 | −2,39 | −1,25 | 4,33 |
| Sloan flux | 4 636 | −17,9 | −1,70 | −0,179 | −0,066 | −0,017 | 0,176 | 1,088 |
| Sloan bilan | 388 | −0,357 | −0,134 | −0,064 | −0,035 | −0,012 | 0,062 | 0,491 |

- Piotroski à 8 critères évalués : 0 → 3, 1 → 61, 2 → 152, 3 → 286,
  4 → 328, 5 → 322, 6 → 278, 7 → 147, 8 → 44.
- Beneish au-dessus de −1,78 : **34 sur 364 (9,3 %)**.
- Z″ : sous 1,10 **56,8 %**, entre 1,10 et 2,60 10,8 %, au-dessus 32,4 %.
  L'univers est dominé par des micro-capitalisations déficitaires ; la
  médiane à 0,03 le dit.

### 4.2 ifrs-full (583 émetteurs)

| score | servi | `missing_inputs` | `undefined` | `not_applicable` |
|---|---:|---:|---:|---:|
| DuPont 3 | 433 (74,3 %) | 113 | 37 | 0 |
| DuPont 5 | 199 (34,1 %) | 215 | 132 | 37 |
| ROIC | 119 (20,4 %) | 357 | 50 | 57 |
| Piotroski (≥ 1 critère) | 525 (90,1 %) — 0 complet | 1 | — | 57 |
| Altman Z″ | 268 (46,0 %) | 258 | 0 | 57 |
| Beneish | 37 (6,3 %) | 487 | 2 | 57 |
| Sloan flux | 507 (87,0 %) | 19 | 0 | 57 |
| Sloan bilan | 92 (15,8 %) | 433 | 1 | 57 |

- Aucun Piotroski complet : le critère d'émission d'actions n'est jamais
  évalué pour un 20-F (base des actions inconnue, 150) ou faute de tag (376).
  Évalués : 8 critères chez 136, 7 chez 190.
- Z″ : `operating_income` absent (137), `retained_earnings` (94),
  `liabilities` (78).
- Distributions : ROE médian 0,068, ROIC médian 0,102, Z″ médian 1,85
  (sous 1,10 : 44,8 % ; au-dessus de 2,60 : 39,9 %), Beneish médian −2,57
  (5 sur 37 au-dessus de −1,78), Sloan flux médian −0,070.

## 5. Panel US avec prix : le Z d'origine

40 émetteurs. SIC réels (`submissions`), tous lus :

- **14 dans la population d'estimation** (SIC 2000-3999) : AAPL, JNJ, KO,
  NVDA, TSLA, PFE, CAT, CVX, INTC, GE, BA, MMM, TMDX, LLY.
- **Z d'origine servi à l'exercice de référence : 7 sur 14** — AAPL 10,20,
  NVDA 59,94, TSLA 19,93, CAT 4,25, BA 1,71, MMM 4,25, TMDX 5,36.
  Sur tout l'historique : AAPL 18/19 exercices, CAT 18/19, MMM 18/19, TSLA
  16/17, NVDA 12/19, BA 9/19, TMDX 6/8.
- Les 7 autres, `missing_inputs` :
  - **JNJ, KO, PFE, CVX, LLY** : pas de `CommonStockSharesOutstanding` non
    dimensionnel → aucun prix demandé (`market_data: not_requested`) ;
  - **INTC** : pas de `Liabilities` ;
  - **GE** : pas d'`OperatingIncomeLoss`.
- 16 hors population (`not_applicable`,
  `outside_calibration_population_use_z_double_prime`) : MSFT, EOG, WMT, AMT,
  GOOGL, AMZN, META, HD, DIS, NFLX, T, UNH, COST, ORCL, RDDT, CRWD.
- 10 à bilan non classé (`not_applicable_to_unclassified_balance_sheet`) :
  JPM, BAC, WFC, GS, PGR, AIG, MET, et trois REIT (PLD, O, SPG) ; AMT, REIT
  à bilan classé, tombe dans « hors population ».
- Critère d'émission d'actions avec le vrai plan de splits : évalué chez les
  9 émetteurs de la population qui ont le tag.

**Vérification des splits** (AAPL, 4 splits depuis 2000) :

| exercice | actions (dépôt) | facteur appliqué au prix | prix dans la base du dépôt | capitalisation |
|---|---|---:|---:|---:|
| 2012 | 939 M (2013-10-30, avant 7:1) | ×28 | 667,10 $ | 626,5 Md$ |
| 2013 | 6 294 M (2014-10-27, après 7:1) | ×4 | 68,96 $ | 434,1 Md$ |
| 2018 | 4 755 M (2019-10-31) | ×4 | 225,74 $ | 1 073,4 Md$ |
| 2019 | 17 773 M (2020-10-30, après 4:1) | ×1 | 54,71 $ | 972,3 Md$ |
| 2025 | 14 773 M | ×1 | 255,46 $ (26/09) | 3 774 Md$ |

Les capitalisations sont celles de l'époque ; sans le facteur, 2012 sortirait
à 22,4 Md$.

## 6. Taille et temps

Enveloppe complète (`{source, data, symbol, family}`), tous exercices, sur
les 6 199 émetteurs du bulk — cf. §6.1 pour la forme finale.

### 6.1 Forme finale (exercices ancrés sur le résultat net, référence courte)

Médiane **48,7 Ko**, p90 77,1 Ko, p99 96,4 Ko, **maximum 169,1 Ko**
(MNKD, 34 exercices portant un résultat net : la société dépose depuis les
années 1990). Aucun émetteur au-dessus des 200 Ko du plafond MCP, deux
au-dessus de 150 Ko. Médiane de 11 exercices servis. `?years=5` est le
bornage que le refus de plafond nomme. Les couvertures du §4 sont
identiques entre le premier jet et la forme finale (mêmes exercices de
référence).

### 6.2 Premier jet, écarté

Exercices ancrés sur l'union résultat net / chiffre d'affaires / actif, et
seuils, population et chemin du document répétés dans chaque bloc : médiane
54 Ko, p90 85 Ko, p99 105 Ko, **maximum 183 Ko** (MNKD, 34 « exercices »
dont des soldes d'ouverture de tableau de variation des capitaux propres).
Trop près des 200 Ko du plafond MCP.

### 6.3 Bout en bout, à froid

`quality.get_quality` appelé directement (sans la pile HTTP), réseau SEC
et yfinance réels, cache no-op.

| émetteur | temps | taille |
|---|---:|---:|
| AAPL | 2,09 s | 87,8 Ko |
| CAT | 2,93 s | 87,6 Ko |
| RIO | 0,86 s (aucun prix demandé) | 52,5 Ko |
| JPM | 7,27 s (7,5 Mo de companyfacts ; prix encore demandés à ce moment, retirés depuis pour un bilan non classé) | 58,8 Ko |

## 7. Cas aberrants — réels, servis tels quels

| score | extrêmes bas | extrêmes hauts |
|---|---|---|
| ROIC us-gaap | BYND −1,58 ; ABEO −0,89 | MCK 3,10 ; RHLD 4,75 ; INDV 8,85 |
| Beneish us-gaap | SDOT −133,8 ; CNFN −31,8 | QTI 17,4 ; PESI 59,5 |
| Sloan flux us-gaap | GGBY 2023 −68 636 ; TCRG −1 633 | NSTM 29,0 ; ESSI 70,6 |
| Z″ us-gaap | GGBY 2023 −5 000 577 ; GTCH −1 718 218 | NNNN 370,8 ; YDKG 988,2 |
| ROE us-gaap | DSY −187,6 ; KAVL −166,4 | WHLR 37,5 ; CL 39,5 |
| ROIC ifrs | HKPD −0,19 | ASAIY 2,28 ; IHG 2,56 |
| Z″ ifrs | NYMXF −1 172 | AVLNF 54,5 ; IONR 73,9 |

Ce sont des micro-capitalisations à actif minuscule (quelques milliers de
dollars chez GGBY), des sociétés à fonds propres réduits par les rachats
(CL, MCK, IHG) ou des coquilles. **Aucun n'est filtré** : même règle que
`max_roe` dans le screener — l'écrêtage appartient à l'appelant.

## 8. Exemples réels (bout en bout, 2026-09-17)

**AAPL, FY2025** (clos le 27/09/2025, SIC 3571, USD) : ROE 151,9 % =
marge 26,9 % × rotation 1,158 × levier 4,872 ; ROIC 87,4 % (taux effectif
15,6 %, dette courante `long_term_debt_current_only`) ; Piotroski **8/9**
(seul raté : CFO 111,5 Md$ < résultat net 112,0 Md$) ; Z 10,20 (clôture du
26/09, capitalisation 3 774 Md$) ; Z″ 2,31 ; Beneish −2,29 (sous le seuil) ;
Sloan flux +0,15 %, bilan −6,66 %.

**CAT, FY2025** (SIC 3531) : ROE 41,7 % ; ROIC 17,8 %
(`short_term_borrowings_only`) ; Piotroski 6 sur **8** évalués (pas de marge
brute publiée) ; Z 4,25 (clôture du 31/12) ; Z″ 4,27 ; Beneish `null`
(GMI manquant) ; Sloan bilan `null` (impôt à payer non publié).

**RIO, FY2025** (IFRS, USD, SIC 1000) : ROE 16,0 % ; ROIC 14,0 % (taux
29,6 %) ; Piotroski 4 sur 7 ; Z `not_applicable` (hors population) ; Z″
3,38 ; Beneish `null` (ni marge brute ni SG&A) ; Sloan flux −5,9 %, bilan
−6,2 %. Aucun prix demandé.

**JPM, FY2025** (SIC 6021, bilan non classé) : ROE 15,7 % (DuPont 3) ; tout
le reste `not_applicable_to_unclassified_balance_sheet`.

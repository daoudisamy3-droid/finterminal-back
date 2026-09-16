# Phase 0 — `ifrs-full` et postes du DCF dans les companyfacts (mesures du 2026-09-16)

Mesures qui justifient la v4 de `app/services/xbrl_facts.py`. La décision est
dans `docs/xbrl-ifrs-concepts.md`. Ce document ne se réécrit pas : une mesure
se date.

Point de départ : `AUDIT_DATA.md` §5, lignes **#2** (DCF impossible : ni
intérêts, ni impôt, ni D&A, ni SBC, ni dette courante, ni actions diluées) et
**#3** (portefeuille réel mal couvert : `RIO` en 404 sur `/fundamentals/long`).

## 0. Méthode

- **Panel** : 42 émetteurs US (`AAPL MSFT JPM XOM EOG JNJ WMT KO NVDA TSLA
  BRK-B BAC WFC GS PGR AIG MET PLD O SPG AMT GOOGL AMZN META PFE CAT HD DIS
  NFLX T UNH CVX COST INTC ORCL GE BA MMM RDDT CRWD TMDX LLY` — deux banques de
  plus que demandé, trois assureurs, quatre REIT) et 44 émetteurs étrangers
  (`RIO BHP SAP NVS AZN SHEL UL BP TTE TM NVO GSK SNY DEO HSBC BCS VALE TSM
  INFY SONY HMC TD RY BUD PHG ERIC NOK VOD BTI NGG E EQNR BNTX ARGX VOXR ITUB
  SAN ING BBVA ABEV CNQ SU BMO ASML`). 86 requêtes `companyfacts`, toutes via
  `SEC_LIMITER` avec le User-Agent du dépôt, 0,3 s de pause en plus entre
  deux ; **0 réponse 429**.
- **Bulk** : `companyfacts.zip` du 2026-09-16 (`Last-Modified: Wed, 16 Sep
  2026 04:31:38 GMT`, 1 408 993 016 octets, **une** requête via le limiteur,
  382 s). Périmètre : les CIK de `company_tickers.json` dont un ticker passe
  la regex `^[A-Z]{1,5}$` et présents dans l'archive — **7 007 émetteurs**,
  proche des 6 909 de l'ingestion (qui part de `universe`, non lue ici pour ne
  pas toucher la base de production).
- **XOM est exclu des chiffres US** : le ticker pointe sur `ExxonMobil
  Holdings Corp` (CIK 2115436, 78 Ko de faits, aucune série annuelle) — défaut
  préexistant, déjà relevé pour `/governance`.
- Tous les comptages portent sur des faits de **rapports annuels**
  (`ANNUAL_REPORT_FORMS`) et des périodes annuelles (350-400 j ou instantané),
  dans la **devise de présentation** de l'émetteur (§2).

## 1. Taxonomies : trois découvertes

### 1.1 La présence d'une clé ne dit pas la taxonomie

| émetteur | tags `us-gaap` | tags `ifrs-full` | classement v3 | séries v3 |
|---|---:|---:|---|---|
| BHP | 56 (annexes pétrolières) | 326 | `us-gaap` | vides |
| TTE | 2 | 279 | `us-gaap` | vides |
| DEO, ERIC, VOD, BTI, BNTX, ARGX, ING, SAN, BBVA, E, EQNR, SU | 1 à 6 | 250-516 | `us-gaap` | vides |

La v3 testait `facts.get("us-gaap")` : un seul tag résiduel suffisait à passer
la gate et à servir 14 séries vides. **La taxonomie principale se lit
désormais sur le dernier rapport annuel original** (celle qui y porte le plus
de faits).

Sur le bulk : **166 émetteurs** passent de `us-gaap` à `ifrs-full` au
reclassement, 421 étaient déjà `ifrs-full`, 6 053 restent `us-gaap`. Exemple
qui change le screener : Agnico Eagle (`AEM`) était daté de son exercice
**2013** (derniers faits us-gaap) ; il l'est désormais de **2025**.

### 1.2 Cinq émetteurs du panel ont changé de référentiel

| émetteur | us-gaap | ifrs-full |
|---|---|---|
| TM | 2007-2020 | 2019-2025 |
| SONY | 2007-2021 | 2020-2025 |
| HMC | 2007-2014 | 2015-2025 |
| VALE | 2006-2023 | 2014-2025 |
| ITUB | 2006-2010 | 2014-2024 |

Les deux chaînes sont parcourues, la principale d'abord : Toyota sert ses
revenus de 2007 à 2025, 2020 en IFRS (29 866 Md¥), 2019 en us-gaap
(30 226 Md¥). Sur le bulk, **621 séries** d'émetteurs aujourd'hui us-gaap
gagnent des années IFRS antérieures (ADC Therapeutics, Aurinia, CRH…).

### 1.3 L'ancienne détection ne perdait rien d'autre

Contrôle de non-régression sur le bulk : pour les émetteurs `us-gaap` publiant
en USD, **aucun point us-gaap des 14 concepts historiques ne change** (valeur,
année, `tag_used`) entre v3 et v4.

## 2. Devises

### 2.1 Ce que le filtre `USD` servait réellement

| émetteur | devise de présentation | autre devise dans les rapports annuels | effet v3 |
|---|---|---|---|
| TM | JPY | USD (traductions de commodité, 113 faits sur nos tags) | séries us-gaap en « USD » de commodité |
| TSM | TWD | USD (200) | idem |
| SAP | EUR | USD (23) | séries vides |
| DEO | USD depuis FY2024 | GBP (412, exercices antérieurs) | — |
| ARGX | USD | EUR, GBP, JPY (233) | — |
| ASML | EUR (us-gaap) | — | **0 série** |

Sur le bulk, **204 émetteurs us-gaap** publient hors USD (CNY, HKD, JPY, CAD,
EUR…) et avaient des ratios calculés sur leurs traductions de commodité.

### 2.2 Règle retenue et sa validation

Devise servie = devise la plus fréquente parmi les faits monétaires du
**dernier rapport annuel original** (un `/A` ne tranche que faute d'original ;
égalité départagée en faveur de USD puis par ordre alphabétique). Faits dans
une autre devise écartés, comptés (`coverage.currency_mismatched`) et nommés
(`coverage.other_currencies`).

Devises constatées :

- **panel IFRS (43)** : USD 15, EUR 11, CAD 5, GBP 4, JPY 3, BRL 2, DKK 1,
  TWD 1, SEK 1 ;
- **bulk (7 007)** : USD 5 798, aucune 683 (fonds, SPAC, émetteurs sans
  rapport annuel exploitable), CNY 135, CAD 115, EUR 63, BRL 27, HKD 25,
  JPY 23, SGD 22, GBP 19, MXN 11, ARS 11, AUD 10, KRW 9, CHF 8, MYR 7, TWD 6,
  INR 6, ZAR 5, ILS 5, PEN 4, CLP 4, COP 2, TRY 2, et 7 devises à un émetteur.

Le BPA IFRS est en `{devise}/shares`, **par action ordinaire** — pas par ADR.
BP et TotalEnergies déclarent aussi des BPA en GBP/EUR à côté de l'USD : comptés
en `currency_mismatched`.

### 2.3 Coût du parcours complet

Lire taxonomie et devise impose de parcourir tous les faits annuels. Variante
mesurée : ne parcourir que les ~90 tags des chaînes. Sur les 7 007 émetteurs,
**7 005 résultats identiques**, 36,8 s contre 6,4 s — mais les deux écarts
sont réels : AIB perdait sa devise (aucun fait de nos tags dans son dernier
rapport, donc toutes ses séries monétaires), AVPMF changeait de taxonomie.
**Parcours complet retenu.**

## 3. Chaînes IFRS des 14 concepts historiques (panel, 43 émetteurs)

| concept | tags retenus (ordre) | couverts | conflits même dépôt | tags écartés, pourquoi |
|---|---|---:|---:|---|
| `revenues` | `Revenue`, `RevenueFromContractsWithCustomers` | 39 | 66 (RIO 2024 : 53 658 vs 54 202 M$) | — |
| `net_income` | `ProfitLossAttributableToOwnersOfParent`, `ProfitLoss` | 43 | 344 (RIO 2021 : 21 115 vs 22 597 M$) | `…OrdinaryEquityHolders…` : troisième sens, non ajouté |
| `assets` | `Assets` | 43 | 0 | |
| `liabilities` | `Liabilities` | 37 | 0 | |
| `stockholders_equity` | `EquityAttributableToOwnersOfParent`, `Equity` | 43 | 82 | |
| `cash_and_equivalents` | `CashAndCashEquivalents` | 43 | 0 | |
| `shares_outstanding_basic` | `WeightedAverageShares` | 40 | 0 | |
| `operating_income` | `ProfitLossFromOperatingActivities` | 35 | 0 | pas de repli avant impôt (doctrine v1) |
| `gross_profit` | `GrossProfit` | 21 | 0 | |
| `operating_cash_flow` | `CashFlowsFromUsedInOperatingActivities`, `…ContinuingOperations` | 42 | 29 (BHP 2022 : 32 174 vs 29 285 M$) | |
| `capex` | `PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities`, `PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets` | 36 | 13 (EQNR 2019 : 10 204 vs 14 782 M$) | le tag large est l'**unique** ligne de RIO, SAP, BP, SNY, BCS, NOK, SONY — analogue de `PaymentsToAcquireProductiveAssets` |
| `long_term_debt` | `NoncurrentPortionOfNoncurrentBorrowings` (0 au panel), `LongtermBorrowings` | 28 | — | `Borrowings` : le total, courant compris |
| `assets_current` | `CurrentAssets` | 34 | 0 | |
| `liabilities_current` | `CurrentLiabilities` | 34 | 0 | |

**`LongtermBorrowings` est la part non courante en pratique.** Sur les 24
émetteurs qui portent aussi `Borrowings`, l'identité LT + emprunts courants =
total tient sur la majorité des exercices chez 18 (RIO 2023 : 12 177 + 824 =
13 001 M$, 10 ans sur 10 ; SAP, SHEL, BP, TM, NVO, HMC, PHG, ERIC, NOK, VOD,
BTI, NGG, E, EQNR, CNQ, VALE, SU) et reste inexpliquée chez 6 (GSK, SNY, DEO,
SONY, AZN, ABEV). `Borrowings` en repli aurait servi, pour BHP, NVS, UL, BUD,
ITUB, un total qui inclut le court terme : écarté.

## 4. Les 16 postes ajoutés

### 4.1 Couverture sur le panel (41 émetteurs US hors XOM, 43 IFRS)

| concept | US | US manquants | IFRS | IFRS manquants |
|---|---:|---|---:|---|
| `interest_expense` | 36 | WMT PGR CAT CVX RDDT | 30 | RIO AZN SNY TSM INFY ERIC NOK VOD NGG E EQNR ARGX CNQ |
| `income_tax` | 41 | — | 43 | — |
| `pretax_income` | 40 | SPG | 40 | TTE SNY TD |
| `depreciation_amortization` | 35 | MSFT PGR MET GOOGL ORCL CRWD | 30 | NVS AZN TTE SNY DEO HSBC TSM TD BTI ARGX ABEV SU BMO |
| `share_based_compensation` | 38 | BRK-B SPG CVX | 36 | RIO TTE VALE HMC EQNR SAN BMO |
| `debt_current` | 15 | 26 émetteurs | 19 | 24 émetteurs |
| `long_term_debt_current` | 24 | banques, assureurs, REIT, META CAT NFLX ORCL BA RDDT CRWD | 17 | 26 émetteurs |
| `short_term_borrowings` | 17 | AAPL EOG NVDA TSLA … (24) | 25 | 18 émetteurs |
| `shares_outstanding_diluted` | 40 | BRK-B | 38 | BP TTE VALE HMC BUD |
| `eps_diluted` | 40 | BRK-B | 38 | SHEL BP VALE ITUB BBVA |
| `dividends_paid` | 34 | TSLA BRK-B AMZN NFLX RDDT CRWD TMDX | 42 | ARGX |
| `share_repurchases` | 37 | TSLA O RDDT TMDX | 35 | UL TM DEO TSM TD BNTX ARGX VOXR |
| `research_and_development` | 20 | banques, assureurs, REIT, distribution, énergie | 28 | banques, énergie, VOD VOXR ABEV |
| `goodwill` | 38 | EOG PLD NFLX | 34 | TM HSBC TSM EQNR ARGX VOXR ING CNQ SU |
| `inventory` | 25 | financières, REIT, META NFLX BA RDDT CRWD | 33 | SAP, banques, INFY VOXR |
| `accounts_receivable` | 26 | financières, REIT, WMT DIS NFLX COST | 31 | banques, SONY BUD NOK |

### 4.2 Couverture sur le bulk (6 053 émetteurs us-gaap, 587 ifrs-full)

| concept | us-gaap | ifrs-full |
|---|---:|---:|
| `interest_expense` | 72,2 % | 54,0 % |
| `income_tax` | 83,7 % | 91,8 % |
| `pretax_income` | 81,0 % | 92,5 % |
| `depreciation_amortization` | 71,9 % | 70,4 % |
| `share_based_compensation` | 81,0 % | 80,1 % |
| `debt_current` | 11,7 % | 27,8 % |
| `long_term_debt_current` | 40,1 % | 31,5 % |
| `short_term_borrowings` | 23,1 % | 43,4 % |
| `shares_outstanding_diluted` | 86,7 % | 77,5 % |
| `eps_diluted` | 86,8 % | 91,5 % |
| `dividends_paid` | 38,8 % | 53,3 % |
| `share_repurchases` | 54,2 % | 45,8 % |
| `research_and_development` | 44,4 % | 43,3 % |
| `goodwill` | 54,9 % | 50,6 % |
| `inventory` | 47,3 % | 63,5 % |
| `accounts_receivable` | 58,9 % | 74,4 % |

Et pour mémoire, les historiques sur les mêmes 6 053 / 587 : `revenues` 80,8 /
85,0 %, `net_income` 92,8 / 99,3 %, `assets` 94,6 / 98,6 %, `long_term_debt`
60,6 / 60,6 %, `assets_current` 79,2 / 89,8 %, `capex` 77,8 / 89,9 %.

### 4.3 Pièges mesurés, poste par poste

**Charges d'intérêts.** `InterestExpense` (35 US), son successeur 2023+
`InterestExpenseNonoperating` (20), `InterestAndDebtExpense` (4, seule ligne
de BA). **Écarté** : `InterestExpenseDebt`, composante — AAPL 2019, 3 200 vs
3 576 M$ — et pas toujours plus petite : EOG 2010, **205,9 M$** bruts sur la
dette contre **129,6 M$** nets des intérêts capitalisés. WMT, PGR, CVX n'ont
qu'elle : null. IFRS : `InterestExpense` seul. **Écartés** : `FinanceCosts`
(SAP 2025 : 1 377 vs 492 M€ ; RIO n'a que lui → null) et
`InterestExpenseOnBorrowings` (AZN 2023 : 1 132 vs 1 626 M$ de finance costs,
hors intérêts locatifs ; seule ligne d'EQNR). Chez une banque, le tag
`InterestExpense` porte la charge sur **dépôts**.

**Impôt.** `IncomeTaxExpenseBenefit` (41/41), repli
`…ContinuingOperations` : un seul conflit, WMT 2009, **signe inversé**
(−7 133 vs +7 133 M$) — et c'est le tag prioritaire qui porte le mauvais
signe : la priorité sert −7 133 M$ (limite connue, §7). IFRS :
`IncomeTaxExpenseContinuingOperations` (43/43).

**Résultat avant impôt** (ajouté pour le taux effectif). Le premier tag inclut
les mises en équivalence, le second non : BRK 2017, 23 838 vs 20 824 M$.

**D&A — le plus piégé.** Conflits dans un même dépôt, bulk :

| paire | A > B | A < B | émetteurs |
|---|---:|---:|---:|
| `DepreciationDepletionAndAmortization` / `Depreciation` | 37 657 | 1 872 | 2 081 |
| `DepreciationAndAmortization` / `Depreciation` | 17 942 | 1 862 | 1 353 |
| `DepreciationDepletionAndAmortization` / `DepreciationAndAmortization` | 6 530 | 3 475 | 823 |
| `DepreciationAmortizationAndAccretionNet` / `DepreciationDepletionAndAmortization` | 1 452 | 586 | 124 |

Adoption : DDA 3 574 émetteurs, DA 2 577, DAAN 480, `Depreciation` 4 255.
`Depreciation` n'inclut pas l'amortissement des incorporels : **écarté**
(MSFT 2026 : 34 300 M$ + 4 700 M$ d'incorporels à part ; MSFT et GOOGL, qui
n'ont que lui, sortent à null). Entre les trois autres, **aucun ordre n'a
raison partout** : Apple 2015 tague la ligne du tableau de flux (11 257 M$)
en DAAN et une annexe corporelle (9 200 M$) en DDA ; depuis 2018 la ligne de
flux est en DDA (2024 : 11 445 M$). Ordre retenu : DDA (le plus adopté, et
sa définition inclut les incorporels), DAAN, DA. Limite connue : Apple
2015-2016 sort ~18 % trop bas. DAAN porte aussi des signes inversés (AES 2022 :
−1 072 M$). IFRS : `DepreciationAndAmortisationExpense`,
`AdjustmentsForDepreciationAndAmortisationExpense` ; **écartées** les
variantes « et dépréciations » (RIO 2016 : −5 466 vs 4 794 M$ ; RIO 2022 :
470 vs 5 010 M$).

**SBC.** Réintégration du tableau de flux (`ShareBasedCompensation`) avant la
charge (`AllocatedShareBasedCompensationExpense`) : 84 conflits, EOG 2010
107,4 vs 41 M$ (charge nette de la part capitalisée), JNJ 2023 1 162 vs
1 100 M$. WMT, CAT, T, GE, AIG n'ont que la charge. IFRS :
`AdjustmentsForSharebasedPayments` avant
`ExpenseFromSharebasedPaymentTransactionsWithEmployees` (NVS 2025 : 1 096 vs
1 330 M$).

**Dette courante.** Le total `DebtCurrent` n'existe que chez 15 émetteurs US
sur 41 : trois concepts distincts, jamais additionnés. **Écarté** de
`short_term_borrowings` : `CommercialPaper`, composante (GS 2010 : 1,3 vs
72,4 Md$ ; KO 2020 : 1 329 vs 2 183 M$), partielle chez PFE qui tague aussi
`OtherShortTermBorrowings`. AAPL, HD, O, dont c'est l'unique ligne, sortent à
null. IFRS : `ShorttermBorrowings` est **ambigu** — RIO y met tous ses emprunts
courants (LT + ST = total, 10 ans sur 10), Eni seulement la part hors
échéances (LT + ST + CP = total, 10 sur 10).

**Actions diluées, BPA dilué.** Aucun conflit au BPA. `…BasicAndDiluted` en
repli (BA 2017 : 610,0 vs 603,2 M d'actions — la priorité garde le dilué).
BRK-B n'a ni l'un ni l'autre (BPA par action de classe A, hors tags).

**Dividendes.** Aucun conflit us-gaap entre `PaymentsOfDividends`,
`…CommonStock` et `PaymentsOfOrdinaryDividends` (ils ne cohabitent pas).
IFRS : `DividendsPaidClassifiedAsFinancingActivities` avant `DividendsPaid`
avant la part du groupe. Bulk : 26 conflits total > part, 3 inverses. Equinor
tague 269 M$ en part du groupe pour 4 791 M$ versés ; son total 2018 est
négatif (−2 672 M$) — non corrigé (doctrine : pas d'heuristique d'absurdité).

**Rachats.** us-gaap : 0 conflit. IFRS : `PaymentsToAcquireOrRedeemEntitysShares`
avant `PurchaseOfTreasuryShares` — BHP 2019, 5 220 vs 188 M$. Limite : SAP
2018 déclare 0 au total et 1 492 M€ en actions propres ; la priorité sert 0.

**R&D.** JNJ tague sa R&D courante sous
`ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost` (14 665 M$ en
2025) et des montants de 0 à 1 841 M$ sous `ResearchAndDevelopmentExpense`.
Bulk : 48 émetteurs en conflit ; « hors IPR&D » < total 236 fois (l'IPR&D
acquise), > total 87 fois (usage JNJ). « Hors IPR&D » passe devant : il est
juste dans les deux cas pour une valorisation (R&D récurrente). **Écarté** :
la variante « logiciels », sous-ensemble (TMDX 2018 : 0 vs 13,7 M$).

**Goodwill.** Un tag, aucun conflit.

**Stocks.** `InventoryNet` ; **écarté** `InventoryGross`, avant provisions
(LLY 2012 : 2 826 vs 2 644 M$). IFRS : `Inventories`.

**Créances clients.** `AccountsReceivableNetCurrent` ; **écartés**
`ReceivablesNetCurrent` (GE 2016 : 42,3 vs 24,1 Md$ ; seule ligne de WMT, DIS,
COST → null) et `AccountsNotesAndLoansReceivableNetCurrent` (CVX 2025 :
18 075 vs 15 986 M$). IFRS : `CurrentTradeReceivables`, `TradeReceivables`
(RIO 2017 : 1 M$ d'écart) ; **écarté** `TradeAndOtherCurrentReceivables`
(RIO 2016 : 3 460 vs 2 283 M$).

## 5. Effet sur le bulk et `financial_metrics`

Comparaison v3 / v4 sur les 7 007 émetteurs, mêmes fichiers :

| | v3 | v4 |
|---|---:|---:|
| émetteurs avec au moins un ratio | 5 588 | **6 180** (+552 ifrs-full, +40 us-gaap) |

Émetteurs dont au moins un des 9 ratios change, par cause :

| cause | émetteurs |
|---|---:|
| us-gaap hors USD : ratios recalculés dans la devise de présentation (ex-traductions) | 204 |
| ifrs-full hors USD, ratios nouveaux ou recalculés | 231 |
| ifrs-full USD, ratios nouveaux | 186 |
| reclassés us-gaap → ifrs-full (dont AEM, ALC, B, VALE) | 165 |
| us-gaap USD : CAGR allongé par une année IFRS antérieure (CRH, BNT…) | 24 |

**Aucun ratio d'émetteur us-gaap publiant en USD ne change pour une autre
raison.** Les quatre entrées brutes (`revenues`, `net_income`,
`stockholders_equity`, `assets`) passent à `null` chez les émetteurs hors USD
(163 à 175 lignes selon la colonne) : la table n'a pas de colonne de devise.
**Schéma inchangé.**

**Temps** (parse seul, hors lecture de l'archive, deux passes) : v3 7,7 à
10,5 s, v4 52,7 à 69,3 s pour 7 007 émetteurs ; la désérialisation JSON pèse
149 à 231 s selon l'état du cache disque. Surcoût ≈ **+45 à +59 s** sur une
ingestion documentée à ~280 s (**+16 à +21 %**), dont 36,8 s pour le parcours
complet de §2.3. Un premier jet à deux parcours coûtait le double.

## 6. Taille des réponses

v3 : ~30 Ko. v4, enveloppe comprise, sur les 7 007 émetteurs : médiane 32 Ko,
p99 81 Ko, maximum **88 Ko** (AMAT). Aucun au-delà des 200 Ko du plafond MCP.
Mesures bout en bout (TestClient, cache no-op, réseau SEC réel) : RIO 42 Ko en
1,18 s, AAPL 75 Ko en 0,32 s, JPM 55 Ko en 1,57 s, SAP 45 Ko, TM 69 Ko, VOXR
16 Ko.

## 7. Limites connues, non traitées

- Novartis (`NVS`) n'a pas de `Revenue` au niveau groupe dans nos tags (null) ;
  les banques IFRS non plus, comme leurs homologues us-gaap.
- D&A d'Apple 2015-2016 ~18 % sous la ligne de flux (§4.3).
- Rachats SAP 2018 à 0 (§4.3).
- Signes inversés isolés (EQNR dividendes 2018, AES D&A, WMT impôt 2009) :
  servis tels quels quand ils gagnent la priorité.
- `ShorttermBorrowings` IFRS de sens variable selon l'émetteur (§4.3).
- Charge d'intérêts IFRS absente chez 13 émetteurs du panel sur 43, dont RIO,
  faute de tag non ambigu.

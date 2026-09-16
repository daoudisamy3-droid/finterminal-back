# Fondamentaux longs v4 — `ifrs-full`, devise de présentation, 30 concepts

**Périmètre livré** : `/fundamentals/long` sert les émetteurs `ifrs-full` (RIO
n'est plus en 404), dans leur devise de présentation, et 16 postes de plus
pour le DCF et les ratios de solidité. Le bulk `financial_metrics` en profite
sans changement de schéma.
**Branche** : `feat/xbrl-ifrs-concepts`. **Base** : `main`.
**Rapport de mesures** : `docs/phase0/xbrl-ifrs-concepts.md` (2026-09-16).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. Ce qui ne change pas

Toute la doctrine v1-v3 tient, et s'applique aux deux taxonomies :

- formes annuelles seulement (`ANNUAL_REPORT_FORMS`), filtrées **avant** la
  déduplication — les 6-K des émetteurs étrangers restent dehors ;
- déduplication INTRA-tag par `filed` le plus récent ;
- coalescence INTER-tags par **priorité sémantique**, jamais par `filed` ;
- null honnête plutôt que chiffre voisin ;
- cache parsé consulté avant le brut ;
- double gate de couverture.

Contrôle mesuré sur les 7 007 émetteurs du bulk : pour un émetteur `us-gaap`
publiant en USD, **aucun point us-gaap des 14 concepts historiques ne bouge**.

## 1. La taxonomie principale se lit sur le dernier rapport annuel

`detect_taxonomy` testait la présence de la clé `us-gaap`. BHP en porte 56
tags (des annexes pétrolières) à côté de 326 tags `ifrs-full` : il était
classé us-gaap et servait 14 séries vides. Quatorze émetteurs du panel étaient
dans ce cas ; 166 émetteurs du bulk changent de taxonomie.

**Règle** : la taxonomie principale est celle qui porte le plus de faits dans
le dernier rapport annuel **original** (un `/A` ne tranche que faute
d'original). Sans rapport annuel exploitable, on retombe sur la présence.

## 2. Deux chaînes par concept, la principale d'abord

`CONCEPTS` porte désormais un `Concept(kind, period_type, usgaap, ifrs)`. Les
deux taxonomies sont parcourues, la principale en tête : Toyota (us-gaap
jusqu'en 2019, IFRS ensuite) sert 2007-2025, en yens. La v3 le classait
us-gaap et ne lui servait que ses traductions de commodité en dollars. Une année
déclarée dans les deux prend la valeur de la principale — la même règle que
entre deux tags d'une chaîne.

**Chaque point porte `taxonomy`**, à côté de `tag_used` : on voit à quelle
année l'émetteur a changé de référentiel, comme on voyait déjà à quelle année
il avait changé de tag. `taxonomies_used` le résume au niveau de la réponse.

## 3. Une devise par réponse, jamais deux

Le filtre `USD` servait des **traductions de commodité** : Toyota et TSMC
déclarent chaque ligne dans leur devise ET en dollars, au taux d'une seule
date. 204 émetteurs us-gaap du bulk publient hors USD (yuan, dollar de Hong
Kong, yen…) et leurs ratios étaient calculés sur ces traductions. À
l'inverse, ASML (us-gaap en euros) et SAP ne servaient rien.

**Règle** : la devise servie est la **devise de présentation**, la plus
fréquente dans le dernier rapport annuel original (égalité départagée en
faveur de USD). Elle est exposée en `currency` ; chaque concept porte son
`unit` (`EUR`, `shares`, `EUR/shares`). Un fait monétaire dans une autre
devise est écarté, compté dans `coverage.currency_mismatched`, et sa devise
nommée dans `coverage.other_currencies`. `coverage.unit_mismatched` ne compte
plus que les erreurs d'unité (un `USD/shares` sous un montant) ; les deux
compteurs sont disjoints et ne portent que sur des faits de rapports annuels.

Conséquence assumée : un émetteur qui a changé de devise de présentation ne
garde que les exercices publiés — ou retraités — dans la devise actuelle
(Diageo, passé de GBP à USD : 2022-2025).

**Aucune conversion.** Convertir demanderait un taux par exercice et une
source de change que ce module pur n'a pas ; un montant converti ressemble
trait pour trait à un montant publié. Le consommateur lit `currency`.

Coût : le parcours complet des faits annuels. La variante « tags des chaînes
seulement » était 6 fois plus rapide mais se trompait sur 2 émetteurs sur
7 007, dont un qui perdait toutes ses séries monétaires.

## 4. Les chaînes IFRS des 14 concepts

Mesurées sur 43 émetteurs (tableau complet dans la Phase 0). Trois choix
méritent d'être connus :

- **`long_term_debt`** : `LongtermBorrowings`, qui est la part non courante
  chez les déposants (RIO 2023 : 12 177 + 824 de courant = 13 001 M$ de
  `Borrowings`). `Borrowings` n'est pas en repli : c'est le total, court
  terme compris.
- **`capex`** : le tag large (corporelles + incorporelles + immeubles de
  placement) en repli. C'est l'analogue de `PaymentsToAcquireProductiveAssets`
  côté us-gaap, et l'unique ligne de capex de RIO, SAP, BP, Nokia.
- **`net_income` et `stockholders_equity`** : part du groupe d'abord,
  consolidé ensuite — la même hiérarchie que `NetIncomeLoss` → `ProfitLoss`.

## 5. Seize postes de plus

| concept | nature | us-gaap (ordre) | ifrs-full (ordre) |
|---|---|---|---|
| `interest_expense` | montant | `InterestExpense`, `InterestExpenseNonoperating`, `InterestAndDebtExpense` | `InterestExpense` |
| `income_tax` | montant | `IncomeTaxExpenseBenefit`, `…ContinuingOperations` | `IncomeTaxExpenseContinuingOperations` |
| `pretax_income` | montant | `…BeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest`, `…MinorityInterestAndIncomeLossFromEquityMethodInvestments` | `ProfitLossBeforeTax` |
| `depreciation_amortization` | montant | `DepreciationDepletionAndAmortization`, `DepreciationAmortizationAndAccretionNet`, `DepreciationAndAmortization` | `DepreciationAndAmortisationExpense`, `AdjustmentsForDepreciationAndAmortisationExpense` |
| `share_based_compensation` | montant | `ShareBasedCompensation`, `AllocatedShareBasedCompensationExpense` | `AdjustmentsForSharebasedPayments`, `ExpenseFromSharebasedPaymentTransactionsWithEmployees` |
| `debt_current` | montant | `DebtCurrent` | `CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings` |
| `long_term_debt_current` | montant | `LongTermDebtCurrent`, `LongTermDebtAndCapitalLeaseObligationsCurrent` | `CurrentPortionOfLongtermBorrowings` |
| `short_term_borrowings` | montant | `ShortTermBorrowings` | `ShorttermBorrowings` |
| `shares_outstanding_diluted` | actions | `WeightedAverageNumberOfDilutedSharesOutstanding`, `…BasicAndDiluted` | `AdjustedWeightedAverageShares` |
| `eps_diluted` | par action | `EarningsPerShareDiluted`, `EarningsPerShareBasicAndDiluted` | `DilutedEarningsLossPerShare`, `BasicAndDilutedEarningsLossPerShare` |
| `dividends_paid` | montant | `PaymentsOfDividends`, `…CommonStock`, `PaymentsOfOrdinaryDividends` | `DividendsPaidClassifiedAsFinancingActivities`, `DividendsPaid`, `…ToEquityHoldersOfParent…` |
| `share_repurchases` | montant | `PaymentsForRepurchaseOfEquity`, `…OfCommonStock` | `PaymentsToAcquireOrRedeemEntitysShares`, `PurchaseOfTreasuryShares` |
| `research_and_development` | montant | `…ExcludingAcquiredInProcessCost`, `ResearchAndDevelopmentExpense` | `ResearchAndDevelopmentExpense` |
| `goodwill` | montant | `Goodwill` | `Goodwill` |
| `inventory` | montant | `InventoryNet` | `Inventories` |
| `accounts_receivable` | montant | `AccountsReceivableNetCurrent` | `CurrentTradeReceivables`, `TradeReceivables` |

`pretax_income` n'était pas dans la demande initiale : sans lui, le taux
d'impôt effectif — la première chose qu'un DCF demande à `income_tax` — est
incalculable.

### Écartés, et pourquoi (null honnête)

| tag | raison mesurée | émetteurs qui sortent à null |
|---|---|---|
| `InterestExpenseDebt` | composante, parfois PLUS GRANDE que le total (EOG 2010 : 205,9 vs 129,6 M$) | WMT, PGR, CVX |
| IFRS `FinanceCosts` | plus large (SAP 2025 : 1 377 vs 492 M€) | **RIO**, AZN, SNY, NOK, VOD… |
| `Depreciation` | sans les incorporels (MSFT 2026 : 34 300 M$ + 4 700 M$ à part) | MSFT, GOOGL |
| IFRS D&A « et dépréciations » | RIO 2016 : −5 466 vs 4 794 M$ | AZN, DEO, BTI, SU |
| `CommercialPaper` | composante (GS 2010 : 1,3 vs 72,4 Md$), partielle chez PFE | AAPL, HD, O |
| `ReceivablesNetCurrent` | plus large (GE 2016 : 42,3 vs 24,1 Md$) | WMT, DIS, COST |
| IFRS `TradeAndOtherCurrentReceivables` | RIO 2016 : 3 460 vs 2 283 M$ | BUD, NOK |
| `InventoryGross` | avant provisions (LLY 2012 : 2 826 vs 2 644 M$) | — |
| `…SoftwareExcludingAcquiredInProcessCost` | sous-ensemble | — |
| IFRS `Borrowings` (dette LT) | total, court terme compris | BHP, NVS, UL, BUD |

### Trois pièges à connaître avant de consommer ces postes

1. **La dette courante tient en trois concepts, jamais additionnés ici.** Le
   total (`debt_current`) n'est publié que par 12 % des émetteurs us-gaap.
   Une dette nette prend le total s'il existe, sinon la somme des deux
   composantes présentes — et IFRS `ShorttermBorrowings` n'a pas le même sens
   partout (RIO : tous les emprunts courants ; Eni : hors échéances du long
   terme).
2. **D&A : aucun ordre n'a raison partout.** Apple 2015 tague la ligne de
   flux en `…AccretionNet` (11 257 M$) et une annexe en DDA (9 200 M$) ; le
   bulk compte 1 452 conflits dans un sens, 586 dans l'autre. DDA passe en
   tête (le plus adopté, et Apple l'utilise pour la ligne de flux depuis
   2018). `tag_used` rend l'écart visible.
3. **R&D : « hors IPR&D acquise » avant le total.** JNJ met sa R&D courante
   (14,7 Md$) sous ce tag et 0 à 1,8 Md$ sous le total. L'ordre inverse
   servait JNJ faux d'un facteur 10 à 100.

Le BPA IFRS est **par action ordinaire**, jamais par ADR.

## 6. La gate après fetch

Elle écarte désormais un émetteur qui ne dépose dans **aucune** des deux
taxonomies (fonds `ffd`/`cef`, SPAC, CIK sans faits). RIO, SAP, Toyota,
Vox Royalty passent. La gate regex en amont est inchangée : `AIXA.DE` reste
en 404 `out_of_coverage`.

## 7. Cache : `v3` → `v4`

Forme (`currency`, `taxonomies_used`, `taxonomy` par point, deux compteurs
de couverture, 30 concepts) **et** contenu (devise, reclassement de
taxonomie). `_FUNDAMENTALS_LONG_CACHE_VERSION = "v4"`.

## 8. Le bulk `financial_metrics`

Même module, donc même effet — sans changement de schéma :

- **les ratios sont calculés dans toutes les devises** (ils sont sans unité) :
  6 180 émetteurs avec au moins un ratio contre 5 588, dont 552 `ifrs-full`
  nouveaux ;
- **les quatre entrées brutes restent nulles hors USD**
  (`RAW_INPUTS_CURRENCY`) : ce sont des montants, et la table n'a pas de
  colonne de devise. Écrire le chiffre d'affaires de SAP dans `revenues` le
  ferait lire en dollars. Ajouter la colonne demanderait une migration
  manuelle, hors périmètre ;
- `taxonomy` change pour 166 émetteurs reclassés `ifrs-full` ;
- compteurs d'ingestion : `ifrs`, `autres_taxonomies` et `devise_non_usd`
  remplacent `non_us_gaap` ;
- temps : +45 à +59 s de parse sur 7 007 émetteurs, soit +16 à +21 % d'une
  ingestion documentée à ~280 s.

Aucun ratio d'un émetteur us-gaap publiant en USD ne change, sauf 24 CAGR
allongés par une année IFRS antérieure (émetteurs passés d'IFRS à us-gaap).

## 9. Taille servie

Médiane 32 Ko, p99 81 Ko, maximum 88 Ko sur le bulk (contre ~30 Ko en v3) :
toujours sous le plafond MCP de 200 Ko. La description de l'outil
`ticker_fundamentals_long` annonce désormais la devise et les deux taxonomies.

## 10. Tests

- `tests/test_xbrl_ifrs.py` : 43 tests, dont la plupart sur des extraits
  réels réduits (`tests/fixtures/xbrl/`, 12 émetteurs, 1 Mo), figés par
  `python -m scripts.extract_xbrl_fixtures --archive companyfacts.zip` —
  **sans réseau**, depuis une archive bulk déjà téléchargée. Chaque émetteur
  protège une décision : RIO (IFRS, USD, `FinanceCosts` écarté), SAP (EUR),
  BHP (tags us-gaap résiduels), TM (deux référentiels, traductions JPY/USD),
  DEO (changement de devise), EQNR, ASML, AAPL, JNJ, EOG, GE, WMT.
- `tests/test_xbrl_facts.py`, `tests/test_financial_metrics.py`,
  `tests/test_edgar.py` adaptés à la nouvelle API ; `test_edgar` vérifie que
  RIO est servi et qu'un émetteur `ffd` reste en 404.

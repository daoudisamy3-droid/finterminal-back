# Phase 0 — D34 : une dette inconnue est-elle une dette nulle dans le WACC ?

Rejouable, hors réseau :

    python -m scripts.measure_wacc_dette_inconnue --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/wacc-dette-inconnue.json`.

## Le défaut

Relu au MCP le 2026-11-27 à 01:31 UTC : `ticker_cost_of_capital("TMDX")`
(première ligne du portefeuille) sert `wacc.status: computed`, **10,20 %**,
`weight_debt: 0`, alors que le même payload sert `book_value_of_debt` `null`
(`long_term_debt_not_reported`), une dette courante de 10 000 000 $ et une
charge d'intérêts de 13 782 000 $.

La cause est dans `wacc()` (`app/services/dcf.py`) : `debt = debt_value or 0.0`.
`total_debt()` rend `null` dès qu'**une** des deux jambes (long terme,
courante) manque — c'est voulu, « une jambe absente n'est pas une jambe
nulle » — mais `wacc()` transforme ensuite ce `null` en zéro, avec la
docstring « une société sans dette publiée […] `D = 0` ». Le même chiffre
nourrit l'écart ROIC − WACC et le DCF.

Rien dans `app/` à cette étape. La mesure choisit la règle que D34-1 codera.

## Les deux règles candidates, écrites avant la lecture

- **R1 — toujours `null`** : dette totale inconnue → WACC `null`,
  `missing_inputs: ["book_value_of_debt"]`. Aucune société sans dette publiée
  n'a plus de WACC.
- **R2 — zéro seulement sans indice de dette** : dette totale inconnue → WACC
  `null`, **sauf** si la série servie ne porte, à l'exercice de référence,
  **aucun** indice de dette : ni `long_term_debt` > 0, ni l'un des trois
  concepts de dette courante (`debt_current`, `long_term_debt_current`,
  `short_term_borrowings`) > 0, ni `interest_expense` > 0. Alors seulement
  `D = 0` (« sans dette publiée »), comme aujourd'hui. R2 ne lit que ce que
  `/fundamentals/long` sert déjà : elle se code sans nouveau tag.

## Le protocole, fixé AVANT la lecture

**Archive** : `mesures/companyfacts.zip` (bulk SEC du 2026-11-23), lue fichier
par fichier. Chaque fichier passe par **le code servi** :
`xbrl_facts.extract_fundamentals` puis `quality_scores._Series`, l'exercice de
référence et le test `classified` exactement comme `build_cost_of_capital`
(dernier exercice portant `net_income`), puis `dcf.total_debt`.

**Population** : bilan classé (`classified`), exercice de référence
**≥ 2024** (émetteurs vivants), toutes taxonomies servies. La capitalisation
n'est pas mesurable hors réseau (pas de cours) : la population est celle qui
**serait** servie avec `weight_debt: 0` dès qu'un cours existe. Le dire, ne
pas le cacher.

- **N** : population ; **N0** : celles dont `total_debt` est `null`
  (aujourd'hui `weight_debt: 0`).
- Dans N0, ventilation par jambe (long terme seul, courante seule, aucune) et
  par indice R2.
- **Z2** : les lignes de N0 que R2 garderait à `D = 0` (aucun indice).

**Le témoin**, indépendant de R2 : dans le fichier brut, un fait **instantané**
(sans `start`), à la **date de clôture** de l'exercice de référence
(`period_end_of`), dans la devise de présentation servie, **> 0**, sous l'un
de ces tags — liste figée ici :

- `us-gaap` : `LongTermDebt`, `LongTermDebtNoncurrent`, `LongTermDebtCurrent`,
  `DebtCurrent`, `ShortTermBorrowings`, `ConvertibleDebtNoncurrent`,
  `ConvertibleDebtCurrent`, `ConvertibleNotesPayable`,
  `ConvertibleNotesPayableCurrent`, `OtherLongTermDebtNoncurrent`,
  `OtherLongTermDebt`, `OtherLongTermDebtCurrent`, `LongTermNotesPayable`,
  `NotesPayable`, `NotesPayableCurrent`, `LineOfCredit`,
  `LinesOfCreditCurrent`, `LongTermLineOfCredit`, `SeniorNotes`,
  `SecuredDebt`, `UnsecuredDebt`, `SubordinatedDebt`, `LoansPayable`,
  `LongTermLoansPayable`, `NotesAndLoansPayable`, `CommercialPaper`,
  `DebtInstrumentCarryingAmount`, `LongTermDebtFairValue`,
  `DebtLongtermAndShorttermCombinedAmount`,
  `LongTermDebtAndCapitalLeaseObligations`,
  `LongTermDebtAndCapitalLeaseObligationsCurrent` ;
- `ifrs-full` : `Borrowings`, `LongtermBorrowings`,
  `NoncurrentPortionOfNoncurrentBorrowings`, `ShorttermBorrowings`,
  `CurrentPortionOfLongtermBorrowings`,
  `CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings`,
  `BondsIssued`, `NotesAndDebenturesIssued`.

Les dettes de **location** seules (`OperatingLeaseLiability`,
`FinanceLeaseLiability`) ne sont pas un témoin : la chaîne de la dette ne les
compte pas non plus. `DebtInstrumentFaceAmount` non plus : il sert aussi
pour des montants autorisés ou historiques.

`TMDX` est nommé par son CIK lu dans l'archive (`0001756262`).

### Critères, écrits avant la lecture

- **C1 — le cas nommé** : `TMDX` est dans N0 **et** R2 le met à `null`
  (un indice au moins). Sinon R2 ne corrige pas le défaut qui l'a fait naître.
- **C2 — R2 ne cache pas de dette** : dans Z2, au plus **5 %** des lignes
  portent un témoin. Au-delà, « aucun indice dans la série » ne veut pas dire
  « sans dette ».
- **Décision** : C1 et C2 → **R2** est la règle de D34-1. Sinon → **R1**.
  Dans les deux cas, la part de N0 qui porte un témoin est donnée : c'est
  l'ampleur du défaut actuel (des WACC servis `computed` avec une dette
  publiée comptée pour zéro).

Donné sans seuil : la taille de N0 et de Z2 (les WACC que chaque règle
retire), les tags témoins les plus fréquents dans Z2, et la part de N0 dont
une jambe est connue et **positive** (la dette est donc certaine, seul son
total manque).

## Résultats — lus le 2026-11-27 à 02:00 UTC, après le protocole (`c9ba735`)

20 609 fichiers lus, aucun illisible, aucune erreur du code servi ; 14 703
hors population (bilan non classé, ou dernier exercice avant 2024).

| | émetteurs | part |
|---|---:|---:|
| **N** — bilan classé, exercice ≥ 2024 | 5 906 | 100 % |
| dette totale connue | 1 927 | 32,6 % |
| **N0** — dette totale `null`, donc `weight_debt: 0` dès qu'un cours existe | **3 979** | **67,4 %** |
| dans N0, un témoin brut > 0 (de la dette publiée comptée pour zéro) | **2 022** | 50,8 % de N0 |
| dans N0, une jambe connue et **positive** (la dette est certaine) | 1 166 | 29,3 % de N0 |
| dans N0, au moins un indice R2 | 2 112 | 53,1 % de N0 |
| **Z2** — ce que R2 garderait à `D = 0` | 1 867 | 46,9 % de N0 |
| dans Z2, un témoin brut > 0 | **381** | **20,4 %** de Z2 |

N0 par jambe : aucune des deux 2 736, long terme seul 614, courante seule 329,
les deux étiquetées mais total refusé (composantes courantes sans total)
300. Par raison servie : `current_debt_not_reported` 3 350,
`current_debt_components_without_total` 324, `long_term_debt_not_reported`
305. Par taxonomie : `us-gaap` 3 680, `ifrs-full` 299.

Indices R2 dans N0 : `interest_expense` 1 769, `long_term_debt` 871,
`short_term_borrowings` 490, `long_term_debt_current` 352, `debt_current` 44.

- **C1 passe** : `TMDX` (CIK 1756262, FY2025) est dans N0, et R2 le met à
  `null` (indices `long_term_debt_current` 10 M$ et `interest_expense`
  13,8 M$). Témoins bruts : `LongTermDebtCurrent`, `ConvertibleDebtNoncurrent`,
  `OtherLongTermDebtNoncurrent` — exactement les tags de D35.
- **C2 tombe** : 381 des 1 867 lignes de Z2 portent un témoin, **20,4 %**
  pour 5 % tolérés. « Aucun indice dans la série » ne veut pas dire « sans
  dette » : billets à payer (`NotesPayableCurrent` 120, `NotesPayable` 38,
  `LongTermNotesPayable` 44), convertibles (`ConvertibleNotesPayableCurrent`
  50, `ConvertibleDebtCurrent` 28, `ConvertibleDebtNoncurrent` 28), lignes de
  crédit (`LinesOfCreditCurrent` 34, `LineOfCredit` 23,
  `LongTermLineOfCredit` 20), prêts (`LoansPayable` 27, `LongTermLoansPayable`
  21) — aucun n'est dans la chaîne de la dette.

**Décision : R1.** D34-1 code « dette totale inconnue → WACC `null`,
`missing_inputs: ["book_value_of_debt"]` », et la même règle pour l'écart
ROIC − WACC et le DCF qui le lisent. Le test épinglé `weight_debt == 0.0`
change en disant pourquoi.

**Le prix, nommé** : sur cette population, R1 retire le WACC à **3 979
émetteurs sur 5 906** (les deux tiers) qui en ont un aujourd'hui. Ce WACC est
faux pour au moins la moitié d'entre eux (2 022 avec une dette publiée
comptée pour zéro) et invérifiable pour les autres. Le gros du retrait vient
d'une jambe courante **non étiquetée** (3 350) : la part qu'on peut rendre
sans fabriquer — une dette courante réellement nulle se distingue-t-elle
d'une dette courante non étiquetée ? — et l'élargissement de la chaîne du
long terme (D35) sont des mesures à part, pas des raisons de garder le zéro.

**Constaté après la lecture, sans effet sur la décision** : 16 lignes de Z2
portent `LongTermDebt` ou `LongTermDebtNoncurrent` en témoin alors que la
série servie n'a pas de `long_term_debt` à cet exercice. La chaîne de
`xbrl_facts` ne retient donc pas tous les faits que le témoin lit (forme du
dépôt, ou date de clôture différente de `period_end_of`) ; non creusé ici.
Et 471 lignes ont un indice R2 sans témoin (souvent une charge d'intérêts
sans dette étiquetée, par exemple sur des locations).

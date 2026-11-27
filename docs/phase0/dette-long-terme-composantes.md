# Phase 0 — D35 : la dette long terme publiée seulement par ses composantes

Rejouable (archive SEC hors réseau, Yahoo pour le seul témoin du panel) :

    python -m scripts.measure_dette_long_terme_composantes --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/dette-long-terme-composantes.json`.

## Le défaut

Relu au MCP le 2026-11-27 à 01:30 UTC (`ticker_quality`, `ticker_valuation_bands`,
`ticker_dcf`) : la série `long_term_debt` de `TMDX` (première ligne du
portefeuille) s'arrête à FY2022 (`LongTermDebtNoncurrent`). Depuis 2023, ses
comptes portent la dette long terme en **deux lignes** :
`ConvertibleDebtNoncurrent` 452 804 000 $ et `OtherLongTermDebtNoncurrent`
49 587 000 $ au 2025-12-31, aucune des deux dans la chaîne
`long_term_debt` d'`app/services/xbrl_facts.py`. ROIC, dette nette / EBITDA,
EV/EBITDA, Beneish, DCF et (depuis D34-1, `#582`) le WACC sortent donc vides.

**Relu au MCP le 2026-11-27 à 02:36 UTC, AVANT ce protocole** (il n'est donc
pas un critère) : `ticker_fundamentals("TMDX")` (Yahoo) sert `Long Term Debt`
2025-12-31 à **502 391 000 $** = 452 804 000 + 49 587 000, au dollar. Et
`ticker_cost_of_capital("TMDX")` sert `wacc.value` `null`,
`missing_inputs: ["book_value_of_debt"]`, `shape_version` `v6` : D34-1 est
vérifiée en production.

Rien dans `app/` à cette étape.

## La règle candidate, écrite avant la lecture

**R — la somme des composantes, faute de total.** Pour un exercice où la chaîne
`long_term_debt` ne rend rien, `long_term_debt` = somme des composantes **non
courantes** de la liste L présentes à la date de clôture ; `tag_used` nomme la
somme et ses termes. Jamais quand un tag de la chaîne existe pour l'exercice.

**Liste L (`us-gaap`), figée ici** : `ConvertibleDebtNoncurrent`,
`OtherLongTermDebtNoncurrent`, `ConvertibleSubordinatedDebtNoncurrent`,
`LongTermNotesPayable`, `LongTermLoansPayable`, `LongTermLineOfCredit`,
`SeniorLongTermNotes`, `SecuredLongTermDebt`, `UnsecuredLongTermDebt`,
`SubordinatedLongTermDebt`.

Hors L, et pourquoi : les tags sans « long terme / non courant » dans leur nom
(`ConvertibleNotesPayable`, `NotesPayable`, `LoansPayable`, `SeniorNotes`,
`LineOfCredit`…), qui peuvent porter la part courante ; les locations
(`OperatingLeaseLiability…`, `FinanceLeaseLiability…`), que la chaîne ne compte
pas ; `DebtInstrumentCarryingAmount` et `LongTermDebtFairValue`, notes
d'annexe. L'IFRS n'est pas mesurée : sa chaîne porte déjà `LongtermBorrowings`.

## Le protocole, fixé AVANT la lecture

**Archive** : `mesures/companyfacts.zip` (bulk SEC du 2026-11-23). Chaque
fichier passe par **le code servi** : `xbrl_facts.extract_fundamentals`, puis
`quality_scores._Series`, exercice de référence = dernier exercice portant
`net_income`, date de clôture par `financial_metrics.period_end_of` — comme
D34-0.

**Population N** : bilan classé, exercice de référence **≥ 2024**, taxonomie
servie `us-gaap`.

**Lecture d'une composante** : faits instantanés (sans `start`) dont `end` est
la date de clôture, dans la devise servie, déposés par un `10-K` ou `10-K/A` ;
le plus récent `filed` gagne (même règle que la chaîne). `S` = somme des
composantes de L ainsi lues.

- **T (cible)** : `long_term_debt` `null` à l'exercice de référence et `S > 0`.
- **C (contrôle)** : `long_term_debt` servi à l'exercice de référence **sous
  `LongTermDebtNoncurrent`** (le seul tag de la chaîne strictement non courant,
  donc de même périmètre que L) et `S > 0`.

### Critères, écrits avant la lecture

- **K1 — R ne compte jamais deux fois** (sur C, où le total publié existe) :
  au plus **2 %** des lignes ont `S > 1,01 × LongTermDebtNoncurrent`. Au-delà,
  des composantes de L se recouvrent (une convertible aussi comptée dans un
  billet, par exemple) et la somme n'est pas une dette.
- **K2 — R redonne la dette que Yahoo lit, sur la cible elle-même** : panel tiré
  de T par une règle — émetteurs dont le CIK a un symbole dans
  `mesures/company_tickers_exchange.json` (le premier listé), rangés par `S`
  décroissant, un sur `max(1, len // 40)`, au plus 40 lus, `TMDX` exclu (lu
  avant le protocole). Témoin : `Long Term Debt` du bilan annuel Yahoo
  (`yfinance`, `Ticker.balance_sheet`) **à la même date de clôture**. Une ligne
  sans témoin à cette date est écartée et comptée. **Au moins 15 lignes
  jugées**, sinon K2 est indécidable (sortie 3 si Yahoo ne rend rien du tout).
  Passe si **au moins 90 %** des lignes jugées ont `|S − Yahoo| ≤ 2 %` de
  Yahoo. Yahoo est un témoin, jamais une source.
- **Décision** : K1 et K2 → D35-1 code R dans la chaîne `long_term_debt`.
  Sinon → D35 `BLOQUÉ`, la cause nommée, rien dans `app/`.

Donné sans seuil : `|T|` et la ventilation par combinaison de composantes ;
sur C, la part où `|S − total| ≤ 1 %` (**pas un critère** : un émetteur qui
publie le total ne détaille souvent qu'une partie de sa dette, donc C mesure
mal la complétude de la somme chez qui ne publie pas le total — d'où K2 sur T) ;
le nombre de lignes de T que R ferait sortir de N0 de D34 (dette totale
connue une fois R appliquée, la jambe courante passant par
`dcf.total_debt` inchangé) ; les composantes les plus fréquentes dans les
dépassements de K1.

## Résultats — lus le 2026-11-27 à 03:04 UTC, après le protocole (`c33430c`)

20 609 fichiers lus, aucun illisible, aucune erreur du code servi, 752 s. Un
premier passage a planté APRÈS la lecture, au seul rangement des
dépassements de K1 (division par une dette publiée à `0`) : tri corrigé, aucun
critère touché, second passage complet.

| | émetteurs |
|---|---:|
| population N (`us-gaap`, bilan classé, exercice ≥ 2024) | 5 366 |
| dette long terme servie | 2 545 |
| **T** — rien servi, mais des composantes de L > 0 | **307** |
| rien servi, aucune composante de L | 2 514 |
| **C** — servie sous `LongTermDebtNoncurrent`, composantes de L > 0 | 151 |

T par composante : `LongTermNotesPayable` 117, `ConvertibleDebtNoncurrent`
71, `LongTermLineOfCredit` 55, `LongTermLoansPayable` 48,
`SecuredLongTermDebt` 27, `OtherLongTermDebtNoncurrent` 22,
`SeniorLongTermNotes` 17, `UnsecuredLongTermDebt` 4,
`SubordinatedLongTermDebt` 1. **255 lignes sur 307 n'ont qu'une
composante.** Sous R, 37 lignes de T sortiraient de N0 de D34 (dette totale
connue) ; 268 restent `null` faute de jambe courante
(`current_debt_not_reported`).

- **K1 tombe** : 25 des 151 lignes de C ont `S > 1,01 ×` le total publié,
  **16,6 %** pour 2 % tolérés. Deux familles : des composantes qui se
  recouvrent ou que l'émetteur ne compte pas dans son total (`TERAWULF`
  4 635 M$ contre 3 052 M$, `OtherLongTermDebtNoncurrent` = le total lui-même ;
  `Mirion` 754,5 M$ de convertibles contre 443,1 M$ ; `BIOREGENX`, la même
  valeur sous deux tags) ; et 6 lignes où le total servi vaut moins de 1 % de
  `S` (`Neptune Insurance` 0 contre 240 M$ de ligne de crédit, `THUNDER
  MOUNTAIN GOLD` 167 900 contre 167,9 M$ — un facteur 1 000).
- **K2 tombe** : 37 lignes jugées sur 40 lues (3 sans témoin Yahoo à la date),
  **29 dans ±2 % (78,4 %)** pour 90 % exigés. Les 29 sont au dollar près
  (`ORCL` 122 342 M$, `PANW` 1 774 M$…). Les ratés : `VRDN` +68,6 %, `SMXT`
  +93,6 %, `ADMQ` +100 % (deux composantes qui se recouvrent), `TBLA` +16,5 %,
  `BW` −88,9 % (une composante sur plusieurs), `LIQT` −18,7 %, `NEXM`
  −11,2 %, `GLXY` −2,3 %.
- `TMDX` (hors panel, lu avant) : `S` = 502 391 000 $, égal à Yahoo.

**Décision : D35 `BLOQUÉ`.** R compte deux fois dans un cas sur six là où le
total est publié, et rate un cas sur cinq sur la cible. Rien dans `app/`.

**Constaté après la lecture, sans effet sur la décision** : sur K2, une seule
composante tient **27 fois sur 31 (87,1 %)**, plusieurs **2 fois sur 6** ;
dans K1, 16 des 25 dépassements n'ont pourtant qu'une composante. Même la
règle restreinte n'atteint pas 90 % sur ce panel, et ce chiffre a été lu après
coup : **rouvrir seulement si** une règle écrite d'avance (une composante
seule, ou des composantes jamais égales entre elles, ET la garde d'un
total servi < 1 % de `S`) passe K1 et K2 sur un panel NEUF. Les 6 totaux
servis à moins de 1 % des composantes (facteur 1 000, total à 0) sont un
défaut à part de la chaîne actuelle, non creusé ici.

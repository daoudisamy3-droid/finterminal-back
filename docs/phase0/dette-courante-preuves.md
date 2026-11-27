# Phase 0 — D37 : ce qui prouve la dette courante quand les trois balises manquent

Rejouable (archive SEC hors réseau, Yahoo pour les seuls panels cibles) :

    python -m scripts.measure_dette_courante_preuves --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/dette-courante-preuves.json`.

## Le défaut

Mesuré au MCP le 2026-11-27 à 04:11-04:13 UTC (`ticker_tear_sheet`) : le ROIC
sort `null` / `current_debt_not_reported` sur 5 des 11 sociétés suivies.
`resolve_current_debt` (`app/services/quality_scores.py`) ne connaît que
`DebtCurrent`, `LongTermDebtCurrent` (et son repli avec locations) et
`ShortTermBorrowings` ; aucune des trois publiée → `null`, parce que ne rien
publier n'est pas publier zéro.

**Lu AVANT ce protocole** (`mesures/d37_explore.py`, archive du 2026-11-23),
donc hors panels et relevé à part :

- `KEX` 2025-12-31 : `LongTermDebt` 919 281 000 − `LongTermDebtNoncurrent`
  911 924 000 = **7 357 000**, égal à `NotesPayableToBankCurrent` et à
  l'échéancier à douze mois.
- `ARDX` : `LoansPayableCurrent` publié à **0** ; `LongTermDebt` =
  `LongTermLoansPayable`, aucune part non courante publiée à part.
- `NAVN` : `LinesOfCreditCurrent` **0** et `NotesPayableCurrent` 584 000.
- `MPWR` : **aucune** balise de dette, ni courante ni longue. Aucune des pistes
  ci-dessous ne la couvre ; prouver une absence de dette par la fermeture du
  passif courant (les lignes connues sommées égalent le total) demande une
  recherche de sous-ensemble que les annexes rendent fragile : **non mesuré ici**.
- `AIXA.DE` (IFRS, Yahoo) est hors champ : cette mesure ne lit que l'us-gaap.

Rien dans `app/` à cette étape.

## Les règles candidates, écrites avant la lecture

Chacune ne s'appliquerait que si `resolve_current_debt` rend
`current_debt_not_reported`, et chacune est jugée seule.

- **R1 — une balise courante d'un autre nom, seule.** Exactement une balise de
  la liste A est publiée à la clôture → sa valeur.
- **R1s — plusieurs balises de A, sommées.** Deux ou plus → leur somme.
  Jugée à part parce que D35-0 a vu des composantes se recouvrir une fois sur
  six.
- **R2 — l'identité du long terme.** `LongTermDebt` (total, part courante
  comprise) et `LongTermDebtNoncurrent` publiés tous deux, total ≥ non courant
  → la différence, part courante du long terme. Total < non courant : la règle
  ne se déclenche pas (compté).
- **R3 — l'échéancier.** `LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths`
  publié → sa valeur, zéro compris (un zéro PUBLIÉ est une mesure).

R2 et R3 ne donnent que la part courante du long terme, comme la base
`long_term_debt_current_only` que la chaîne sert déjà ; la jambe cible (K t)
dit si c'est toute la dette courante.

**Liste A (`us-gaap`), figée ici** : `NotesPayableCurrent`,
`LoansPayableCurrent`, `LinesOfCreditCurrent`, `NotesPayableToBankCurrent`,
`ConvertibleNotesPayableCurrent`, `ConvertibleDebtCurrent`,
`ConvertibleSubordinatedDebtCurrent`, `SecuredDebtCurrent`,
`UnsecuredDebtCurrent`, `SubordinatedDebtCurrent`, `SeniorNotesCurrent`,
`OtherLongTermDebtCurrent`, `LongTermNotesPayableCurrent`,
`NotesAndLoansPayableCurrent`, `ShortTermBankLoansAndNotesPayable`,
`ShortTermNonBankLoansAndNotesPayable`, `CommercialPaper`,
`OtherShortTermBorrowings`, `BankOverdrafts`,
`NotesPayableRelatedPartiesClassifiedCurrent`. Les balises jamais vues dans
l'archive sont listées dans les résultats.

Hors A, et pourquoi : les trois balises de la chaîne et son repli ; les
locations (`OperatingLeaseLiabilityCurrent`, `FinanceLeaseLiabilityCurrent`),
que la chaîne ne compte pas ; `DueToRelatedPartiesCurrent`, qui n'est pas
forcément une dette financière.

## Le protocole, fixé AVANT la lecture

**Archive** : `mesures/companyfacts.zip` (bulk SEC du 2026-11-23). Chaque
fichier passe par **le code servi** : `xbrl_facts.extract_fundamentals`, puis
`quality_scores._Series`, exercice de référence = dernier exercice portant
`net_income`, clôture par `financial_metrics.period_end_of` — comme D35-0.

**Population N** : bilan classé, exercice de référence **≥ 2024**, taxonomie
servie `us-gaap`. **Cible T** : `resolve_current_debt` rend
`current_debt_not_reported`.

**Lecture d'une balise** : fait instantané dont `end` est la clôture, dans la
devise servie, déposé par un `10-K` ou `10-K/A` ; le plus récent `filed` gagne.

**Tolérance** : `|règle − vérité| ≤ max(t × |vérité|, 1 000)` — 1 000 couvre
l'arrondi au millier des dépôts ; une vérité à zéro n'admet que ±1 000.

### Critères, écrits avant la lecture

- **K c — la règle redonne la valeur publiée, là où elle l'est** (t = 1 %).
  - R1 et R1s : émetteurs de N qui publient le total `debt_current` **sans**
    `long_term_debt_current` ni `short_term_borrowings` (ils ressemblent à la
    cible, la vérité est connue) ; vérité = `debt_current` servi.
  - R2 et R3 : émetteurs de N dont `long_term_debt_current` est servi sous
    `LongTermDebtCurrent` (périmètre strict, sans locations) ; vérité = ce
    montant.
  - **Au moins 30 lignes jugées** (sinon indécidable), **au moins 95 %** dans
    la tolérance.
- **K t — la règle redonne la dette courante que Yahoo lit, sur la cible
  elle-même** (t = 2 %). Panel par règle, tiré de T par une règle : émetteurs
  où elle se déclenche et dont le CIK a un symbole dans
  `mesures/company_tickers_exchange.json` (le premier listé), rangés par valeur
  décroissante puis CIK, un sur `max(1, len // 40)`, au plus 40, les quatre
  nommés exclus. Témoin : `Current Debt` du bilan annuel Yahoo (`yfinance`,
  `Ticker.balance_sheet`) **à la même clôture** ; un zéro de Yahoo est un
  témoin, une ligne absente ou `NaN` ne l'est pas (écartée, comptée). **Au
  moins 15 lignes jugées** (sinon indécidable), **au moins 90 %** dans la
  tolérance. Yahoo est un témoin, jamais une source.
- **Décision, règle par règle** : K c et K t → retenue pour D37-1. Une règle
  indécidable n'est pas codée. Aucune retenue → D37 `BLOQUÉ`, la cause nommée,
  rien dans `app/`. Deux règles retenues qui se déclenchent ensemble et
  divergent : `null` à D37-1, jamais une somme ni un choix.

Donné sans seuil : `|T|`, combien de T chaque règle couvre (et à zéro), les
balises de A rencontrées dans T, les désaccords entre règles sur T, les quatre
nommés.

Si Yahoo ne répond sur aucun panel : sortie 3, rien d'écrit.

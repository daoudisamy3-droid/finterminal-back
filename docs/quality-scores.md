# Scores de qualité fondamentale — `/ticker/{symbol}/quality`

**Périmètre livré** : DuPont 3 et 5 facteurs, ROIC, Piotroski F-score, Altman
Z (d'origine) et Z″, Beneish M-score, accruals de Sloan (flux et bilan), par
exercice, calculés depuis les séries XBRL annuelles de `/fundamentals/long`.
Un outil MCP, `ticker_quality`. Cinq postes de plus dans `xbrl_facts`
(35 concepts, cache `fundamentals_long` v4 → **v5**).
**Branche** : `feat/quality-scores`. **Base** : `main` (dbb8df9).
**Rapport de mesures** : `docs/phase0/quality-scores.md` (2026-09-17).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. Ce qui ne change pas

- **Aucune série n'est recalculée.** Les scores lisent le payload de
  `EDGARService.get_fundamentals_long` : même gate de couverture (regex US
  avant tout réseau, taxonomie après le fetch), même devise de présentation,
  mêmes règles de déduplication, même null honnête. Un correctif de
  `xbrl_facts` profite aux scores sans y toucher.
- **Aucune conversion de change.** Les ratios sont sans unité ; le seul
  montant croisé avec un prix (la capitalisation du Z d'origine) exige que la
  devise de cotation soit la devise de présentation.
- **Rapports annuels seulement** (`ANNUAL_REPORT_FORMS`), comme la source.
- **`financial_metrics` n'est pas touché** : ni schéma, ni ratios. Le ROE du
  DuPont est, à l'exercice de référence, exactement le `roe` du screener
  (divisé par 100 — les scores servent des fractions).
- **Aucun ratio AAOIFI, aucun verdict halal** : ce chantier ne touche pas au
  statut de conformité, qui reste une saisie manuelle.

## 1. Des scores de littérature, jamais des verdicts

Chaque seuil publié est servi **comme référence**, dans `definitions` :
Altman 1,81 / 2,99, Z″ 1,10 / 2,60, Beneish −1,78. La position du chiffre est
servie dans un vocabulaire descriptif — `below_lower_reference_threshold`,
`between_reference_thresholds`, `above_upper_reference_threshold`,
`above_reference_threshold`, `at_or_below_reference_threshold`. Jamais
« zone de détresse », jamais « manipulateur ». Un M-score au-dessus de −1,78
est **au-dessus du seuil de Beneish**, rien de plus : sur le bulk, 9,3 % des
émetteurs us-gaap calculables le sont (§4 de la Phase 0), ce qui dit assez que
le seuil n'est pas un jugement. Un test verrouille l'absence de ces mots dans
le payload.

## 2. Forme de la réponse

Enveloppe EDGAR habituelle `{source: "edgar", data, symbol, family:
"quality"}`. `data` :

| champ | contenu |
|---|---|
| `taxonomy`, `currency` | ceux de `/fundamentals/long` |
| `balance_sheet` | `classified` / `unclassified` (cf. §3) |
| `issuer` | `sic`, `sic_description` (depuis `submissions`) |
| `market_data` | `status` (`loaded` / `not_requested` / `unavailable`), `reason`, `source: "yfinance"`, `price_series`, `quote_currency`, bornes de l'historique |
| `definitions` | par score : formule, entrées (`concept[t]`, `[t-1]`…), référence bibliographique, seuils, ancre de ce document |
| `input_tags` | par concept, les tags utilisés par plages d'années (`{from, to, tag}`) |
| `years[]` | un exercice par ligne, du plus récent au plus ancien, ancrés sur le résultat net comme `financial_metrics` |
| `coverage` | `years_available`, `years_served`, et par score le nombre d'exercices calculés |

Chaque bloc de score porte `value`, `status`, `reason`, `missing_inputs` et
`definition` (clé de `definitions`). Les entrées **utilisées** sont décrites
une fois dans `definitions` et `input_tags` : les répéter par exercice
triplait le payload. Les entrées **manquantes** sont nommées par exercice
(`gross_profit[2024]`).

Cinq statuts, jamais confondus :

| `status` | sens | `value` |
|---|---|---|
| `computed` | calculé | nombre |
| `partial` | Piotroski seulement : une partie des critères évaluée | somme des critères évalués |
| `missing_inputs` | un poste manque | `null` |
| `undefined` | garde de signe (cf. §4) | `null` |
| `not_applicable` | score sans objet pour cet émetteur | `null` |

Ratios en **fraction** (`0.25` = 25 %). `?years=N` (1-40) borne les exercices
servis ; le payload complet est caché, la coupe se fait à la sortie. Taille
mesurée sur le bulk (Phase 0 §6) : médiane 48,7 Ko, p99 96,4 Ko, maximum
169,1 Ko (MNKD, 34 exercices) — sous le plafond MCP de 200 Ko.

## 3. Bilan non classé : `not_applicable`, jamais un chiffre

Un émetteur **sans aucun** point `assets_current` ni `liabilities_current`
publie un bilan non classé (banques, assureurs, une partie des REIT) :
16 % des us-gaap, 10 % des ifrs-full. Pour lui, tout score qui lit
l'actif courant ou le résultat opérationnel sort en `not_applicable` avec
`reason: "not_applicable_to_unclassified_balance_sheet"` — DuPont 5, ROIC,
Piotroski, Altman Z et Z″, Beneish, Sloan. **Seul le DuPont 3 facteurs est
servi** : c'est la décomposition standard du ROE bancaire. Le critère est
dans la donnée, pas dans un code SIC — c'est la même absence sémantique que
documente `xbrl_facts` pour `current_ratio`.

<a id="dupont-3"></a>
<a id="dupont-5"></a>
## 4. DuPont

```
ROE = NI/Rev × Rev/TA × TA/E                          (3 facteurs)
ROE = NI/EBT × EBT/EBIT × EBIT/Rev × Rev/TA × TA/E    (5 facteurs)
```

- **Soldes de clôture**, pas moyens : c'est la convention de
  `financial_metrics.roe`, et c'est ce qui rend le ROE décomposé identique à
  celui du screener. Le produit des facteurs servis se recompose au `value`
  servi à 1e-12 près, sur chaque exercice des quatre émetteurs de test.
- **Gardes** : fonds propres ≤ 0 (`non_positive_equity`, même règle que le
  screener), chiffre d'affaires ≤ 0, actif ≤ 0. Le 5 facteurs exige en plus
  un résultat avant impôt ET un résultat opérationnel **strictement
  positifs** (`non_positive_pretax_or_operating_income`) : sur une perte, une
  « charge d'intérêts » EBT/EBIT de deux négatifs est positive et fausse. Le
  3 facteurs reste servi, une marge nette négative est un fait.
- `NI` est la part du groupe, `EBT` le résultat consolidé : la « charge
  fiscale » NI/EBT absorbe aussi la part des minoritaires. Assumé, et c'est ce
  qui garde l'identité exacte avec le ROE servi.

<a id="roic"></a>
## 5. ROIC

```
NOPAT            = EBIT × (1 − t)
t                = income_tax / pretax_income, borné à [0 ; 0,5]
capital investi  = fonds propres + dette LT + dette courante − trésorerie
ROIC             = NOPAT / capital investi                (soldes de clôture)
```

- **Taux effectif borné.** Mesuré sur le bulk (§3 de la Phase 0) : médiane
  21,5 %, 7,6 % des taux sous zéro (produits d'impôt), 5,2 % au-dessus de
  50 %. Un taux négatif ferait un NOPAT subventionné, un taux de 200 % un
  NOPAT négatif sur un bénéfice. Le taux brut (`tax_rate_effective`), le taux
  appliqué et `tax_rate_bounded` sont servis : l'écrêtage se voit. Résultat
  avant impôt ≤ 0 → `null` (`tax_rate_undefined_non_positive_pretax_income`) :
  aucun taux n'a de sens, et on ne substitue pas un taux légal (hypothèse non
  arbitrée).
- **Dette courante : un seul concept, jamais une somme** (`current_debt_basis`) :
  1. le total `debt_current` s'il est publié ;
  2. sinon la composante publiée **seule** (`long_term_debt_current_only`,
     `short_term_borrowings_only`) ;
  3. deux composantes sans total → `null`
     (`current_debt_components_without_total`) : là où les trois sont
     publiés, leur somme **dépasse** le total dans 167 couples
     dépôt-exercice sur 741 (22,5 %) ; en IFRS, `ShorttermBorrowings`
     inclut déjà les échéances du long terme une fois sur deux (identité
     LT + ST = total 158 fois, LT + ST + échéances = total 155 fois, sur 472)
     — additionner compterait deux fois ;
  4. rien de publié → `null` (`current_debt_not_reported`). Ne rien publier
     n'est pas publier zéro.

  La composante seule est une **borne basse** assumée, et nommée : quand le
  total existe aussi, elle donne le même capital investi dans 57 % des cas
  (`LongTermDebtCurrent`) et un écart médian nul, mais > 5 % dans 13 % des cas.
  Apple en est l'exemple : son papier commercial vit sous `CommercialPaper`,
  tag écarté de `short_term_borrowings`.
- **Dette LT absente → `null`**, pas zéro : un émetteur sans tag de dette
  n'est pas un émetteur sans dette.
- Capital investi ≤ 0 → `null` (`non_positive_invested_capital`) ; le montant
  reste servi.
- **Pas de WACC, pas d'écart ROIC − WACC** : la prime de risque est une
  hypothèse non arbitrée.

<a id="piotroski"></a>
## 6. Piotroski F-score

Neuf critères de Piotroski (2000), chacun servi avec sa valeur, `passed`,
son statut et ses entrées manquantes :

| critère | valeur | passe si |
|---|---|---|
| `roa_positive` | NI[t] / TA[t-1] | > 0 |
| `cfo_positive` | CFO[t] / TA[t-1] | > 0 |
| `roa_improving` | ROA[t] − ROA[t-1] | > 0 |
| `cfo_exceeds_net_income` | (CFO[t] − NI[t]) / TA[t-1] | > 0 |
| `leverage_not_increasing` | Δ(dette LT / actif moyen) | ≤ 0 |
| `current_ratio_improving` | Δ(CA / CL) | > 0 |
| `no_share_issuance` | actions[t] / actions[t-1] − 1 | ≤ 0 |
| `gross_margin_improving` | Δ(marge brute) | > 0 |
| `asset_turnover_improving` | Δ(Rev[t] / TA[t-1]) | > 0 |

- **Le score est la somme des critères ÉVALUÉS, servie avec
  `criteria_evaluated`, `criteria_total: 9` et `complete`.** 6 sur 7 n'est
  pas 6 sur 9 : un critère non calculable n'est jamais compté zéro. Statut
  `partial` tant que les neuf ne le sont pas.
- **Levier « n'a pas augmenté »** (≤ 0) : une société sans dette les deux
  années ne perd pas le point. Dette LT absente → critère `null`.
- **Actions émises prises pour des actions en circulation** (D160) : un
  nombre de clôture que la page de garde du même rapport contredit est retiré
  (Boeing, 1 012 M pour 785 M). Altman Z et critère d'émission `null`, raison
  `share_count_filed_is_issued_shares`. `docs/phase0/actions-emises.md`.
- **Émission d'actions** : actions en circulation à la **clôture**
  (`shares_outstanding_end`), proxy du « n'a pas émis d'actions » d'origine.
  Les deux nombres viennent en général de **deux rapports différents**
  (l'exercice t-1 est repris en comparatif du rapport t, l'exercice t dans
  celui de t+1) ; un split entre les deux dépôts change la base d'un seul.
  Le nombre de t-1 est donc remis dans la base de t par le plan de splits
  yfinance (`Π splits ∈ ]dépôt t-1 ; dépôt t]`). Sans plan
  (`split_plan_unavailable`) ou pour un déposant 20-F
  (`foreign_private_issuer_share_basis_unknown`), le critère est `null`.
  Vérifié sur AAPL 2013 : 6 294 M d'actions après le 7:1 contre 939 M avant —
  +570 % sans le plan, −4,3 % avec.
- Marge brute : `gross_profit` seul. Un émetteur qui ne la publie pas n'en a
  pas de reconstruite par chiffre d'affaires − coût des ventes (même doctrine
  que les totaux non publiés).

<a id="altman-z"></a>
## 7. Altman Z (1968)

```
Z = 1,2·X1 + 1,4·X2 + 3,3·X3 + 0,6·X4 + 1,0·X5
X1 = (CA − CL) / TA    X2 = bénéfices non distribués / TA    X3 = EBIT / TA
X4 = capitalisation / passif total                             X5 = Rev / TA
```

Servi seulement si les quatre conditions tiennent — sinon `null` avec la
raison, et le Z″ reste servi :

1. **Population d'estimation** : SIC 2000-3999 (industrie manufacturière),
   lu dans `submissions`. Hors de cette plage →
   `not_applicable` / `outside_calibration_population_use_z_double_prime` ;
   SIC illisible → `sic_unavailable`.
2. **Déposant domestique (10-K)** : un 20-F cote en ADR, dont le ratio n'est
   pas dans les companyfacts (`foreign_private_issuer_adr_ratio_unknown`).
3. **Devise de cotation = devise de présentation**
   (`quote_currency_differs_from_presentation_currency`).
4. **Une clôture au plus 7 jours avant la fin d'exercice**
   (`no_close_near_fiscal_year_end`).

**D'où vient le prix, et à quelle date.** yfinance, série `auto_adjust=False`
(`close_split_adjusted_only`) : ajustée des splits, pas des dividendes — une
capitalisation est un prix coté, pas un rendement total (même arbitrage que
`/portfolio/history`). La **dernière clôture à la date de fin d'exercice ou
avant** ; `market_value_of_equity.price_date` la dit (AAPL FY2025, exercice
clos le samedi 27/09 : clôture du vendredi 26/09).

**Les deux nombres dans la même base.** La clôture yfinance est rétro-ajustée
jusqu'à aujourd'hui ; le nombre d'actions XBRL est dans la base de son
**dépôt** (retraité des splits antérieurs). Le prix est remis dans la base du
dépôt : `prix = clôture ajustée × Π(splits postérieurs au dépôt)`, facteur
servi (`split_factor_since_filing`). AAPL 2013 : 6 294 M d'actions déposées
le 2014-10-27 (après le 7:1), clôture ajustée 17,24 $ × 4 (le 4:1 de 2020)
= 68,96 $ → **434 Md$**, la capitalisation de l'époque.

**Actions** : `CommonStockSharesOutstanding` à la clôture, pas la moyenne
pondérée. JNJ, KO, PFE, CVX, LLY ne le taguent pas hors dimension : pas de Z
d'origine chez eux (Phase 0 §5).

**Bénéfices non distribués** : `RetainedEarningsAccumulatedDeficit` /
IFRS `RetainedEarnings`, ajoutés à `xbrl_facts` (§11). Négatifs chez Apple
(−14,3 Md$, rachats massifs) : X2 négatif est un fait, pas une anomalie.
**Passif total** : le tag `Liabilities` seul — EOG, KO, INTC ne le publient
pas et n'ont ni Z ni Z″ ; il n'est jamais reconstruit par actif − fonds
propres.

<a id="altman-z2"></a>
## 8. Altman Z″ (1995)

```
Z″ = 6,56·X1 + 3,26·X2 + 6,72·X3 + 1,05·X4        X4 = fonds propres comptables / passif total
```

Sans capitalisation ni rotation de l'actif : servi à tout émetteur à bilan
classé, y compris IFRS, dans sa devise. Version à quatre variables, **sans**
la constante de +3,25 de la variante « marchés émergents » (seuils 1,10 /
2,60 correspondants). Fonds propres = part du groupe (`stockholders_equity`).

<a id="beneish"></a>
## 9. Beneish M-score (1999, 8 variables)

```
M = −4,84 + 0,920·DSRI + 0,528·GMI + 0,404·AQI + 0,892·SGI
          + 0,115·DEPI − 0,172·SGAI + 4,679·TATA − 0,327·LVGI
```

| variable | définition |
|---|---|
| DSRI | (AR/Rev)[t] ÷ (AR/Rev)[t-1] |
| GMI | marge brute[t-1] ÷ marge brute[t] — deux marges > 0 exigées |
| AQI | (1 − (CA+PPE)/TA)[t] ÷ idem[t-1] |
| SGI | Rev[t] ÷ Rev[t-1] |
| DEPI | (D/(D+PPE))[t-1] ÷ (D/(D+PPE))[t] |
| SGAI | (SG&A/Rev)[t] ÷ (SG&A/Rev)[t-1] |
| LVGI | ((CL+dette LT)/TA)[t] ÷ idem[t-1] |
| TATA | (NI[t] − CFO[t]) ÷ TA[t] |

- **Servi seulement si les huit le sont.** Sinon `null`,
  `missing_variables` et, si toutes les entrées existent,
  `reason: "non_positive_denominator:<variables>"`. Les variables calculables
  restent servies une à une.
- Deux écarts à la formule d'origine, assumés et documentés : **D = D&A**
  (`depreciation_amortization`, qui inclut l'amortissement des incorporels —
  `Depreciation` seul est écarté par `xbrl_facts`), et **TATA sur le résultat
  net part du groupe** au lieu du résultat des activités poursuivies (tag
  présent chez 9,8 % des us-gaap seulement).
- Couverture faible (6,5 % des us-gaap) : SG&A, marge brute et dette LT sont
  les trois goulets. `null` avec la liste plutôt qu'une variable voisine.
- Vocabulaire : `above_reference_threshold` / `at_or_below_reference_threshold`
  par rapport à −1,78. **Jamais « manipulateur ».**

<a id="sloan-cash-flow"></a>
<a id="sloan-balance-sheet"></a>
## 10. Accruals de Sloan (1996)

```
flux  : (NI − CFO) / actif moyen
bilan : [(ΔCA − ΔCash) − (ΔCL − ΔSTD − ΔTP) − Dep] / actif moyen
```

- Actif moyen = (TA[t] + TA[t-1]) / 2.
- **STD** : la dette courante du §5, même règle, et **la même base les deux
  années** — une variation entre `debt_current` et une composante mesurerait
  le changement de tag (`current_debt_basis_changed`).
- **TP** : `income_taxes_payable` (ajouté, §11). Absent → `null`. Sa
  couverture (21 % des us-gaap classés) fait de la version bilan la moins
  couverte du lot ; la version flux est servie à 82,5 %.

<a id="interest-coverage"></a>
<a id="net-debt-to-ebitda"></a>
<a id="gross-debt-to-ebitda"></a>
## 10 bis. Solidité : couverture des intérêts, dette / EBITDA (R3-1)

```
EBITDA                  = EBIT + D&A          (la forme de l'EV/EBITDA servi)
couverture des intérêts = EBIT / interest_expense
dette brute / EBITDA    = (dette LT + dette courante) / EBITDA
dette nette / EBITDA    = (dette LT + dette courante − trésorerie) / EBITDA
```

Servis dans `years[].solvency`, à côté de `ebitda`, `gross_debt`, `net_debt`,
`current_debt_basis` et `current_debt_reason`. Définitions et règle fixées
**avant** la lecture : `docs/phase0/ratios-solidite.md` ; le panel de dix titres
y est rejoué titre par titre par `tests/test_quality_solvency.py`.

- **Dette courante** : la règle du §5 (`resolve_current_debt`). Non publiée ou
  deux composantes sans total : comptée **0 et nommée** dans
  `current_debt_reason` — la règle de l'EV/EBITDA. Mesuré : absente chez 2 des
  6 titres à dette nette calculée (critère C2, sous la moitié).
- **Dette LT absente → `null`**, jamais 0 : MPWR ne publie ni dette ni charge
  d'intérêts, ses trois cases restent `missing_inputs`. TMDX publie des
  intérêts mais sa chaîne `long_term_debt` s'arrête en 2022 : trou nommé, non
  comblé ici.
- **Gardes** : EBITDA ≤ 0 → `non_positive_ebitda` ; charge d'intérêts ≤ 0 →
  `non_positive_interest_expense`. Une **couverture négative** (perte
  opérationnelle : TTAN −23,4, ARDX −2,04) et une **dette nette négative**
  (trésorerie nette : AIXA.DE −0,85) sont des mesures, servies sans verdict.
- **Bilan non classé** : `not_applicable`, comme le ROIC — chez une banque la
  charge d'intérêts est le coût de production, pas un levier.
- RIO n'a pas de couverture : sa seule ligne est `FinanceCosts`, écartée par
  `xbrl_facts` (plus large que la charge d'intérêts).
- Poids : ≤ 396 octets par exercice en Phase 0, mesuré ici sur le payload
  complet (cf. PR R3-1). Cache `/quality` v2 → **v3**, chemin yfinance v1 → **v2**.

## 11. Cinq postes de plus dans `xbrl_facts` — cache v5

Mesurés sur le bulk (Phase 0 §1), un tag par chaîne, aucun repli :

| concept | us-gaap | ifrs-full | couverture à l'exercice de référence (bilans classés, us / ifrs) | écarté |
|---|---|---|---|---|
| `retained_earnings` | `RetainedEarningsAccumulatedDeficit` | `RetainedEarnings` | 98,2 % / 82,1 % | — |
| `ppe_net` | `PropertyPlantAndEquipmentNet` | `PropertyPlantAndEquipment` | 77,7 % / 81,3 % | variante incluant les droits d'utilisation (plus large) |
| `sga` | `SellingGeneralAndAdministrativeExpense` | idem | 37,2 % / 31,0 % | `GeneralAndAdministrativeExpense` (composante) |
| `income_taxes_payable` | `AccruedIncomeTaxesCurrent` | `CurrentTaxLiabilitiesCurrent` | 21,0 % / 46,5 % | `TaxesPayableCurrent`, `CurrentTaxLiabilities` (toutes taxes) |
| `shares_outstanding_end` | `CommonStockSharesOutstanding` | `NumberOfSharesOutstanding` | 74,0 % / 30,1 % | — |

`_FUNDAMENTALS_LONG_CACHE_VERSION` passe **v4 → v5** : la forme change
(`coverage.concepts_requested` 30 → 35) et `/quality` lit ce payload — sans
bump, tout ticker chaud servirait 7 jours Altman et Beneish à null.
**Non-régression mesurée sur les 7 007 émetteurs du bulk : 0 point des 30
concepts existants ne bouge, ni taxonomie ni devise.**

Les fixtures `tests/fixtures/xbrl/` ont été ré-extraites de la même archive :
seuls les compteurs de couverture bougent (RIO 26 → 29 concepts servis,
`currency_mismatched` SAP 23 → 25, Toyota 113 → 129).

## 12. Cache et coût

- Clé `quality:{SYMBOL}:{QUALITY_CACHE_VERSION}` (`app/services/quality.py`,
  `v1`), TTL `quality` = **24 h**, pas les 7 jours de `fundamentals` : les
  deux caches se superposent, et 7 jours sur un payload bâti depuis un autre
  payload de 7 jours ferait vivre un 10-K périmé jusqu'à 14 jours. Le
  recalcul coûte une lecture de cache et un parcours pur.
- Trois lectures, toutes déjà cachées ailleurs : `fundamentals_long` (7 j),
  `submissions` (24 h, partagé avec `/filings`), et chez yfinance `info`,
  l'historique `max` non ajusté des dividendes (namespace `_raw`, partagé
  avec `/portfolio/history`), qui porte aussi les splits (D136).
- Sans prix (panne, historique amputé par une division), la réponse ne vit que
  **dix minutes** : `docs/phase0/prix-manquant-cache.md`.
- **Aucun appel de prix** pour un bilan non classé ni pour un émetteur sans
  nombre d'actions domestique (`market_data.status: "not_requested"`).
- Une panne yfinance ou `submissions` ne fait tomber que le Z d'origine et le
  critère d'émission d'actions — jamais la réponse.
- Mesuré bout en bout à froid (réseau SEC réel, cache no-op) : AAPL 2,1 s,
  CAT 2,9 s, RIO 0,9 s, JPM 7,3 s (7,5 Mo de companyfacts).

## 13. Outil MCP `ticker_quality`

Description écrite à la main : scores de littérature et non verdicts, lire
`status` avant `value`, `criteria_evaluated`, devise de présentation, d'où
vient le prix, US-only (404 `out_of_coverage`). `years` est son paramètre de
bornage, et le refus de plafond le nomme (`narrow_with="years=5"`). Compteurs
d'outils : 49 → **50** (ticker 27 → 28) dans les quatre fichiers de test.

## 14. Tests

`tests/test_quality_scores.py`, hors réseau :

- fixtures companyfacts réelles réduites (`tests/fixtures/quality/` AAPL, CAT,
  JPM ; `tests/fixtures/xbrl/RIO.json`) et clôtures/splits yfinance réels
  autour des fins d'exercice (`market.json`, figé par
  `python -m scripts.extract_quality_fixtures`) ;
- valeurs de référence **recalculées à la main** depuis les montants des
  10-K / 20-F écrits en clair dans le test : AAPL (les huit familles), CAT
  (Z d'origine, Piotroski à 8 critères), RIO (IFRS, Z″, ROIC, Z hors
  population), JPM (`not_applicable` partout sauf DuPont 3) ;
- recomposition exacte du DuPont sur tous les exercices, égalité avec le ROE
  du screener, splits (AAPL 2012/2013), gardes de signe, dette courante jamais
  additionnée, absence de mots de verdict, taille sous le plafond MCP,
  non-régression v5, service (cache versionné, dégradation), route (gate
  avant réseau, gate après fetch, `years`).

## 15. Limites connues

- Couverture du ROIC (13,6 % us-gaap) bornée par la dette : aucun tag de
  dette courante chez 57 % des émetteurs à bilan classé, aucun tag de dette
  LT chez la moitié. Absence de tag ≠ dette nulle ; rien à inventer ici.
- Beneish et Sloan-bilan à ~7 % : SG&A, marge brute, impôt à payer.
- Z d'origine absent chez les émetteurs sans `CommonStockSharesOutstanding`
  non dimensionnel (JNJ, KO, PFE, CVX, LLY). Piste : le nombre d'actions de
  la page de garde (`dei`), daté du dépôt et non de la clôture — non retenu.
- Valeurs extrêmes réelles chez les micro-capitalisations (Z″ à −5 000 000,
  accruals à −68 636 sur un actif de quelques milliers de dollars) : servies
  telles quelles, aucune heuristique d'absurdité (doctrine du screener).

<a id="zmijewski"></a>
<a id="springate"></a>
<a id="grover"></a>

## Trois modèles de détresse de plus — et cinq qui n'y sont pas (R107)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision.

Mesures : `docs/phase0/r107-modeles-detresse.md`. Les formules et les
coefficients sont **recopiés depuis les publications**, jamais le code de
`FinanceToolkit` — mesuré 15/20 et écarté comme dépendance, son épingle
`yfinance>=1.6` étant incompatible avec notre `yfinance<0.3`.

| modèle | formule | seuils de référence |
|---|---|---|
| **Zmijewski** (1984) | −4,336 − 4,513·(NI/actif) + 5,679·(passif/actif) ± 0,004·(actif courant/passif courant) | 0 |
| **Springate** (1978) | 1,03·(FdR/actif) + 3,07·(EBIT/actif) + 0,66·(avant impôt/passif courant) + 0,40·(CA/actif) | 0,862 |
| **Grover** (2001) | 1,650·(FdR/actif) + 3,404·(EBIT/actif) − 0,016·(NI/actif) **+ 0,057** | −0,02 et 0,01 |

### Le signe de Zmijewski est disputé, et il est servi comme tel

Le terme de liquidité porte un coefficient de **0,004**, déclaré non significatif
dans la publication d'origine, et **les reprises secondaires se contredisent sur
son signe** : plusieurs écrivent `− 0,004`, d'autres `+ 0,004`.

Le dépôt n'arbitre pas un désaccord de sources par préférence. **Les deux signes
sont calculés** : `value` porte la variante positive, `value_negative_sign`
l'autre, et quand les deux placent le score **de part et d'autre du seuil**, la
`position` sort à **`null`** avec `liquidity_sign_disputed`. Le score reste
servi — c'est bien un chiffre, et le lecteur doit pouvoir voir de combien le
désaccord le déplace.

### La constante de Grover n'est pas un détail

**+0,057 fait partie de la formule.** L'omettre déplacerait chaque score de
0,057, soit **1,9 fois la largeur de la zone grise** (−0,02 à 0,01) : un score
au milieu de cette zone en sortirait.

### Cinq des huit modèles du lot ne sont PAS servis, et chacun pour une raison

| modèle | ce qui manque |
|---|---|
| **CHS** (2008) | capitalisation, volatilité, rendement en excès d'un indice |
| **Shumway** (2001) | taille relative au marché, rendement en excès, écart-type des résidus |
| **Taffler** (1983) | un « no-credit interval » qui divise par des charges d'exploitation **journalières** |
| **Ohlson** (1980) | l'actif déflaté par un **indice de prix du PNB** |
| **Fulmer** (1984) | **ses neuf coefficients, qu'aucune source consultée ne publie** |

**Aucun n'est approché par un substitut.** Remplacer un rendement en excès par
autre chose donnerait un nombre qui porte le nom d'un modèle publié sans en être
un — pire que son absence. Et pour Fulmer, les neuf **termes comptables sont
disponibles** : c'est la publication qui manque, pas la donnée. Le lot rouvrira
le jour où elle sera lue, pas avant.

Les deux modèles de marché ne sont pas non plus déplaçables ici par commodité :
un modèle de marché posé dans un module de scores comptables hériterait d'une
couverture et d'une date qui ne sont pas les siennes.

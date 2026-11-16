# Phase 0 — R3 : dette / EBITDA et couverture des intérêts depuis le XBRL

Ligne **R3** de `docs/chantiers.md` (feuille « ROIC, dette/EBITDA, couverture
des intérêts calculés depuis le XBRL », P1, Fiche ticker › Valorisation).

**Ce protocole est commité et poussé AVANT toute lecture des séries.** Les
sections 1 à 4 ne bougent plus après ce commit ; la section 5 reçoit les
résultats.

## 0. D'où part la ligne

Constaté le 2026-11-16 sur le payload de `ticker_ratios` (EOG) : la carte
« Solidité » de l'onglet Valorisation lit `netDebtToEBITDA` et
`interestCoverage`, et la carte « Rentabilité » lit
`returnOnCapitalEmployed`/`returnOnCapital`/`roic` — trois noms de l'ancienne
forme FMP. La source servie est `yfinance`, dont l'`info` ne porte **aucun**
des trois : les trois cases sont `—` sur toute cotation.

- **ROIC** : déjà calculé depuis le XBRL et servi par `/quality` (back #103),
  affiché dans l'onglet Qualité. Rien à calculer ; seul le front le cherche
  au mauvais endroit (étape front, hors de cette Phase 0).
- **Dette / EBITDA** et **couverture des intérêts** : calculés nulle part.
  Tous les postes existent pourtant dans `xbrl_facts.CONCEPTS`
  (`operating_income`, `depreciation_amortization`, `interest_expense`,
  `long_term_debt`, les trois concepts de dette courante,
  `cash_and_equivalents`), et l'EBITDA est déjà formé par
  `relative_valuation._multiples_for` pour l'EV/EBITDA.

## 1. Panel

Les titres du portefeuille et de la watchlist au 2026-11-16, une cotation par
société : `RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN`, `RS`, `MPWR`, `KEX`,
`ARDX`, `6525.T` (10). `AIXA` est la même société qu'`AIXA.DE` (même ISIN) :
une seule entrée.

Lus par l'outil MCP `ticker_fundamentals_long` (séries annuelles, sans
`period`), figés dans `docs/phase0/ratios-solidite-brut.json` par
`python -m scripts.measure_ratios_solidite --freeze <réponses>` — seuls les
postes du §2 et leurs trois derniers exercices sont gardés.

## 2. Définitions, fixées avant la lecture

Exercice de référence : le **dernier exercice où `operating_income` est
servi** ; à défaut, le dernier exercice de n'importe quel poste du §2.

- **EBITDA** = `operating_income` + `depreciation_amortization` (la forme de
  l'EV/EBITDA déjà servi, pour qu'un même titre n'ait pas deux EBITDA).
- **Dette financière** = `long_term_debt` + dette courante résolue par
  `quality_scores.resolve_current_debt` (le total s'il est publié, sinon la
  composante SEULE, jamais une somme). Dette courante non publiée : comptée
  0 **et nommée** dans la base — la règle de l'EV/EBITDA servi.
- **Dette nette** = dette financière − `cash_and_equivalents`.
- **Dette nette / EBITDA** et **dette brute / EBITDA** : les deux sont
  mesurés ; le front affiche aujourd'hui une case « Dette / EBITDA » branchée
  sur un nom de dette NETTE.
- **Couverture des intérêts** = `operating_income` / `interest_expense`.

Statuts, vocabulaire de `quality_scores` :

- `missing_inputs` : un poste manque, il est nommé. **`long_term_debt`
  absent n'est pas une dette nulle** : `null`, jamais 0.
- `undefined` : EBITDA ≤ 0 (`non_positive_ebitda`), charge d'intérêts ≤ 0
  (`non_positive_interest_expense`).
- `computed` sinon. Une dette nette NÉGATIVE (trésorerie nette) et une
  couverture NÉGATIVE (perte opérationnelle) sont des mesures, servies.

## 3. Ce qui est mesuré

1. Par titre : la source (`sec` ou `yfinance`), l'exercice de référence, la
   présence de chacun des postes à cet exercice, et le `tag_used`.
2. Par ratio : le statut sur chaque titre et la valeur.
3. La base de la dette courante (`debt_current`, composante seule, non
   publiée, composantes sans total).
4. Le poids ajouté au payload de `/quality` pour un exercice, au format
   servi (JSON compact).

## 4. Règle de décision, écrite d'avance

- **C1** — un ratio passe au code s'il est `computed` ou `undefined` (raison
  nommée) sur **au moins 6 titres sur 10**. En dessous, il passe `BLOQUÉ`
  avec les postes manquants nommés, et on ne cherche pas un poste voisin.
- **C2** — si la dette courante est « non publiée » sur plus de la moitié
  des titres où la dette nette est calculée, la dette BRUTE n'est pas
  servie seule : elle l'est à côté de sa base.
- **C3** — si un titre a `long_term_debt` absent ALORS que la société
  publie une charge d'intérêts, c'est un trou de chaîne et non une absence
  de dette : il est nommé, et la ligne n'est pas comblée par un autre tag
  dans ce lot.
- Le calcul servi vivra dans `/quality`, par exercice, à côté du ROIC : même
  lecture des séries, mêmes statuts, aucun appel neuf.

## 5. Résultats

Lu le 2026-11-16 par `ticker_fundamentals_long`, après le commit du
protocole (`29d44e2`). Rejouer : `python -m scripts.measure_ratios_solidite`
(relit `ratios-solidite-brut.json`, écrit `ratios-solidite.json`).

**Deux écarts au §1, écrits ici.** (1) Le gel ne garde que l'**exercice de
référence**, pas trois : les règles C1 à C3 ne lisent que lui. (2) Cinq des
dix réponses (RIO, AIXA.DE, TMDX, TTAN, 6525.T) sont passées sous le plafond
du client MCP et sont arrivées en ligne, sans fichier : leurs points sont
**recopiés à la main** dans `ratios-solidite-transcrit.json`, valeur et tag
tels que servis ; `origin` le dit titre par titre. Les cinq autres sont
figées par `--freeze` depuis les fichiers de réponse.

### 5.1 Par titre, exercice de référence

| Titre | Ex. | Couverture des intérêts | Dette nette / EBITDA | Dette brute / EBITDA | Base de la dette courante |
|---|---|---|---|---|---|
| RIO | 2025 | `missing_inputs` (intérêts) | 0,607 | 1,019 | emprunts courts seuls |
| AIXA.DE | 2025 | 133,5 | −0,853 | 0,023 | non publiée |
| EOG | 2025 | 27,2 | 0,419 | 0,732 | échéances du LT seules |
| TMDX | 2025 | 7,88 | `missing_inputs` (dette LT) | idem | échéances du LT seules |
| TTAN | FY2026 | −23,4 | `undefined` (EBITDA ≤ 0) | idem | emprunts courts seuls |
| RS | 2025 | 18,2 | 0,933 | 1,101 | échéances du LT seules |
| MPWR | 2025 | `missing_inputs` (intérêts) | `missing_inputs` (dette LT) | idem | non publiée |
| KEX | 2025 | 10,7 | 1,096 | 1,199 | non publiée |
| ARDX | 2025 | −2,04 | `undefined` (EBITDA ≤ 0) | idem | non publiée |
| 6525.T | FY2026 | 28,9 | −0,173 | 0,834 | total publié |

### 5.2 Décision

- **C1 passe pour les trois ratios : 8 titres sur 10** servables chacun
  (seuil 6). Le lot passe au code.
- **C2 : la dette brute est servie seule, avec sa base.** La dette courante
  n'est « non publiée » que chez 2 des 6 titres à dette nette calculée
  (AIXA.DE, KEX) — sous la moitié. La base reste servie à côté de chaque
  ratio de dette.
- **C3 : un trou de chaîne, TMDX.** Charge d'intérêts publiée (13,8 M$),
  échéance courante du LT publiée (10 M$), mais `long_term_debt` s'arrête à
  2022 : la dette existe, sous un tag que la chaîne ne porte pas (lequel :
  non lu ici). Nommé, pas comblé dans ce lot ; c'est une ligne de chaîne
  `xbrl_facts` à mesurer à part.
- **Poids** : 396 octets par exercice au plus, au format servi (JSON
  compact). Sur ~20 exercices US, ~8 Ko de plus dans `/quality` — sous le
  plafond MCP même au pire cas documenté de l'outil (169 Ko).

### 5.3 Ce que la mesure a trouvé et qu'on ne corrige pas ici

- **Une société sans dette sort à `null`, pas à 0 — MPWR.** Ni dette ni charge
  d'intérêts publiées : la règle « absent n'est pas zéro » l'emporte, et c'est
  voulu. Le prix est nommé : la case reste `—` chez un émetteur réellement
  désendetté, avec `missing_inputs` qui dit pourquoi.
- **RIO n'a pas de couverture des intérêts** : sa seule ligne est
  `FinanceCosts`, écartée par `xbrl_facts` parce que plus large (SAP 2025 :
  1 377 M€ contre 492 M€). Choix existant, inchangé.
- **Une couverture négative est une mesure** : TTAN −23,4 et ARDX −2,04 sont
  des pertes opérationnelles rapportées à la charge d'intérêts, servies telles
  quelles, sans verdict.
- **La dette brute d'AIXA.DE inclut les loyers** (`Long Term Debt And
  Capital Lease Obligation`, le seul libellé Yahoo retenu) : le tag est servi,
  `tag_used` le dit.

### 5.4 La suite, découpée

- **R3-1** (back) : un bloc `solvency` par exercice dans `/quality`
  (`quality_scores`), les trois ratios ci-dessus avec ces statuts et la base
  de la dette courante, tests sur les nombres de ce tableau.
- **R3-2** (front) : la carte « Solidité » de l'onglet Valorisation lit ce
  bloc au lieu des noms FMP absents, et la case ROIC lit le ROIC déjà servi
  par `/quality`.

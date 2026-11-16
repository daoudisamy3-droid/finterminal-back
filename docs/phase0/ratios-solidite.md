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

*(rempli après la lecture)*

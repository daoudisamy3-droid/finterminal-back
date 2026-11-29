# Phase 0 de D76 — une valeur d'état qui n'est pas un fait sans dimension

Dette D76 (`docs/chantiers.md`) : le jeu « tels que présentés » (R34-1a) sert
pour CRWD, bilan au 2023-01-31, des primes d'émission à **29 300 000 $** (premier
publié 2 612 705 000) et un déficit à **−29 300 000 $**.

Protocole écrit et poussé **avant** la lecture du panel (2026-11-29, pilote
local, réveil de 04:18 UTC).

## 0. La cause, lue sur un dépôt avant le protocole

Sonde du 2026-11-29 vers 04:25 UTC, dépôt `0001535527-26-000010` (10-K de CRWD
clos le 2026-01-31), edgartools 5.49.0 :

- `XBRL.get_statement("BalanceSheet")` rend la ligne **non ventilée**
  `us-gaap_AdditionalPaidInCapital` avec trois valeurs : 2026-01-31
  5 694 549 000, 2025-01-31 4 409 503 000, **2023-01-31 29 300 000** ;
- dans `xbrl.facts`, le fait au 2023-01-31 est **ventilé**
  (`is_dimensioned: True`, contexte `c-319`, la ligne « Adjustments » du
  retraitement) ; **aucun fait sans dimension** n'existe pour ce concept à cette
  date. Les deux autres valeurs sont des faits sans dimension (`c-4`, `c-5`) ;
- même chose pour `us-gaap_RetainedEarningsAccumulatedDeficit` (−29 300 000).

edgartools remplit donc une ligne non ventilée avec un fait ventilé quand la
ligne n'a pas de fait propre à cette date. L'assemblage (R34-1a) prend la
valeur du dépôt le plus récent qui porte la date : ce dépôt-là gagne sur le
10-K de 2023, qui porte le vrai solde.

La question : **sur le panel, combien de valeurs des lignes non ventilées ne
sont pas un fait sans dimension du dépôt, lesquelles atteignent le tableau
servi, et une règle « une valeur n'est gardée que si un fait sans dimension du
même concept, à la même période, porte la même valeur » enlève-t-elle
seulement des valeurs fausses ?**

## 1. Panel et dépôts lus

Le panel de R34-0 (`etats-presentes.md` §1), qui couvre les titres suivis
déposant à la SEC : `EOG`, `TMDX`, `TTAM`, `RS`, `MPWR`, `KEX`, `ARDX`, `CRWD`,
`RIO`, `NVO`, `VOXR`, `AAPL`, `XOM`. Par titre, les dépôts que lit le job
(`scripts.refresh_presented_statements._annual_filings`), les trois états.
Chemin de lecture : celui du job (`XBRL.from_filing`, `get_statement`, `_rows`)
et l'assemblage de production (`app.services.presented_statements.assemble`).

## 2. Ce qui est figé (`docs/phase0/etats-presentes-faits-brut.json`)

Par dépôt et par état, pour chaque ligne **non ventilée** : concept, et pour
chaque période la valeur rendue par `get_statement` et la liste des valeurs
des faits **sans dimension** du même concept à la même période (`period_key`
de `xbrl.facts`). Plus, par dépôt : numéro d'accès, date, fin d'exercice.
Rien n'est filtré au gel ; les critères se rejouent sans réseau.

## 3. Classement d'une valeur

- `plain` : un fait sans dimension du même concept et de la même période porte
  la même valeur (écart relatif ≤ 1e-9) ;
- `plain_differs` : des faits sans dimension existent, aucun ne porte cette
  valeur ;
- `no_plain_fact` : aucun fait sans dimension du concept à cette période.

## 4. Critères, fixés avant la lecture

- **F1 (la sonde se reproduit)** : la valeur CRWD AdditionalPaidInCapital au
  2023-01-31 du dépôt `0001535527-26-000010` sort `no_plain_fact`.
- **F2 (la règle ne retire rien de juste dans les colonnes servies)** : sur les
  13 titres, **aucune** valeur de la colonne principale d'un dépôt (l'exercice
  qu'il clôt, celle que l'assemblage sert) n'est `no_plain_fact` ni
  `plain_differs`. Si F2 tombe, la règle ne s'applique pas telle quelle et les
  cas sont listés.
- **F3 (ce que la règle change au tableau servi)** : assemblage de production
  rejoué avec et sans la règle ; compter par titre les valeurs servies qui
  changent, les `restated` qui disparaissent ou apparaissent, les cellules qui
  passent à `null`. CRWD 2023-01-31 doit revenir à 2 612 705 000.
- **F4 (VOXR)** : les charges de VOXR servies négatives en 2023 et 2022 alors
  que 2025 et 2024 sont positives : dire si la règle les explique (valeurs
  `no_plain_fact` / `plain_differs`) ou si c'est une autre cause (signe publié
  par le dépôt), sans corriger ici.

Décision écrite ensuite : F1 et F2 passent → la règle va dans `sec_read`
(`_rows`), test d'abord, et le jeu de production se relit par
`--force`. F2 tombe → la règle est restreinte à ce que la mesure justifie, ou
la ligne repart en arbitrage.

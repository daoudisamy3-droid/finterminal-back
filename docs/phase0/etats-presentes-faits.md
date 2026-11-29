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

Décision écrite ensuite (voir §5 et §6) : F1 et F2 passent → la règle va dans `sec_read`
(`_rows`), test d'abord, et le jeu de production se relit par
`--force`. F2 tombe → la règle est restreinte à ce que la mesure justifie, ou
la ligne repart en arbitrage.

## 5. Lecture du panel (2026-11-29, 04:27 UTC, pilote local)

`python -m scripts.measure_etats_presentes_faits --fetch`, code 0, 13 titres,
62 dépôts lus (TTAM 2, VOXR 4). Gel : `etats-presentes-faits-brut.json`.

- **F1 passe** : la valeur de CRWD sort `no_plain_fact`.
- **F2 TOMBE : 19 valeurs de colonne principale** n'ont pas de fait sans
  dimension, sur EOG (9 : chiffre d'affaires de contrats et hors contrats, les
  cinq exercices), RIO (5 : capital émis), XOM (3 : autres passifs non
  courants), CRWD (2 : actions autorisées, valeur nominale). Lu sur EOG
  (`0000821189-26-000054`) : aucun fait sans dimension pour
  `RevenueFromContractWithCustomerIncludingAssessedTax` en 2025, quatre faits
  ventilés par produit (`srt:ProductOrServiceAxis`) que l'état présente en
  lignes, et **22 582 M$ = 12 501 + 2 376 + 2 791 + 4 914** : la valeur est la
  somme des lignes présentées, pas un montant faux. `plain_differs` : **0 sur
  tout le panel** (une valeur sans fait propre n'en contredit jamais un).
- **F3** : la règle stricte rétablit CRWD (2 612 705 000 et −1 148 163 000)
  mais met 22 cellules servies à `null` (EOG 10, RIO 5, XOM 3, CRWD 2, NVO 2) et
  efface le retraitement du chiffre d'affaires 2021 d'EOG (19 669 contre
  18 642), celui que R34-1b vérifie.
- **F4** : VOXR n'a **aucune** cellule servie changée, ni par la règle stricte
  ni par la règle amendée : ses charges négatives en 2023 et 2022 sont des faits
  sans dimension publiés ainsi par ses 40-F anciens (une autre cause, hors de
  cette dette).

La règle stricte ne s'applique donc pas telle quelle.

## 6. Amendement, écrit après la lecture du §5 et avant le panel neuf

Constat du §5 : les valeurs fausses sont toutes **hors des colonnes de
l'état** du dépôt qui les porte — CRWD 2023-01-31 est portée par 10 lignes du
bilan du 10-K de 2026 contre 48 pour une vraie colonne (des soldes d'ouverture
du tableau des capitaux propres et du tableau de retraitement, que
`get_statement` mêle au bilan). Les valeurs sans fait propre des colonnes
principales sont des sommes de lignes présentées (EOG).

**Règle amendée** : une période est une **colonne de l'état** si elle est
portée par au moins la moitié du nombre de lignes non ventilées de la période
la plus portée. Hors des colonnes, une valeur n'est gardée que si un fait sans
dimension du dépôt la porte ; dans une colonne, rien ne change.

Rejouée sur le gel du §5 (donc **après** lecture, à ne pas compter comme
preuve) : 0 colonne principale touchée, 0 cellule d'EOG changée (retraitement
2021 gardé), CRWD rétabli, 19 cellules servies changées (CRWD 2, RIO 4, NVO 6,
XOM 7), 2 à `null` (NVO, deux lignes que le dépôt de l'exercice ne présentait
pas encore). Bilan XOM 2023 : actif 262 978 M$ contre passif 376 317 M$ avant,
**équilibré après** (376 317).

**Panel neuf** pour la juger, aucun titre du §1 : `MSFT`, `JNJ`, `PG`, `NEE`,
`VZ`, `NUE`, `PLD` (10-K, panel de R35-0b), `SHEL` (20-F, IFRS). Même lecture
(`--fetch --panel neuf`, gel `etats-presentes-faits-neuf-brut.json`).

- **G1** : chaque cellule servie que la règle amendée change finit sur une
  valeur portée par un fait sans dimension de son dépôt d'origine, ou sur
  `null`. Une seule exception fait tomber G1.
- **G2** : aucune colonne de bilan servie (actif contre passif et capitaux
  propres) ne se rompt par la règle ; on compte celles qu'elle répare.
- **G3** (compté, sans seuil) : les cellules servies sans fait propre que la
  règle laisse dans les colonnes, pour dire ce qui reste de sommes
  d'edgartools.

G1 et G2 passent → la règle amendée va dans `sec_read`, test d'abord.

## 7. Lecture du panel neuf (2026-11-29, 04:34 UTC) et décision

`python -m scripts.measure_etats_presentes_faits --fetch --panel neuf`, code 0,
8 titres, 40 dépôts. Gel : `etats-presentes-faits-neuf-brut.json`. Les deux gels
ne portent que les lignes non ventilées (§2) ; l'analyse rejouée après cette
coupe est identique octet pour octet.

- **G1 passe : 0 cellule** changée ne finit sur une valeur sans fait propre.
- **G2 passe : aucun bilan rompu** par la règle. NUE 2022-12-31 était rompu
  avant et le reste (pas une cellule que la règle touche : hors de cette dette).
- **G3** (sommes d'edgartools laissées dans les colonnes, servies) : PG 9,
  NEE 16, VZ 5, PLD 23 ; MSFT, JNJ, NUE, SHEL 0.
- La règle **stricte** aurait mis 53 cellules servies à `null` sur ce panel
  (PG 9, NEE 16, VZ 5, PLD 22, SHEL 1) ; l'amendée **1** (SHEL, immobilisations
  2021, que seul un dépôt plus récent portait hors colonne).
- Les 17 cellules changées, relues : toutes vont vers le chiffre publié.
  MSFT capitaux propres au 2023-06-30 199 880 → **206 223** M$ ; JNJ frais
  commerciaux 2021 800 → **20 118** M$ ; NUE immobilisations 2022 0 → **9 617**
  M$ ; SHEL immobilisations 2023 116 000 → **194 835** M$, autres réserves
  2023 42 290 → **21 145** M$ (le double exact : deux membres additionnés).

Sur les deux panels réunis (21 titres), la règle amendée change **36 cellules
servies sur 10 titres**, toutes vers un fait publié, n'en met que **3** à `null`, ne
touche aucune colonne principale et répare un bilan (XOM 2023).

**Décision : la règle amendée va dans le job** (`scripts/refresh_presented_statements.py`,
`_rows` et `_columns`, faits lus par `_plain_facts`), test d'abord. Le jeu de
production, écrit le 2026-11-29 à 04:01 UTC sans la règle, est relu une fois au
passage suivant sans geste manuel (`READ_RULE_SINCE`).

**Vérifié de bout en bout** (2026-11-29, 04:35 UTC, `mesures/verif_d76.py`, non
versionné) : vrai job, vraie SEC, base SQLite en mémoire, vraie route. CRWD
2023-01-31 : primes d'émission **2 612 705 000**, déficit **−1 148 163 000**
(dépôt `0001535527-24-000007`) ; EOG chiffre d'affaires 2021 **19 669 M$**,
retraitement 18 642 gardé ; EOG 2025 22 582 M$ ; XOM 2023 actif et passif
**376 317 M$** tous deux.

Hors de cette dette, nommé : les charges de VOXR servies négatives en 2023 et
2022 (faits publiés ainsi, F4) et le bilan NUE 2022 rompu.

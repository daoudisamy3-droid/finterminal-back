# Phase 0 — lot 3, filtre sectoriel charia : les entrées des deux méthodologies sont-elles servies ?

Lot 3 de `docs/chantiers.md`, rouvert le 2026-12-27 quand Daoudi a déposé les deux
méthodologies en vigueur :
`docs/sources/msci-islamic-index-series-methodology-2025-12.md` (MSCI) et
`docs/sources/sp-shariah-indices-methodology-2026-12.md` (S&P). La Phase 0 de
2026-10-25 (`docs/phase0/equipe-fonds.md` §5) a mesuré le côté ACTIVITÉ
(trois vocabulaires d'industrie, deux points d'application). Celle-ci mesure le
côté RATIOS, que personne n'avait encore regardé : avant d'écrire une ligne dans
`app/`, savoir si les nombres que les deux textes divisent existent chez nous.

Rejouable : `python -m scripts.measure_filtre_sectoriel` relit le gel
`docs/phase0/filtre-sectoriel.json` ; `--fetch` le refait depuis Yahoo (la
source que sert `ticker_fundamentals`), sortie 3 sans rien écrire si un titre ne
se lit pas.

**Ce document ne rend aucun verdict.** Il dit si un ratio se CALCULE, et avec
quoi. Comparer un ratio au seuil d'une méthodologie est le travail du lot codé,
qui servira les deux lectures côte à côte et citera la page.

## 1. Protocole — écrit et poussé avant la première lecture

**Panel, par règle** : les lignes ouvertes de `portfolio_summary` et les titres
de `watchlist`, relus au MCP le 2026-12-27 vers 22:50 UTC — `RIO`, `AIXA.DE`,
`EOG`, `TMDX`, `TTAN` (détenus) ; `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`
(suivis). **11 titres.**

**Ce qui se lit, par titre** (Yahoo, par `yfinance`, comme le relais) :

- bilan annuel, **dernier exercice** : `Total Debt`, `Cash And Cash Equivalents`,
  `Cash Cash Equivalents And Short Term Investments`, `Accounts Receivable`
  (à défaut `Receivables`), `Total Assets` ;
- compte de résultat annuel, même exercice : `Interest Income` (à défaut
  `Interest Income Non Operating`), `Operating Revenue` (`Total Revenue` n'est
  servi sur aucun titre depuis D236) ;
- clôtures **mensuelles** non ajustées des dividendes (`auto_adjust=False`),
  divisions d'actions, nombre d'actions daté (`get_shares_full`) ;
- `marketCap` de la fiche, pour le contrôle C2b.

**Les correspondances avec les textes** (à confirmer ou corriger par la mesure,
jamais après) :

| texte | numérateur retenu | dénominateur |
|---|---|---|
| MSCI p. 6-7, Total Debt | `Total Debt` | `Total Assets` |
| MSCI p. 6-7, cash et titres porteurs d'intérêts | `Cash Cash Equivalents And Short Term Investments` | `Total Assets` |
| MSCI p. 6-7, créances et cash | `Accounts Receivable` + la ligne précédente | `Total Assets` |
| S&P p. 7, Leverage | `Total Debt` | capitalisation moyenne 36 mois |
| S&P p. 7, Cash | `Cash Cash Equivalents And Short Term Investments` | capitalisation moyenne 36 mois |
| MSCI p. 4 note 4 / S&P p. 7, part des intérêts | `Interest Income` | `Operating Revenue` + `Interest Income` |

**Capitalisation moyenne 36 mois** : les 36 fins de mois de décembre 2023 à
novembre 2026 (dernier mois clos). Chaque mois : clôture × nombre d'actions
connu à cette date (dernier relevé `get_shares_full` antérieur ou égal), les
deux sur la MÊME échelle de division — les clôtures de Yahoo sont ajustées des
divisions, pas les nombres d'actions : un nombre d'actions daté d'avant une
division est multiplié par le rapport des divisions postérieures.

**Recoupement R0** : sur `EOG`, les cinq lignes de bilan et les deux lignes de
résultat lues par la sonde doivent égaler celles du payload MCP
`ticker_fundamentals('EOG')` relu le 2026-12-27 à 22:5x UTC (Total Debt
8 408 000 000, Total Assets 51 799 000 000, Cash And Cash Equivalents
3 396 000 000, Cash Cash Equivalents And Short Term Investments 3 396 000 000,
Accounts Receivable 2 681 000 000, Interest Income 210 000 000, Operating
Revenue 22 582 000 000, exercice 2025-12-31) : écart 0, sinon la sonde ne
mesure pas ce que sert l'API et rien ne se conclut.

**Critères, fixés d'avance** :

- **C1 — MSCI (actif total)** : les entrées des trois ratios sont servies, non
  nulles, sur le dernier exercice, pour **au moins 10 titres sur 11**.
- **C2 — S&P (capitalisation 36 mois)** : 36 mois sur 36 ont une clôture ET un
  nombre d'actions connu, pour **au moins 10 titres sur 11**.
- **C2b — la capitalisation dérivée est la bonne** : au dernier mois, clôture ×
  actions est à **moins de 5 %** du `marketCap` de la fiche rapporté au même
  cours, pour au moins 10 titres sur 11. Un titre au-delà est nommé : c'est une
  cotation (ADR, double cotation) dont le nombre d'actions ne parle pas de la
  même chose que le cours.
- **C3 — part des intérêts** : `Interest Income` et `Operating Revenue` servis
  sur le dernier exercice pour au moins 10 titres sur 11. `null` n'est pas `0`.

**Ce que chaque issue décide** :

- C1 passe → le lot codé calcule les trois ratios MSCI sur le bilan servi ;
  échoue → les titres sans entrée sortent `null` avec la ligne manquante
  nommée, et **jamais** « non conforme » : MSCI (p. 4 §2) traite l'information
  manquante comme une exclusion, notre règle `null ≠ 0` la sert comme
  inconnue, et l'écart se dit dans la réponse.
- C2 et C2b passent → la capitalisation moyenne se dérive chez nous ; un
  échec → le dénominateur S&P est servi `null` avec sa raison sur les titres
  concernés, jamais remplacé par la capitalisation du jour.
- C3 : quelle que soit l'issue, **la tolérance de 5 % n'est pas calculable** —
  aucune source servie ne donne le revenu des activités interdites. Seule la
  part des intérêts, qui en est un minorant, peut être servie, et sous ce nom.

## 2. Résultats — lus le 2026-12-27 vers 22:51 UTC, gel `docs/phase0/filtre-sectoriel.json`

**R0 tient** : sur `EOG`, les sept lignes et l'exercice lus par la sonde égalent
le payload MCP, écart 0. La sonde mesure donc ce que sert `ticker_fundamentals`.

| critère | résultat | issue |
|---|---|---|
| C1 — entrées MSCI (actif total) | **11/11** | passe |
| C2 — 36 mois de capitalisation | **9/11** | **échoue** |
| C2b — capitalisation dérivée contre la fiche | 11/11, écart 0,0000 | passe, **mais ne prouve rien** (§2.2) |
| C3 — produits d'intérêts et chiffre d'affaires | **10/11** | passe |

### 2.1 Les ratios, tels qu'ils se calculent (aucun verdict)

Dernier exercice servi ; MSCI divise par l'actif total, S&P par la
capitalisation moyenne de décembre 2023 à novembre 2026.

| titre | exercice | MSCI dette | MSCI cash | MSCI créances + cash | S&P dette | S&P cash | intérêts / (CA + intérêts) |
|---|---|---:|---:|---:|---:|---:|---:|
| RIO | 2025-12-31 | 18,36 % | 5,82 % | 7,89 % | 19,31 % | 6,12 % | 0,12 % |
| AIXA.DE | 2025-12-31 | 0,45 % | 21,60 % | 34,17 % | 0,17 % | 8,34 % | 0,17 % |
| EOG | 2025-12-31 | 16,23 % | 6,56 % | 11,73 % | 12,05 % | 4,87 % | 0,92 % |
| TMDX | 2025-12-31 | **48,60 %** | 45,71 % | 53,60 % | **14,84 %** | 13,96 % | `null` |
| TTAN | 2026-01-31 | 2,94 % | 24,57 % | 27,78 % | `null` | `null` | 1,97 % |
| BSX | 2025-12-31 | 26,19 % | 4,50 % | 11,20 % | 9,89 % | 1,70 % | 0,14 % |
| ADBE | 2025-11-30 | 22,54 % | 22,36 % | 30,31 % | 3,92 % | 3,89 % | 1,10 % |
| PODD | 2025-12-31 | 29,75 % | 22,45 % | 38,47 % | 5,96 % | 4,49 % | 1,27 % |
| NAVN | 2026-01-31 | 10,20 % | 43,34 % | 55,97 % | `null` | `null` | 1,30 % |
| RS | 2025-12-31 | 16,77 % | 2,09 % | 16,93 % | 10,24 % | 1,28 % | 0,03 % |
| MPWR | 2025-12-31 | 0,48 % | 29,96 % | 36,05 % | 0,04 % | 2,80 % | 1,03 % |

**Le même bilan se lit très différemment selon le dénominateur.** `TMDX` : sa
dette pèse 48,60 % de son actif total, et 14,84 % de sa capitalisation moyenne.
Les seuils publiés sont 33,33 % chez MSCI (p. 7) et 30 % chez S&P (p. 7) : sur
cette ligne détenue, les deux méthodes ne disent pas la même chose. C'est
exactement pourquoi le lot sert les deux lectures côte à côte et jamais un
mélange — et pourquoi aucune des deux n'est « la bonne ».

### 2.2 Ce que la mesure a trouvé et que le protocole ne prévoyait pas

1. **C2 échoue pour une raison de calendrier, pas de données.** `TTAN` (24 mois)
   et `NAVN` (14 mois) sont cotés depuis décembre 2024 et octobre 2025 : il
   n'existe pas 36 mois de capitalisation. Le passage S&P transcrit (p. 7) ne
   dit pas comment il traite une société plus jeune. **Décision appliquée (§1)** :
   dénominateur S&P `null`, raison « moins de 36 mois de cotation », jamais la
   capitalisation du jour ; et relire le PDF S&P déposé pour ce cas avant 3-1.
2. **C2b est une tautologie** : la fiche Yahoo calcule `marketCap` avec le même
   nombre d'actions que `get_shares_full` sert en dernier, d'où 0,0000 sur les
   onze. Le contrôle ne compare pas deux sources. Il dit au moins ce que Yahoo
   compte : pour `RIO`, 1 626 millions d'actions, soit Rio Tinto plc **et** Ltd
   (le `sharesOutstanding` de la même fiche n'en porte que 1 255, plc seule) ;
   pour `TTAN`, 97,3 millions, toutes classes (85,0 dans `sharesOutstanding`).
   La capitalisation dérivée est donc celle du GROUPE, valorisée au cours de la
   cotation lue.
3. **`get_shares_full` sert des pointes.** `RIO` : 1 996 millions d'actions les
   22/01 et 04/02/2026, entre 1 625 et 1 661 avant et après ; c'est la dernière
   valeur de janvier, donc ce mois est gonflé de 22,8 %, et la moyenne 36 mois
   de **+0,78 %**. `TMDX` porte trois relevés en pointe (47,5 millions le
   29/10/2024 pour une médiane de 33,6), `ADBE` et `MPWR` un chacun ; aucun ne
   tombe sur une fin de mois cette fois. Règle rendue par la sonde (`spikes`) :
   une « marche » de relevés à moins de 0,1 % l'un de l'autre, à plus de 10 % de
   ses DEUX voisines, est une pointe et s'écarte. Le lot codé la reprend, en
   test sur ce gel.
4. **La ligne « cash » change le ratio sur 5 titres sur 11** (`RIO`,
   `AIXA.DE`, `ADBE`, `NAVN`, `MPWR`) : `Cash And Cash Equivalents` y diffère
   de `Cash Cash Equivalents And Short Term Investments`. Les deux textes
   visent le cash **et** les titres porteurs d'intérêts : la seconde ligne est
   retenue, et la réponse doit nommer la ligne lue.
5. **`Total Debt` de Yahoo compte les loyers capitalisés** (`EOG` : 7 819
   millions de dette long terme + 589 de contrats de location = 8 408). Les
   passages transcrits ne disent pas si MSCI ou S&P les incluent : à relire
   dans les deux PDF avant 3-1, et à nommer dans la réponse.
6. **`TMDX` n'a pas de produits d'intérêts servis** (ni `Interest Income`, ni
   `Interest Income Non Operating`), alors que la société détient 45,71 % de son
   actif en cash et placements : la part des intérêts sort `null`, jamais 0.

### 2.3 Ce que cela décide pour la suite

- **3-1** peut coder les trois ratios MSCI et les deux ratios S&P sur ce qui est
  servi, la capitalisation 36 mois dérivée chez nous (clôtures mensuelles ×
  actions à la même échelle de division, pointes écartées), `null` nommé pour
  les sociétés de moins de 36 mois de cotation.
- La **tolérance de 5 %** sur le revenu des activités interdites ne se
  calcule pas : seule la part des produits d'intérêts est servie, sous ce nom.
- Le côté ACTIVITÉ reste celui d'`equipe-fonds.md` §5 : une table explicite par
  vocabulaire, chaque ligne citant sa page (3-2), puis les deux points
  d'application (3-3).

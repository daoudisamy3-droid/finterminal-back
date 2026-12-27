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

## 2. Résultats

*(rempli après la lecture)*

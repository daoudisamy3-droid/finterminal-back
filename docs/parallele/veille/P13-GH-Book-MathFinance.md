# P13 · `wanghemath/Book-MathFinance` — NOTION (pas un outil), porte C fermée

Analysé le 2026-12-15, ligne R103, lot P13. **Classé « notion » : c'est de la matière de
formation, pas un outil. Aucune note d'outil ne lui est inventée.**

## Fiche d'identité (`gh api`, 2026-12-15)

| | |
| --- | --- |
| Licence | **`NOASSERTION`** → creusé, voir ci-dessous : **CC BY-NC 4.0** |
| Dernier commit de `main` | **2026-06-22T13:15:04Z** (« Upload Quarto book ») |
| Archivé | non — `fork` : non |
| Taille, étoiles | 15 681 Ko, **0 étoile** |
| Langage déclaré | TeX |
| CI | **aucune** — `contents/.github` rend **404** |

## `NOASSERTION` : ce qu'il cachait

La consigne R103 impose de creuser un `NOASSERTION` — « signature d'une clause commerciale
greffée ». **Elle en était bien une.** `gh api repos/.../license` rend
`{"name":"Other","spdx":"NOASSERTION","path":"License.md"}` ; le fichier, lu, dit :

> Copyright (c) 2026 He Wang. Unless otherwise noted, the course materials in this repository,
> **including lecture notes, book chapters, labs, explanations, and figures**, are licensed
> under the Creative Commons Attribution-**NonCommercial** 4.0 International License.

Donc : **CC BY-NC 4.0**, et la clause couvre explicitement **les labs**, c'est-à-dire le code
Python. Ce n'est pas une licence de logiciel permissive déguisée en « Other » : c'est une
licence de contenu **avec restriction d'usage commercial**, appliquée au code comme au texte.
Le `NOASSERTION` de l'API aurait pu se lire « licence non reconnue, sans doute bénigne » —
il fallait ouvrir le fichier pour voir la restriction.

## Les trois lectures

1. **Gitingest** (CLI) : **non lancé sur ce dépôt**, et la raison est mesurée — 15,7 Mo pour
   **601 fichiers**, dont **141 PNG, 71 PDF, 109 JSON** qui sont des artefacts de rendu
   (`.quarto/_freeze/`, `docs/`) et non des sources. Lecture par l'arbre (`gh api
   git/trees/main?recursive=1`, qui donne chemins et tailles), le README et `License.md`,
   comme `P0.md` l'autorise pour un gros dépôt. **Dit plutôt que masqué : les 31 `.qmd` de
   chapitres et les 18 notebooks n'ont pas été lus ligne à ligne.**
2. **GitDiagram** : première requête **HTTP 308**, suivie vers
   `https://gitdiagram.com/wanghemath/book-mathfinance` → **200, 51 858 octets, `text/html`**,
   `grep -c flowchart` = **0**. Coquille de l'application.
   **Le diagramme n'est PAS obtenu** (et un livre n'a de toute façon pas d'architecture à
   schématiser).
3. **`gh api`** : ci-dessus.

## Ce que c'est, mesuré

**Un livre Quarto** : *Mathematical Finance: Pricing, Hedging, Stochastic Models, Portfolios,
and Risk*, publié sur GitHub Pages, destiné — le README le dit — « for students in applied
mathematics, statistics, operations research, data science, economics ».

- **31 chapitres** `.qmd`, du chapitre 01 « what is mathematical finance » au 30
  « model-risk-ai-finance », en passant par Brownian motion, Itô, Black–Scholes, change de
  mesure, HJM, options américaines, exotiques, volatilité stochastique, théorie du
  portefeuille, CAPM, mesures de risque, risque de crédit.
- **18 notebooks** `labs/*.ipynb`, ouverts dans Google Colab, en Python (NumPy, pandas, SciPy,
  matplotlib d'après les badges du README).
- Le reste est du rendu : `docs/` (le site), `.quarto/_freeze/` (le cache d'exécution),
  les figures. **Le dépôt porte même son `.DS_Store` et ses `.ipynb_checkpoints`** — un dépôt
  non nettoyé, publié d'un bloc en un seul commit (« Upload Quarto book »).

**Aucune API, aucune route, aucun schéma, aucun jeu de données, aucun test, aucune CI.**
Rien n'est importable : il n'y a pas de paquet, pas de `pyproject.toml`, pas de module.

## Les trois portes

| porte | état | mesure |
| --- | --- | --- |
| **A. Accès** | ouverte | aucune clé, aucun service payant ; les labs s'ouvrent dans Colab (gratuit) et ce n'est pas une dépendance du terminal |
| **B. Utilité** | sans objet comme OUTIL | il n'y a pas d'outil à évaluer |
| **C. Licence** | **FERMÉE pour le code** | CC BY-NC 4.0 : **idée seulement** |

**Porte C, et la précision qui compte.** `P0.md` ferme la porte C sur « absente ou AGPL (idée
seulement) ». La clause **NonCommercial** n'y est pas nommée, mais elle produit le même effet
sur ce qu'on reprend : une restriction d'usage que notre dépôt ne peut pas porter sans se
l'appliquer. Le terminal est personnel et sans but lucratif — la restriction ne mord donc
peut-être pas **aujourd'hui** — mais la doctrine impose de la signaler, et elle fait du
dépôt une source d'**idée** et non de code : recopier un lab, même amendé, importerait la
clause. **C'est la décision, et elle ne dépend pas de l'usage actuel.**

## Décision

**NOTION.** Matière de formation, classée comme telle. **Aucune note sur 20 n'est produite** :
la grille note un outil, et il n'y en a pas. La porte C est fermée pour le code, ce qui
ramènerait de toute façon le dépôt à « s'inspirer » si une note avait été faite.

### Ce qui, honnêtement, est déjà chez nous

Le sommaire croise nos familles, et le croisement est à notre avantage :

- `lab-16-value-at-risk-expected-shortfall-backtesting` est **exactement** le lot 17-1 déjà
  livré : `app/services/var_backtest.py` rejoue la VaR 95 % hors échantillon sur une fenêtre
  de 189 séances, avec **Kupiec, Christoffersen et le feu de Bâle**, portés depuis arch 9.0.0
  et recoupés contre rugarch à **1,42e-14** et la Table 2 de Bâle
  (`docs/phase0/var-backtest.md`). Un notebook pédagogique n'y ajoute rien.
- `lab-15-capm-factor-models-risk-decomposition` : bêta et décomposition servis par
  `app/services/risk.py` et `risk_metrics.py`.
- `lab-05-implied-volatility-volatility-smile`, `lab-17-stochastic-volatility-heston` :
  nous servons `ticker_implied_volatility` et `ticker_volatility_cones` ; Heston n'est **pas**
  une case du terminal (pas de calibration de surface, pas de dérivés en portefeuille).
- Les chapitres 15 à 25 (Black–Scholes, américaines, exotiques, sauts) portent sur des
  instruments que le terminal **n'évalue pas** et, pour plusieurs, que la charte range en
  « observation seulement » (P15).

## Ce que cette fiche ne prouve pas

- Les 31 chapitres et les 18 notebooks **n'ont pas été lus** : la décision tient à la nature du
  dépôt (livre de cours) et à sa licence, deux faits lisibles sans les ouvrir. Il est donc
  **possible qu'un lab contienne une démonstration numérique utile** ; sous CC BY-NC, elle
  resterait de l'idée, jamais du code à reprendre.
- Gitingest n'a pas été lancé : l'arbre et les tailles viennent de l'API GitHub. **C'est un
  écart assumé à la méthode des trois outils**, motivé par 15,7 Mo d'artefacts de rendu, et il
  est écrit ici plutôt que tu.
- Le diagramme GitDiagram n'a pas été obtenu.

# R112 / S8-1 — ce que `bt` et `ffn` ajoutent à `backtest_family.py`

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

## UN AVEU DE MÉTHODE, EN PREMIER

**Les critères de ce lot n'ont PAS été écrits avant la lecture.** Pour R113,
R114 et R115, ils l'ont été et le commit qui les fige précède toute mesure. Ici
j'ai ingéré les deux dépôts d'abord, et je l'écris plutôt que de post-dater des
critères.

Ce que cela coûte, et ce que cela ne coûte pas : le protocole existe pour
empêcher qu'un **seuil** soit choisi après avoir vu les chiffres. Ce lot n'a
aucun seuil — ses constats sont « telle fonction existe-t-elle, et que
fait-elle », vérifiables par quiconque ouvre les mêmes fichiers. La garantie
est donc plus faible en méthode et intacte en substance. **Mais elle est plus
faible, et c'est dit.**

## Fiches d'identité, relevées à `gh api` le 2026-12-21

| | `pmorissette/bt` | `pmorissette/ffn` |
|---|---|---|
| licence | **MIT** | **MIT** |
| archivé | non | non |
| dernier commit | **2026-12-18** | **2026-12-17** |
| étoiles | 3 061 | 2 707 |

Les deux sont vivants et sous une licence qui autorise la réutilisation du
code. **Rien n'a été installé, rien n'a été exécuté des dépôts ingérés** —
lecture seule, par `gitingest`, et l'ingestion a été restreinte à `*.py` hors
`tests/*`.

GitDiagram a été consulté comme le veut la règle. Sa page se déclare
**générée par IA**, **datée du 2025-05-22**, et invite elle-même à recouper sur
la source. Son découpage (`core.py` / `algos.py` / `backtest.py`) recoupe la
lecture directe ; **c'est la source qui fait foi ici**, elle est de dix-neuf
mois plus récente.

## LE RÉSULTAT PRINCIPAL : LA LIGNE DE FILE SE TROMPE

La ligne de R112 affirmait, en reprenant IG-68 de R111 :

> le vrai trou est ailleurs — **le test de surajustement** […] qu'**AUCUN des
> neuf moteurs mesurés ne fournit** […] : celui-là s'écrit chez nous ou
> n'existe pas.

**C'est faux.** `ffn` en fournit **deux**, publiés et sourcés :

| fonction | ce qu'elle fait | référence citée dans le code |
|---|---|---|
| `calc_prob_backtest_overfitting` | **PBO** par validation croisée combinatoire symétrique (CSCV) : la part des découpages où le gagnant en échantillon finit **sous la médiane** hors échantillon | Bailey, Borwein, López de Prado, Zhu (2017), *J. Computational Finance* 20(4) |
| `calc_deflated_sharpe_ratio` | le Sharpe **dégonflé** du nombre d'essais de la recherche | compagnon du précédent, nommé dans sa docstring |

**Et nous n'avons ni l'un ni l'autre**, vérifié : le seul « PBO » du dépôt est
la chaîne à l'intérieur de « **UP**BOUND **GROUP** ».

## Quatre questions distinctes, et la ligne de file les confondait en une

C'est le vrai apport du lot. Il n'existe pas « un » test de surajustement mais
quatre questions, et aucune ne se déduit d'une autre :

1. **Le meilleur bat-il la référence, une fois payé le prix d'avoir essayé
   plusieurs candidats ?** → le **SPA de Hansen**, que nous avons déjà
   (`spa_test`, bootstrap stationnaire d'`arch`, graine fixe, `k` servi).
2. **Le gagnant franchit-il la barre que sa propre recherche place par
   hasard ?** → le **Sharpe dégonflé** de `ffn`. **Absent chez nous.**
3. **Le fait de SÉLECTIONNER s'est-il transmis hors échantillon ?** → le
   **PBO** de `ffn`. **Absent chez nous.** Sa docstring dit précisément
   pourquoi il ne se déduit pas du point 2 : *« une famille à alpha commun
   réel peut passer le premier et montrer un PBO proche d'un demi parce que le
   choix du paramètre dans la famille était arbitraire. »*
4. **Ma logique bat-elle le hasard pur ?** → `bt.benchmark_random`, qui rejoue
   N **stratégies aléatoires** sur les mêmes données.

**Et IG-68 est une CINQUIÈME question, qu'aucun des deux ne pose** : rebattre
l'ordre de **mes propres transactions** pour voir si c'est le séquencement qui
portait le résultat. `benchmark_random` tire des stratégies au hasard ; IG-68
garde les transactions et tire leur **ordre**. Lu dans le code
(`bt.py:4101`), `benchmark_random` reconstruit un `Backtest` par simulation en
conservant capital, coûts et données — il ne touche jamais à une liste
d'ordres existante.

**Donc la conclusion de la ligne de file tient pour IG-68 seul, et tombe pour
tout le reste.** Trois des quatre premières questions ont une réponse
publiée ; deux nous manquent.

## Le relevé fonction par fonction

### Ce que `bt` apporte et que `backtest_family.py` n'a pas

`backtest_family.py` fait **449 lignes** et n'est pas un moteur de
portefeuille : c'est un **banc d'essai statistique** à huit membres
(`2 × 2 × 2`), qui simule des poids sur des rendements alignés et juge l'écart
au bâtonnier par le SPA. `bt` est un moteur d'arbre, et l'essentiel de sa
surface est hors de notre besoin actuel :

| famille `bt` | contenu | nous concerne ? |
|---|---|---|
| **sélection** | `SelectAll`, `SelectN`, `SelectMomentum`, `SelectWhere`, `SelectRandomly`, `SelectRegex`, `SelectHasData`, `SelectTypes`, `SelectActive` | **non** : notre univers est fixé par la Phase 0, il ne se sélectionne pas |
| **pondération** | `WeighEqually`, `WeighInvVol`, `WeighERC`, `WeighMeanVar`, `WeighTarget`, `WeighRandomly`, `ScaleWeights` | **partiellement** : nos deux axes (`equal`, `inverse_vol`) existent déjà chez nous ; **`WeighERC` et `WeighMeanVar` sont des axes que nous n'avons pas** |
| **plafonds** | `LimitWeights`, `LimitDeltas`, `TargetVol`, `PTE_Rebalance` | **oui pour un** : notre `line_20` est un plafond par ligne ; **`TargetVol` et `PTE_Rebalance` sont des règles que nous n'avons pas** |
| **calendrier** | `RunDaily`, `RunMonthly`, `RunQuarterly`, `RunAfterDays`, `RunEveryNPeriods`, `RunIfOutOfBounds` | **non** : notre règle de fin de mois est écrite et verrouillée, et `RunIfOutOfBounds` est un rééquilibrage par bande que la Phase 0 n'a pas retenu |
| **coûts** | `CostModel`, `SqrtCostModel`, `AlmgrenChrissCostModel` | **à ne PAS prendre tel quel** : notre moteur sert des rendements **bruts** avec la rotation à côté, précisément pour n'inventer aucun coût. Un modèle d'impact est une **hypothèse**, et elle demanderait son propre arbitrage |
| **comptabilité** | `Margin`, `TaxLiabilities`, `CorporateActions`, `CapitalFlow`, `CloseDead` | **non ici**, mais `CorporateActions` touche le sujet de **D239** (le livre fictif n'ajuste pas les divisions) |
| **revenu fixe** | `FixedIncomeStrategy`, `CouponPayingSecurity`, `HedgeSecurity`, `UpdateRisk`, `HedgeRisks` | **non** : hors univers |
| **rejeu** | `ReplayTransactions`, `SimulateRFQTransactions`, `audit_table`, `realized_pnl` | **à regarder** : `ReplayTransactions` rejoue une liste d'ordres donnée — c'est le socle sur lequel IG-68 se bâtirait, sans être IG-68 |

### Ce que `ffn` apporte

`ffn` est une bibliothèque de **statistiques de performance**, et c'est là que
se trouve le vrai gain :

| fonction | nous l'avons ? |
|---|---|
| `calc_prob_backtest_overfitting` (PBO/CSCV) | **non** |
| `calc_deflated_sharpe_ratio` | **non** |
| `calc_information_ratio`, `calc_sharpe`, `calc_sortino_ratio` | oui en substance (`_performance`, `min_detectable_ir`) |
| `calc_max_drawdown`, `drawdown_details`, `to_drawdown_series` | **non servi par ce module** |
| `calc_erc_weights`, `calc_mean_var_weights`, `calc_inv_vol_weights` | `inv_vol` oui ; **ERC et moyenne-variance non** |
| `calc_clusters`, `calc_ftca` | non, et hors besoin |
| `calc_prob_mom` | **non** |
| `winsorize`, `rescale`, `annualize`, `deannualize`, `rollapply` | utilitaires, remplacés par nos propres passages |

## Le prix, puisque la ligne le demandait

**Trois dépendances pour `bt`** (`ffn`, `pyprind`, `tqdm`), elles-mêmes
tirant `pandas` et `numpy` que nous avons déjà — contre 288 pour LEAN. Mais le
prix qui compte n'est pas celui-là : **nos épingles**. `yfinance<0.3` a déjà
fait échouer `FinanceToolkit` par `ResolutionImpossible` (R107), et
`fastmcp>=2.3` avait échoué sur `pydantic`. **Aucune installation n'a été
tentée ici** — la mesure de compatibilité est un contrôle à part, et l'annoncer
sans l'avoir faite serait exactement la faute que ce dépôt traque.

## Ce que ce lot ne fait PAS

- **Il n'installe rien et n'exécute rien** des dépôts ingérés.
- **Il ne recopie aucun code.** Les deux dépôts sont MIT, donc la réutilisation
  serait permise, mais ce lot est un relevé : la décision d'emprunter est le
  lot suivant.
- **Il ne tranche pas** entre « dépendre de `ffn` » et « écrire le PBO chez
  nous d'après la publication ». Les deux sont ouverts, et le second a un
  précédent (R107 : formules recopiées, jamais le code).
- **Il n'ajoute aucun coût de transaction** au moteur. Les rendements restent
  bruts, la rotation à côté.

# Phase 0 — lot 6, backtest : `bt` et le test SPA d'`arch`

Mesuré le 2026-11-09 par la routine. Rejouable :
`python -m scripts.measure_backtest` (sous-mesures `deps`, `bt`, `spa`,
`inputs`). Prix figés : `docs/phase0/backtest-isdw-1y.json` (ISDW.L, 254
séances du 2025-11-06 au 2026-11-06, lues sur le MCP `ticker_ohlcv`,
`period=1y`, source yfinance, clôture `source_adj_close`).

La cellule du lot dit une ligne : « moteur bt (MIT) et test SPA d'arch (le
meilleur backtest bat-il vraiment le benchmark ?) ». La Phase 0 commune n'y a
rien mesuré (`equipe-fonds.md`, ligne 6 : « Rien mesuré, rien bloqué »). Voici
ce qui se mesure avant d'écrire une ligne dans `app/`.

## 1. `bt` ajoute 16 paquets et 158 Mo, dont matplotlib et scikit-learn

Installation à blanc dans un environnement qui porte déjà `requirements.txt` :

| grandeur | mesure |
|---|---|
| paquets ajoutés | **16** |
| épingles déplacées | **0** |
| poids installé des 16 | **158 Mo** (scikit-learn 48, matplotlib 34, fonttools 29, pillow 23) |
| licences | MIT, BSD, PSF-like, MIT-CMU : rien de contaminant |

La chaîne : `bt` → `ffn` → `matplotlib` (+ contourpy, cycler, fonttools,
kiwisolver, pillow, pyparsing) et `scikit-learn` (+ joblib, threadpoolctl),
plus `pyprind`, `decorator`, `cloudpickle`, `narwhals`. Ce ne sont pas des
dépendances facultatives : `ffn/core.py` importe `matplotlib.pyplot` et
`sklearn.cluster`, `sklearn.covariance`, `sklearn.manifold` **au chargement du
module**, et `bt/backtest.py` importe `pyplot` de même. Importer `bt`, c'est
charger matplotlib dans le processus de l'API.

**C'est la même catégorie que le refus d'`alphalens-reloaded` au lot 1**
(24 paquets, matplotlib et seaborn, refusé pour cette raison). Le précédent
s'applique.

## 2. `bt` fonctionne sous nos épingles, et ne fait rien qu'on n'ait déjà

`bt 1.4.1` sous pandas 3.0.5 et numpy 2.5.2 : import en 1,2 s, **aucun
avertissement**, un achat-conservation sur ISDW.L rendu à **17,0569 %** contre
**17,0577 %** par le calcul direct (`dernier / premier − 1`). L'écart, 0,0009
point, vient des **actions entières** que `bt` achète par défaut : c'est un
choix de modèle, pas une erreur.

Ce que `bt` apporte au-delà : un arbre d'« algos » (sélection, pondération,
rééquilibrage) et ses rapports. Ce que le lot demande — appliquer des poids à
des rendements et en tirer une série de pertes pour le SPA — tient en une
multiplication matricielle et un `cumprod` sur les séries que le dépôt sert
déjà (`ticker_ohlcv`, `/portfolio/risk`). Le moteur de risque du lot 5b le fait
déjà sur les poids actuels.

## 3. Le SPA est déjà en production, et un an ne suffit pas à conclure

`arch.bootstrap.SPA` existe dans `arch==8.0.0`, **épinglé et déployé** (il sert
la volatilité). Coût en dépendances : **zéro**. `StepM` et `MCS` sont dans le
même module.

Passage réel, graine fixe, 1 000 tirages, bootstrap stationnaire : ISDW.L
contre la trésorerie à rendement nul, sur 253 rendements.

| grandeur | mesure |
|---|---|
| rendement journalier moyen | 0,0673 % |
| écart-type journalier | 1,0052 % |
| t de la moyenne | **1,06** |
| p-valeurs SPA (inférieure / cohérente / supérieure) | **0,128 / 0,128 / 0,128** |
| séances pour t = 1,645 au même rapport moyenne/écart-type | **≈ 604** (≈ 2,4 ans) |

Un an à **+17 %** ne bat pas « ne rien faire » au seuil de 5 %. C'est le point
qui compte pour la suite : le SPA répond à « le MEILLEUR de N candidats bat-il
la référence, une fois payé le fait d'en avoir essayé N ? ». Avec un seul
candidat et un an, il ne peut déjà rien conclure ; avec N candidats il exige
davantage. Toute sortie du lot doit donc servir `observations` et la p-valeur
**à côté** du verdict, et ne jamais dire « bat le benchmark » sous le seuil.

## 4. Il n'y a rien à backtester aujourd'hui

| entrée possible | état mesuré le 2026-11-09 |
|---|---|
| journal du livre fictif (`fund_proposals`) | **0 proposition** (`rows_available: 0`) |
| portefeuille réel (DCA sur 4 à 7 lignes) | écarté par la doctrine : lignes choisies après coup, le backtest mesurerait le biais de survie (`debrief_roadmap.md`, cat. 13 ; `phase0_portefeuille.md` §6) |
| règles de taille (lot 9) et de régime (lot 10) | **pas encore écrites** |

Un SPA a besoin d'une **famille de candidats** définie avant de regarder le
résultat. Aucun document du dépôt ni la cellule du lot ne la définit. La seule
famille qui se profile est celle des lots 9 et 10 : la taille en 1/σ et ses
plafonds (20 % par ligne, 40 % par secteur), et le filtre de régime — des
règles à paramètres, exactement le cas où l'on essaie plusieurs variantes et
où le SPA corrige le biais de sélection.

## Ce que la Phase 0 tranche, et ce qu'elle ne tranche pas

**Tranché par la mesure :**

- **Pas de `bt` en dépendance.** 16 paquets et 158 Mo pour une multiplication
  de poids par des rendements, dans la catégorie exacte refusée au lot 1. Le
  moteur s'écrit dans le dépôt, à côté de `risk_metrics`.
- **Le SPA vient d'`arch`, déjà en production**, sans dépendance nouvelle.
- **Le verdict sert ses observations et sa p-valeur** ; sous le seuil, il dit
  « non démontré », jamais « bat » ni « ne bat pas ».

**Non tranché, parce que ce n'est pas une mesure :** quelle famille de
stratégies on backteste. C'est une question de produit, posée à Daoudi dans un
ticket `arbitrage`, avec par défaut : **les variantes des règles des lots 9 et
10, donc le lot 6b après le lot 10.**

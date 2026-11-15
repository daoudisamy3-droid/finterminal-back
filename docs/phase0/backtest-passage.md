# Lot 6b-2 — le passage unique : la famille rejouée sur 26 ans et 10 mois

Passé le 2026-11-15 par le pilote local. Rejouable :
`python -m scripts.measure_backtest_passage` (sous-mesures `signal` puis
`passage`). Signal figé : `docs/phase0/backtest-passage-signal.json` ;
résultat : `docs/phase0/backtest-passage.json`.

La famille, l'univers, les règles et le seuil sont ceux de
`docs/phase0/backtest-famille.md`, commités (`dcd7258`) **avant** toute lecture
de rendement ; le moteur est `app/services/backtest_family.py` (lot 6b-1),
appelé tel quel. Ce passage ne fixe rien de neuf, sauf le délai de
publication de `NFCI`, qui se cite.

## 1. Conclusion : non démontré

| | |
|---|---|
| test | SPA de Hansen, bootstrap stationnaire (bloc 82), 1 000 tirages, graine 20261115 |
| candidats distincts | **K = 3** (sur 7 membres hors référence) |
| séances évaluées | **6 758**, du 2000-01-03 au 2026-11-13 |
| p-valeur `consistent` | **0,896** (`lower` 0,666, `upper` 0,896) |
| rejet à 5 % | **non** → `not_demonstrated` |
| IR minimal détectable à 80 %, un candidat | 0,48 |

**Les règles de taille 1/σ et de régime n'ont pas démontré d'apport sur la
taille égale, sur ces neuf fonds et ces 6 758 séances.** Ce n'est pas « elles
ne battent pas » : le test voyait, avec 80 % de chances, un apport d'IR de
l'ordre de 0,5 à 0,6 (0,48 pour un seul candidat ; la Phase 0 §4 mesure
82,5 % de puissance à 0,6 pour K = 5, donc au moins autant à K = 3). Un apport
plus petit lui échappait. Mais aucun des trois candidats n'a un IR
**positif** : la question de la puissance ne se pose même pas ici.

**Conséquence pour le lot, écrite avant le passage** (Phase 0 §5) : le SPA ne
rejette pas, donc **aucune route, aucun outil MCP, aucun cron**. Le lot 6b se
clôt sur ce document.

## 2. Les huit membres

Rendements bruts, annualisés géométriquement ; IR et écart de suivi contre
`equal/none/none`, sur les rendements quotidiens arithmétiques.

| membre | rend. annuel | vol. annuelle | rotation / an | écart de suivi | IR |
|---|---|---|---|---|---|
| `equal/none/none` (référence) | 8,97 % | 18,06 % | 15,3 % | — | — |
| `equal/none/stress_cash` | 9,01 % | 15,24 % | 28,4 % | 9,69 % | −0,045 |
| `inverse_vol/none/none` | 8,87 % | 17,04 % | 17,1 % | 1,79 % | −0,153 |
| `inverse_vol/none/stress_cash` | 8,79 % | 14,59 % | 30,0 % | 9,79 % | −0,074 |

Les quatre membres plafonnés sont **identiques au bit près** à leur jumeau
non plafonné (`duplicates`) : en taille égale par construction (11,1 % < 20 %),
**et aussi en 1/σ** — aucun des 323 rééquilibrages n'a fait mordre le plafond
de 20 % (`cap_binding_rebalances: 0`). La Phase 0 §1 avait nommé ce cas sans
le mesurer ; le moteur l'a constaté et n'a payé que K = 3.

**Un écart à lire, pas une contradiction** : `equal/none/stress_cash` rapporte
plus que la référence en annuel GÉOMÉTRIQUE (9,01 % contre 8,97 %) avec un IR
NÉGATIF. L'IR porte sur la moyenne ARITHMÉTIQUE des écarts quotidiens, qui est
négative ; le géométrique profite de la volatilité plus basse (15,2 % contre
18,1 %). Le SPA, lui, lit les rendements quotidiens arithmétiques — c'est sa
définition, fixée en Phase 0 §3.

Ce que le filtre de régime fait, chiffré et non jugé : **9,09 % des séances en
trésorerie**, deux épisodes (2007-09-14 → 2009-12-04, 117 vendredis ;
2020-04-03 → 2020-06-05, 10 vendredis), volatilité réduite de 2,8 à
2,5 points, rotation presque doublée. Les rendements sont BRUTS : la rotation
est servie pour que son coût se lise, aucun coût n'est supposé.

## 3. Les entrées

| entrée | lecture | mesure |
|---|---|---|
| clôtures | `YFinanceService.get_history(s, "max", "1d")`, série ajustée des dividendes | 9 fonds, **7 017 séances chacun, du 1998-12-22 au 2026-11-13**, 0 clôture absente, 0 séance écartée |
| trésorerie | `DGS3MO`, `fredgraph.csv` | 11 299 observations, 1981-09-01 → 2026-11-12 ; jamais muette plus de 7 jours dans la fenêtre (le moteur l'aurait refusé) |
| signal | `NFCI`, `fredgraph.csv` | 2 914 observations, 1971-01-08 → 2026-11-06 ; **1 459 vendredis** rejoués, 127 stress, 1 332 calme, **0 nul** ; 326 s sur 8 processus |

**La première séance quotidienne de chaque fonds** (le recoupement que la
Phase 0 §2 renvoyait à ce lot) : le 1998-12-22 pour les neuf, dans le mois
commun 1998-12 du mensuel. Le quotidien ne commence pas plus tôt que le
mensuel sur cet univers — l'écart mesuré sur 8 titres sur 18 dans la
description de `ticker_ohlcv` ne le touche pas.

**Le délai de publication de `NFCI` : 6 jours**, cité dans
`docs/sources/chicagofed-nfci-calendrier-2026-11-15.md` — mercredi 8:30 ET
pour la semaine close le vendredi, jeudi après un férié. À chaque vendredi D,
l'ajustement voit l'observation de D − 7 et pas celle de D ;
`tests/test_measure_backtest_passage.py` l'épingle.

**FRED sans clé.** Le poste n'a pas `FRED_API_KEY`, et un réveil ne lit pas
`.env` : `NFCI` et `DGS3MO` sont lus sur l'export public `fredgraph.csv`.
Recoupé sur `NFCI` : les 2 000 points servis par le MCP `macro_us_series`
(client FRED du dépôt, 1988-07-15 → 2026-11-06) sont identiques au CSV, écart
maximal 0. Le recoupement du signal contre le cron servi n'a pas pu se faire :
`macro_regime_stress` rend `no_rows`, `cron-regime` n'existant toujours pas
(lot 10a-2).

## 4. Réserves, nommées et non corrigées

- **Révisions de `NFCI`** : le passage lit le millésime courant de toute
  l'histoire. La Chicago Fed dit les révisions « very small » sans les
  chiffrer ; ALFRED, qui porte les millésimes, exige la clé FRED. Un
  rejeu sur millésimes pourrait déplacer quelques bascules ; il ne rendrait
  pas positifs des IR négatifs sans un changement d'ampleur que rien ne
  suggère — **non mesuré**.
- **Série ajustée de Yahoo** : relue aujourd'hui, elle porte les dividendes
  réinvestis. Une relecture future rescalera les niveaux à chaque coupon, pas
  les rendements ; l'empreinte `returns_sha256` du résultat dira si les
  rendements eux-mêmes ont bougé.
- **Univers d'instruments, pas proposition de placement** (Phase 0 §2) :
  aucun verdict de conformité n'est rendu ici, ni sur ces fonds ni sur un
  autre.
- **Option non mesurée** (Phase 0 §5) : une histoire plus longue (portefeuilles
  sectoriels de Kenneth French) ferait tomber l'IR détectable vers 0,3. C'est
  un autre lot, pas une variante de celui-ci — et avec trois IR négatifs sur
  26 ans, rien ne le réclame.

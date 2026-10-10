# Phase 0 — cônes de volatilité réalisée

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de
> référence des MESURES du lot, et `docs/volatility-cones.md` celui de
> la décision qu'elles justifient.

**Ce document est GÉNÉRÉ**, il ne se modifie pas à la main :

```
python -m scripts.measure_volatility_cones all \
    --out docs/phase0/volatility-cones.md \
    --cutoff 2026-10-09
```

Sonde exécutée en mode `all` le 2026-10-10T15:16:38+00:00, `cutoff` = **2026-10-09**. **Lecture seule** : aucune
écriture ailleurs que dans les fichiers passés en `--out` / `--json`.

Tout pourcentage servi par le code du lot — docstring du module,
`INTERVAL_REASON`, description de la route, description de l'outil MCP —
doit se retrouver LITTÉRALEMENT ici :
`tests/test_volatility_cones.py::test_every_cone_figure_SERVED_has_its
_MEASUREMENT` le vérifie par balayage, sans liste de nombres à tenir.

---

# 1. Profondeur réelle en `period=max`

Dernière séance close retenue (`as_of`) : **2026-10-09**.

| cotation | 1re séance | dernière | séances | rendements | passe la gate 1000 de `/volatility` | ce qu'elle protège |
|---|---|---|---:|---:|---|---|
| AAPL | 1980-12-12 | 2026-10-09 | 11549 | 11548 | oui | témoin positif, le plus long historique du panel |
| RIO | 1990-06-28 | 2026-10-09 | 9137 | 9136 | oui | ligne du portefeuille, USD, NYSE |
| RIO.L | 1988-07-01 | 2026-10-09 | 9814 | 9813 | oui | sous-unité GBp + Londres (les deux séries de la source) |
| AIXA.DE | 1997-11-11 | 2026-10-09 | 7401 | 7400 | oui | EUR, XETRA — la devise de cotation n'est pas convertie |
| EOG | 1989-10-04 | 2026-10-09 | 9322 | 9321 | oui | ligne du portefeuille, USD |
| TMDX | 2019-05-02 | 2026-10-09 | 1871 | 1870 | oui | ligne du portefeuille, historique court |
| TTAN | 2024-12-12 | 2026-10-09 | 457 | 456 | **non** | cas de REFUS : historique le plus court du panel |

# 2. Calibration du seuil — en fenêtres NON CHEVAUCHANTES

Le seuil ne porte PAS sur le nombre d'observations glissantes. 205 fenêtres glissantes de 252 séances tirées de 457 séances ne sont pas 205 observations : elles se recouvrent à 99,6 % et ne couvrent qu'une fois et demie la fenêtre elle-même. Ce qui se compte, c'est `k = ⌊rendements / W⌋`, le nombre de fenêtres réellement disjointes.

Reste à fixer `k`. Deux critères ont été essayés et **le premier a échoué** — il est gardé ici parce qu'une mesure qui réfute est la plus utile des deux.

## 2.1 Le critère du dépôt (`CV ≤ 20 %`) est INATTEIGNABLE ici

Pour chaque fenêtre `W` et chaque `k`, on tire **500 blocs contigus** de `k·W` rendements dans l'historique complet, on recalcule les trois quantiles servis sur chacun, et on mesure leur coefficient de variation. C'est la forme exacte de ce qui a produit `MIN_SESSIONS_DISPERSION` pour `/portfolio/performance`, critère compris : `CV ≤ 20 %`.

Un bloc contigu de `k·W` rendements porte exactement `k·W − W + 1` valeurs consécutives de la série glissante : le sous-échantillon est tranché dans la série complète, pas reconstruit.

Pire CV du panel, en % (le maximum des trois quantiles) :

| fenêtre | k=1 | k=2 | k=3 | k=4 | k=5 | k=6 | k=8 | k=10 | k=15 | k=20 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | — | 62,7 | 109,1 | 68,3 | 64,2 | 55,7 | 53,4 | 58,7 | 46,8 | 50,7 |
| 20 | — | 83,0 | 58,8 | 111,1 | 56,3 | 60,5 | 57,4 | 57,1 | 48,6 | 45,7 |
| 30 | — | 55,5 | 75,1 | 95,7 | 55,6 | 55,6 | 52,4 | 48,3 | 43,4 | 40,2 |
| 60 | — | 57,6 | 73,8 | 76,5 | 58,0 | 48,6 | 43,5 | 43,3 | 34,4 | 31,5 |
| 90 | — | 69,6 | 82,5 | 73,3 | 45,9 | 49,1 | 42,3 | 35,0 | 29,9 | 29,0 |
| 120 | — | 64,9 | 62,6 | 81,6 | 51,6 | 44,3 | 37,8 | 31,6 | 27,8 | 26,8 |
| 180 | — | 67,1 | 64,5 | 64,5 | 42,4 | 39,2 | 30,5 | 29,2 | 26,3 | 23,6 |
| 252 | — | 56,3 | 52,4 | 48,6 | 38,1 | 29,9 | 28,4 | 28,1 | 23,2 | 20,1 |

**Plus petit `k` qui tient le critère : None.** Aucun, jusqu'à `k = 20` inclus, soit **5 040 séances** sur la fenêtre de 252 — plus que l'historique de cinq cotations du panel sur sept.

**Pourquoi ce critère ne peut pas converger, et c'est une propriété de la grandeur, pas un défaut de la mesure.** Ce que le CV capte ici n'est pas le bruit d'estimation d'un paramètre : c'est la dispersion des RÉGIMES de l'historique lui-même. Deux blocs de vingt fenêtres disjointes prélevés à trente ans d'écart décrivent deux marchés différents, et leurs médianes diffèrent légitimement. Un cône n'est pas un estimateur d'une loi stationnaire — c'est la DESCRIPTION de l'historique qu'il a. Lui appliquer un critère de convergence d'estimateur était une erreur de catégorie, et la table le chiffre : le CV décroît (62,2 → 20,2 sur la fenêtre de 252) sans jamais passer sous la barre.

## 2.2 Le critère retenu : le RECOUVREMENT du jeu de comparaison

La dégénérescence qui compte est arithmétique. La fenêtre courante est comparée à `N = k·W − W + 1` fenêtres, dont `W` partagent au moins un rendement avec elle — elle-même comprise, puisque le percentile l'inclut. La part recouvrante vaut donc `min(W, N) / N` — un percentile dont 99 % du jeu de comparaison chevauche l'objet comparé ne compare rien.

| fenêtre | k=1 | k=2 | k=3 | k=4 | k=5 | k=6 | k=8 | k=10 | k=15 | k=20 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 100,0 | 90,9 | 47,6 | 32,3 | 24,4 | 19,6 | 14,1 | 11,0 | 7,1 | 5,2 |
| 20 | 100,0 | 95,2 | 48,8 | 32,8 | 24,7 | 19,8 | 14,2 | 11,0 | 7,1 | 5,2 |
| 30 | 100,0 | 96,8 | 49,2 | 33,0 | 24,8 | 19,9 | 14,2 | 11,1 | 7,1 | 5,3 |
| 60 | 100,0 | 98,4 | 49,6 | 33,1 | 24,9 | 19,9 | 14,3 | 11,1 | 7,1 | 5,3 |
| 90 | 100,0 | 98,9 | 49,7 | 33,2 | 24,9 | 20,0 | 14,3 | 11,1 | 7,1 | 5,3 |
| 120 | 100,0 | 99,2 | 49,8 | 33,2 | 24,9 | 20,0 | 14,3 | 11,1 | 7,1 | 5,3 |
| 180 | 100,0 | 99,4 | 49,9 | 33,3 | 25,0 | 20,0 | 14,3 | 11,1 | 7,1 | 5,3 |
| 252 | 100,0 | 99,6 | 49,9 | 33,3 | 25,0 | 20,0 | 14,3 | 11,1 | 7,1 | 5,3 |

Critère posé : **part recouvrante ≤ 25 %**, c'est-à-dire au moins trois quarts du jeu de comparaison disjoint de la fenêtre courante. Il est tenu sur les huit fenêtres à partir de `k = 5` (24,4 % sur la fenêtre de 10, 25,0 % sur celle de 252) et jamais avant : à `k = 4` la part monte à 32,3 % / 33,3 %, à `k = 2` à 90,9 % / 99,6 %, et à `k = 1` elle vaut 100 % — le jeu de comparaison EST la fenêtre courante.

## 2.3 Ce que le seuil achète, mesuré

Part des 500 tirages où la fenêtre COURANTE est l'extrême de sa propre distribution — c'est-à-dire où le percentile servi tombe sur 100 ou sur son plancher et n'ordonne rien. Pire cas du panel :

| fenêtre | k=1 | k=2 | k=3 | k=4 | k=5 | k=6 | k=8 | k=10 | k=15 | k=20 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 100,0 | 43,2 | 24,8 | 16,6 | 12,4 | 13,2 | 9,8 | 7,2 | 3,8 | 4,4 |
| 20 | 100,0 | 31,0 | 17,2 | 12,6 | 10,6 | 7,4 | 6,6 | 5,2 | 4,8 | 3,0 |
| 30 | 100,0 | 29,6 | 21,4 | 11,6 | 10,0 | 8,0 | 6,2 | 7,8 | 4,4 | 3,0 |
| 60 | 100,0 | 23,8 | 15,4 | 11,0 | 10,6 | 8,8 | 6,4 | 6,6 | 4,0 | 3,4 |
| 90 | 100,0 | 22,8 | 15,4 | 11,0 | 9,4 | 8,6 | 6,2 | 4,8 | 2,8 | 3,4 |
| 120 | 100,0 | 22,2 | 14,4 | 12,8 | 9,4 | 9,6 | 8,6 | 4,2 | 5,2 | 3,2 |
| 180 | 100,0 | 20,0 | 14,8 | 11,4 | 9,0 | 7,8 | 6,8 | 6,4 | 4,0 | 3,4 |
| 252 | 100,0 | 23,4 | 15,4 | 13,2 | 9,0 | 8,2 | 6,8 | 6,0 | 3,4 | 2,8 |

Le seuil retenu ramène cette part de **43,2 %** (`k = 2`, fenêtre de 10) à **12,4 %**, et de **23,4 %** (`k = 2`, fenêtre de 252) à **9,0 %**. Elle ne tombe jamais à zéro, et c'est normal : la fenêtre courante PEUT être le plus haut de son histoire, et le dire est précisément l'objet de la case. Ce que le seuil écarte, c'est le cas où elle l'est par construction.

Valeur retenue dans le code : `MIN_INDEPENDENT_WINDOWS = 5`, traduite dans l'unité servie par `observations_required = k·W − W + 1` :

| fenêtre | observations requises | séances d'historique requises |
|---:|---:|---:|
| 10 | 41 | 51 |
| 20 | 81 | 101 |
| 30 | 121 | 151 |
| 60 | 241 | 301 |
| 90 | 361 | 451 |
| 120 | 481 | 601 |
| 180 | 721 | 901 |
| 252 | 1009 | 1261 |

# 3. Le payload réellement servi

Le poids est celui de l'ENVELOPPE complète `{source, data, symbol, family}`, avec `currency` et `exchange_timezone` réellement chargés : un payload mesuré avec ces deux champs à `null` pèse ~250 octets de moins que celui qui est servi.

| cotation | devise | séances | fenêtres servies | refusées | poids du payload (octets) | % du plafond 204 800 |
|---|---|---:|---:|---:|---:|---:|
| AAPL | USD | 11549 | 8 | 0 | 7624 | 3,72 |
| RIO | USD | 9137 | 8 | 0 | 7617 | 3,72 |
| RIO.L | GBp | 9814 | 8 | 0 | 7637 | 3,73 |
| AIXA.DE | EUR | 7401 | 8 | 0 | 7597 | 3,71 |
| EOG | USD | 9322 | 8 | 0 | 7614 | 3,72 |
| TMDX | USD | 1871 | 8 | 0 | 7592 | 3,71 |
| TTAN | USD | 457 | 5 | 3 | 7271 | 3,55 |

## Percentile courant par fenêtre, et la distribution

### AAPL — `as_of` 2026-10-09, 11549 séances depuis 1980-12-12

| fenêtre | obs. | obs. requises | fenêtres disjointes | courante | percentile | min | p25 | médiane | p75 | max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 11539 | 41 | 1154 | 19,69 % | 16,28 % | 5,28 % | 23,45 % | 33,62 % | 46,77 % | 277,63 % |
| 20 | 11529 | 81 | 577 | 16,36 % | 5,79 % | 7,23 % | 25,41 % | 35,04 % | 47,83 % | 204,55 % |
| 30 | 11519 | 121 | 384 | 21,54 % | 13,73 % | 8,07 % | 26,17 % | 36,07 % | 48,17 % | 170,94 % |
| 60 | 11489 | 241 | 192 | 25,95 % | 22,46 % | 10,40 % | 27,12 % | 38,08 % | 48,44 % | 131,13 % |
| 90 | 11459 | 361 | 128 | 28,89 % | 26,84 % | 13,77 % | 27,66 % | 38,57 % | 48,60 % | 115,55 % |
| 120 | 11429 | 481 | 96 | 27,34 % | 23,04 % | 14,03 % | 28,09 % | 38,21 % | 49,32 % | 104,46 % |
| 180 | 11369 | 721 | 64 | 26,77 % | 20,44 % | 15,41 % | 28,92 % | 38,51 % | 49,48 % | 95,00 % |
| 252 | 11297 | 1009 | 45 | 24,69 % | 13,37 % | 16,92 % | 29,74 % | 39,50 % | 50,81 % | 87,75 % |

### RIO — `as_of` 2026-10-09, 9137 séances depuis 1990-06-28

| fenêtre | obs. | obs. requises | fenêtres disjointes | courante | percentile | min | p25 | médiane | p75 | max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 9127 | 41 | 913 | 21,81 % | 29,39 % | 4,11 % | 20,53 % | 27,28 % | 36,48 % | 221,47 % |
| 20 | 9117 | 81 | 456 | 21,79 % | 24,45 % | 7,27 % | 21,94 % | 28,30 % | 36,42 % | 213,95 % |
| 30 | 9107 | 121 | 304 | 22,08 % | 22,75 % | 10,32 % | 22,66 % | 28,72 % | 36,28 % | 188,97 % |
| 60 | 9077 | 241 | 152 | 26,07 % | 35,74 % | 11,60 % | 23,61 % | 29,13 % | 36,03 % | 171,44 % |
| 90 | 9047 | 361 | 101 | 29,50 % | 50,77 % | 12,92 % | 24,09 % | 29,32 % | 36,66 % | 153,59 % |
| 120 | 9017 | 481 | 76 | 31,49 % | 58,88 % | 14,07 % | 24,58 % | 29,38 % | 36,67 % | 140,50 % |
| 180 | 8957 | 721 | 50 | 32,61 % | 61,02 % | 14,79 % | 24,87 % | 29,98 % | 36,97 % | 125,08 % |
| 252 | 8885 | 1009 | 36 | 30,41 % | 50,42 % | 15,11 % | 25,12 % | 30,29 % | 37,38 % | 110,47 % |

### RIO.L — `as_of` 2026-10-09, 9814 séances depuis 1988-07-01

| fenêtre | obs. | obs. requises | fenêtres disjointes | courante | percentile | min | p25 | médiane | p75 | max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 9804 | 41 | 981 | 21,21 % | 33,20 % | 2,46 % | 18,91 % | 25,72 % | 34,23 % | 228,85 % |
| 20 | 9794 | 81 | 490 | 20,19 % | 24,59 % | 7,39 % | 20,27 % | 26,64 % | 34,09 % | 196,68 % |
| 30 | 9784 | 121 | 327 | 19,94 % | 21,70 % | 7,14 % | 21,02 % | 26,93 % | 34,11 % | 174,44 % |
| 60 | 9754 | 241 | 163 | 22,51 % | 27,68 % | 10,81 % | 21,67 % | 27,44 % | 34,42 % | 157,50 % |
| 90 | 9724 | 361 | 109 | 25,90 % | 42,55 % | 13,58 % | 22,26 % | 27,56 % | 34,49 % | 138,59 % |
| 120 | 9694 | 481 | 81 | 28,03 % | 50,74 % | 13,88 % | 22,33 % | 27,87 % | 35,22 % | 127,13 % |
| 180 | 9634 | 721 | 54 | 28,79 % | 50,63 % | 14,42 % | 22,75 % | 28,60 % | 35,52 % | 113,73 % |
| 252 | 9562 | 1009 | 38 | 27,25 % | 46,27 % | 14,97 % | 23,28 % | 28,34 % | 35,80 % | 101,26 % |

### AIXA.DE — `as_of` 2026-10-09, 7401 séances depuis 1997-11-11

| fenêtre | obs. | obs. requises | fenêtres disjointes | courante | percentile | min | p25 | médiane | p75 | max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 7391 | 41 | 740 | 59,84 % | 70,80 % | 4,48 % | 34,39 % | 46,63 % | 63,26 % | 1 114,08 % |
| 20 | 7381 | 81 | 370 | 63,28 % | 73,32 % | 6,69 % | 38,14 % | 49,02 % | 64,52 % | 776,63 % |
| 30 | 7371 | 121 | 246 | 58,69 % | 65,24 % | 9,13 % | 39,72 % | 50,43 % | 64,87 % | 631,09 % |
| 60 | 7341 | 241 | 123 | 59,09 % | 65,18 % | 15,13 % | 42,26 % | 51,31 % | 64,77 % | 445,60 % |
| 90 | 7311 | 361 | 82 | 63,19 % | 72,68 % | 19,51 % | 42,97 % | 52,18 % | 65,00 % | 364,18 % |
| 120 | 7281 | 481 | 61 | 65,91 % | 76,31 % | 28,11 % | 43,02 % | 52,23 % | 64,83 % | 316,75 % |
| 180 | 7221 | 721 | 41 | 69,32 % | 77,21 % | 29,89 % | 44,20 % | 51,63 % | 67,12 % | 261,37 % |
| 252 | 7149 | 1009 | 29 | 69,41 % | 75,76 % | 29,96 % | 45,16 % | 50,86 % | 68,62 % | 229,60 % |

### EOG — `as_of` 2026-10-09, 9322 séances depuis 1989-10-04

| fenêtre | obs. | obs. requises | fenêtres disjointes | courante | percentile | min | p25 | médiane | p75 | max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 9312 | 41 | 932 | 22,81 % | 22,77 % | 5,46 % | 23,49 % | 30,90 % | 41,44 % | 215,58 % |
| 20 | 9302 | 81 | 466 | 32,61 % | 52,27 % | 8,38 % | 25,37 % | 31,99 % | 40,82 % | 174,46 % |
| 30 | 9292 | 121 | 310 | 28,46 % | 34,06 % | 10,70 % | 26,13 % | 32,59 % | 40,79 % | 155,86 % |
| 60 | 9262 | 241 | 155 | 32,80 % | 48,34 % | 15,15 % | 27,47 % | 33,15 % | 40,51 % | 119,20 % |
| 90 | 9232 | 361 | 103 | 32,10 % | 42,73 % | 16,60 % | 28,09 % | 33,26 % | 40,67 % | 102,88 % |
| 120 | 9202 | 481 | 77 | 31,36 % | 35,99 % | 17,53 % | 28,57 % | 33,54 % | 40,57 % | 93,96 % |
| 180 | 9142 | 721 | 51 | 31,01 % | 30,90 % | 19,01 % | 29,64 % | 33,86 % | 41,08 % | 85,29 % |
| 252 | 9070 | 1009 | 36 | 29,01 % | 20,04 % | 19,50 % | 30,06 % | 33,88 % | 40,54 % | 77,53 % |

### TMDX — `as_of` 2026-10-09, 1871 séances depuis 2019-05-02

| fenêtre | obs. | obs. requises | fenêtres disjointes | courante | percentile | min | p25 | médiane | p75 | max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1861 | 41 | 187 | 46,21 % | 35,09 % | 9,42 % | 40,98 % | 53,64 % | 72,71 % | 266,97 % |
| 20 | 1851 | 81 | 93 | 41,47 % | 13,88 % | 25,13 % | 47,87 % | 58,33 % | 72,86 % | 198,06 % |
| 30 | 1841 | 121 | 62 | 42,93 % | 11,57 % | 30,18 % | 49,43 % | 60,29 % | 75,13 % | 166,91 % |
| 60 | 1811 | 241 | 31 | 45,86 % | 7,29 % | 37,37 % | 54,24 % | 61,74 % | 74,98 % | 134,74 % |
| 90 | 1781 | 361 | 20 | 50,08 % | 7,80 % | 40,69 % | 55,62 % | 64,77 % | 79,37 % | 116,37 % |
| 120 | 1751 | 481 | 15 | 60,63 % | 31,58 % | 42,66 % | 58,46 % | 64,66 % | 81,36 % | 109,01 % |
| 180 | 1691 | 721 | 10 | 58,15 % | 13,07 % | 51,27 % | 59,75 % | 71,51 % | 80,70 % | 98,54 % |
| 252 | 1619 | 1009 | 7 | 57,32 % | 5,93 % | 55,01 % | 66,96 % | 71,39 % | 77,48 % | 90,15 % |

### TTAN — `as_of` 2026-10-09, 457 séances depuis 2024-12-12

| fenêtre | obs. | obs. requises | fenêtres disjointes | courante | percentile | min | p25 | médiane | p75 | max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 447 | 41 | 45 | 56,67 % | 64,88 % | 16,08 % | 35,54 % | 46,69 % | 62,26 % | 173,12 % |
| 20 | 437 | 81 | 22 | 67,97 % | 86,27 % | 22,71 % | 38,91 % | 49,97 % | 63,78 % | 131,35 % |
| 30 | 427 | 121 | 15 | 109,87 % | 98,13 % | 22,46 % | 39,97 % | 53,49 % | 61,08 % | 113,58 % |
| 60 | 397 | 241 | 7 | 89,47 % | 99,50 % | 33,79 % | 45,41 % | 55,44 % | 59,92 % | 89,84 % |
| 90 | 367 | 361 | 5 | 79,86 % | 95,91 % | 38,52 % | 44,98 % | 52,51 % | 58,52 % | 82,31 % |
| 120 | 337 | 481 | 3 | null | null | null | null | null | null | null |
| 180 | 277 | 721 | 2 | null | null | null | null | null | null | null |
| 252 | 205 | 1009 | 1 | null | null | null | null | null | null | null |

# 4. Invariance d'unité — MESURÉE sur RIO.L

Deux questions que « la volatilité est invariante d'unité » confond, et une seule des deux est vraie.

## 4.1 Diviser la série par 100 ne change RIEN

| cotation | fenêtre | cône en sous-unité | cône ÷ 100 | écart absolu |
|---|---:|---:|---:|---:|
| RIO.L | 10 | 21,208683 % | 21,208683 % | 9.59e-14 |
| RIO.L | 20 | 20,193232 % | 20,193232 % | 8.17e-14 |
| RIO.L | 30 | 19,936187 % | 19,936187 % | 8.88e-14 |
| RIO.L | 60 | 22,510826 % | 22,510826 % | 4.26e-14 |
| RIO.L | 90 | 25,898486 % | 25,898486 % | 3.55e-14 |
| RIO.L | 120 | 28,031144 % | 28,031144 % | 1.07e-14 |
| RIO.L | 180 | 28,789070 % | 28,789070 % | 0.00e+00 |
| RIO.L | 252 | 27,251902 % | 27,251902 % | 0.00e+00 |
| AAPL | 10 | 19,692570 % | 19,692570 % | 2.13e-14 |
| AAPL | 20 | 16,362750 % | 16,362750 % | 1.07e-14 |
| AAPL | 30 | 21,538683 % | 21,538683 % | 0.00e+00 |
| AAPL | 60 | 25,950505 % | 25,950505 % | 1.07e-14 |
| AAPL | 90 | 28,894522 % | 28,894522 % | 1.42e-14 |
| AAPL | 120 | 27,344668 % | 27,344668 % | 3.55e-15 |
| AAPL | 180 | 26,774486 % | 26,774486 % | 7.11e-15 |
| AAPL | 252 | 24,690133 % | 24,690133 % | 1.07e-14 |

L'invariance d'échelle est donc **vérifiée** et non supposée : l'écart est du bruit de flottant, pas une différence.

## 4.2 Ce qui change, en revanche : la RECONSTRUCTION du coupon

La série servie à une ligne en sous-unité est reconstruite depuis `Close` + `Dividends` (cf. `docs/pence-total-return.md`). Le cône s'en trouve déplacé — et ce n'est pas un effet d'unité.

| cotation | fenêtre | cône sur la série SERVIE (rendement total) | cône sur le PRIX seul | écart (points) |
|---|---:|---:|---:|---:|
| RIO.L | 10 | 21,2087 % | 21,2087 % | 0,0000 |
| RIO.L | 20 | 20,1932 % | 20,1932 % | 0,0000 |
| RIO.L | 30 | 19,9362 % | 19,9362 % | 0,0000 |
| RIO.L | 60 | 22,5108 % | 23,9547 % | -1,4439 |
| RIO.L | 90 | 25,8985 % | 26,7000 % | -0,8015 |
| RIO.L | 120 | 28,0311 % | 28,6011 % | -0,5699 |
| RIO.L | 180 | 28,7891 % | 29,7088 % | -0,9197 |
| RIO.L | 252 | 27,2519 % | 27,9613 % | -0,7094 |
| AAPL | 10 | 19,6926 % | 19,6926 % | 0,0000 |
| AAPL | 20 | 16,3628 % | 16,3628 % | 0,0000 |
| AAPL | 30 | 21,5387 % | 21,5387 % | 0,0000 |
| AAPL | 60 | 25,9505 % | 25,9729 % | -0,0224 |
| AAPL | 90 | 28,8945 % | 28,9084 % | -0,0139 |
| AAPL | 120 | 27,3447 % | 27,3589 % | -0,0142 |
| AAPL | 180 | 26,7745 % | 26,7908 % | -0,0164 |
| AAPL | 252 | 24,6901 % | 24,7009 % | -0,0108 |

# 5. Le QUOTIDIEN seul — les deux séries de la source se contredisent

Séries **brutes** (`auto_adjust=False`) des deux côtés : le chemin ajusté du dépôt agrège déjà le quotidien pour les lignes en sous-unité, donc il masquerait la contradiction de la source.

| cotation | seaux hebdo | seaux dont l'OUVERTURE n'est portée par aucune séance du quotidien | dont le 1er jour du seau est férié | seaux dont la CLÔTURE diffère |
|---|---:|---:|---:|---:|
| RIO.L | 1998 | **61** (3,05 %) | 61 | 0 |
| AAPL | 2392 | **0** (0,00 %) | 0 | 0 |

Soit **3,05 %** des seaux de RIO.L contre **0,00 %** de ceux d'AAPL. Une ouverture qu'aucune séance du quotidien ne porte n'est pas une erreur d'arrondi : c'est un prix que la source fabrique pour un jour où la place était fermée. Un cône bâti sur l'hebdomadaire hériterait de ces 61 prix sans aucun signal, et la clôture — la seule colonne que le close-to-close lit — coïncide de toute façon des deux côtés : il n'y a donc rien à gagner et une contradiction à importer.

# 6. Les colonnes `Open`/`High`/`Low` — pourquoi aucun estimateur à fourchette

Un estimateur de Parkinson, Garman-Klass, Rogers-Satchell ou Yang-Zhang lit la fourchette de la séance. Avant de l'offrir, on mesure ce que la source met dedans.

| cotation | séances | `High == Low` | `Close` hors [`Low` ; `High`] | `High < Low` | une des quatre colonnes absente |
|---|---:|---:|---:|---:|---:|
| AAPL | 11549 | 28 (0,24 %) | 0 | 0 | 0 |
| RIO | 9137 | 257 (2,81 %) | 0 | 0 | 0 |
| RIO.L | 9814 | 1970 (20,07 %) | 9 | 0 | 0 |
| AIXA.DE | 7401 | 68 (0,92 %) | 1 | 0 | 0 |
| EOG | 9322 | 9 (0,10 %) | 0 | 0 | 0 |
| TMDX | 1871 | 2 (0,11 %) | 0 | 0 | 0 |
| TTAN | 457 | 0 (0,00 %) | 0 | 0 | 0 |

RIO.L porte **20,07 %** de séances à fourchette NULLE (1 970 sur 9 814) et **9** séances dont le `Close` sort de `[Low ; High]` — une contradiction interne entre deux colonnes de la MÊME ligne, le seul genre d'incohérence que la doctrine autorise à signaler. AIXA.DE en porte 1, les cinq autres cotations du panel aucune.
Une séance où `High == Low` rend une fourchette NULLE : tout estimateur qui divise par `ln(H/L)` y perd l'observation ou sort un zéro qui n'est pas une volatilité nulle. C'est la doctrine `null ≠ 0` appliquée à une colonne, et elle suffit à écarter la famille : un cône à deux estimateurs servirait deux réponses à une question.


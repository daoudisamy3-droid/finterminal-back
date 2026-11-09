# Mesure — la fenêtre d'EDGE et le seuil de saut (lot 8b-3)

`python -m scripts.measure_edge_fenetre`, lecture seule. Graine `20261109`, celle du lot 8a, pour que les deux tables se comparent.

## 1. La fenêtre, par simulation

Critère écrit avant la mesure : **la plus courte fenêtre dont la demi-bande p10-p90 reste sous 25% de l'écart vrai à 0.50%**.

| fenêtre | écart vrai | médiane | p10 | p90 | demi-bande / écart |
|---:|---:|---:|---:|---:|---:|
| 21 | 0.10% | 0.22% | 0.09% | 0.36% | 138% |
| 21 | 0.50% | 0.49% | 0.22% | 0.77% | 55% |
| 21 | 1.00% | 0.93% | 0.54% | 1.27% | 36% |
| 21 | 2.00% | 1.93% | 1.53% | 2.24% | 18% |
| 63 | 0.10% | 0.18% | 0.06% | 0.27% | 105% |
| 63 | 0.50% | 0.50% | 0.26% | 0.65% | 40% |
| 63 | 1.00% | 1.00% | 0.78% | 1.18% | 20% |
| 63 | 2.00% | 1.98% | 1.79% | 2.15% | 9% |
| 252 | 0.10% | 0.13% | 0.06% | 0.21% | 76% |
| 252 | 0.50% | 0.50% | 0.39% | 0.58% | 19% |
| 252 | 1.00% | 1.01% | 0.89% | 1.09% | 10% |
| 252 | 2.00% | 2.00% | 1.90% | 2.10% | 5% |

**Fenêtre retenue : 252** séances.

## 2. Le seuil de saut, sur les séries réelles

Une séance est écartée quand son rendement de clôture à clôture dépasse le seuil en valeur absolue. `edge` est l'estimation sur la dernière fenêtre, avec puis sans ces séances.


### `RIO.L` — 504 séances, EDGE sur la fenêtre 0.55%, pire rendement absolu dans la fenêtre 5.77%

| seuil | séances écartées | EDGE |
|---:|---:|---:|
| 8% | 0 | 0.55% |
| 10% | 0 | 0.55% |
| 12% | 0 | 0.55% |
| 15% | 0 | 0.55% |
| 20% | 0 | 0.55% |
| 25% | 0 | 0.55% |

### `AIXA.DE` — 505 séances, EDGE sur la fenêtre 0.28%, pire rendement absolu dans la fenêtre 18.52%

| seuil | séances écartées | EDGE |
|---:|---:|---:|
| 8% | 20 | 0.83% |
| 10% | 14 | 1.01% |
| 12% | 4 | 0.62% |
| 15% | 1 | 0.14% |
| 20% | 0 | 0.28% |
| 25% | 0 | 0.28% |

### `EOG` — 500 séances, EDGE sur la fenêtre 0.43%, pire rendement absolu dans la fenêtre 6.69%

| seuil | séances écartées | EDGE |
|---:|---:|---:|
| 8% | 0 | 0.43% |
| 10% | 0 | 0.43% |
| 12% | 0 | 0.43% |
| 15% | 0 | 0.43% |
| 20% | 0 | 0.43% |
| 25% | 0 | 0.43% |
- `VOXR.DE` : **AttributeError: 'NoneType' object has no attribute 'text'**

### `CRWD` — 500 séances, EDGE sur la fenêtre 0.34%, pire rendement absolu dans la fenêtre 18.65%

| seuil | séances écartées | EDGE |
|---:|---:|---:|
| 8% | 8 | 0.84% |
| 10% | 5 | 0.54% |
| 12% | 2 | 0.83% |
| 15% | 1 | 0.83% |
| 20% | 0 | 0.34% |
| 25% | 0 | 0.34% |

### `NVO` — 500 séances, EDGE sur la fenêtre 0.73%, pire rendement absolu dans la fenêtre 17.95%

| seuil | séances écartées | EDGE |
|---:|---:|---:|
| 8% | 7 | 0.32% |
| 10% | 2 | 0.22% |
| 12% | 2 | 0.22% |
| 15% | 2 | 0.22% |
| 20% | 0 | 0.73% |
| 25% | 0 | 0.73% |

### `TTAN` — 478 séances, EDGE sur la fenêtre 1.61%, pire rendement absolu dans la fenêtre 35.64%

| seuil | séances écartées | EDGE |
|---:|---:|---:|
| 8% | 10 | 1.22% |
| 10% | 3 | 1.22% |
| 12% | 2 | 1.23% |
| 15% | 1 | 1.15% |
| 20% | 1 | 1.15% |
| 25% | 1 | 1.15% |

# Mesure — le plancher de l'écart estimé (D232)

Écrit par `python -m scripts.measure_edge_plancher` ; protocole et lecture : `docs/phase0/edge-plancher.md`.

Fenêtres réelles : 144 de réglage, 144 de jugement. 1000 tirages par case.

## La règle d'aujourd'hui (0,20 % fixe, valeur absolue)

- fenêtres réelles servies : réglage 82%, jugement 71% ;
- `S0`, écart vrai 0,02 %, servies : σ 1% : 0%, σ 2% : 6%, σ 4% : 65% ;
- `S1`, écart vrai 0,02 %, servies : σ 1% : 44%, σ 2% : 84%, σ 4% : 95% ;
- `S2`, écart vrai 0,02 %, servies : σ 1% : 60%, σ 2% : 89%, σ 4% : 96% ;

## Les trois règles, jugées

| règle | constante | C1 pire case | C2 à 1 % | C2 à 0,5 % | C3 (0,5 / 1 / 2 %) | C4 réel | servies à 0,5 %, trois σ | passe |
|---|---:|---:|---:|---:|---|---:|---:|---|
| A | 0.0179 | 4.2% | 0.0% | 0.0% | — / — / 0.0% | 0.0% | 0.4% | non |
| B | 0.46 | 0.7% | 62.9% | 5.7% | 33.3% / 0.3% / 0.0% | 4.2% | 23.5% | non |
| C | 2.2 | 2.2% | 83.8% | 22.4% | 21.0% / 0.2% / 0.0% | 3.5% | 36.5% | non |

**Règle retenue : aucune.**

## Règle A : ce qu'elle sert sous `S1` à σ 2 %

| écart vrai | servies | médiane | p10 | p90 |
|---:|---:|---:|---:|---:|
| 0.10% | 0% | trop peu servis | | |
| 0.30% | 0% | trop peu servis | | |
| 0.50% | 0% | trop peu servis | | |
| 1.00% | 0% | trop peu servis | | |
| 2.00% | 98% | 2.006% | 1.897% | 2.133% |

Part servie à 0,5 % et 1 % d'écart vrai, par σ : σ 1% : 0% et 0% ; σ 2% : 0% et 0% ; σ 4% : 1% et 3%.

## Règle B : ce qu'elle sert sous `S1` à σ 2 %

| écart vrai | servies | médiane | p10 | p90 |
|---:|---:|---:|---:|---:|
| 0.10% | 0% | trop peu servis | | |
| 0.30% | 1% | trop peu servis | | |
| 0.50% | 6% | 0.684% | 0.557% | 0.887% |
| 1.00% | 63% | 1.032% | 0.919% | 1.176% |
| 2.00% | 100% | 2.006% | 1.888% | 2.132% |

Part servie à 0,5 % et 1 % d'écart vrai, par σ : σ 1% : 65% et 100% ; σ 2% : 6% et 63% ; σ 4% : 0% et 4%.

## Règle C : ce qu'elle sert sous `S1` à σ 2 %

| écart vrai | servies | médiane | p10 | p90 |
|---:|---:|---:|---:|---:|
| 0.10% | 2% | trop peu servis | | |
| 0.30% | 6% | 0.587% | 0.445% | 0.887% |
| 0.50% | 22% | 0.625% | 0.501% | 0.836% |
| 1.00% | 84% | 1.015% | 0.879% | 1.179% |
| 2.00% | 100% | 2.006% | 1.888% | 2.132% |

Part servie à 0,5 % et 1 % d'écart vrai, par σ : σ 1% : 84% et 100% ; σ 2% : 22% et 84% ; σ 4% : 3% et 22%.

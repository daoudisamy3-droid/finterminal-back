# Mesure — la taille 1/σ, ses deux σ et ses deux plafonds (lot 9)

`python -m scripts.measure_taille_volatilite`, lecture seule, sur les payloads SERVIS par l'application du dépôt.

- `as_of` du bloc risque : **2026-11-09**, 6 lignes
- plafonds essayés : **20% par ligne**, **40% par secteur**

## 1. Les deux σ, ligne par ligne

| ligne | secteur | σ propre (ann.) | σ intersectée (ann.) | écart (pts) |
|---|---|---:|---:|---:|
| `RIO` | Materials | 29.04 % | 28.24 % | -0.80 |
| `AIXA` | Information Technology | 53.36 % | 64.80 % | +11.44 |
| `EOG` | Energy | 32.34 % | 29.97 % | -2.37 |
| `TMDX` | Health Care | 72.47 % | 62.63 % | -9.85 |
| `AIXA.DE` | Information Technology | 53.36 % | 64.80 % | +11.44 |
| `TTAN` | Information Technology | 57.03 % | 57.49 % | +0.46 |

## 2. Les allocations, par famille de σ et par lecture des plafonds

### σ propre — plafonds par ligne

- plafonds qui mordent : **line:RIO, line:EOG** (3 passe(s), somme 1.000000)

| ligne | 1/σ brut | après plafonds |
|---|---:|---:|
| `RIO` | 25.66% | 20.00% |
| `AIXA` | 13.97% | 16.34% |
| `EOG` | 23.04% | 20.00% |
| `TMDX` | 10.28% | 12.03% |
| `AIXA.DE` | 13.97% | 16.34% |
| `TTAN` | 13.07% | 15.29% |

### σ propre — plafonds par sous-jacent

- plafonds qui mordent : **line:RIO, line:AIXA.DE, line:EOG, line:TTAN** (5 passe(s), somme 1.000000)

| ligne | 1/σ brut | après plafonds |
|---|---:|---:|
| `RIO` | 25.66% | 20.00% |
| `AIXA` | 13.97% | 10.00% |
| `EOG` | 23.04% | 20.00% |
| `TMDX` | 10.28% | 20.00% |
| `AIXA.DE` | 13.97% | 10.00% |
| `TTAN` | 13.07% | 20.00% |

### σ intersectee — plafonds par ligne

- plafonds qui mordent : **line:RIO, line:EOG** (3 passe(s), somme 1.000000)

| ligne | 1/σ brut | après plafonds |
|---|---:|---:|
| `RIO` | 26.62% | 20.00% |
| `AIXA` | 11.60% | 14.42% |
| `EOG` | 25.08% | 20.00% |
| `TMDX` | 12.01% | 14.92% |
| `AIXA.DE` | 11.60% | 14.42% |
| `TTAN` | 13.08% | 16.25% |

### σ intersectee — plafonds par sous-jacent

- plafonds qui mordent : **line:RIO, line:AIXA.DE, line:EOG, line:TTAN** (5 passe(s), somme 1.000000)

| ligne | 1/σ brut | après plafonds |
|---|---:|---:|
| `RIO` | 26.62% | 20.00% |
| `AIXA` | 11.60% | 10.00% |
| `EOG` | 25.08% | 20.00% |
| `TMDX` | 12.01% | 20.00% |
| `AIXA.DE` | 11.60% | 10.00% |
| `TTAN` | 13.08% | 20.00% |

## 3. Actions entières

Montant 500 €, prix de clôture `as_of` convertis : **326.17 € investis**, **173.83 € non investis**, dérive maximale de poids **20.00%**.

**1 ligne(s) sur 6 reçoivent ZÉRO action** : `EOG`.

**Montant plancher de cette allocation : 742 €** — en dessous, au moins une ligne reçoit zéro action, donc l'allocation n'est pas exprimable en actions entières. Par ligne : `EOG` 742 €, `TMDX` 469 €, `RIO` 432 €, `TTAN` 413 €, `AIXA` 317 €, `AIXA.DE` 317 €.

| ligne | cible | prix | actions | dépensé | poids après |
|---|---:|---:|---:|---:|---:|
| `RIO` | 20.00% | 86.38 | 1 | 86.38 | 26.48% |
| `AIXA` | 10.00% | 31.74 | 1 | 31.74 | 9.73% |
| `EOG` | 20.00% | 148.39 | 0 | 0.00 | 0.00% |
| `TMDX` | 20.00% | 93.79 | 1 | 93.79 | 28.75% |
| `AIXA.DE` | 10.00% | 31.74 | 1 | 31.74 | 9.73% |
| `TTAN` | 20.00% | 82.52 | 1 | 82.52 | 25.30% |

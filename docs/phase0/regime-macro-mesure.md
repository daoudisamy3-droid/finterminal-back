# Mesure — le régime macro : le registre, et le prix du lissage (lot 10)

`python -m scripts.measure_regime_macro`, lecture seule.

## 1. Ce que le registre porte

**60 séries**, par fréquence : daily **34**, monthly **13**, quarterly **4**, weekly **9**.

**AUCUNE série de PIB trimestriel dans le registre.**

| clé | identifiant FRED | groupe | libellé |
|---|---|---|---|
| `SLOOS_CI_LARGE` | `DRTSCILM` | credit | SLOOS : banques durcissant le crédit aux grandes et moyennes |
| `SLOOS_CI_SMALL` | `DRTSCIS` | credit | SLOOS : banques durcissant le crédit aux petites entreprises |
| `CORPORATE_PROFITS_AFTER_TAX` | `CP` | profits | Profits des sociétés après impôt, sans ajustements IVA et CC |
| `CORPORATE_PROFITS_ADJUSTED` | `CPATAX` | profits | Profits des sociétés après impôt, avec ajustements IVA et CC |

Les mensuelles, candidates du nowcast :

| clé | identifiant FRED | groupe | libellé |
|---|---|---|---|
| `SAHM_RULE` | `SAHMREALTIME` | cycle | Règle de Sahm en temps réel |
| `RECESSION_PROBABILITY` | `RECPROUSM156N` | cycle | Probabilité de récession lissée (Chauvet-Piger) |
| `NBER_RECESSION` | `USREC` | cycle | Indicateur de récession NBER (1 = récession) |
| `NONFARM_PAYROLLS` | `PAYEMS` | cycle | Emplois salariés non agricoles |
| `JOB_OPENINGS` | `JTSJOL` | cycle | Offres d'emploi (JOLTS) |
| `QUITS_RATE` | `JTSQUR` | cycle | Taux de démissions (JOLTS) |
| `INDUSTRIAL_PRODUCTION` | `INDPRO` | cycle | Production industrielle (indice 2017 = 100) |
| `CAPACITY_UTILIZATION` | `TCU` | cycle | Taux d'utilisation des capacités |
| `CORE_CAPEX_ORDERS` | `NEWORDER` | cycle | Commandes de biens d'équipement hors défense et aéronautique |
| `CONSUMER_SENTIMENT` | `UMCSENT` | cycle | Confiance des consommateurs, Université du Michigan |
| `OECD_LEADING_INDICATOR` | `USALOLITOAASTSAM` | cycle | Indicateur composite avancé OCDE, États-Unis (amplitude ajus |
| `COPPER_PRICE` | `PCOPPUSDM` | commodities | Cuivre, prix mondial (moyenne mensuelle, FMI) |
| `IRON_ORE_PRICE` | `PIORECRUSDM` | commodities | Minerai de fer, prix mondial (moyenne mensuelle, FMI) |

## 2. Filtrées contre lissées, sur la même estimation

| série | observations | ajustement | dates qui CHANGENT de régime | écart max | écart moyen | écarts > 0,25 |
|---|---:|---:|---:|---:|---:|---:|
| `INDPRO` | 1292 | 0.332 s | **88 (6.81 %)** | 0.7119 le 1937-08-01 | 0.0754 | 146 |
| `NFCI` | 2913 | 0.62 s | **68 (2.33 %)** | 0.8694 le 1973-01-19 | 0.0242 | 105 |

- `INDPRO` : 1919-02-01 → 2026-09-01, convergence True.
- `NFCI` : 1971-01-08 → 2026-10-30, convergence True.

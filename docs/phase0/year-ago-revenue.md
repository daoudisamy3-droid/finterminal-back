# D71-0 — `yearAgoRevenue` contre le chiffre d'affaires publié

Mesuré le 2026-11-28 vers 18:30 UTC depuis le poste, `yfinance` (la source du
service). Rejouable : `scripts/measure_year_ago_revenue.py` (`--fetch` fige
`docs/phase0/year-ago-revenue.json`).

**Panel** : portefeuille, watchlist, premier pair `ticker_peers` de chacun, soit
21 titres. **Seuil, écrit avant la lecture** : écart de plus de 5 % entre
`yearAgoRevenue` de l'exercice en cours et les deux derniers exercices publiés.

| verdict | titres |
|---|---|
| concorde | 17 |
| écart | 3 : `6525.T`, `285A.T`, `ADI` |
| sans valeur | 1 : `BGL` (comptes à zéro) |

| titre | `yearAgoRevenue` | dernier exercice publié | lecture |
|---|---|---|---|
| `6525.T` | 168,4 Md JPY | 235,1 Md (clos 2026-03-31), 238,9 Md (2025-03-31) | **faux**, −28 % |
| `285A.T` | 99,6 Md JPY | 2 337,6 Md (clos 2026-03-31), 1 706,5 Md (2025-03-31) | **faux**, −96 % |
| `ADI` | 15,18 Md USD | 11,02 Md (clos 2025-10-31) | **juste** : voir ci-dessous |

**`ADI` est un faux positif du critère** (seconde lecture, quelques minutes
après le gel, non figée) : résultats annuels publiés le
2026-11-24 (`lastFiscalYearEnd` 2026-10-31), `info.totalRevenue` vaut les mêmes
15,18 Md, et les comptes annuels de la source n'ont pas encore l'exercice.

## Ce que la mesure tranche

- L'écart se confirme sur les **deux valeurs japonaises du panel, sur deux**.
  La cause n'est pas établie : sur `6525.T`, le `yearAgoRevenue` du trimestre
  suivant (`+1q`, 62,0 Md) est bien le trimestre clos le 2026-03-31, et seul le
  chiffre annuel diverge. Deux titres ne disent rien des autres places.
- `growth`, servi par la source dans le même tableau, en est dérivé :
  +107 % sur `6525.T` (+48 % contre les comptes), +9 801 % sur `285A.T`.
- Rien dans le tableau des prévisions ne signale la valeur fausse : le `+1y`
  reprend bien la moyenne du `0y`. La détecter demande un appel de plus aux
  comptes, et la comparaison aux seuls comptes annuels aurait effacé la valeur
  **juste** d'`ADI`.
- **Recommandation (D71-1)** : aucune valeur modifiée ; l'aide de
  `ticker_analyst_estimates` dit que `yearAgoRevenue` peut contredire les
  comptes, avec ces deux mesures, et renvoie à `ticker_fundamentals`.

## Ce que ça ne mesure pas

Les trimestres (`0q`, `+1q`) hors le seul `6525.T`, les prévisions FMP, et
`yearAgoEps` titre par titre.

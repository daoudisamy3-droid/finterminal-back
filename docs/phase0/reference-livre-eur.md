# Phase 0 — D81 : la référence du livre fictif en euros

Rejouable : `python -m scripts.measure_reference_livre_eur` (aucune clé ; sortie
3 si une source est muette). Mesuré le 2026-11-29 depuis le pilote local, sur
`ISDW.L` non ajusté et le fixing BCE `EXR.D.USD.EUR`.

## Le défaut

`/fund/scorecard` valorise le livre en EUR et le régressait sur `ISDW.L` lu en
dollars. `hit_rate_vs_benchmark`, bêta et alpha mêlaient donc le change au choix
des titres.

## Mesure (2 526 séances, 2016-11-28 → 2026-11-27)

| fenêtre | référence en USD | référence en EUR | écart USD − EUR |
|---|---|---|---|
| 21 séances | −9,85 % | −8,42 % | −1,42 point |
| 252 séances | +11,02 % | +17,19 % | −6,17 points |
| 10 ans | +129,47 % | +121,74 % | +7,73 points |

Corrélation quotidienne entre les deux lectures : 0,897. Écart-type de la
différence quotidienne : 0,458 %.

## Ce que ça tranche

L'écart change de signe selon la fenêtre : aucune correction forfaitaire n'est
possible, il faut convertir séance par séance. On réutilise
`benchmark_eur_levels` (déjà celui de `/portfolio/performance`) avec le fixing
BCE, qui valorise aussi le livre.

## Limites

- Le fixing (14:15 CET) précède la clôture de Londres, comme pour le livre.
- Un jour sans fixing reprend le dernier taux connu côté référence ; le livre,
  lui, n'est pas valorisé ce jour-là, donc la séance n'entre pas dans la
  régression.

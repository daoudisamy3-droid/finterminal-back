# D121 — Un plus bas à 0 dans les bougies hebdomadaires et mensuelles

Mesuré le **dimanche 2026-12-06 à 22:05 UTC**, depuis le pilote local, sur les
lignes du portefeuille, la liste suivie et les indices de `markets_indices`.
Rejouable :

    python -m scripts.measure_bougies_aberrantes --fetch   # relit Yahoo, fige le JSON
    python -m scripts.measure_bougies_aberrantes           # relit le gel

Gel : `docs/phase0/bougies-aberrantes.json`. Critères dans l'en-tête du script,
poussés (`d0ffc772`) avant la lecture. Connu avant de les écrire : les deux zéros de `^KS11`.

## Ce qui est mesuré

| critère | résultat | verdict |
|---|---|---|
| C1 bougies impossibles (prix absent ou à 0, plus haut ou plus bas incohérent) | **2**, `^KS11` en `1wk` et en `1mo` | défaut présent |
| C2 plus haut et plus bas des séances à 0,01 % de ceux de la bougie, hors dividende et division | **1 472 / 1 478** (99,6 %) | passe (99 %) |
| C3 bougie impossible rendue possible par ses séances | **2 / 2** | passe |

Aucune séance quotidienne impossible dans le panel.

## La cause

Marché fermé, Yahoo ajoute à la série de `^KS11` une ligne « en direct » datée du
04/12 dont l'ouverture, le plus haut, le plus bas et le volume valent **0**, la
clôture 5 241,55. La bougie d'à côté était juste (plus bas 5 012,87 sur la
semaine, 5 220,55 sur le mois). `yfinance` (`fix_Yahoo_returning_live_separate`)
fond les deux lignes en prenant le **minimum** des plus bas : 0.

## Règle appliquée

- prix à 0 dans une bougie `1wk` ou `1mo` : plus haut ou plus bas repris des
  séances quotidiennes du seau, `corrected_fields: {"Low": "daily_sessions"}` sur
  cette seule bougie ;
- séances illisibles ou elles-mêmes à 0, dividende ou division dans le seau,
  ouverture ou clôture à 0 : `null`, `"unavailable"` ;
- sinon rien ne change, et aucune requête de plus (une seule dans le cas fautif).

**Amendement écrit après lecture, qui réduit la règle.** Les critères visaient
aussi les bougies incohérentes sans zéro. Un test épinglé a montré `ISDW.L`,
semaine du 2025-01-13 : clôture 50,185 au-dessus du plus haut 50,17, à
l'identique dans la séance du 17. Effacer ce plus haut perdrait une cotation.
Même forme sur `CL=F`, semaine du 2001-12-10. Seul le zéro est donc corrigé ; les
deux bougies du panel sont dans ce cas, les verdicts ne changent pas.

Vérifié par le vrai service, sans cache : `^KS11` rend 5 012,87 et 5 220,55 ;
aucune bougie touchée sur `AIXA.DE`, `EURUSD=X`, `CL=F`, `KO`, `GE`, `^GSPC`,
`^STOXX50E`, `6525.T`, `BHP.AX`, sur un an, 18 ans ou toute la profondeur selon
le titre.

## Limites

- un seul symbole fautif, lu un seul jour : la fréquence du défaut est inconnue ;
- **six bougies possibles sortent de leurs séances** de 0,22 à 3,72 %
  (`^STOXX50E` quatre fois, `6525.T` deux). Laquelle des deux granularités a
  raison n'est pas mesuré ; elles restent servies telles quelles ;
- le quotidien et l'horaire ne sont pas visés : aucun zéro quotidien observé ;
- une série déjà en cache garde son zéro jusqu'à la rotation de sa clé (un jour
  au plus).

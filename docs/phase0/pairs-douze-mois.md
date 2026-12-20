# D228-2 : comparer aux pairs sur douze mois

Protocole écrit et commité **avant** la lecture (§1 à §3) ; les résultats sont
ajoutés après, sans toucher aux seuils.

    python -m scripts.measure_pairs_douze_mois --fetch   # comptes : archive SEC ; cours : Yahoo
    python -m scripts.measure_pairs_douze_mois           # relit le gel et juge

## 1. Le défaut et la règle candidate

`/relative-valuation` compare la société à ses pairs sur leur dernier exercice
clos, alors que D228 sert déjà le multiple sur douze mois prouvés de la société
seule. La règle : pour P/E, P/FCF et EV/EBITDA, une seconde comparaison où la
cible **et** chaque pair sont sur douze mois (`trailing_multiples`, inchangé).

- Jamais de mélange : un pair sans douze mois prouvés sort de cette médiane-là,
  il n'y entre pas avec son exercice.
- Même seuil que l'existant : trois pairs au moins, sinon `null` et sa raison.
- Le P/B n'a pas de flux, donc pas de version sur douze mois.
- La comparaison sur l'exercice ne change pas d'une décimale.

## 2. Panel

Douze titres : les six suivis (`BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`),
`EOG`, `CRWD`, et les quatre cités par l'audit (`GOOGL`, `NVDA`, `PFE`, `KO`).
Leurs pairs sont ceux que la production sert le 2026-12-20. Comptes de l'archive
SEC du 2026-11-23, clôtures Yahoo du jour de la lecture.

## 3. Critères, fixés avant la lecture

| critère | quoi | seuil |
|---|---|---|
| C1 | parmi les cases dont la médiane sur l'exercice est servie, celles dont la médiane sur douze mois l'est aussi | ≥ 80 % |
| C2 | parmi les pairs ayant un multiple sur l'exercice, ceux qui en ont un sur douze mois (ou une raison de signe) | ≥ 80 % |
| C3 | blocs sur l'exercice inchangés | tous |

C1 et C3 tiennent : codé. C2 tombe seul : codé aussi, la perte est écrite. C1
tombe : la comparaison sur douze mois n'est pas servie.

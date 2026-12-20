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

## 4. Résultats (lus le 2026-12-20, règle inchangée)

Gel : `pairs-douze-mois.json` (la réponse du vrai `load_peer_block`, douze titres).

| critère | mesuré | verdict |
|---|---|---|
| C1 | 29 médianes sur 32, **90,6 %** | passe |
| C2 | 190 pairs sur 215, **88,4 %** | passe |
| C3 | `multiples` identique avec et sans fenêtre (test `test_the_fiscal_year_comparison_does_not_move`) | passe |

**Effet** : sur les 25 primes calculables des deux côtés, l'écart médian est de 12,9
points, et deux changent de signe.

| titre | multiple | exercice | douze mois |
|---|---|---|---|
| `EOG` | EV/EBITDA | +25,0 % | +1,1 % |
| `EOG` | P/E | +6,5 % | +14,2 % |
| `GOOGL` | P/E | +1,3 % | −27,2 % |
| `PODD` | P/FCF | −40,0 % | +46,8 % |
| `PFE` | P/E | −17,7 % | −4,8 % |

`PODD`, relu dans les faits déposés : son flux libre passe de 377,7 M$ (exercice 2025)
à 260,0 M$ sur douze mois (exploitation 509,0, investissements 249,0). Une part de la
bascule vient aussi de la LISTE : `BAX` et `TFX` sortent, `GKOS` entre, et la médiane
des pairs tombe de 42,8 à 25,4. C'est pourquoi `peers_left_out` et `peers_used` sont
servis avec la prime.

## 5. Ce que ça ne fait pas

- `PEP` est refusé (`trailing_window_too_old`) : ses cumuls durent 24 et 36 semaines
  (168 et 252 jours), hors des fourchettes de `xbrl_quarters` (170 à 195, 260 à 285).
  Sa dernière fenêtre lue s'arrête en mars. `KO`, à trois pairs, perd donc sa médiane.
  Nombre d'émetteurs touchés non mesuré : D234.
- Les fenêtres ne finissent pas toutes le même jour (`ADBE` le 28/08, ses pairs du
  31/07 au 31/10) : `window_ends` les date, rien n'est recalé.
- L'archive a un mois : `NVDA` et `MPWR` n'ont pas ici la prime sur l'exercice que sert
  la production, des pairs ayant publié un exercice depuis.
- Un élément exceptionnel reste dans le chiffre (`GOOGL`) : D228-3.

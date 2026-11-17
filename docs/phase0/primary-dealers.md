# R55-0 — Positions des primary dealers (NY Fed) : Phase 0

Feuille : P3 · Marchés › Positionnement, « Positions des primary dealers »,
source NY Fed, « hebdomadaire, sans clé ». Rejouable :
`python -m scripts.measure_primary_dealers` (relit le gel) ; `--freeze` relit
l'API de la NY Fed et réécrit le gel.

**Ce document est écrit et poussé AVANT toute lecture de valeur.** Les critères
ci-dessous ne bougent plus après ce commit ; un écart se dit au §5, jamais en
réécrivant le §3.

## 1. La question

La NY Fed publie chaque semaine (formulaire FR 2004) les positions nettes
(long − short) des primary dealers, en millions de dollars, par catégorie de
titre et par maturité. L'API `markets.newyorkfed.org/api/pd/` répond sans clé.
Avant d'écrire une route, il faut savoir :

1. si l'API se lit **à la requête** (comme le positionnement CFTC, client
   caché) ou s'il faut un jeu reconstruit, avec cron, seuil dans `/health` et
   `cron-watchdog` ;
2. sur quelle profondeur une comparaison à l'historique (percentile, comme
   `cftc_positioning`) est honnête : la NY Fed **coupe** ses séries à chaque
   révision du formulaire, et les identifiants changent d'une rupture à l'autre ;
3. si les tranches de maturité **somment** au total servi — sinon on ne peut
   pas les présenter comme une décomposition ;
4. quel poids pèse le bloc servi.

## 2. Ce qui est figé avant la lecture

**Rupture retenue** : `SBN2024` seule (« JUL 2024 AND ON », depuis le
2024-07-03, lu dans `/api/pd/list/seriesbreaks.json`). On ne raboute pas les
ruptures précédentes : leurs identifiants et leurs définitions diffèrent, un
raboutage serait une construction maison.

**Séries retenues** (positions nettes, toutes décrites « LONG − SHORT » dans
`/api/pd/list/timeseries.json`) :

| groupe | identifiants |
|---|---|
| Trésor hors TIPS, total | `PDPOSGST-TOT` |
| Trésor, bills | `PDPOSGS-B` |
| Trésor, coupons par maturité | `PDPOSGSC-L2`, `-G2L3`, `-G3L6`, `-G6L7`, `-G7L11`, `-G11L21`, `-G21` |
| Trésor, taux variable | `PDPOSGS-BFRN` |
| TIPS par maturité | `PDPOSTIPS-L2`, `-G2`, `-G6L11`, `-G11` |
| Agences hors MBS, total | `PDPOSFGS-TOT` |
| MBS d'agence, total | `PDPOSMBS-TOT` |
| Obligations d'entreprise, total | `PDPOSCS-TOT` |
| Municipales, total | `PDPOSSMGO-TOT` |
| ABS, total | `PDPOSABS-TOT` |

Les séries `…C` (« Change From Previous Week ») ne sont pas lues : une
variation se calcule sur les niveaux.

Lecture : `/api/pd/get/{keyid}.json` pour chaque identifiant, trois fois
chacune au gel pour la latence ; le gel garde la dernière réponse.

## 3. Les critères

- **C1 — lecture à la requête** : 200 JSON sur chaque identifiant, et latence
  médiane ≤ 2,0 s par appel (trois essais). Échec → jeu reconstruit, avec ses
  trois gardes.
- **C2 — profondeur** : ≥ 100 observations par série dans `SBN2024`.
- **C3 — régularité** : ≥ 98 % des intervalles entre deux dates successives
  valent 7 jours.
- **C4 — fraîcheur** : dernière date ≤ 14 jours avant la lecture.
- **C5 — identité du Trésor** : `PDPOSGST-TOT` = somme des composantes, à
  2 M$ près (arrondis), sur ≥ 98 % des semaines. Deux hypothèses fixées
  d'avance : **Ha** = bills + sept tranches de coupons ; **Hb** = Ha + taux
  variable. Celle qui tient fixe la décomposition servie ; aucune → les
  tranches sont servies comme lignes séparées, **jamais** comme une
  décomposition du total.
- **C6 — valeurs** : on compte les valeurs non numériques (`*`, vide). Toute
  valeur non numérique est servie `null`, jamais `0` ; le critère tient si
  elles sont ≤ 2 % des observations des séries retenues.
- **C7 — taille** : le bloc type (dernière semaine des 19 séries, variation
  d'une semaine, percentile dans la rupture, plus l'historique hebdo du total
  Trésor sur la rupture) pèse ≤ 30 Ko en JSON compact
  (`separators=(",", ":")`).

**Décision fixée d'avance** :

- C1 à C4, C6 et C7 tiennent → **R55-1** code une route à la requête, client
  caché (comme CFTC), et un outil MCP en lecture ; le percentile se calcule sur
  la rupture `SBN2024` seule, et sa fenêtre est servie avec lui ;
- C1 tombe sur la latence seule → jeu reconstruit, cron, `/health`,
  `cron-watchdog` ;
- C2, C4 ou C6 tombe → R55 se bloque sur la source, avec la mesure.

Descriptif, sans critère : jour de la semaine des dates, plus grande et plus
petite valeur du total Trésor sur la rupture, et le rang de la dernière
semaine.

## 4. Lectures faites avant ce commit

Le 2026-11-17 vers 18:55 UTC : `/api/pd/list/timeseries.json` (1 539
identifiants, tous en `SBN2024`, descriptions seulement) et
`/api/pd/list/seriesbreaks.json` (dates des ruptures). **Aucune valeur n'a été
lue avant ce commit.**

## 5. Résultats

À remplir après le gel.

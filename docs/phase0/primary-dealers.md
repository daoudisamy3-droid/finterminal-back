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

Gel lu le 2026-11-17 à 18:53:59 UTC (`primary-dealers-gel.json`, 19 séries,
trois appels chacune). Sortie : `primary-dealers.json`.

| critère | mesuré | seuil | |
|---|---|---|---|
| C1 lecture à la requête | 57 appels sur 57 en 200 ; pire latence médiane **0,087 s** | ≤ 2,0 s | tient |
| C2 profondeur | **123** semaines par série (2024-07-03 → 2026-11-04) | ≥ 100 | tient |
| C3 régularité | 100 % d'intervalles à 7 jours, tous des mercredis | ≥ 98 % | tient |
| C4 fraîcheur | dernière semaine 2026-11-04, **13 jours** avant la lecture | ≤ 14 j | tient, juste |
| C5 identité du Trésor | Ha : 0/123 (écart médian 35 678 M$) ; Hb : 0/123 (26 930 M$) | ≥ 98 % à 2 M$ | **tombe** |
| C6 valeurs | 0 valeur non numérique sur 2 337 | ≤ 2 % | tient |
| C7 taille | bloc type **4 735 o** en JSON compact | ≤ 30 Ko | tient |

**Décision du §3 : R55-1 code une route à la requête, client caché, comme
CFTC.** C5 tombant, les tranches ne sont **pas** présentées comme une
décomposition des hypothèses Ha ou Hb.

### 5.1 Le libellé du total est faux : il contient les TIPS

Vérifié hors protocole, pour savoir pourquoi C5 tombe : l'écart de Hb est
toujours positif (17 848 à 41 145 M$), et sa médiane, **26 930 M$**, est
exactement la médiane de la somme des quatre tranches de TIPS. Une troisième
hypothèse, **Hc = bills + sept tranches de coupons + taux variable + TIPS**,
tient **123 semaines sur 123 à 0 M$ près**, alors que `PDPOSGST-TOT` se décrit
« EXCLUDING TREASURY INFLATION-PROTECTED SECURITIES (TIPS) ». Le calcul est
dans la sonde (`identity_off_protocol`), il n'entre dans aucun critère.

Conséquence pour R55-1, écrite ici et non dans le §3 : le total servi ne peut
pas porter le libellé de la NY Fed. Deux voies, sans rien fabriquer :

- servir le total **avec le libellé mesuré** (« Trésor, y compris TIPS ») et
  revérifier Hc **sur la semaine servie** à chaque réponse ; si l'égalité casse,
  le total est servi seul, sans décomposition, et l'écart est nommé ;
- ou ne pas servir le total, seulement ses quinze composantes.

R55-1 prend la première : c'est un contrôle de l'identité, pas un calcul de
substitution. Le total « hors TIPS » qu'un lecteur attendrait (Hb) n'est
**pas** servi : la NY Fed ne le publie pas sous ce nom.

### 5.2 L'historique antérieur existe, il n'est pas raccordé

L'API rend sous les mêmes identifiants les semaines **antérieures** à la
rupture : depuis le 2013-04-03 pour 16 séries, 2015-01-07 pour le taux
variable, 2022-01-05 pour les coupons à plus de 11 et 21 ans. Le §2 ne
raboute pas : la NY Fed coupe ses séries à chaque révision du formulaire
(2015, 2022, 2024), et l'identité ci-dessus n'a été vérifiée que sur la
rupture `SBN2024`. Le percentile servi par R55-1 porte donc sur **123
semaines**, et sa fenêtre est servie avec lui. Le gel ne garde que la rupture
(1,2 Mo bruts contre 70 Ko), le nombre de semaines antérieures y est compté.

### 5.3 Ce que la dernière semaine montre (2026-11-04, M$)

| ligne | net | sur 1 sem. | percentile sur 123 sem. |
|---|---|---|---|
| Trésor, y compris TIPS | 467 271 | +14 512 | 75,6 |
| bills | 92 044 | −7 813 | 81,3 |
| coupons ≤ 2 ans | 74 983 | +14 320 | 59,3 |
| coupons 11 à 21 ans | 71 419 | +3 685 | 96,7 |
| TIPS ≤ 2 ans | 28 492 | +2 886 | 100,0 |
| MBS d'agence | 115 529 | −612 | 38,2 |
| obligations d'entreprise | 18 316 | +6 039 | 92,7 |

Plus haut du total sur la rupture : 557 087 M$ (2026-03-25) ; plus bas :
253 768 M$ (2024-10-23). Ce sont des mesures, pas des signaux.

### 5.4 Prix et suite

- **Fraîcheur** : le mercredi est publié le jeudi de la semaine suivante ; à
  la lecture d'un mardi, l'âge atteint 13 jours. Le seuil de C4 (14 jours)
  tient sans marge : R55-1 sert `as_of` et l'âge en jours, jamais une semaine
  présentée comme « cette semaine ».
- **R55-1** : client NY Fed (sans clé, son propre limiteur), route
  `/api/v1/macro/primary-dealers/positions`, outil MCP en lecture, cache de
  quelques heures ; 19 appels par réponse à moins de 0,1 s chacun (ou
  l'appel groupé `/api/pd/get/latest/SBN2024.json`, à mesurer au code).
- **R55-2** : l'affichage dans Marchés › Positionnement, fixture produite par
  la vraie route.

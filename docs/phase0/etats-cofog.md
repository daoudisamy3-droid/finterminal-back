# R149-3 / P25-3 — dépenses des États par fonction (COFOG) : ce que le FMI sert, et si la somme recompose le total

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Spécification : S23 (`docs/parallele/specs.md`). Lot P25, après
R149 (`etats-budget-dette.md`), R149-1 et R149-2.

**Critères écrits AVANT la lecture.** Le premier commit de la branche
`lot/r149-3-cofog` les fige ; ce qui suit « Résultat » est écrit après, et
tout écart entre l'annonce et le fait est déclaré là plutôt que corrigé ici.

## Ce qui est déjà tranché

- R149 : le flux `IMF.STA,GFS_COFOG`, clé
  `<panel>.S13.G2MF.GF01_T+…+GF10_T.POGDP_PT.A` (administrations publiques,
  dix fonctions, % du PIB), sert 27 pays sur 40 avec une valeur récente,
  1972 → 2024 ; manquent l'Inde, le Mexique, l'Arabie saoudite, l'Argentine,
  le Vietnam, les Philippines, la Malaisie, la Colombie et le Bangladesh ; la
  Corée s'arrête en 2010, l'Iran en 2009.
- R149 : « le flux ne sert pas de total » ; la somme des dix fonctions contre
  les dépenses du WEO (`GGX_NGDP`) en 2022 : écart médian 0,35 pt, le plus
  grand 8,97 pt (Afrique du Sud), 27 pays.
- Même panel, même client, même job (`imf_fiscal`) qu'en R149-1 : une
  requête par flux, le panel dans la clé, XML SDMX 2.1.

## Critères, fixés d'avance

- **C1 — couverture** : par fonction, nombre de pays du panel avec une valeur
  en 2022-2024. Le lot sert le flux si la moyenne des dix est d'au moins
  20 pays ; chaque absent est nommé dans la réponse, jamais rempli.
- **C2 — le total existe-t-il ?** Une requête sur la France seule, dimension
  de la fonction LAISSÉE VIDE, liste les codes servis. Si un code de total
  (dépense totale par fonction, `GF_T`, `G2M` ou voisin) est servi, il est
  lu et l'écart se mesure contre lui ; sinon l'affirmation de R149 est
  confirmée et l'écart se mesure contre le WEO, un autre flux.
- **C3 — somme contre total** : pour chaque (pays, année) où les dix
  fonctions sont servies, somme − total ; médiane et maximum en valeur
  absolue, le pays et l'année du maximum. **L'écart est servi, jamais
  corrigé** ; une année où manque une fonction n'a PAS de somme (`null`),
  jamais une somme partielle.
- **C4 — marquage** : attributs de série, de groupe et d'observation servis
  (frontière d'estimation, `STATUS`, ruptures). Aucune frontière → les années
  ne sont pas marquées et c'est dit (`not_marked_by_source`, comme le GDD).
- **C5 — poids** : la réponse d'un pays, tout l'historique, les dix fonctions,
  sous 60 Ko en JSON compact.

## Ce que ce lot ne fait PAS

- Pas les sous-fonctions (GF0101…) ni l'administration centrale seule
  (`S1311`) : le panel mesuré est `S13`, l'ajout d'un autre secteur se
  mesure à part.
- Aucun verdict sur la structure d'un budget, aucune note de pays.
- Aucun écran : route et outil MCP en lecture.

## Résultat

Mesuré le 2027-01-01 à 14:34 UTC, `python -m scripts.measure_r149_3_cofog`
(gel : `etats-cofog.json` ; `--replay` rejoue depuis les réponses gardées dans
`mesures/`). Quatre requêtes, toutes en 200 : COFOG panel (3,48 Mo), France
toutes fonctions (2,22 Mo), total du panel (351 Ko), WEO `GGX_NGDP` (141 Ko).
Édition du jeu : `PUBLICATION_DATE` 2027-01-01 07:46 UTC.

### C1 — couverture : tenu

**28 pays sur 40** ont une valeur en 2022-2024 pour chacune des dix
fonctions (R149 en comptait 27), 29 pour le total. Absents récents, tous
nommés dans la réponse : Inde, Russie, Corée (fonctions jusqu'en 2010, total
jusqu'en 2015), Mexique, Arabie saoudite, Argentine (2004), Vietnam,
Philippines, Malaisie (2001), Colombie (2013), Bangladesh, Iran (2009).
Le parseur du service lit **344 séries sur 34 pays, 8 522 valeurs**.

### C2 — le total existe : l'affirmation de R149 était FAUSSE

La France, fonction laissée vide, sert 240 séries, 82 indicateurs (les dix
divisions, leurs groupes, et trois unités : % du PIB, % des dépenses totales,
monnaie nationale) et **deux codes hors fonctions : `TOTOUT_T` « Total
outlays » et `TOA_T` « Total outlays (adjustment) »** (noms lus dans la liste
`CL_GFS_INDICATOR` du FMI). R149 n'avait interrogé que les dix fonctions,
d'où « le flux ne sert pas de total ».

**Écart à l'annonce, déclaré** : la première lecture de la France a rendu un
jeu VIDE en 200 — la clé `FRA.S13...A` n'avait que cinq dimensions sur les
six du flux (`COUNTRY.SECTOR.GFS_GRP.INDICATOR.TYPE_OF_TRANSFORMATION.FREQUENCY`).
Corrigé dans la sonde (`FRA.S13....A`), épinglé par un test sur la clé du
service. Le total est ensuite lu par une quatrième requête, non annoncée.

### C3 — la somme recompose le total du même flux

| total de comparaison | couples (pays, année) | écart médian | sous 0,05 pt | plus grand écart |
|---|---:|---:|---:|---|
| `TOTOUT_T`, même flux | 760 | **0,00 pt** | **746** | −2,93 pt (Afrique du Sud 1996) |
| `GGX_NGDP`, WEO | 725 | 0,36 pt | 245 | +14,98 pt (Iran 2009) |

Les 14 couples hors tolérance, tous de 2012 ou avant : Afrique du Sud
1996-1999 (−2,1 à −2,9 pt), Russie 2003, 2005, 2006, 2008 (jusqu'à −1,01),
Corée 2009-2010, Chine 2005, Iran 2001, Israël 2012, Singapour 2002 (0,07 à
0,59 pt). **L'écart est servi, jamais corrigé**
(`gap_sum_minus_total`, `sum_matches_total`). Contre le WEO, 2022 : Afrique
du Sud +8,98 pt, Singapour +4,66, Turquie +4,48, Canada −3,33 — c'est l'écart
entre DEUX totaux de deux flux, pas un défaut de la somme ; le WEO reste servi
par `macro_states_fiscal`, jamais sur le même graphique.
**12 années** n'ont pas leurs dix fonctions (Afrique du Sud 2006 : la défense
manque) : elles n'ont PAS de somme (`null`).

### C4 — marquage : aucune frontière, mais deux attributs par observation

Aucun attribut de groupe ne porte une frontière d'estimation (les 21 groupes
décrivent l'unité et la fonction) : `estimate: null`,
`not_marked_by_source`, comme le GDD et IL. Chaque observation porte en
revanche :

- **`NATURE_OF_DATA`** : « A » (4 530), « P » (4 790), « NA » (2 240). Le FMI
  définit le concept (« actual, budget, forecast, provisional, revised ») mais
  **ne publie aucune liste de codes** : texte libre dans la structure
  (`CS_GFS`), et les listes cherchées (`CL_NATURE_OF_DATA` sous trois agences)
  rendent 204. Et « P » ne suit pas l'âge : **toutes** les années 1995-2024
  de l'Autriche, de la France, de l'Allemagne… sont « P ». Le lire
  « provisoire » serait une supposition : **servi tel quel, non traduit**.
- **`BASES_OF_RECORDING_CASH_NON_CASH`** : « AC » (20 450) et « CA » (910) ;
  Indonésie et Corée en « CA », **Singapour passe de l'un à l'autre**. Servi
  tel quel (`recording_basis`), la règle dit que deux bases ne se comparent
  pas sans le dire.
- `DERIVATION_TYPE` « O » partout, `STATUS` « NA » seulement sur des
  observations vides : aucune rupture de série.

Stockés dans une table neuve `imf_fiscal_flags` (même raison que
`imf_fiscal_breaks` : aucune colonne ajoutée à une table déjà en production).

### C5 — poids : tenu

Réponse d'un pays, tout l'historique, à la forme de la route : **23,4 Ko**
au plus (États-Unis), 13,1 Ko pour l'Afrique du Sud — sous 60 Ko.

### Conditions d'usage

`LICENSE` du jeu : « © International Monetary Fund Copyright. All Rights
Reserved », renvoyant aux conditions du FMI (`imf.org/external/terms.htm`),
les mêmes que le WEO, le GDD et IL déjà servis ; citation demandée
(`SUGGESTED_CITATION`), servie dans `attribution`.

### Ce que la mesure change à la ligne de la file

La ligne R149-3 annonçait « le flux ne sert pas de total : l'écart de la somme
au total du WEO s'affiche ». Livré à la place : le total du même flux, la
somme, l'écart et sa concordance ; le total du WEO reste à sa route.

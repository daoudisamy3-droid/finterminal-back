# D235 : le premier trimestre de 16 semaines dans les trimestres des 10-Q

Protocole écrit et commité **avant** la lecture de l'archive et de Yahoo (§1 à
§4) ; les résultats sont ajoutés après, sans toucher aux seuils.

    python -m scripts.measure_trimestre_seize_semaines --protocol 3 --extract   # archive SEC
    python -m scripts.measure_trimestre_seize_semaines --protocol 3             # relit et juge

`--protocol 1` et `2` rejouent les deux premiers, refusés.

## 1. Le défaut

`xbrl_quarters` ne lit un trimestre de 10-Q que s'il dure 80 à 100 jours, six mois
170 à 195, neuf mois 260 à 285. Kroger découpe son année en 16, 12, 12 et 12
semaines : son premier trimestre (111 jours entre les deux bornes) est absent, sans
raison nommée. PepsiCo (12, 12, 12 et 16) a ses trois trimestres, mais ses cumuls
de 24 et 36 semaines (167 et 251 jours) ne sont pas vus : rien ne les recoupe.

## 2. La règle candidate

| | avant | candidate |
|---|---|---|
| trimestre isolé | 80 à 100 j | 80 à 100 j, **ou 105 à 120 j** |
| six mois | 170 à 195 j | **160 à 200 j** |
| neuf mois | 260 à 285 j | **245 à 285 j** |

Deux faits de même fin, l'un de 12 et l'autre de 16 semaines : celui de 12 semaines
est gardé, c'est déjà lui qui sort. Une différence de cumuls reste nommée et jamais
servie, avec sa fourchette inchangée (80 à 100 j). Chaque trimestre servi dira sa durée.

## 3. Ce qu'on compte

Les 5 804 émetteurs du relevé de D228 (archive du 2026-11-23), cinq postes, toutes
les années, règle d'avant et règle candidate dans la même passe.

- **Par le cumul** : un triplet (trois trimestres et leur neuf-mois, par balise) est
  *neuf* si la règle d'avant ne le recoupait pas. Témoin : les triplets déjà recoupés.
- **Par Yahoo** : chaque trimestre de 16 semaines servi et fini depuis mars 2025,
  contre la colonne trimestrielle de Yahoo du même mois. Un poste dont les autres
  trimestres du même titre ne concordent pas tous déjà est une autre définition : il
  ne juge rien. Tolérance du module : 1 %.

## 4. Critères, fixés avant la lecture

| critère | quoi | seuil |
|---|---|---|
| G1 | triplets neufs concordants | au plus 2 points sous les triplets déjà recoupés |
| G2 | nombre de triplets neufs, d'émetteurs | ≥ 30 et ≥ 5 |
| G3 | trimestres de 16 semaines concordants avec Yahoo | ≥ 95 % |
| G4 | nombre de ces trimestres | ≥ 30 |
| G5 | valeur déjà servie qui change | 0 |
| G6 | valeur déjà servie retirée autrement que pour l'échelle de mille | 0 |

Les six tiennent : la règle est codée. G4 tombe seul : G1 et G2 suffisent si G3
tient sur ce qui existe, et le petit nombre est écrit. G1, G2, G3, G5 ou G6
tombe : rien n'est servi de neuf, seule l'absence est nommée. Les retraits pour
échelle sont listés un par un.

## 5. Premier protocole : refusé (lu le 2026-12-20)

    python -m scripts.measure_trimestre_seize_semaines --protocol 1

| critère | mesuré | verdict |
|---|---|---|
| G1 | 973 triplets neufs concordants sur 997, 97,59 %, contre 96,77 % déjà recoupés | passe |
| G2 | 997 triplets, 19 émetteurs | passe |
| G3, G4 | 2 cases sur 3 ; 68 sans colonne du même mois | **échoue** |
| G5 | `PRMB`, flux d'exploitation du 2024-09-30 : 261,6 M$ remplacés par 0 | **échoue** |
| G6 | aucune | passe |

Deux causes. **La règle était trop large** : sur 83 émetteurs à « trimestre long »,
huit seulement coupent vraiment leur année en 16 semaines (`KR`, `ACI`, `AAP`,
`FLO`, `JACK`, `CAVA`, `RRGB`, `ESCA`), et les leurs durent tous 111 jours. Presque
tous les autres n'en ont qu'un : une société née en cours d'année, ou quatre mois de
transition (`VAL`, `IHRT`). **L'appariement était faux** : Yahoo range le 23 mai de
Kroger au 30 avril.

## 6. Second protocole, écrit et commité avant sa lecture

Règle resserrée : le trimestre long dure **108 à 114 jours** et commence au
lendemain d'une **clôture annuelle déposée sous la même balise**. Les cumuls gardent
les fourchettes du §2. Yahoo : la colonne la plus proche, à **35 jours** au plus,
pour le trimestre jugé comme pour les autres trimestres du titre. Les valeurs Yahoo
sont gelées depuis le §5 mais pas lues, sauf trois cases de `JACK` et `NINE` : le
trimestre de `JACK` ne juge donc plus rien, **justes comme fausses**. Yahoo ne garde
que cinq trimestres, donc un seul de 16 semaines par titre : 30 cases au mieux (six
titres, cinq postes), d'où H4.

| critère | quoi | seuil |
|---|---|---|
| H1 | triplets neufs concordants (déjà lu au §5, à une règle près) | au plus 2 points sous les déjà recoupés, ≥ 30 triplets, ≥ 5 émetteurs |
| H2 | trimestre long servi chez un émetteur sans aucun triplet concordant | 0 |
| H3 | trimestres de 16 semaines concordants avec Yahoo | ≥ 95 % |
| H4 | nombre de ces trimestres | ≥ 20 |
| H5 | valeur déjà servie qui change, ou retirée autrement que pour l'échelle | 0 |

Les cinq tiennent : la règle est codée. Sinon aucune valeur neuve n'est servie,
l'absence seule est nommée, et il n'y a pas de troisième protocole sur ces titres.

## 7. Second protocole : refusé (lu le 2026-12-20)

| critère | mesuré | verdict |
|---|---|---|
| H1 | 920 triplets neufs concordants sur 941, 97,77 %, contre 96,75 % ; 18 émetteurs | passe |
| H2 | `MC`, 110 jours en 2014 : l'exercice est coupé par l'introduction en bourse | **échoue** |
| H3 | 12 sur 12 | passe |
| H4 | 12 cases pour 20 : Yahoo n'a pas de colonne assez proche pour 51 autres | **échoue** |
| H5 | aucune | passe |

Conformément au §6, rien n'est codé sur cette lecture, et ces titres ne jugent plus.
`ESCA` sort de la règle à raison : c'est son **deuxième** trimestre qui dure 16 semaines.

## 8. Troisième protocole, écrit et commité avant sa lecture

Seize semaines pleines font **exactement 111 jours** entre les deux bornes ; les sept
émetteurs du §5 n'ont jamais une autre durée, et la période de `MC` en fait 110. La
règle devient : 111 jours, au lendemain d'une clôture annuelle de la même balise.
Elle est jugée sur **d'autres émetteurs** : toute l'archive, moins les 5 804 déjà
lus. Deux témoins, aucun n'est Yahoo :

- le cumul de neuf mois, pour les seuls émetteurs à trimestre de 16 semaines ;
- le **rapport annuel** : jusqu'en 2020 il republiait les trimestres. Même balise,
  mêmes bornes, valeur du 10-K contre valeur du 10-Q. Ce témoin n'a jamais été lu.

| critère | quoi | seuil |
|---|---|---|
| J1 | triplets neufs concordants | au plus 2 points sous les déjà recoupés, ≥ 30 triplets, ≥ 5 émetteurs |
| J2 | trimestres de 16 semaines égaux à celui du rapport annuel (1 %) | ≥ 95 %, ≥ 30 cases, ≥ 5 émetteurs |
| J3 | trimestre long servi sans aucun triplet concordant chez l'émetteur, archive entière | 0 |
| J4 | valeur déjà servie qui change, archive entière | 0 |

Les quatre tiennent : la règle est codée. Sinon aucune valeur neuve n'est servie,
et c'est la dernière lecture de l'archive pour cette question.

## 9. Résultats du troisième protocole (lus le 2026-12-20)

| critère | mesuré | verdict |
|---|---|---|
| J1 | 97,46 % de 276 triplets neufs, 12 émetteurs, contre 95,46 % déjà recoupés | passe |
| J2 | 98 trimestres sur 101 égaux au rapport annuel, 97,03 %, 9 émetteurs | passe |
| J3 | aucun, sur 20 609 fichiers | passe |
| J4 | aucune | passe |

Les trois écarts (CIK 39047 deux fois, 1,3 % ; CIK 877422, 2 %) viennent de trimestres
dont le rapport annuel donne un autre montant ; leur cause n'est pas cherchée.
**Décision : la règle est codée.**

**Le module livré, comparé à l'ancien** sur les 40 émetteurs concernés : 795 valeurs
neuves (toutes des trimestres de 16 semaines), aucune valeur servie qui change ou
disparaît, 3 107 valeurs déjà servies maintenant recoupées par leur cumul (3 011
concordantes, 96 divergentes, donc marquées). Sur 243 témoins : une seule ligne de
plus, sans valeur. Réponse la plus lourde à 80 trimestres : 108 Ko, `days` et
`long_quarter` compris.

## 10. Ce que ça ne fait pas

- Un trimestre de 16 semaines **ailleurs qu'en début d'année** (`ESCA`, deuxième
  trimestre ; `CRAI` en 2010) reste absent : la règle exige une clôture juste avant.
- Un premier trimestre de 17 semaines (118 jours) n'a pas été observé et resterait absent.
- Le quatrième trimestre de `COST` et de `PEP`, long lui aussi, reste nommé sans
  valeur : aucun 10-Q ne le porte.
- L'écran apparie Yahoo à 3 jours près : il ne trouve pas de colonne en face de
  Kroger, que Yahoo range à une autre fin de mois (F159).
- `measure_trimestres_neuf_mois` et `measure_trimestres_pont` lisent les fourchettes du
  module : rejouées aujourd'hui, elles ne redonnent plus leurs nombres de novembre.

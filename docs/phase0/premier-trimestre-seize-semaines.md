# D235 : le premier trimestre de 16 semaines dans les trimestres des 10-Q

Protocole écrit et commité **avant** la lecture de l'archive et de Yahoo (§1 à
§4) ; les résultats sont ajoutés après, sans toucher aux seuils.

    python -m scripts.measure_trimestre_seize_semaines --extract   # archive SEC
    python -m scripts.measure_trimestre_seize_semaines --fetch     # trimestres Yahoo
    python -m scripts.measure_trimestre_seize_semaines             # relit et juge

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

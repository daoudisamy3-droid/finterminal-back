# D210-10 : « Chairman » et « Independent Director » servis comme des personnes, avec la paie de l'année d'avant

Constat, règle et critères écrits le 2026-12-19, après lecture des grilles gelées et des panels de 2022 et 2023, et
**avant** celle du panel neuf. Rejouer : `python -m scripts.measure_administrateurs_deux_exercices`.

## Constat

Le règlement demande un seul exercice d'administrateurs. Quelques sociétés en impriment deux ou trois par personne, la
fonction écrite sous le nom, sur la ligne de l'exercice d'avant. La dette croyait le tableau seulement vide : il est
aussi servi **faux**.

| Titre | Ce qui est servi | Ce que la circulaire dit |
|---|---|---|
| `GRUSF` | « Independent Director », 157 234 $ ; « Former Director », 126 734 $ | la paie 2024 de Stephen Gledhill et d'Abhilash Patel |
| `OPTX` | « Chairman » 0 $, et trois « Director » à 150 000 $ | la paie 2024 des quatre administrateurs |
| `AERG` | « Executive Chairman », 215 000 $ | la paie 2024 de Bradford Adamczyk |
| `AIM`, AgEagle (2023) | rien | quatre et cinq administrateurs |

Sur 2 471 grilles gelées, 12 ont deux exercices, dont une (`IBOC`) détaille les avantages des dirigeants. `NVNO`, `NRXS`,
`RMCO`, `CRMZ` et `NIXX`, où la seconde ligne n'a pas de nom, servent déjà le dernier exercice.

`AMN`, dirigeants : les montants servis sont ceux de l'imprimé, dont le total ne fait pas la somme (voir Résultats).

## Règle

Après toutes les lectures d'administrateurs, pour un tableau qui porte au moins deux exercices différents :

1. Seules les lignes de l'exercice le plus récent du tableau sont gardées, colonne de l'exercice retirée. Le nom est celui
   de la ligne ; si elle n'en porte pas, ou porte une fonction, celui de la ligne plus ancienne juste au-dessus.
2. Le tableau réduit passe par les lectures existantes et n'est servi que s'il est entier : chaque ligne payée est une
   personne et tombe sur son total.
3. Il ne remplace ce qui est servi que si rien ne l'était, ou si une **fonction** était servie pour une personne. Une
   personne déjà servie garde les mêmes montants, sinon rien ne change.
4. Un tableau qui détaille « All Other Compensation » (avantages, cotisations, primes) est celui des dirigeants : refusé.

## Critères

- **C0** : `GRUSF`, `OPTX`, `AERG` ne servent plus aucune fonction pour une personne ; `AIM` et AgEagle servent leurs
  administrateurs du dernier exercice. Montants égaux à l'imprimé.
- **C1** : aucune personne déjà servie ne change de montant ni ne disparaît, sur les grilles gelées et les panels.
- **C2** : panel neuf, chaque tableau gagné ou corrigé est relu contre l'imprimé : bonne personne, bon exercice, bonne
  colonne. Aucune exigence sur le nombre, mais il est dit ; sous cinq tableaux, la preuve est dite mince.
- **C3** : `NVNO`, `NRXS`, `RMCO`, `CRMZ`, `NIXX` et `IBOC` ne changent pas.
- **C4** : moins d'une seconde de plus par circulaire.
- **Refus** : un seul montant d'un autre exercice, d'une autre personne ou d'un dirigeant. Une règle retouchée après
  lecture du panel se juge sur un panel de plus.

Panel neuf : les circulaires gardées sur le disque par D220-5 (2023 à 2026), dont seuls les tableaux de paie contre
performance ont été lus. Celles que les panels de D210-9 contiennent déjà sont retirées.

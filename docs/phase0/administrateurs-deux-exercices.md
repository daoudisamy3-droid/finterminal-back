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

**Panel ajouté** : le premier (867 circulaires) ne contient aucun cas et ne prouve donc que l'absence de dégât. Un panel
**cible** est fixé par une règle de recherche, avant lecture et sans toucher à la règle : les circulaires de 2022 à 2025
où la SEC trouve « Director » suivi de l'exercice d'avant, 50 par an au plus, une par société
(`administrateurs-deux-exercices-panel.json`). C1, C2 et C4 s'y jugent de la même façon.

## Résultats

| Lecture | Circulaires | Tableaux gagnés | Corrigés | Personnes changées | Le plus lent |
|---|---|---|---|---|---|
| grilles gelées | 2 471 | 1 (`AIM`) | 3 (`AERG`, `GRUSF`, `OPTX`) | 0 | 0,12 s |
| panels de D210-9 (2022, 2023) | 504 | 2 (`AIM`, AgEagle) | 0 | 0 | 0,04 s |
| panel neuf (D220-5) | 867 | 0 | 0 | 0 | 0,04 s |
| panel cible (2022 à 2025) | 200 | 3 (`AIM`, AgEagle, SCWorx) | 2 (`OPTX`, Nano Nuclear) | 0 | 0,04 s |

- **C0, C1, C3 et C4 tenus.** Chez `AERG`, le nom perd seulement la virgule qui le finissait.
- **C2 tenu** : cinq tableaux au panel cible, tous relus contre l'imprimé, aucune erreur. Mais deux sociétés seulement y
  sont nouvelles, SCWorx et Nano Nuclear ; les trois autres y sont pour une autre année que celle qui a fait la règle.
- La règle n'a pas été retouchée après l'ouverture du panel neuf. Avant, elle l'a été une fois : « Thomas M. Sauve,
  Director » (`RMCO`) était pris pour une fonction.
- `AMN`, rien à corriger : la somme de l'émetteur est fausse de 10 500 $ (Laughlin 2025, 1 704 243 publiés pour
  1 714 743) et de 30 $ (Scott 2024).
- Production, avant déploiement : `OPTX` sert bien « Chairman » et trois « Director » (circulaire du 2026-11-30).

## Limites

- Une autre forme sert encore des fonctions : le nom seul sur sa ligne, la fonction et les montants dessous, un seul
  exercice. `QTI` (6 lignes sur 6), iSpecimen (8 sur 8), `INNID` (3 sur 3, sans total). Les montants sont les bons, les noms
  manquent. Part en D210-11.
- `AURX` (« Option Equity Awards ») et `QUTX` (aucune paie) restent vides.

# D194-2 : le nom est écrit sous le dernier exercice

Écrit le 2026-12-15, **avant** la retouche et avant la lecture du panel neuf.

## Constat

Dans un tableau de rémunération, le nom est d'ordinaire sur la ligne du dernier
exercice. Trois titres des gels le centrent dans son bloc :

| ligne | `TIPT` |
|---|---|
| *(vide)* | 2025, total 8 215 284 |
| Michael G. Barnes | 2024, total 6 934 324 |
| Chairman and Chief Executive Officer | 2023, total 5 444 695 |
| *(vide)* | 2025, total 10 278 460 |
| Jonathan Ilany | 2024, total 8 993 520 |

edgartools garde la personne en cours devant une case vide. Conséquences, lues au
MCP le 2026-12-15 vers 06:40 UTC :

- `TIPT` : **chaque dirigeant porte la paie 2025 du suivant**. Barnes sort à
  10 278 460 $ ; le même payload (`pay_vs_performance.peos`) lui donne 8 215 284 $,
  et 10 278 460 $ à Ilany. La paie 2025 de Barnes n'est servie nulle part.
- `GS` : même décalage **dans le gel** (118 135 674 $ sous Solomon au lieu de
  118 891 684 $). En production le tableau sort vide, pour une autre cause
  (D195-3) : rien de faux n'y est servi aujourd'hui.
- `PARR` : seul le premier bloc est ainsi écrit. La paie 2025 du directeur général
  manque, et le recollement de D177, qui attend un tableau commençant par son
  dernier exercice, est sauté : « Refining and Logistics » sort comme une personne.

`WSBC`, `WERN`, `MRVI`, `HE`, `GEO`, cités par la ligne de la file : relus en
direct à la SEC le même jour, leurs salaires sont lus, et chaque ligne chiffrée
tombe sur son total (D195-1 et D188 à D191). Il n'y reste que des **noms** mal
coupés, hors de cette étape (D197).

## Règle

Le nom remonte d'une ligne quand **tout** est vrai :

1. la première ligne datée du tableau n'a pas de nom, et aucune ligne au-dessus
   n'en porte un (`HD`, `AES` l'écrivent sur une ligne à part : rien à remonter) ;
2. la ligne sans nom est du dernier exercice du tableau ;
3. la ligne suivante, vides exclues, est de l'exercice juste avant et porte un nom
   qui n'est pas un intitulé.

Sans la condition 1, un tableau rangé du plus ancien au plus récent (`MRVL`,
`NBIX`) donnerait la paie de l'un à la personne suivante.

## Critères (fixés avant lecture)

Comparaison sans et avec la règle, sur tous les tableaux de dirigeants gelés, puis
sur un panel neuf (rangs SEC 3501 à 3700).

- **C1** : aucun montant ni exercice d'une ligne déjà servie ne change, aucune
  ligne n'est perdue ; seuls le nom et l'intitulé d'une ligne bougent, et des
  lignes s'ajoutent.
- **C2** : chaque ligne ajoutée est le dernier exercice du tableau.
- **C3** : aucun couple (nom, exercice) en double, là où la règle joue.
- **C4** : chaque tableau changé est relu à la main contre sa grille. Pour `TIPT`
  et `PARR`, les totaux du directeur général égalent ceux que la circulaire balise
  (`peos`, `peo_total_comp`).
- **Refus** : une seule paie donnée à une autre personne que celle de son bloc, et
  la règle n'est pas appliquée. Elle n'est pas retouchée après lecture du panel
  neuf.

## Résultats (`scripts/measure_nom_sous_annee.py`)

| | gelés | panel neuf (rangs 3501 à 3700) |
|---|---|---|
| tableaux de dirigeants | 1 785 | 70 |
| lignes servies | 18 996 → 18 999 | 522 → 522 |
| tableaux changés | 3 (`TIPT`, `PARR`, `GS`) | 0 |

- **C1, C2, C3 passent** sur les deux. Trois lignes s'ajoutent (la paie 2025 de
  Barnes, Monteleone et Solomon), sept changent de personne.
- **C4 tient** : les dix lignes ont été relues contre leur grille. Barnes
  8 215 284 $ et Ilany 10 278 460 $ égalent `peos`, Monteleone 4 414 054 $ et
  Solomon 118 891 684 $ égalent `peo_total_comp`. `TIPT` et `PARR` relus en
  direct à la SEC rendent la même chose.
- **Limite** : le panel neuf ne porte aucun tableau ainsi écrit. Il prouve
  l'absence d'effet de bord, pas que la forme est couverte partout.
- `GS` reste vide en production tant que D195-3 n'est pas faite ; ses noms seront
  alors justes.

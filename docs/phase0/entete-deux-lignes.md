# D199 : les actions reçues manquent quand l'en-tête tient sur plusieurs lignes

Cause, règle et critères écrits le 2026-12-15, **avant** la retouche et avant de
lire le panel neuf. L'inventaire, lui, vient des tableaux gelés.
Rejouer : `python -m scripts.measure_entete_deux_lignes`.

## Constat

edgartools garde UNE ligne d'en-tête. `ticker_governance("ZBRA")` sert
`stock_awards: null` sur ses 10 administrateurs (220 257 $ publiés pour Linda
Connly) : « Stock » est sur une ligne, « Awards » sur la suivante, « ($)(1) » sur
une troisième. D191 sait empiler ces lignes, mais ne joue que quand **rien** n'est
servi ; ici le tableau sort, avec une colonne en moins et sans le dire.

Sur les tableaux gelés, 117 sortent sans aucune action alors qu'une ligne au moins
ne tombe pas sur son total. Deux familles :

| famille | exemples |
|---|---|
| en-tête sur plusieurs lignes | `ZBRA`, `XYL`, `ARCB`, `BMRC`, `AXTI`, `GVA`, `AGX`, `NSTS` |
| intitulé non reconnu, sur une ligne | « Equity Awards » (`ORI`, `BRKR`, `REI`, `CDP`), « Stock Grants » (`RXO`), « RSUs » (`VTRS`), « Fees Paid in Stock » (`ULH`) |

**Seule la première est traitée ici.** Dans la seconde, « Equity Awards » peut mêler
actions et options : `ROL` y range deux sortes d'actions, `NMRK` publie une colonne
d'options à côté, et rien dans la grille de `AHRT` ou `REI` ne dit ce que la colonne
contient. La servir en « actions » demande de lire la note : ligne à part.

## Règle

Quand une ligne servie ne tombe pas sur son total publié, le tableau est relu avec
ses lignes d'en-tête empilées (celles de D191). La relecture n'est gardée que si :

- toutes les lignes servies sortent encore, sans doublon ;
- une ligne de plus est un autre exercice d'une personne déjà servie, et tombe sur
  son total (**élargi le même soir, avant lecture du panel neuf** : la première
  version exigeait exactement les mêmes lignes et refusait `GVA`, où 10 exercices
  sur 16 manquent) ;
- aucun montant déjà servi ne change ;
- chaque ligne qui gagne un montant tombe sur son total publié (à 2 $ près).

Une seule ligne en défaut, et le tableau reste tel qu'il est servi aujourd'hui.

## Critères

Comparaison sans et avec la règle, ligne à ligne, sur tous les tableaux gelés, puis
sur un panel neuf (rangs SEC 4701 à 5000, absents de tout gel).

- **C1** : une ligne qui tombait sur son total y tombe toujours, aucun de ses
  montants ne change.
- **C2** : aucun tableau ne perd de ligne.
- **C3** : aucun montant non vide ne change, sur aucune ligne.
- **C4** : C1, C2, C3, C5 et C7 tiennent sur le panel neuf.
- **C5** : aucun montant neuf sur une ligne qui ne tombe pas sur son total.
- **C6** : dix tableaux changés, pris à intervalle régulier dans la liste, sont
  relus contre leur grille : chaque montant neuf est dans la colonne de son intitulé.
- **C7** : aucun doublon (nom, exercice) nouveau.
- **Refus** : un montant neuf qui n'est pas celui de la colonne publiée. Aucune règle
  n'est retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_entete_deux_lignes.py`)

| | gelés | panel neuf (rangs 4701 à 5000) |
|---|---|---|
| tableaux | 4 171 | 204 |
| tableaux changés | 82 | 8 |
| lignes qui tombent sur leur total | 33 819 → 34 445 | 960 → 998 |

- **C1, C2, C3, C5 et C7 passent** sur les deux panels, donc **C4** aussi ; la règle
  n'a pas été retouchée après lecture du panel neuf.
- **C6** : dix tableaux pris à intervalle régulier et les huit du panel neuf, relus
  contre leur grille : chaque montant est dans la colonne de son intitulé.
- La règle rend plus que des actions : honoraires, options, autres avantages et
  totaux étaient perdus de la même façon (`PPLI`, `FCAP`, `BMI`). `GVA` retrouve ses
  exercices 2024 et 2023, dix lignes.
- Lu en direct à la SEC avec la chaîne de l'application : `ZBRA` (Connly 220 257 $),
  `M` (Arel 159 992 $), `GVA` (Larkin 7 178 777 $) ; `EOG` et `TTAN`, détenus,
  sortent complets.

## Hors périmètre

- Les intitulés non reconnus sur une ligne, « Equity Awards » d'abord : D208.
- Refusés parce qu'une ligne ne tombe pas sur son total : `ENBP` (un montant publié
  n'est pas lu), `HSTM` (deux colonnes d'honoraires). `FF` n'a pas de colonne « Name »,
  `BC` a un en-tête décalé d'une colonne.

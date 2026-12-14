# D186 — le salaire de Berkshire était servi en prime

Sonde : `python -m scripts.measure_salaire_decale --fetch` (lit la SEC, fige
`salaire-decale-brut.json`), puis sans option (relit tous les gels).

## 1. La cause, lue sur la grille gelée de `BRK-B` avant d'écrire les critères

Le tableau a deux lignes d'en-tête. La seconde (« Salary », « Bonus ») suit des
cellules « Name » et « Year » fusionnées sur les deux lignes : la grille ne les
répète pas, et les deux sous-titres glissent à gauche. « Salary » tombe sous le
nom, « Bonus » sous la colonne des salaires. Le total, écrit
« TotalCompensation » sans espace, n'est pas reconnu.

## 2. Règle candidate R, écrite avant toute lecture sous R

1. Déclencheur : la première ligne sous l'en-tête ne porte que des intitulés de
   colonnes de montants (au moins deux, aucun montant), et le premier est à
   gauche de la colonne « Year » — impossible sans cellules fusionnées.
2. Elle est alors replacée : son premier intitulé vient sous le premier intitulé
   de groupe à droite de « Year ».
3. La lecture replacée n'est retenue que si **chaque** ligne datée qui porte des
   montants tombe sur son total publié (contrôle de D175). Sinon rien ne change.
4. Un en-tête entier « TotalCompensation » est la colonne du total.

## 3. Panel

- **Panel vu** : toutes les grilles déjà gelées dans `docs/phase0/`. `BRK-B` est
  le contrôle et ne juge pas.
- **Panel neuf** : les sociétés de rang 1201 à 1400 de `company_tickers.json`,
  hors celles du panel vu. Ses grilles n'ont pas été lues à l'écriture.

## 4. Critères

- **C0** (contrôle) : sans R, `BRK-B` n'a aucun salaire ; avec R, le directeur
  général sort avec 100 000 $ de salaire, sans prime.
- **C1** : toute ligne dont une valeur change tombe sur son total publié avec R.
- **C2** : aucune ligne perdue ni ajoutée.
- **C3** : toute ligne qui tombait sur son total publié y tombe encore, avec les
  mêmes montants.

## 5. C1 et C2 réécrits APRÈS la lecture du panel vu, avant le panel neuf

La règle 4 a un effet bien plus large que `BRK-B` : « TotalCompensation » collé
laissait le total vide chez beaucoup d'émetteurs, et chez `CRWD` (détenu) le
tableau des administrateurs sortait vide. Deux critères tombent sur le panel vu :

- C2 : 8 lignes d'administrateurs apparaissent chez `CRWD`, qui n'en servait
  aucune. Chacune tombe sur son total publié.
- C1 : une ligne de `MKL` reçoit son total (juste) sans tomber dessus, parce que
  son salaire et sa prime, suivis d'une lettre d'appel de note, restent non lus
  avec ou sans R.

Réécriture, écrite sans avoir lu une grille du panel neuf, qui les juge :

- **C1 bis** : toute ligne qui change tombe sur son total publié, ou bien le
  seul changement est un total jusque-là vide, au moins égal à la somme des
  composantes lues.
- **C2 bis** : aucune ligne perdue ; des lignes ne s'ajoutent que dans un
  tableau qui n'en servait aucune, et chacune tombe sur son total publié.

## 6. Panel neuf : C2 bis tombe. Troisième panel

Sur 168 sociétés (180 grilles, 1 433 lignes) : C1 bis et C3 tenus. C2 bis tombe
chez `VICR` : un sixième administrateur apparaît dans un tableau qui en servait
cinq. Lu sur la grille : ligne publiée, sans jeton de présence, 107 224 $ égal à
son total ; sans total reconnu, il ne restait qu'un montant et la ligne était
écartée. Le critère interdisait trop, mais il n'est pas tenu.

Réécrit avant d'avoir lu le troisième panel (rangs 1401 à 1600), qui le juge :

- **C2 ter** : aucune ligne perdue, et toute ligne ajoutée tombe sur son total
  publié.

## 7. Résultat (2026-12-14)

| | vu | neuf | troisième |
|---|---|---|---|
| grilles | 929 | 180 | 232 |
| lignes | 7 930 | 1 433 | 1 746 |
| lignes dont la somme tombe sur le total, avant / après | 7 136 / 7 289 | 1 351 / 1 366 | 1 505 / 1 505 |
| sociétés dont une ligne change | 13 | 2 (`MMSI`, `VICR`) | 0 |

- **C0 tenu** : `BRK-B` sert 100 000 $ de salaire au directeur général, sans
  prime, total 389 488 $ (2025).
- **C1 bis, C2 ter, C3 tenus** sur les trois jeux.
- `CRWD` (détenu) passe de 0 à 8 administrateurs, `VICR` de 5 à 6.
- Le troisième panel ne contient aucun cas : il ne juge que l'absence de
  régression. Le jury de C2 ter sur une ligne ajoutée reste donc les lignes déjà
  lues (`CRWD`, `VICR`), et il a été écrit après elles.
- Vu en passant, non corrigé (D187) : `MKL` (lettres d'appel de note collées aux
  montants et aux noms), `BRKR` (nom de division servi comme une personne),
  `CGNX` (intitulé servi comme un nom).

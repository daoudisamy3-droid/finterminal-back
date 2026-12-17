# D203-6 : des lignes de paie comptées mais toujours pas lues (Abbott, Eastman)

Causes, règles et critères écrits le 2026-12-17, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_lignes_comptees`.

## Constat

Depuis D203-5, `executive_compensation.rows_not_read` compte les lignes publiées et non
servies. Sur les 2 653 grilles de paie gelées, 41 titres servent une partie de leur tableau.

La relecture de D203-2 (chaque ligne remise sous « Year ») lit déjà ces lignes, montants
justes sous les bons intitulés. C'est l'ADMISSION qui les refuse, pour trois raisons qui se
répètent :

1. **Une colonne du tableau n'est pas lue**, donc aucune ligne ne tombe sur son total : `PJT`
   et `INSP` (« Other »), `MTN` (droits à la plus-value), `ABT` (« SEC Total »), `SIEB` et
   `NEWT` (« Totals »), `USNA`, `REI`, `CERT` (« Equity Awards », servi à côté depuis D208-2).
   La première ligne de chacun est servie avec ce trou, les exercices antérieurs sont tus.
2. **Une personne écrite deux fois sur un exercice**, la seconde vide (`EMN`) : tout est refusé.
3. **« Year » n'est pas à la même distance du salaire dans l'en-tête et dans les lignes**
   (`PHM`, `PEBO`, aucun dirigeant servi) : remettre l'exercice sous « Year » décale le reste.

## Règles

- **R1** : des intitulés de plus à la relecture : « Other » seul, « Totals », « SEC Total », « Options ($) »,
  les droits à la plus-value avec les options (le règlement les met dans la même colonne).
- **R2** : une ligne qui ne tombe pas sur son total est ajoutée quand ce que l'émetteur
  IMPRIME y tombe, colonne non lue comprise, et que chaque montant servi est dans la case où
  une ligne déjà servie porte la même donnée. Elle est servie comme sa voisine : la colonne non
  lue reste `null`, et l'écart au total se voit.
- **R3** : une ligne sans aucun montant, pour une personne et un exercice déjà servis, est ôtée.
- **R4** : la lecture par le rang (D216) joue aussi quand RIEN n'est servi. Sa preuve ne change
  pas : le tableau est servi entier, chaque ligne sur son total, ou pas du tout.
- **R5**, ajoutée APRÈS lecture du premier panel neuf (`EPC`, Edgewell) : elle joue aussi quand
  tout ce qui est servi tombe juste mais qu'une ligne payée est comptée non lue. D'où un second
  panel neuf (rangs décalés), qui seul juge la règle.
- **R2 durcie** après ce second panel (`PWP`, Perella Weinberg) : elle ne joue pas quand deux
  intitulés du tableau tombent dans la même colonne (« Cash Bonus » et « Equity Bonus Awards »,
  tous deux rangés en prime). Le montant déjà servi y est celui des actions ; la règle le
  recopiait sur sept lignes de plus. D'où un troisième panel neuf.

## Critères (fixés avant lecture)

Panel neuf : même tirage que D203-5, moins les circulaires lues par D203-5.

- **C0** : `ABT` sert 16 lignes, chacune sur son total ; `EMN` 13 ; `MTN` 13 ; `PJT` 12 ; `PHM` 16 ;
  `PEBO` 15.
- **C1** : aucun montant déjà servi ne change, aucune ligne payée ne disparaît ; un champ vide
  peut se remplir. Administrateurs identiques.
- **C2** : chaque ligne ajoutée porte les montants publiés, sous le bon intitulé. Relecture à la
  main : toutes sur les titres vus en direct, trois au plus par titre sur le gel.
- **C3** : sur le gel, au moins la moitié des lignes comptées chez les 41 titres servis en partie
  sont retrouvées.
- **C4** : sur le panel neuf, C1 et C2 tiennent ; le nombre de titres qui gagnent des lignes est
  dit, même nul.
- **C5** : aucune lecture au-delà de 12 s (plafond de la route : 18 s).
- **Refus** : un seul montant servi sous un mauvais intitulé. Aucune règle retouchée après
  lecture sans un panel de plus.

## Résultats (2026-12-17)

Règle finale, rejouée sur tout le gel (`lignes-comptees.json`) :

| Critère | Résultat |
|---|---|
| C0 | tenu : `ABT` 16, `EMN` 13, `MTN` 13, `PJT` 12, `PHM` 16, `PEBO` 15 |
| C1 | tenu : aucun montant servi ne change, sur 2 653 grilles et 123 circulaires lues à la SEC ; administrateurs identiques |
| C2 | tenu avec la règle finale ; le deuxième panel l'a d'abord fait échouer (`PWP`, R2 durcie) |
| C3 | tenu : 161 lignes non lues deviennent 61 chez 41 titres (62 % retrouvées) ; 131 lignes ajoutées chez 32 titres |
| C4 | troisième panel neuf : 21 circulaires lues, aucun changement, aucun gain |
| C5 | tenu : 5,2 s au plus |

Les panels neufs, dans l'ordre :

1. 38 circulaires lues, 24 servies, 23 complètes, aucun gain. `EPC` (6 lignes sur 12) donne R5.
2. 25 lues. Gagnent `TGLS` (Tecnoglass, 0 à 15, juste) et `PWP` (4 à 11, refusé : R2 durcie).
3. 21 lues, 14 servies, toutes complètes. `SMR` ne sert aucune de ses 19 lignes, et le dit.

Le rejeu du gel a aussi fait tomber le garde de R2 sur `CMMB` (montants en milliers, sans
séparateur) : corrigé, avec un test.

## Limites

- Le troisième panel prouve l'absence de régression, pas un gain : peu de sociétés ont ce trou.
- Une ligne admise par R2 garde sa colonne non lue à `null` (`AHRT`, `USNA` : « Equity Awards ») ;
  la somme des colonnes est alors sous le total, qui est juste.
- `EPC` 2023 : le total publié (10 157 128) ne fait pas la somme des colonnes (10 517 128, chiffre
  que la même circulaire donne ailleurs). Coquille de l'émetteur, servie telle que publiée.
- **Deux titres servaient déjà des actions sous « prime », et les servent encore** : `CERT`
  (1 799 603 pour Gallagher 2025, case de prime vide) et `PWP` (3 636 553 pour Bednar 2025, dont la
  prime en espèces est de 1 000 000). Versé à D203-7, avec `ROL`, `MC`, `THRY`, `BB`, `SMR` (aucune
  ligne servie), `WS`, `CW`, et `CSBB`, `APH`, `JEF`, `REI`, `FEMY` (une ou deux lignes).

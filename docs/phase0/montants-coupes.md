# D203-25 : trois tableaux de paie vides, et des montants coupés ou mal finis (JAKK, VENU, EDVA)

Causes, règles et critères écrits le 2026-12-19, **avant** de rejouer les gels et de lire le panel neuf.
Rejouer : `python -m scripts.measure_montants_coupes`.

## Constat

Circulaires relues à la SEC avec la chaîne de `3be2a998` : le tableau est trouvé, aucune ligne n'est servie.

| Titre | Pourquoi |
|---|---|
| `JAKK` | « (15,949 » dans une case, « ) » dans la suivante : la baisse de retraite de Kimble en 2025 n'est pas lue, et l'émetteur la compte dans son total |
| `VENU` | « Option and Warrant Awards » n'est pas lu. La file l'attribuait à « 20,000- », qui n'est que chez `DYNR` |
| `EDVA` | « Options » seul n'est pas lu |
| `DYNR` | « 20,000- » n'est pas lu ; et Keough 2025 est imprimé à 751 000 sous des cases qui font 826 000 |
| `NCRA` | « Equity Awards » ne dit pas s'il s'agit d'actions ou d'options ; Jin 2024 est mal additionné |

## Règles

- **R1** : « (15,949 » suivi de « ) » est le montant négatif « (15,949) » ; « 20,000- » est « 20,000 ». La case n'est
  réparée que si la ligne tombe alors, à 2 $ près, sur son dernier montant, le total. Sinon la ligne reste telle quelle :
  le règlement S-K laisse hors du total une baisse de retraite, et un tiret final peut aussi vouloir dire « moins ».
  Vaut pour les dirigeants et les administrateurs.
- **R2** : « Option and Warrant Awards » est la colonne des options, comme « Option/ Warrant Awards ». À la relecture.
- **R3** : « Options » seul aussi, jamais « Options (#) », un nombre de titres. À la relecture.

`_proven_table` juge toujours le tableau entier. `NCRA` reste vide : rien ne tranche.

## Critères (fixés avant lecture)

- **C0** : `JAKK` 6 lignes, `VENU` 6, `EDVA` 6, aucune non lue ; `NCRA` vide. `DYNR` : constaté, pas exigé.
- **C1** : toutes les grilles gelées, dirigeants et administrateurs : aucun montant déjà servi ne change, aucune ligne ne
  disparaît. Un montant ajouté doit faire tomber sa ligne sur son total.
- **C2** : panel neuf de 300 circulaires du printemps 2026, une par société, aucune société des panels de D203-23 et de
  D203-24. Même exigence qu'en C1.
- **C3** : chaque société gagnée ou changée est relue contre son tableau : la bonne personne, colonne, exercice.
- **C4** : aucune lecture des témoins ne dépasse 9 s.
- **Refus** : un seul montant servi faux ou sous un autre nom. Aucune règle retouchée après lecture sans un panel de plus.

## Première passe : R1 refusée telle qu'écrite

C1 a échoué sur `GTHP` (2020) : la case « 12,000 » puis « - » à la ligne empile deux exercices, et R1 y voyait un tiret
final. Ses 193 200 $ d'options étaient servis sans ses 12 000 $ de salaire. R1 exige depuis un tiret **collé** au montant.
Le premier panel ne compte donc plus pour juger R1 : un second, d'autres sociétés, a été lu après.

## Résultat (2026-12-19), règle resserrée

| Critère | Résultat |
|---|---|
| C0 | tenu : `JAKK` 6, `VENU` 6, `EDVA` 6, aucune ligne non lue ; `NCRA` vide ; `DYNR` vide aussi (Keough 2025) |
| C1 | tenu : 5 307 grilles gelées, dirigeants et administrateurs, aucun montant servi ne change. Hors `JAKK`, trois lignes complétées, qui tombent sur leur total |
| C2 | tenu : 300 puis 202 circulaires neuves (la recherche n'en rend pas 300 de plus), aucune en erreur. Une seule change, `ISPR`, déjà dans les gels |
| C3 | tenu : les trois témoins et les trois lignes complétées relus case par case contre leur tableau |
| C4 | tenu : 3 s au plus sur les témoins |

Les trois lignes complétées :

| Titre | Ligne | Ajouté |
|---|---|---|
| `ATI` | Wetherbee 2025 | retraite −3 753 ; la ligne dépassait son total d'autant |
| `ISPR` | Michael Wang 2025 | options −5 537 903 et total −3 183 808 ; le total était absent |
| `FNMA` | Duberstein, administrateur | actions −26 090 ; la ligne dépassait son total d'autant |

**Preuve mince** : le panel qui juge la règle resserrée n'a aucun gain, et R2 et R3 n'ont aucun cas hors de leur témoin.
Les panels et les gels prouvent surtout qu'elles n'abîment rien. « 20,000- » n'a aucun cas servi : `DYNR`, qui l'a fait
écrire, reste vide pour une autre raison.

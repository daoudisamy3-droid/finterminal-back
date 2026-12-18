# D203-24 : cinq tableaux de paie reconnus mais vides (EVFM, SURG, AMTX, ACCS, TSGB)

Causes, règles et critères écrits le 2026-12-19, **avant** de lire le panel neuf et de rejouer les gels.
Rejouer : `python -m scripts.measure_paie_intitules_restants`.

## Constat

Circulaires relues avec la chaîne de `a4d6fc5e` : le tableau est trouvé, aucune ligne n'est servie.

| Titre | Pourquoi |
|---|---|
| `EVFM` | « Retention » à côté de « Bonus » n'est pas lu : 450 000 $ manquent à Pelletier en 2023, tout est refusé |
| `SURG` | « Annual Compensation » est imprimé au-dessus de « Year » : la colonne de l'exercice n'est plus reconnue |
| `AMTX` | « Option/ Warrant Awards » n'est pas lu |
| `ACCS` | le même intitulé ; l'ouvrir seul donnait à Steven Knerr la paie 2014 de Wesley Pollard, pris pour la suite d'un poste |
| `TSGB` | la première personne, toute en tirets, passe dans l'en-tête ; et un salaire de 710 $, sans virgule, n'était pas compté |

Laissé vide : `BBLG` (« Deferred Compensation », rien ne dit si c'est du salaire différé ou un autre avantage).

## Règles

Toutes jouent à la relecture ; R1 et R5 seulement quand rien n'est servi. `_proven_table` juge toujours le tableau entier.

- **R1** : plusieurs colonnes de prime en numéraire (« Bonus », « Retention », « Signing Bonus »…) sont additionnées dans
  la prime, où le règlement S-K les range (article 402(c)(2)(iv)). « Equity Bonus » n'en est pas.
- **R2** : « Option/ Warrant Awards » est la colonne des options.
- **R3** : l'en-tête s'arrête avant un exercice tout en tirets ; « Year » reste l'exercice sous un titre de groupe ; « -1 »
  seul dans une case d'en-tête est un appel de note.
- **R4** : un nom complet juste après une ligne vide, quand les deux lignes d'avant se suivent sans vide, est une personne
  nouvelle et non la fin du poste de la précédente.
- **R5** : la lecture par le rang (D203-21) compte aussi un montant inférieur à mille.

## Critères (fixés avant lecture)

- **C0** : lignes payées `EVFM` 6, `SURG` 7, `AMTX` 8, `ACCS` 6 (dont Pollard 2014 sous son nom), `TSGB` 9, aucune non lue.
  `BBLG` reste vide.
- **C1** : toutes les grilles de dirigeants gelées sont rejouées : aucun montant servi ne change, aucune ligne ne
  disparaît, sauf si la ligne changée était servie sous un autre nom que le sien (R4), relu un par un.
- **C2** : panel neuf, les circulaires de 2023 à 2026 rendues par la recherche plein texte de la SEC (requêtes dans le
  script), la plus récente de chaque société, aucune société des panels de D203-20 et D203-21. Même exigence qu'en C1.
- **C3** : chaque société gagnée ou changée est relue contre son tableau : la bonne personne, colonne, exercice.
- **C4** : le compte des lignes non lues tombe à 0 chez les sociétés gagnées.
- **C5** : aucune lecture ne dépasse 9 s.
- **Refus** : un seul montant servi faux ou sous un autre nom. Aucune règle retouchée après lecture sans un panel de plus.

## Résultat (2026-12-19)

170 circulaires neuves, aucune en erreur, 163 servies après le lot. Aucune règle de dirigeants retouchée après lecture.

| Critère | Résultat |
|---|---|
| C0 | tenu : `EVFM` 6, `SURG` 7, `AMTX` 8, `ACCS` 6 (Pollard 2014 sous son nom), `TSGB` 9, aucune ligne non lue ; `BBLG` vide |
| C1 | tenu : 2 653 grilles gelées rejouées, aucune ne change |
| C2 | tenu : une seule société change, `BTCY` (0 → 4 lignes), par R2 ; aucun montant déjà servi ne bouge |
| C3 | tenu : `BTCY` et les cinq témoins relus case par case contre leur tableau |
| C4 | tenu : 0 ligne non lue chez les six sociétés gagnées |
| C5 | **manqué dans la mesure** : `LIFD` 16,75 s, quatre lectures en parallèle. Lue seule : 8,7 s, contre 10,7 s avec la chaîne d'avant |

Recoupement : la paie 2023 de Pelletier (`EVFM`) est aussi balisée par l'émetteur, 1 520 455 $, le total de la ligne lue.

**Preuve mince hors des témoins** : un seul cas neuf, pour R2. R1, R3, R4 et R5 n'en ont aucun ; le panel et les gels
prouvent surtout qu'elles n'abîment rien. « -1 » n'est retiré que des en-têtes de dirigeants : les tableaux
d'administrateurs n'ont pas été rejoués, et leur lecture ne change pas.

## Restent, vus dans ce panel

- `JAKK` (2026) : « (15,949 » puis « ) » dans la case suivante, une baisse de retraite non lue ; sans elle la ligne 2025 de
  Kimble dépasse son total de 15 949 $ et les six lignes sont refusées.
- `EDVA` (« Options » seul), `NCRA` (« Equity Awards », et une ligne que l'émetteur additionne mal), `DYNR` et `VENU` (cause
  non cherchée).

# D210-11 : « Director (Class II) » servi à la place de Ross Taylor

Constat, règle et critères écrits le 2026-12-19, après lecture des grilles gelées et des panels de D210-10, et **avant**
celle des panels neufs. Rejouer : `python -m scripts.measure_fonction_sous_le_nom`.

## Constat

L'émetteur écrit le nom seul sur sa ligne ; la fonction et les montants sont sur la ligne d'après. Les montants servis sont
justes, mais la personne est perdue. Sur 4 042 lectures (2 471 grilles gelées, 1 571 circulaires), 32 circulaires servent un
nom qui contient une fonction. Trois seulement servent une fonction **seule** ; les autres servent bien la personne,
suivie ou précédée de son titre (« Ruzwana Bashir, Director », « General John M. Keane »).

| Titre | Ce qui est servi | Ce que la circulaire dit |
|---|---|---|
| `QTI` (2026-07-02) | « Chairman of the Board », cinq « Director (Class …) » | Avi S. Katz, John C. Klock, Ross Taylor, Daniel Dickson, James Greene, Zeev Weiner |
| iSpecimen (2025) | cinq « Former Director », trois « Director » | Andrew L. Ross, Steven Gullans, John L. Brooks III… |
| `INNID` | trois « Director », sans total | Mark Berset, John Micek III, Mark Radcliffe, et Charles Pope, absent |

**Piège** : NL Industries et Valhi écrivent « CompX Director Services » puis « Kronos Worldwide Director Services » sous un
nom. C'est la paie d'une filiale, une partie seulement du total. Et un barème écrit « Audit Committee: » puis « Chair ».

## Règle

Posée dans la relecture de D210-10, qui ne joue que si rien n'est servi ou si une fonction l'est :

1. Une ligne payée dont la première case est une fonction **et rien d'autre** prend le nom écrit seul sur la ligne juste
   au-dessus. Une seule ligne payée sans nom au-dessus, ou un « nom » qui est un comité : le tableau est laissé tel quel.
2. Le tableau passe par les lectures existantes et n'est servi que s'il est entier : chaque ligne payée est une personne
   et tombe sur son total. Une personne déjà servie garde ses montants (gardes de D210-10, inchangées).
3. `INNID` ne publie pas de total. Si toutes les lignes servies étaient des fonctions et que la relecture rend les mêmes
   lignes, montant pour montant et dans le même ordre, seuls les noms changent : elle est servie.

## Critères

- **C0** : `QTI` sert ses six administrateurs et iSpecimen ses huit, montants égaux à l'imprimé.
- **C1** : aucun montant déjà servi ne change ni ne disparaît : une ligne corrigée ne change que de nom.
- **C2** : panels neufs, chaque tableau gagné ou corrigé est relu contre l'imprimé. Aucune exigence sur le nombre, mais il
  est dit ; sous cinq tableaux, la preuve est dite mince.
- **C3** : NL Industries, Valhi et les barèmes de comités ne changent pas.
- **C4** : moins d'une seconde de plus par circulaire.
- **Refus** : un seul nom faux, ou un seul montant attribué à une autre personne. Une règle retouchée après lecture d'un
  panel se juge sur un panel de plus.

Panels neufs : (a) les circulaires HTML gardées sur le disque par D203-28, dont les administrateurs n'ont jamais été lus ;
(b) un panel **cible** fixé par une règle de recherche : les circulaires de 2021 à 2025 où la SEC trouve « Name and Position
Fees Earned » ou « Name and Principal Position Fees Earned », 50 par an et par formule au plus, une par société, plus
toutes celles de `QTI` et d'iSpecimen que les panels n'ont pas lues (`fonction-sous-le-nom-panel.json`).

## Résultats

| Lecture | Circulaires | Tableaux de cette forme | Corrigés | Montants changés | Le plus lent |
|---|---|---|---|---|---|
| grilles gelées | 2 471 | 2 | 2 (`INNID`, `QTI`) | 0 | 0,35 s |
| panels de D210-9 et D210-10 | 1 571 | 15 | 1 (iSpecimen) | 0 | 0,31 s |
| panel neuf (a), disque | 751 | 5 | 0 | 0 | 0,89 s |
| panel neuf (b), cible | 39 | 2 | 2 (`QTI` de 2025 et de 2026) | 0 | 0,43 s |

- **C0, C1, C3 et C4 tenus.** Les 23 lignes corrigées distinctes (`QTI` de 2026 paraît deux fois) ont été relues contre
  l'imprimé : bon nom, bons montants. Aucun barème, ni NL Industries, ni Valhi ne change.
- **C2 tenu, preuve mince** : sur 790 circulaires neuves, un seul tableau corrigé est inédit, `QTI` de 2025 (six lignes
  justes). La forme est rare, et la recherche de la SEC n'a rendu que 39 documents au lieu des 500 permis.
- Les autres tableaux de cette forme sont des barèmes, ou des tableaux déjà servis avec le nom des personnes : la
  relecture ne s'ouvre pas, ou est refusée par ses gardes.
- La règle n'a pas été retouchée après l'ouverture des panels neufs. La partie 3 (`INNID`) a été ajoutée avant.

## Limites

- `INNID` : les jetons (« 14,750(2 ») ne sont pas lus, et Charles Pope, qui n'a que des jetons, reste absent. Ce n'est pas
  nouveau, et la société ne publie aucun total qui prouverait une relecture. Non repris.
- NL Industries et Valhi publient la paie société par société, avec une somme sans nom : non mesuré ici.

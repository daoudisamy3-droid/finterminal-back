# D219-6 : un exercice de trop, à la date où un patron est parti (Caterpillar, Credit Acceptance)

Protocole, règle et critères (§1 à §4) écrits le 2026-12-18, **avant** d'ouvrir le panel neuf ; résultat au §5.
Sonde : `python -m scripts.measure_exercice_de_trop --fetch [--neuf]` (lit la SEC, fige), puis sans `--fetch`.

## 1. Ce qui est relevé

Une date est « hors exercice » quand la paie d'un patron y est balisée, mais ni la moyenne des autres dirigeants ni le
rendement pour l'actionnaire. Le gel de D219 en donne dans 23 sociétés (seule la moyenne est regardée ici), toutes ouvertes :

- **Copie** (`CAT`, `VZ`, `FANG`, `CART`, `EIG`, Dycom) : le tableau principal date la paie du 31 décembre, le détail du calcul la redonne
  au jour du départ. Une année de trop, rien ne manque.
- **Patron manquant** (`CACC` 2021 et 2025, TrueBlue 2023, Talkspace 2021 et 2022, Vince) : la ligne principale de l'exercice
  imprime les deux patrons, mais celui qui part y est balisé au jour de son départ. L'exercice en sert un sur deux.
- **Date fausse sur la ligne principale** (CarGurus : 2021-01-21).
- **Rien ne le prouve** : Sanara (la ligne principale imprime un autre montant), Dynatrace et Jones Soda (hors du tableau
  principal), Commonwealth Edison pour une de ses deux dates (la paie d'un patron sous le nom d'un autre).
- **Pas hors exercice** : Integer, Elastic, Pulmatrix, Energous… publient un rendement à cette date ; seule la moyenne des
  autres manque. Le rendement entre donc dans la définition.

## 2. Population

- **Développement** : les 780 circulaires détaillées du gel de D219.
- **Neuf** : toutes les autres sociétés des cadres `ecd` de la SEC. D219 ne les avait pas gardées, parce qu'aucun de leurs
  exercices n'a deux patrons : c'est justement là que le second manquerait. Gel ouvert une fois, règle figée.

## 3. Règle

Pour un montant de patron à une date hors exercice :

1. **La ligne principale le porte** (celle du rendement) : il est rendu à l'exercice de ce rendement. Si le détail donne à la
   même personne un autre montant pour cet exercice, la ligne principale l'emporte (`CACC` : Booth y reçoit la paie de Hegde).
   Si la ligne principale porte elle-même les deux montants, rien ne bouge.
2. **Sinon, c'est une copie** d'un montant de l'exercice que la date coupe (la première clôture qui la suit, à moins d'un an) : même
   montant à 1 $ près, même nom ou aucun nom. Il sort.
3. Sinon il reste où il est. Une date vidée n'est plus servie comme un exercice.

Aucun montant n'est calculé, aucune date n'est devinée.

## 4. Critères

- **C0** : `CAT`, `VZ`, `FANG`, `CART`, `EIG`, Dycom perdent leur ligne de trop et leurs exercices ne changent pas ; `CACC` sert Hegde et Booth en 2025
  (62 567 647 et 27 416 214), Booth et Roberts en 2021 ; TrueBlue Owen et Cooper en 2023 ; Talkspace deux patrons en 2021 et 2022.
- **C1** : aucun montant publié ne disparaît de la fiche, sauf une copie ou un montant que la ligne principale contredit.
- **C2** : chaque circulaire modifiée est relue dans ses lignes de tableau. Une paie rendue au mauvais exercice, une seule
  fois, et la règle est refusée.
- **C3** : les dates hors exercice qui restent sont comptées et nommées.
- Règle retouchée sur le développement seulement, jamais après le neuf.

## 5. Résultat (lecture du 2026-12-18)

| | développement (gel de D219) | neuf (toutes les autres sociétés) |
|---|---|---|
| circulaires lues (en erreur) | 780 (0) | 1 365 (0) |
| dates hors exercice | 20, chez 16 sociétés | 13, chez 10 sociétés |
| dates vidées | 15, chez 12 sociétés | 8, chez 6 sociétés |
| dont sociétés où un patron manquait à son exercice | 3 (`CACC`, TrueBlue, Talkspace) | **5** (Antero, Graham, USANA, LifeStance, Blue Ridge) |
| paies rendues au mauvais exercice | 0 | 0 |

- **C0 tenu**, rejoué par la vraie chaîne du service sur dix circulaires. Antero 2025 sert Rady (12 231 359) et Kennedy (6 687 656) ;
  il ne servait que Kennedy.
- **C1 tenu, avec une réserve** : chez Commonwealth Edison, la copie retirée (Dominguez, 3 388 832) était le seul endroit où ce montant
  s'affichait, parce que l'exercice 2021 y est déjà `null` (`ambiguous_peo` : la société y balise deux montants pour Butler).
- Vince avait ses deux patrons, mais l'un des deux montants manquait à chacun des deux exercices.
- **C2 tenu** : chaque circulaire du neuf modifiée est relue dans ses lignes, et sa ligne principale imprime les deux patrons.
  F&M Bank retrouve son exercice 2023, dont la seule paie balisée était datée du 30 avril ; l'autre (433 237) n'est pas balisée comme celle d'un patron.

## 6. Ce qui reste (C3)

Dix dates hors exercice, chez neuf sociétés, sont laissées où elles sont :

- Sanara 2024-05-31 : la ligne principale donne à l'ancien patron 1 693 865, la somme des deux. Scotts Miracle-Gro 2026-06-26 : deux paies sur la même ligne, **sans
  nom** ; les réunir ferait un exercice contradictoire. Commonwealth Edison 2021-11-14 : la paie de Butler au nom de Dominguez.
- Dianthus 2023 (deux dates), Velo3D 2025 : la ligne imprime tout, mais son rendement n'est pas balisé.
- Dynatrace, Ribbon, Jones Soda, Bally's : balisées hors du tableau principal, sans copie dans un exercice ; pour les trois premières c'est
  un exercice plus ancien que le tableau.

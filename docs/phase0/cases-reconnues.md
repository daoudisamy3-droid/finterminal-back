# D208-6 : un montant lu sous « Stock Awards » va dans la case des actions (NVTS, BKYI)

Règle et critères écrits le 2026-12-19, **avant** d'écrire le code et de lire le panel neuf.
Rejouer : `python -m scripts.measure_cases_reconnues`.

## Constat

Depuis D208-4, `unclassified` porte les montants publiés que la chaîne de lecture a laissés hors de leur case. Le gel de
D208-4 (`montants-sans-case-brut.json`) en compte dont l'intitulé est pourtant l'un de ceux du règlement (Item 402(c)) :

| Titre | Intitulé | Exemple |
|---|---|---|
| `NVTS` | « Stock Awards », « All Other Compensation » | Allexandre 2025 : 4 823 438 d'actions |
| `BKYI` | « Stock Awards », « All Other Compensation » | DePasquale 2025 : 33 750 et 199 |
| `POCI` | « Stock Awards » | Forkey 2026 : 30 002 |
| `ENBP` | « All Other Compensation » | Stauffer 2025 : 43 897 |

Dans le même gel, le classement d'edgartools reconnaît aussi des intitulés qui ne tranchent PAS : « Bonus Awards »
(`KLC`), « Non-Equity Incentive Plan Compensation Annual Incentive Bonus » (`WOR`, la moitié d'un intéressement), « Salary
Compensation Paid in Cash » (`CHCT`, salaire payé pour partie en actions). Suivre ce classement serait faux.

## Règle

Après `add_unclassified`, et sur sa preuve (chaque montant servi se retrouve, le reste fait l'écart au total) : si CHAQUE
montant restant de la ligne porte, en entier, un intitulé du règlement, que sa case est vide et que deux montants ne
visent pas la même, chacun va dans sa case et `unclassified` vaut `null`. Sinon la ligne reste telle que D208-4 la sert.

Tout ou rien : une ligne à moitié rangée ferait passer une part d'un groupe pour le tout.

## Critères (fixés avant lecture)

- **C0** : `NVTS`, `BKYI`, `POCI` et `ENBP` ont leurs cases remplies, et chaque ligne remplie tombe sur son total.
- **C1** : aucun montant déjà servi ne change ; `WOR`, `KLC`, `CHCT`, `PRK` gardent leur `unclassified` à l'identique.
- **C2** : panel neuf, les 480 circulaires de D203-23 que D208-4 n'a pas lues en entier. Chaque ligne remplie est relue
  contre son tableau imprimé : bonne case, bonne personne, bon exercice. Aucun nombre de gains n'est exigé, il est dit.
- **Refus** : un seul montant rangé dans une case qui n'est pas la sienne.

## Résultats (2026-12-19)

488 circulaires lues à la SEC (8 témoins, 480 neuves), aucune en erreur, et 2 653 grilles gelées. Règle non retouchée après
lecture.

| Critère | Résultat |
|---|---|
| C0 | tenu : 19 lignes remplies (`NVTS` 6, `ENBP` 6, `BKYI` 5, `POCI` 2), chacune à 1 $ au plus de son total, relues contre leur ligne imprimée |
| C1 | tenu : aucun montant servi ne change ; `WOR`, `KLC`, `CHCT` et `PRK` gardent leur `unclassified` |
| C2 | **aucun cas neuf** : 462 circulaires neuves sur 480 ont des lignes, aucune n'est remplie. Rien de faux, mais la règle n'est prouvée que sur les quatre sociétés qui l'ont fait naître. Sur le gel, ces quatre-là aussi, et elles seules |

Relu par la vraie route (`--route NVTS BKYI POCI ENBP WOR PRK`) : mêmes cases, mêmes montants, même `rows_off_total`.

## Limites

- **Cinq lignes de ces sociétés restent sous leur total.** Trois parce que l'émetteur additionne mal, donc sans
  preuve : `NVTS` Kinzer 2025 (parts 457 474, total publié 457 747), `BKYI` Sullivan 2024 (325 429 pour 325 179), `ENBP`
  Kitsch 2025 (312 670 pour 312 691). Leurs montants restent à `null`.
- Deux chez `POCI` (Forkey 2025, Traut 2026) : l'en-tête est mal réuni, « Option ($) » n'est pas reconnu. Versé à D203-25.
- La cause première, la chaîne qui laisse ces colonnes vides, n'est pas cherchée : la règle range après coup.

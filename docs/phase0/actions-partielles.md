# D203-8 : une partie des actions servie comme le tout (Universal Electronics, Ruger)

Causes, règles et critères écrits le 2026-12-17, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_actions_partielles`.

## Constat

Compté sur les 2 653 grilles de paie gelées : chez 240 titres, au moins une ligne servie ne tombe
pas sur son total, ou n'en a pas. La plupart sont des additions fausses de l'émetteur, à quelques dollars.
Six titres servent un montant faux ou incomplet :

| Titre | Servi | Publié |
|---|---|---|
| `UEIC` | actions 66 085 (Carnifax 2024) | 119 420 + 66 085, en deux colonnes |
| `RGR` | actions 1 031 300 (Killoy 2024), 5 lignes sur 15 | deux fois 1 031 300 |
| `LFUS` | actions 2 275 057 (Henderson 2025) | 14 545 184 + 2 275 057 |
| `PTRN` | actions 835 488 (Wright 2025), total vide, 3 lignes sur 9 | actions 43 517 460, total 44 352 948 |
| `UNF` | actions justes, 350 040 manquent au total (Sintros 2024) | « Share-Based Awards » |
| `FCNCA` | intéressement 191 869 (Holding 2024) | 9 706 250 ; 191 869 est sa retraite |

Quatre causes :

1. **Deux colonnes d'actions, une seule servie.** D208 sait les réunir, mais ne garde le
   résultat que si CHAQUE ligne tombe sur son total. `UEIC` a deux lignes mal additionnées (740 $ et
   1 000 $), `LFUS` une (9 000 $), et `RGR` une colonne « Profit Sharing » qu'on ne range pas.
2. **Un total pris pour des actions** (`PTRN`) : « With All » et « Without Any Cancelled Stock Awards »,
   sous un « Total » commun.
3. **« Share-Based Awards » à côté de « Stock Awards »** (`UNF`) : ce ne sont PAS des actions. La circulaire
   l'écrit : « We sometimes refer to our SARs herein as "Share-Based Awards" ». Les additionner aurait
   servi des droits à la plus-value comme des actions.
4. **« -0- » pour zéro** (`FCNCA`) n'était pas lu comme un montant, donc la lecture par le rang (D216)
   était refusée.

## Règles

- **R1** : toutes les colonnes d'actions sont réunies, avec toute la chaîne, quand une ligne servie ne
  tombe pas sur son total. Gardé si seules les actions changent, si aucune ligne juste ne bouge, et si
  chaque ligne changée tombe sur son total. À défaut, ce qui manque est UN montant imprimé dans une
  colonne non rangée (`RGR`). Une ligne sur quatre au plus peut rester à côté, si elle s'en rapproche.
- **R2** : rien n'est réuni s'il reste une attribution qu'on ne range pas (`FOXF`, « Elective
  Cash-to-PSU Conversion ») : ce serait de nouveau un morceau servi comme le tout.
- **R3** : « With / Without … Cancelled Stock Awards » sous « Total » sont deux totaux ; D204 garde
  celui qui vaut la somme de la ligne.
- **R4** : « Share-Based Awards » sort dans `equity_awards`, avec son intitulé, sous la condition de
  D208-2 (la ligne tombe alors sur son total).
- **R5** : « -0- » est un zéro.

## Critères (fixés avant lecture)

Deux panels neufs, sans aucun titre gelé ni relu par un lot de paie : `neuf`, le tirage de D203-7 ;
`cible`, les circulaires que la recherche plein texte de la SEC rend pour « Performance Stock Awards »,
« Time-Based Stock Awards » ou « Performance-Based Stock Awards ».

- **C0** : en direct, les six titres servent les montants publiés du tableau ci-dessus ; `RGR` 15 lignes,
  `PTRN` 9 ; les actions d'`UNF` ne changent pas.
- **C1** : sur le gel, aucun montant ne change hors de ces six titres, aucune ligne ne disparaît.
- **C2** : chaque société changée est relue à la main, trois lignes au plus.
- **C3** : sur les deux panels, aucun montant juste ne change ; chaque changement est relu.
- **C4** : sur `cible`, le nombre de tableaux à deux colonnes d'actions est dit, et aucun n'en sert une
  partie comme le tout.
- **C5** : aucune lecture au-delà de 12 s (plafond de la route : 18 s).
- **Refus** : un seul montant servi sous un mauvais intitulé. Aucune règle retouchée après lecture sans
  un panel de plus.

## Résultats (2026-12-17)

Règle non retouchée après la lecture des panels (`actions-partielles.json`) :

| Critère | Résultat |
|---|---|
| C0 | tenu : les six titres en direct, montants du constat ; `RGR` 15 lignes, `PTRN` 9 ; actions d'`UNF` inchangées, 350 040 dans `equity_awards` |
| C1 | tenu : sur 2 653 grilles, seuls les six titres changent, aucune ligne perdue, 16 ajoutées (`RGR` 10, `PTRN` 6) ; 2 471 tableaux d'administrateurs identiques |
| C2 | tenu : les six sociétés relues ; pour `PTRN`, la note 2 confirme que 2023 et 2024 sont des actions |
| C3 | tenu : 73 circulaires neuves lues (13 et 60), aucun changement |
| C4 | tenu, mais mince : 43 des 73 servent des dirigeants, une seule (`SAFT`) publie deux colonnes d'actions, déjà réunies |
| C5 | tenu : 9,7 s au plus |

Écrire la règle a fait apparaître deux pièges, trouvés par le rejeu COMPLET du gel et non par les tests,
avant toute lecture des panels :

- `FOXF` aurait servi deux de ses quatre colonnes d'actions, le défaut même qu'on corrige (d'où R2) ;
- `FCNCA` tombait sur son total avec un intéressement rangé sous « actions » : la somme ne prouvait rien.
  C'est ce qui a montré que la production y servait déjà la retraite en intéressement (R5).

## Limites

- Les panels neufs prouvent l'absence de régression, pas un gain : ce défaut est rare.
- `RGR` : « Profit Sharing » (39 379 $ pour Killoy en 2024) n'est servi nulle part, la somme reste dessous.
- `UEIC` et `LFUS` : trois lignes restent à côté de leur total, l'émetteur additionne mal.
- `FOXF`, `CHCT`, `ALLO`, `VNOM` et `CW` restent sans actions ou avec leur seule colonne « Stock Awards » ;
  `CHCT` paie aussi des salaires et des primes en actions, sous « Salary » et « Bonus ».
- `BKR` : une variation de retraite négative, « (171,000 », sort à `null` et non en négatif.
- **Non corrigé, versé à D203-9** : aucune ligne servie chez `FANG` (16 non lues), `MC` (16), `ROL` (15),
  `ALNT` (13), `OFIX` (8), `VUZI` et `PED` (7), et aucun tableau reconnu chez une vingtaine d'autres.

# D203-15 : un total publié trop haut, et des « RSUs » non reconnues (Health Catalyst, NuScale)

Causes, règles et critères écrits le 2026-12-18, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_total_au_dessus`.

## Constat

Circulaires 2026 lues avec la chaîne de `main` (`e1a033bb`), aucune ligne servie chez l'une ni l'autre.

- **`HCAT`** (13 lignes payées) : tout est lu, colonne par colonne. Une seule ligne fait refuser le
  tableau : Jason Alger 2023, 217 250 + 495 014 + 36 026 + 21 325 = 769 615, pour un total publié de
  823 615 (54 000 $ de plus). `_proven_table` refuse toute ligne SOUS son total, parce que d'ordinaire
  c'est une colonne non lue. Ici chaque montant imprimé est servi : c'est l'émetteur qui se trompe.
- **`SMR`** (19 lignes payées), deux causes : « RSUs ($) (2) » n'est reconnu que lorsqu'un tableau est
  déjà servi (D208), jamais quand rien ne l'est ; et l'appel de note est écrit DEVANT le montant
  (« (6) 38,686 »), ce qui rend la case illisible.

## Règles

- **R1** : une ligne sous son total est admise quand `_read_as_published` la prouve : mêmes cases qu'une
  ligne juste, et chaque montant imprimé est servi. La proportion d'une sur quatre reste exigée. La ligne
  est servie telle que publiée, et `rows_off_total` la compte.
- **R2** : « RSUs », « PSUs » seuls (notes et « ($) » ôtés) sont des actions à la relecture de D203-2 ;
  « RSUs (#) » n'en est pas.
- **R3** : « (6) 38,686 » vaut 38 686. Seulement devant un montant à virgule, et seulement si la case
  était illisible : aucun montant déjà lu ne peut changer.

## Critères (fixés avant lecture)

Deux panels neufs, sans titre gelé ni relu par un lot de paie : `neuf`, le tirage des lots précédents
(60 au plus) ; `cible`, les circulaires 2026 que la recherche plein texte de la SEC rend pour
« Salary RSUs Option Awards » et « RSUs Non-Equity Incentive » (la forme de `SMR`).

- **C0** : en direct, `SMR` sert ses 19 lignes payées, toutes sur leur total (Hopkins 2025 : 4 084 073,
  dont 38 686 d'autres avantages) ; `HCAT` ses 13 (Burton 2025 : 3 991 159 ; Alger 2023 : 823 615), une
  seule hors total ; lignes non lues 0 chez les deux.
- **C1** : sur les grilles de dirigeants gelées, aucun montant servi ne change, aucune ligne ne disparaît.
- **C2** : sur les grilles d'administrateurs gelées, aucun montant servi ne change ; une case vide remplie
  l'est par un montant imprimé, et chacune est relue.
- **C3** : chaque société changée est relue à la main, trois lignes au plus.
- **C4** : sur les deux panels, aucun montant juste ne change ; chaque ligne admise sous son total est relue.
- **C5** : aucune lecture ne devient plus lente que 12 s du fait des règles (`SMR` y était déjà).
- **Second panel, fixé le même jour avant de le lire** : le premier n'a rendu que deux circulaires neuves,
  aucune par la recherche ciblée. `cible_2` : « Bonus RSUs » et « Principal Position Year Salary », 2025 et
  2026, soit une trentaine de petites sociétés, là où un total mal additionné est le plus probable.
- **Refus** : un seul montant servi faux. Aucune règle retouchée après lecture sans un panel de plus.

## Résultats (2026-12-18)

Règles non retouchées après lecture (`total-au-dessus.json`).

| Critère | Résultat |
|---|---|
| C0 | tenu : `SMR` 19 lignes payées (et 5 exercices sans paie, servis vides), toutes sur leur total ; `HCAT` 13 (et 1 vide), Alger 2023 seule hors total ; lignes non lues 0 chez les deux |
| C1 | tenu : 2 653 grilles de dirigeants gelées, aucun montant changé, aucune ligne perdue ; deux sociétés gagnent des lignes |
| C2 | tenu : 2 471 grilles d'administrateurs gelées, aucun changement |
| C3 | tenu : les six sociétés changées sont relues ci-dessous |
| C4 | tenu, **mais faible** : 15 circulaires neuves seulement (2, puis 13), aucune lecture n'y change. Pas de régression, pas de preuve de gain hors du gel |
| C5 | tenu : la plus lente est `CMTL` (7,0 puis 9,6 s, machine chargée), non touchée ; `SMR` passe de 9,8 à 2,2 s, les relectures suivantes n'ayant plus lieu |

**Relu contre ce que l'émetteur imprime** :

- `SMR` : Hopkins 2025, 632 615 + 2 899 987 + 512 785 + 38 686 = 4 084 073 (montant balisé).
- `HCAT` : Burton 2025, 525 000 + 3 444 040 + 22 119 = 3 991 159 (montant balisé).
- `NEE` (NextEra, 11 → 12 lignes) : la paie 2023 de John Ketchum manquait, son salaire étant tapé
  « 1,575.000 ». 1 575 000 + 10 568 909 + 2 599 993 + 4 636 800 + 811 026 + 399 396 = 20 591 124, au
  dollar près, et c'est le montant balisé. Elle était refusée parce que le total d'un AUTRE dirigeant
  (Sieving 2023) dépasse ses cases de 50 001 $ chez l'émetteur.
- `PED` (8 lignes, 0 avant) : Schick 2024 est publiée 1 000 $ au-dessus de ses cases ; les sept autres sont justes.
- `TXMD` (4 lignes, 0 avant) : Walker 2024 est publiée 50 000 $ au-dessus de ses cases ; les trois autres sont justes.
- `AQMS` (gel, 6 lignes, 0 avant) : Cotton 2024 est publiée 6 000 $ au-dessus ; les cinq autres sont justes.

## Limites

- Une ligne admise sous son total est servie telle que publiée : `rows_off_total` la compte, rien ne dit
  laquelle des cases l'émetteur a mal tapée.
- Un test de D203-11 (`OFIX`, 92 $ sous le total) encodait l'ancienne décision, tout refuser. Il est changé
  exprès : aucune colonne n'y est oubliée. La garde est reprise par le même cas avec une colonne non lue.
- Un second test (D203-2) refusait de même 48 000 $ manquants, au nom de `GERN`, « peut-être une colonne ».
  Relu en direct sur ses circulaires de 2024 à 2026 : `GERN` imprime toutes ses colonnes, c'est son total qui
  est trop haut (Eid 2024, 556 250 $), et ses lignes étaient déjà servies par une autre lecture, inchangées
  ici. Le cas est changé, et la garde reprise avec 48 000 $ imprimés sous un intitulé inconnu.
- L'intitulé de Schick garde son appel de note (« Officer# »).
- **Versé à D203-16** : `ESCA` (une colonne « Director Fees » chez un dirigeant), `VUZI`, `CMTL`, les huit
  titres sans tableau trouvé, sept titres des panels neufs au compte `null`, et le compte `rows_not_read`
  qui saute une ligne au salaire égal au total (`TXMD` disait 2 pour 4).

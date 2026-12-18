# D203-15 : un total publié trop haut, et des « RSUs » non reconnues (Health Catalyst, NuScale)

Causes, règles et critères écrits le 2026-12-18, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_total_au_dessus`.

## Constat

Circulaires 2026 lues avec la chaîne de `main` (`e1a033bb`), aucune ligne servie chez l'une ni l'autre.

- **`HCAT`** (13 lignes payées) : tout est lu, colonne par colonne. Une seule ligne fait refuser le
  tableau : Jason Alger 2023, 217 250 + 495 014 + 36 026 + 21 325 = 769 615, pour un total publié de
  823 615 (54 000 $ de plus). `_proven_table` refuse toute ligne SOUS son total, parce que d'ordinaire
  c'est une colonne non lue (`GERN`). Ici chaque montant imprimé est servi : c'est l'émetteur qui se trompe.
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

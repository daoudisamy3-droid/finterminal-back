# D203-7 : des actions servies comme une prime (Certara, Perella Weinberg)

Causes, règles et critères écrits le 2026-12-17, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_actions_en_prime`.

## Constat

Compté d'abord sur les 2 653 grilles de paie gelées : chaque montant servi est replacé sous
l'intitulé imprimé au-dessus de lui. Cinq titres servent un montant sous un mauvais intitulé,
pas deux (`PWP` n'est pas dans le gel) :

| Titre | Servi | Publié |
|---|---|---|
| `CERT` | prime 1 799 603 (2025) | case de prime vide ; c'est « Equity Awards » |
| `CPHI` | prime 16 000 (2025) | « All Other Compensation » |
| `SXTP` | prime 24 175 (2024) | « Stock Bonus » ; la prime en espèces est de 20 000 |
| `BEAT` | prime 55 080 (2025) | « Equity Bonus in lieu of Cash » ; en espèces, 128 520 |
| `NDSN` | intéressement 559 095 (2024) | la retraite d'à côté ; l'intéressement est de 925 721 |

Quatre causes :

1. **Une colonne qu'on ne range pas n'arrête pas la lecture de sa voisine** (`CERT`, `CPHI`).
   La case vide prend le montant d'à côté, et la somme tombe sur le total : rien ne le signale.
2. **Une prime en actions est classée en prime** (`SXTP`, `BEAT`, `PWP`) : de deux colonnes
   « bonus », la dernière gagne.
3. **Une ligne juste par hasard bloque la correction des fausses** (`NDSN`) : en 2023
   l'intéressement d'un dirigeant est un tiret, la retraite d'à côté le remplit, la somme ne
   bouge pas, et la lecture par le rang refusait de toucher une ligne qui tombe sur son total.
4. **Un tableau à « Equity Awards » ne tombe jamais sur son total** tant que la colonne n'est
   pas lue, donc aucune relecture n'est admise (`THRY`, aucune ligne servie sur 15).

## Règles

- **R1** : un intitulé non reconnu, entre « Year » et « Total », borne le bloc de la colonne
  d'avant. Son montant compte dans le contrôle de la somme, il n'est servi nulle part.
- **R2** : un intitulé qui commence par « Equity Bonus », « Stock Bonus » ou « Share Bonus »
  n'est pas la prime. Il sort dans `equity_awards`, avec son intitulé publié, sous la
  condition de D208-2 : la ligne tombe alors sur son total.
- **R3** : la lecture par le rang peut déplacer les montants d'une ligne juste, jamais les
  changer, si au moins autant de lignes fausses sont corrigées avec elle.
- **R4** : quand une ligne payée manque, le tableau est relu AVEC ses « Equity Awards ». Il est
  gardé si chaque ligne tombe sur son total, si aucune ne manque, et si aucun montant servi ne
  change. La colonne est ensuite retirée et servie à part, comme avant.

## Critères (fixés avant lecture)

Panel neuf : même tirage que D203-6, moins les circulaires lues par D203-6.

- **C0** : en direct, `CERT` sert 13 lignes et aucune prime pour Gallagher en 2025 ; `PWP` sert
  1 000 000 de prime pour Bednar en 2025 ; `THRY` sert 15 lignes.
- **C1** : aucun montant servi ne change, sauf ceux des titres ci-dessus et de ceux que le
  même défaut touche, chacun relu à la main. Aucune ligne payée ne disparaît. Administrateurs
  identiques.
- **C2** : chaque montant ajouté ou déplacé est sous l'intitulé que l'émetteur imprime :
  toutes les sociétés relues à la main, trois lignes au plus par société.
- **C3** : sur le gel, les cinq titres du constat ne servent plus aucun montant mal rangé.
- **C4** : sur le panel neuf, C1 et C2 tiennent ; le nombre de titres touchés est dit, même nul.
- **C5** : aucune lecture au-delà de 12 s (plafond de la route : 18 s).
- **Refus** : un seul montant servi sous un mauvais intitulé. Aucune règle retouchée après
  lecture sans un panel de plus.

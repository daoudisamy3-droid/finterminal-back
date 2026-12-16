# D208-2 : « Equity Awards », une colonne qui ne dit pas si ce sont des actions ou des options

Constat, règles et critères écrits le 2026-12-16, **avant** la retouche et avant de lire
le panel neuf. L'inventaire, lui, vient des tableaux gelés.
Rejouer : `python -m scripts.measure_attributions_non_precisees`.

## Constat

5 154 tableaux gelés, 233 dont une ligne au moins reste sous son total publié. Une
vingtaine le doivent à une colonne d'attributions dont l'intitulé ne tranche pas :
« Equity Awards » (`ORI`, `BRKR`, `REI`, `USNA`, `CACC`, `AHRT`, `ROL`, `NMRK`, `BGC`,
`HPK`, `NIQ`, `ANNA`, `MDRR`, `RCMT`), « Equity-Based Awards » (`EPD`, `CDP`, `MRBK`),
« Equity Compensation Awards » (`EFC`), « Equity Grant » (`DNUT`), « Stock
Compensation » (`GALT`, `ORN`, `AATC`), « Service-Based » et « Performance-Based Awards »
(`GLPI`), « Time-Based » et « Performance-Based Equity Awards » (`REPX`).

## Règles

- **R1** : le montant est servi dans un champ neuf, `equity_awards`, avec l'intitulé
  publié dans `equity_awards_titles` (une liste : deux colonnes sont servies par leur
  somme). Ni `stock_awards` ni `option_awards` ne le reçoivent.
- **R2** : l'intitulé ENTIER est reconnu, notes et « ($) » ôtés. Un « # », « non-equity »
  ou « incentive » n'est jamais une attribution. « Awards » seul non plus : c'est souvent
  la seconde moitié d'un intitulé coupé (« Stock » au-dessus, `SHO`, `NVTS`, `POCI`).
- **R3** : ligne à ligne, le montant n'est servi que si la ligne ne tombait pas sur son
  total publié et y tombe avec lui, à 2 près. Sinon `null`.
- **R4** : la lecture est faite à côté ; aucune colonne déjà servie ne peut changer.

## Critères

Sur tous les tableaux gelés, puis sur un panel neuf (rangs SEC 6301 à 6700, absents de
tout gel, non lu avant la retouche).

- **C0** : `ORI`, `BRKR` et `EPD` portent un montant sur chaque ligne payée en
  attributions.
- **C1** : aucun montant déjà servi ne change, sur aucune ligne.
- **C2** : chaque montant neuf est écrit tel quel dans la grille, ou est la somme de deux
  cases de la même ligne quand deux intitulés sont retenus.
- **C3** : chaque intitulé retenu est nommé ; aucun ne dit « actions » seules, « options »
  seules, ni numéraire.
- **C4** : un tableau où seule une partie des lignes gagne un montant est nommé et relu.
- **Refus** : un montant neuf qui n'est pas celui de la colonne publiée. Aucune règle n'est
  retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_attributions_non_precisees.py`, 2026-12-16)

| | gelés | panel neuf (rangs 6301 à 6700) |
|---|---|---|
| tableaux | 5 154 | 156 |
| tableaux qui gagnent un montant | 25 | 1 (`NIXX`) |
| lignes qui tombent sur leur total | 39 558 → 39 701 | 618 → 622 |

- **C0 non tenu pour `EPD`** : `ORI` 13 lignes sur 13 et `BRKR` 9 sur 9, mais `EPD` 0 sur 14.
  Son salaire, intitulé « CashSalary », n'est pas lu non plus : la ligne ne peut pas tomber
  sur son total, et R3 refuse. Le critère était mal choisi, la règle n'a pas été assouplie.
- **C1 et C2 tenus** sur les deux panels : aucun montant servi ne change, chaque montant neuf
  est dans la grille.
- **C3 tenu** : les intitulés retenus sont dans le JSON (`C3_gained`). Retouche après le
  premier passage, avant le panel neuf : la lettre du règlement (« (e) ») est ôtée de
  l'intitulé servi.
- **C4** : six tableaux gagnent une partie de leurs lignes. Chez quatre, les autres n'ont pas
  de total lu ; chez `USNA` (Hekking 2025), les cases publiées font 100 $ de moins que le
  total publié, et l'attribution reste à `null` ; chez `HPK` (Jack Hightower 2023), l'écart
  n'a pas été relu.
- **Lu en direct à la SEC** par la chaîne de l'application, jusqu'au payload : `ORI`, `BRKR`,
  `AHRT` (dirigeants) portent leur attribution ; `AAPL` est inchangé.

## Limites

- **Un seul cas sur le panel neuf** : il montre surtout l'absence de casse.
- Restent vides, en D208-3 : les administrateurs d'`AHRT` (l'en-tête dit « Directors » et non
  « Name », vu après la lecture du panel neuf, donc la règle n'a pas été retouchée), `EPD`
  (salaire, et administrateurs), les dirigeants de `ROL` sur le gel (« Equity Awards »
  coiffe « RSA » et « PSU », qui sont des actions ; en direct, aucun dirigeant n'est servi),
  `CMMB` (unité dans l'intitulé), `JBHT` (« Restricted Share or Stock Option Awards »),
  « Awards » seul (`GRML`, `FEMY`, `ARCT`).
- Un tableau que seule la lecture de D210 trouve doit tomber sur ses totaux pour être servi :
  avec une colonne « Equity Awards », il reste absent.

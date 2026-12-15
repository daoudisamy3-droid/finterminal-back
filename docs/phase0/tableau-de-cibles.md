# D201 : un autre tableau est lu à la place du tableau de paie

Causes, règles et critères écrits le 2026-12-15, **avant** la retouche et avant la
lecture du panel neuf. Rejouer : `python -m scripts.measure_tableau_de_cibles`.

## Constat

`ticker_governance("CRUS")` sert `executive_compensation.rows: []` (relu au MCP le
2026-12-15 vers 10:05 UTC). edgartools s'arrête à la première mention du « Summary
Compensation Table » et choisit parmi les dix tableaux suivants : chez `CRUS`, celui
des salaires et primes **cibles**.

Sur les 2 222 titres gelés avec une grille de dirigeants, **128** ont une grille qui
n'est pas le tableau de paie et ne rend aucune ligne. Leurs circulaires relues à la SEC
avec la chaîne exacte de l'application : **93 sont déjà servies** (la seconde lecture de
D191 retrouve le vrai tableau sous son titre, chaque ligne tombe sur son total) et **35
restent vides**. Dans ces 35, le vrai tableau existe ; il est refusé ou pas vu :

| cause | titres |
|---|---|
| une ligne d'exercice entièrement en tirets fait refuser tout le tableau | `AIRO`, `OLMA`, `SAIL`, `SHOE` |
| un appel de note seul, « (6) », tient la case du nom et la ligne n'est pas lue | `CRUS` |
| le titre est « … for Fiscal Year Ended December 31, 2025 » | `NRG` (avec une ligne de tirets) |
| le titre est écrit DANS le tableau, qui n'est donc pas « après » lui | `ISTR`, `BCTF` |
| autres causes, hors de ce lot (D203) | les 27 autres |

## Règles

Elles ne jouent que dans la seconde lecture de D191, donc **seulement quand la lecture
actuelle ne rend aucune ligne**. Le contrôle de D191 reste entier : chaque ligne payée
tombe sur son total publié, et aucune ligne portant des montants ne manque.

- **R1** : une ligne lue sans aucun montant ne fait plus refuser le tableau. Elle est
  servie comme publiée, tous montants à `null` (comme `TSLA`, D195-3).
- **R2** : une case de nom qui ne porte qu'un appel de note est vide.
- **R3** : « for (the) fiscal year(s) ended <date> » fait partie du titre.
- **R4** : un titre écrit dans un tableau désigne aussi ce tableau. Écrite « désigne
  d'abord » avant la mesure, **resserrée après le premier panel neuf** (voir `BCAL`) :
  ce tableau n'est essayé qu'en dernier.

## Critères (fixés avant lecture)

Comparaison sans et avec les règles, sur les 128 titres, puis sur un **panel neuf** : les
titres des gels pour lesquels edgartools ne trouvait aucun tableau de dirigeants
(749, jamais regardés pour ces règles), un sur cinq dans l'ordre alphabétique.

- **C0** : `CRUS`, `NRG`, `AIRO`, `OLMA`, `SAIL`, `SHOE`, `ISTR`, `BCTF` sont servis, et
  chaque ligne payée tombe sur son total.
- **C1** : aucun titre déjà servi ne change, ni en lignes ni en montants.
- **C2** : chaque tableau gagné est relu contre sa circulaire : c'est bien le tableau de
  paie de la société, les exercices sont ceux publiés, aucun nom n'est un intitulé.
- **C3** : pour chaque titre gagné dont la réponse porte `pay_vs_performance`, le total du
  dirigeant principal est le même dans les deux blocs. Arbitre indépendant : il est balisé
  par l'émetteur, pas lu dans le tableau.
- **Refus** : un montant servi qui n'est pas une case publiée, ou un tableau gagné qui
  n'est pas le tableau de paie. Aucune règle n'est retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_tableau_de_cibles.py`)

| | 128 titres vus | panel neuf | second panel neuf |
|---|---|---|---|
| circulaires lues | 128 | 152 | 152 |
| dirigeants servis, avant → après | 93 → 101 | 36 → 42 | 39 → 41 |
| administrateurs servis | 115 → 115 | 57 → 57 | 58 → 58 |
| lignes payées hors de leur total | 0 | 0 | 0 |

- **Le critère C1 est tombé une fois, et la règle a été resserrée.** Au premier passage,
  `BCAL` perdait un dirigeant servi : son tableau est coupé en deux pages, chacune sous
  son propre titre, et R4 servait la première moitié (3 dirigeants) à la place de la
  seconde (1). R4 ne joue plus qu'en dernier, `BCAL` ne change plus. Une règle retouchée
  après lecture ne peut pas être jugée sur le même panel : les titres `[1::5]` de la même
  liste, jamais lus, forment le **second panel neuf**, et le gel entier a été relu.
- **C0 passe** : les huit titres sont servis (`CRUS` 13 lignes, Forsyth 2026 :
  10 769 395 $ ; `NRG` 13).
- **C1, règle resserrée** : aucun montant ne change. `ORBS` gagne une ligne, l'exercice
  2024 de Kevin O'Donnell que sa circulaire publie en tirets : même tableau, servi par
  D195-3 sans cette ligne et maintenant avec elle.
- **C2 passe** : les seize tableaux gagnés sont bien le tableau de paie. Les huit de C0 sont
  comparés à leur grille brute. Les huit jamais regardés (`HUBS`, `TR`, `IPAR`, `VVX`, `URG`,
  `BETRF`, `FIBK`, `TG`) sont relus dans leur circulaire : tous les montants d'une ligne servie
  sont sur une même ligne publiée. `BETRF` empile deux exercices par case, ses quatre lignes
  payées sont vérifiées à la main.
- **C3** : le total balisé du dirigeant principal est retrouvé chez 12 titres sur les 13
  qui en balisent un. L'exception est `NRG`, dont le tableau publie 21 788 422 $ pour 2025
  (la somme de ses cases) et la balise 20 131 942 $ ; 2024 concorde (5 463 154 $).
  L'écart est dans la circulaire, sa cause n'a pas été cherchée. `AIRO`, `BCTF` et `BETRF`
  ne balisent rien.

## Hors périmètre : 27 titres restent vides (D203)

- `PEP` publie des sous-totaux d'intéressement, `EG` deux colonnes d'actions, `MARA` et
  `GTLB` des « Equity Awards », `NNE` des « RSUs » ;
- `ESE`, `GABC`, `PKG`, `UBSI`, `FBRT` empilent leurs exercices dans une case ;
- `KEX`, `PBH`, `SRI` n'ont pas de colonne d'année ou de nom titrée, `RPAY` n'a pas de titre ;
- `BW`, `CWT`, `CHE`, `NWL`, `GERN` : des lignes ne sont pas lues ou sont mal lues ;
- chez `LE`, `ARWR` et `ATNI`, le total publié lui-même ne tombe pas sur ses cases (écarts
  de 20 000, 200 000 et 45 000 $) : le contrôle refuse tout le tableau pour une ligne ;
- `GPN`, `PATK`, `MAGN`, `PURR`, `RLMD` : cause à chercher.

`BCAL` ne sert qu'un dirigeant sur quatre : son tableau tient sur deux pages.

# D203-20 : un tableau de paie sans titre, annoncé par une phrase, n'est pas lu (NTRB, MDBH, PANL, BNKK)

Cause, règle et critères écrits le 2026-12-18, **avant** de lire le panel.
Rejouer : `python -m scripts.measure_tableau_annonce`.

## Constat

Circulaires relues avec la chaîne de `main` (`235f7beb`) : aucune ligne servie, aucun tableau reconnu.

| Titre | Ce que l'émetteur écrit au-dessus du tableau |
|---|---|
| `NTRB` | une phrase de portée (« … collectively as our “named executive officers” ; ») |
| `MDBH` | « Our named executive officers for the years ended … are (in thousands): » |
| `PANL` | « The following table sets forth the total compensation for the fiscal years ended … » |
| `BNKK` | une phrase de portée, aucun titre |
| `ITP` | « The following compensation table summarizes … » ; et le **même** tableau pour ses administrateurs |

`NTRB` a deux autres causes : « Option/ Awards(1)$ » n'est pas reconnu, et l'émetteur additionne mal une ligne
(Sheridan 2024 : 295 110 de cases pour un total imprimé de 285 110). `MDBH` écrit « Shares » pour les actions.

## Règle

- **R1** : quand **aucun** passage de la circulaire n'est un titre de tableau de paie, un tableau est reconnu à ses
  intitulés (nom, exercice, salaire, total). Écarté si la phrase du dessus parle d'administrateurs sans parler de
  dirigeants (`ITP`), ou si elle ou l'en-tête dit une paie cible, réalisée, pro forma ou supplémentaire.
- **R2** : à la relecture seulement (`_NEAR_TITLES`), « Option/ Awards » est une colonne d'options et « Shares » une
  colonne d'actions.
- **R3** (après le premier panel) : un nom servi sur le dernier exercice est une personne, jamais la suite d'un poste.
- **R4** (après le premier panel) : « in thousand », au singulier, dit aussi des milliers.
- **R5** (après le second panel) : « Advisor » est un mot de fonction.
- Les gardes ne bougent pas : chaque ligne sur son total publié ; une ligne que l'émetteur additionne mal ne passe que
  si la ligne imprimée le prouve (`_proven_table`). Chaque nom est une personne.

## Critères (fixés avant lecture)

- **C0** : `NTRB` 8 lignes dont une hors total (Sheridan 2024, telle que publiée), `MDBH` 6, `PANL` 6, `BNKK` 7 ; `ITP` ne
  sert pas ses administrateurs comme des dirigeants.
- **C1** : R1 ne touche pas une circulaire qui a un titre (par construction). Les grilles gelées où paraît un intitulé de
  R2 sont rejouées avant et après : aucun montant servi ne change, aucune ligne ne disparaît.
- **C2** : panel neuf, les circulaires de 2023 à 2026 (élargi de 2025-2026 avant toute lecture : 145 réponses
  seulement), la plus récente de chaque société, que la recherche plein texte de la SEC rend pour
  « Name and Principal Position » et « All Other Compensation » sans « Summary Compensation Table ». Aucun montant déjà
  servi ne change ; toute ligne gagnée tombe sur son total, ou est prouvée telle que publiée.
- **C3** : chaque société gagnée est relue contre sa circulaire : le bon tableau, des dirigeants, le bon exercice.
- **C4** : le compte des lignes non lues ne change que là où il dit vrai.
- **C5** : la lecture d'aucune société du panel ne dépasse 9 s (la moitié du plafond de 18 s).
- **C6** (ajouté après le premier panel, avant le second) : toutes les grilles de dirigeants gelées sont rejouées ; R3
  n'y change un nom que là où il dit vrai, relu à la main.
- **Refus** : un seul montant servi faux, ou un administrateur servi comme dirigeant. Aucune règle retouchée après
  lecture sans un panel de plus.

## Premier panel : refusé (2026-12-18)

75 circulaires, 68 sans titre, 24 sociétés gagnées hors des quatre de départ, relues une à une. Deux défauts :

- `NNVC` range son tableau par exercice : les 449 834 $ de Diwan en 2025 sortaient sous le nom de Vyas. Le défaut est
  dans la lecture commune (`_join_title_rows`), pas dans R1. D'où R3.
- `ROLR` écrit « compensation (in thousand) » : les montants seraient sortis mille fois trop petits. D'où R4.

## Second panel (fixé avant lecture)

Les mêmes deux recherches sur 2019 à 2022, et « Executive Compensation Table » et « compensation of our named executive
officers » sans « Summary Compensation Table » sur 2019 à 2026 ; aucune société du premier panel, sauf `NNVC` et `ROLR`
en contrôle. Mêmes critères.
Résultat : 71 circulaires, 59 sans titre, 17 sociétés gagnées. Un nom faux, donc refusé : `REKR` (2019) range « Strategic
Advisor » sous McCarthy, et sa paie 2017 sortait sous ce nom. D'où R5.

## Troisième panel (fixé avant lecture)

Les deux recherches du premier panel sur 2014 à 2018, aucune société déjà lue, sauf `REKR` en contrôle (sa circulaire de
2019). Mêmes critères.

## Résultat (2026-12-18)

Troisième panel : 26 circulaires, 20 sans titre, 11 sociétés neuves gagnées, aucun défaut. Le code final a relu les 84
circulaires des trois panels où la règle joue : seules `NNVC` et `REKR` changent, et ce sont les deux corrections.

| Critère | Résultat |
|---|---|
| C0 | tenu : `NTRB` 8, `MDBH` 6 (en milliers, reconnu), `PANL` 6, `BNKK` 7 ; `ITP` ne sert rien |
| C1, C6 | tenu : 2 653 grilles gelées rejouées avec R1 à R4, une seule change, `REBN`, et c'est une correction : les 150 000 $ de Jay Kim en 2023 sortaient sous le nom de Stephan Kim. R5 rejouée sur les seules grilles où une règle peut jouer (`tableau-annonce.json`) |
| C2 | tenu : aucun montant déjà servi ne change ; dix lignes gagnées ne tombent pas sur leur total (`NTRB`, `MDCX`, `BSFC`, `PW`, `BTLN` trois fois, `ELTP`, `ORN` deux fois), toutes servies telles qu'imprimées et comptées par `rows_off_total` |
| C3 | tenu au troisième panel : chaque ligne servie est imprimée sous le nom servi (contrôle mécanique), phrase et en-tête relus société par société |
| C4 | tenu : le compte passe d'inconnu à sa valeur ; il reste inconnu quand aucun tableau n'est reconnu |
| C5 | tenu : la plus lente prend 6,8 s (`UAVS`) ; un tableau reconnu puis refusé coûte 3 à 6 s, contre 0,5 s quand rien n'était vu |

Les trois panels ne sont pas un tirage de toutes les sociétés : la recherche plein texte ne rend que celles qui
n'écrivent nulle part « Summary Compensation Table ». La part des circulaires qui citent ce titre sans l'employer
(`BNKK` en est une) n'est pas mesurée.

## Limites

- Reconnus mais refusés, le compte le dit : `CAPS`, `ZEO`, `TSGB`, `NXTT`, `RMCO`, `REED`, `VGTK`, `ASNS` (« 125,00 »
  imprimé), `FSI` (un montant négatif).
- `ITP` reste vide : un seul montant par ligne ne prouve pas les colonnes.
- `AREC` (2023) imprime deux fois 2022 pour Sauve : servi tel quel.
- `BTLN` « David J Smith CCO » et `PW` « Susan P. Hollander, CAO » : le poste reste collé au nom, les montants sont justes.

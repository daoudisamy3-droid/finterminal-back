# D197-1 : un poste n'est plus servi à la place d'une personne

Causes, règles et critères écrits le 2026-12-15, **avant** la retouche et avant de
lire le panel neuf. Rejouer : `python -m scripts.measure_poste_a_part`.

D197 est découpée : ici les postes servis comme des personnes et les postes
attribués à un autre. Les noms mal coupés (`HE`, `WERN`, `MRVI`, `GEO`, « Corporate »
ou un tiret resté au nom) sont D197-2.

## Constat (gels commités, et lecture directe à la SEC le 2026-12-15)

| cause | titres | servi |
|---|---|---|
| le poste a sa colonne, distincte du nom | `R`, `ABX`, `VERX`, `APLE` | le poste comme personne ; chez `APLE`, quatre dirigeants sous « Investments » |
| la même, sous le titre « Title », et le nom coupé sur deux lignes | `ACAD` | « Mark C. » puis « Schneyer », sans poste |
| « SEVP » n'est pas reconnu comme un poste | `CLBK`, `KRNY` | « SEVP and » comme personne ; Allen et Klimowich « Chief Financial Officer » au lieu de « Chief Operating Officer » et « Chief Risk Officer » |
| « MD & CFO », « MD & CAO » non plus | `TXCP` | quatre postes comme personnes |
| un poste coupé après « of » | `ARVN` | « Research and » porte les paies 2023 et 2024 d'Ian Taylor |

edgartools range « Name » et « Principal Position » dans le même champ, et la
dernière colonne trouvée l'emporte : le nom, écrit dans la première, n'est jamais lu.

## Règles

- **R1** : quand l'en-tête porte une colonne de noms ET une colonne de postes
  distincte, toutes deux avant l'année, le nom se lit dans la première et le poste
  dans la seconde, réuni sur les lignes du bloc. Un mot seul dans la colonne des
  noms, sur l'exercice d'avant, finit le nom du dessus (`ACAD`).
- **R2** : une case qui commence par « SEVP », ou par « MD » suivi de « & », d'une
  virgule ou de « and », est une ligne de poste.
- **R3** : la règle D187 (le poste au-dessus finit par une virgule, la ligne suivante
  le continue) vaut aussi quand il finit par « of », « and » ou « & ».

## Critères

Comparaison sans et avec les règles, sur tous les tableaux de dirigeants gelés, puis
sur un panel neuf (rangs SEC 3701 à 4000, absents de tout gel).

- **C1** : aucun montant, aucun exercice, aucune ligne ne change ; seuls le nom et le
  poste bougent.
- **C2** : chaque mot d'un nom changé est écrit dans le tableau, et aucun nom changé
  ne porte un mot de fonction.
- **C3** : aucun couple (nom, exercice) en double n'est créé.
- **C4** : chaque ligne changée est relue à la main contre sa grille.
- **Refus** : une paie donnée à une autre personne que celle de son bloc, et la règle
  fautive n'est pas appliquée. Aucune règle n'est retouchée après lecture du panel
  neuf.

## Résultats (`scripts/measure_poste_a_part.py`)

| | gelés | panel neuf (rangs 3701 à 4000) |
|---|---|---|
| tableaux de dirigeants | 1 855 | 112 |
| lignes servies | 19 521 | 806 |
| tableaux changés | 10 | 0 |

- **C1, C2, C3 passent** sur les deux : aucun montant, aucune ligne, aucun doublon.
- **C4 tient** : chaque ligne changée relue contre sa grille. Aux neuf titres visés
  s'ajoute `UHAL` (« U-Box Project Manager » portait deux paies de Samuel J. Shoen).
  Pour `APLE`, les trois totaux de Justin G. Knight égalent ceux que la circulaire
  balise pour son directeur général (5 075 148 $, 5 788 558 $, 6 973 468 $).
- `R`, `VERX`, `APLE`, `CLBK` et `ACAD` relus en direct à la SEC, avec la chaîne de
  l'application : même résultat.
- **Limite** : le panel neuf ne porte aucun tableau que les règles changent. Il prouve
  l'absence d'effet de bord, pas que toutes les formes sont couvertes.
- **Vu au passage** (D198) : chez `APLE`, la colonne « Share Awards » n'est pas lue, les
  actions sortent à `null` (3 800 578 $ publiés pour Justin G. Knight en 2025). Seize
  autres titres gelés portent cet en-tête sans aucune action servie, à confirmer un par
  un : `AGO`, `ARX`, `BDN`, `BHVN`, `CLDT`, `CRSP`, `CSR`, `EPR`, `FLEX`, `FROG`, `IVZ`,
  `SKT`, `SPNT`, `THO`, `UUUU`, `WTW`.

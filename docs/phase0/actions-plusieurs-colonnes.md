# D195-3 : des actions publiées sur plusieurs colonnes vident le tableau de paie

Causes, règles et critères écrits le 2026-12-15, **avant** la retouche et avant la
lecture du panel neuf. Les causes viennent des grilles gelées.
Rejouer : `python -m scripts.measure_actions_plusieurs_colonnes`.

## Constat, titre par titre

| titre | ce que le tableau publie | effet |
|---|---|---|
| `GS` | « Stock Awards » coiffe trois sous-colonnes : attribution annuelle, RSU de rétention (80 000 099 $), « Total » | la première est lue seule, deux lignes ne tombent pas sur leur total, le tableau entier est refusé (`rows: []` au MCP le 2026-12-15) |
| `GEN` | idem, la seconde ligne d'en-tête glisse en plus à gauche (D186) et l'année est « FiscalYear » (D192) | aucune ligne |
| `FELE` | « Time-Based Stock Awards » et « Performance-Based Stock Awards », sans total des deux | la seconde est servie comme le tout ; les exercices antérieurs sont perdus (D189 exige que la ligne tombe sur son total) |
| `MRK` | deux lignes d'exercice où tout est « — » | elles ne tombent sur aucun total, le tableau entier est refusé |
| `TTC` | en-têtes « FiscalYear », « Salary1 » | déjà lu : 11 lignes justes depuis D192 et D195-1 |
| `RDN`, `MCHP` | `Macia`, `Sanghi`, `Little` : tous les montants sont « — » | personne n'est payé sur ces lignes, rien n'est perdu |
| `CRUS` | un tableau de cibles est lu à la place du vrai | autre cause, hors de ce lot |

## Règles

Elles ne jouent que si la lecture actuelle ne rend rien, ou rend une ligne qui ne
tombe pas sur son total.

- **R1** : quand les sous-colonnes portent leur « Total » publié, c'est lui qui est lu.
- **R2** : quand deux colonnes d'actions n'ont pas de total publié, leur somme est
  servie. C'est la seule valeur calculée, et seulement si R4 tient.
- **R3** : une ligne d'exercice sans nom dont chaque montant est un tiret n'est pas lue.
- **R4** : le tableau relu est servi **entier ou pas du tout** : chaque ligne tombe sur
  son total publié, chacune porte un nom de personne, et aucune ligne payée d'avant ne
  manque. Sinon la lecture d'avant est gardée telle quelle.

**Resserrée après lecture des tableaux gelés, avant celle du panel neuf** : la première
version rejouait aussi les tableaux déjà justes, et 25 d'entre eux y perdaient leurs
exercices de tirets (`TSLA`, Musk 2024 et 2023). Un tableau dont toutes les lignes
**payées** tombent sur leur total n'est plus relu. Les 25 ne bougent plus.

## Critères (fixés avant lecture)

Comparaison sans et avec la règle, ligne à ligne, sur tous les tableaux de dirigeants
gelés, puis sur un panel neuf (rangs SEC 4401 à 4700, absents de tout gel).

- **C0** : `GS`, `GEN`, `FELE` et `MRK` sont servis en entier.
- **C1** : une ligne qui tombait sur son total y tombe toujours, aucun montant non vide
  n'y change.
- **C2** : aucun tableau ne perd de ligne payée ni de ligne qui tombe sur son total.
- **C3** : sur une ligne qui ne tombait pas sur son total, seul le champ actions change
  de valeur ; tout autre champ changé est nommé et relu contre sa grille.
- **C5** : aucun montant neuf sur une ligne qui ne tombe pas sur son total.
- **C6, C7** : aucun tableau neuf partiel, aucun doublon (nom, exercice) nouveau.
- **Refus** : une valeur servie qui n'est ni une case publiée ni la somme des colonnes
  d'actions publiées. Aucune règle n'est retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_actions_plusieurs_colonnes.py`)

| | gelés | panel neuf (rangs 4401 à 4700) |
|---|---|---|
| tableaux de dirigeants | 2 121 | 103 |
| tableaux changés | 9 | 0 |
| lignes qui tombent sur leur total | 20 408 → 20 497 | 603 → 603 |

- **C0 passe.** `GS` (14 lignes), `GEN` (9) et `FELE` (18) sont entiers et justes. `MRK` se
  juge en direct : son refus vient de D188, que la lecture d'une grille gelée ne rejoue
  pas. Lu à la SEC avec la chaîne de l'application le 2026-12-15 : 13 lignes, 13 justes.
- **C1, C5, C6, C7 passent** sur les deux panels. **C3** : seul le champ actions change.
- **C2** : une ligne disparaît, `NESR` (Howard, 2023), où tout est « - » : aucune paie.
- Six titres n'avaient pas été regardés en écrivant la règle et y gagnent : `IONS`
  (0 → 18 lignes justes), `BL` (1 → 16), `CTEV` (0 → 11), `NESR` (6 → 14), `LRMR` (0 → 6),
  `MLP` (1 → 4). Relus contre leur grille : chaque valeur est le total publié ou la somme
  des colonnes d'actions publiées. Chez `CTEV`, l'une d'elles est réglée en espèces
  (« Cash Settled Restricted Stock Awards »).
- Le panel neuf ne porte **aucun cas** : il prouve l'absence d'effet de bord, pas le gain.
- Temps : `GS` lu en 8,5 s avec la règle, 10,8 s sans, sur une seule mesure chacune,
  connexion déjà ouverte. Aucun surcoût visible. À froid, `GS` a pris 15 à 22 s sur le
  poste : le premier appel peut dépasser le plafond de 18 s et sortir en 503.

## Hors périmètre

`CRUS` : un tableau de cibles est lu à la place du tableau de paie, et les dirigeants
sortent vides (vérifié au MCP le 2026-12-15) : ligne D201.

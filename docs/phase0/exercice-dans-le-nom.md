# D203-3 : aucun dirigeant quand l'exercice est dans la colonne du nom

Causes, règles et critères écrits le 2026-12-17 (heure de Paris), **avant** de lire le panel
neuf. Rejouer : `python -m scripts.measure_exercice_dans_le_nom`.

## Constat

Sept circulaires relues en direct à la SEC (`HD`, `IBM`, `LMT`, `MAT`, `COLM`, `HVT`, `NGS`) :
aucun dirigeant servi. Sur les 2 653 grilles gelées, 58 ne rendent rien, dont huit pour
cette cause : les sept, et `EVR`, que la dette ne nommait pas.

| forme | titres |
|---|---|
| une seule colonne « Name, Principal Position and Year » : le nom seul sur sa ligne, puis l'exercice dans la même colonne | `HD`, `IBM`, `MAT`, `COLM`, `HVT`, `EVR` (le poste sur une ligne de plus) |
| « Year » imprimé SOUS « Name and Principal Position » : lui et les exercices antérieurs glissent en première case | `LMT`, `NGS` |

`IBM` a deux causes de plus : son titre (« 2025 Summary compensation table and related
narrative ») et trois colonnes marquées « (h) » (retenue, retraite, intérêts différés).

## Règles

Dans la lecture de D203 (`read_untitled_tables`) : quand rien d'autre n'est servi, tableau
servi **entier ou pas du tout**, chaque ligne payée sur son total, chaque nom une personne.

- **R1** : l'exercice de la première colonne passe dans une colonne « Year », et la ligne de
  nom qui le précède descend sur la première de ses lignes.
- **R2** : quand « Year » est sous l'intitulé du nom, les lignes qui commencent par un
  exercice sont décalées sous lui.
- **R3** : rien n'est touché si un exercice ne dit pas à qui il est : exercice sans nom
  devant, même exercice deux fois de suite sous un nom, ou seconde ligne de texte qui
  n'est pas un poste (une section « Former Officers » suivie d'un nom).
- **R4** : des colonnes qui portent toutes la lettre « (h) » du règlement sont une seule
  donnée, leur somme ; le total publié la contrôle.

## Critères (fixés avant lecture)

Panel neuf : la moitié (`[::2]`) des titres gelés sans tableau de dirigeants et un huitième
(`[::8]`) des 5 000 premiers rangs de la SEC, jamais lus par D201, D203, D203-2 ni D203-4.

- **C0** : les huit titres servent tous leurs exercices, sur la page et non sur la grille.
- **C1** : aucun montant ni aucune ligne déjà servis ne change ; administrateurs identiques.
- **C2** : chaque paie au bon nom et au bon exercice, relue sur la page.
- **C3** : le total du dirigeant principal est celui balisé dans `pay_vs_performance`, quand
  il l'est.
- **C4** : moins de 3 s de plus sur les circulaires les plus lentes (plafond de 18 s).
- **Refus** : un montant sous un autre intitulé, une paie donnée à un autre. Aucune règle
  retouchée après lecture sans un panel de plus.

Attendu : la forme est rare (8 grilles sur 2 653). Le panel neuf juge surtout l'absence de
casse ; il peut ne porter aucun cas.

## Résultats (`scripts/measure_exercice_dans_le_nom.py`, 2026-12-17)

| | grilles gelées | 25 titres vus, en direct | panel neuf |
|---|---|---|---|
| lus | 2 653 | 25 | 147 (141 titres n'en déposent pas) |
| dirigeants servis, avant → après | — | 17 → 25 | 58 → 59 (`TBI`, 15 lignes) |
| lignes gagnées, toutes sur leur total | 106 | 106 | 15 |
| montants déjà servis qui changent | 0 | 0 | 0 |

- **C0 tenu** : `HD` 14 lignes, `IBM` 14, `LMT` 14, `MAT` 16, `COLM` 16, `EVR` 13, `HVT` 12, `NGS` 7.
- **C1 tenu** : ni montant, ni ligne, ni administrateur ne change. `EOG`, `CRWD`, `TMDX`, `TTAN`,
  `ARDX`, `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR` identiques.
- **C2 tenu** : les quinze lignes de `TBI` (« Name and Principal Position / Year ») relues une à
  une sur la page. Aucune règle retouchée après lecture.
- **C3 tenu** : le total balisé du dirigeant principal est retrouvé chez les neuf.
- **C4 tenu** : au plus 0,6 s de plus sur sept circulaires lentes, dans le bruit de la mesure.
  `CITR` prend 16 s avant comme après, près du plafond.
- **R3 sert** : gardes ôtées, la paie d'une personne dont le nom manque, ou qui suit une section
  « Former Officers », sort sous le nom de la précédente en tombant sur son total.
- **Limite** : un seul cas sur le panel neuf, de la première forme. Celle de `LMT` et `NGS`, et les
  colonnes « (h) » d'`IBM`, n'ont pour preuve que les titres qui ont servi à les écrire.

## Restent

Cinquante des 58 grilles gelées vides, pour d'autres causes, versées à D203-5 : `MDXG` (« Period »),
`LAZ` (« Incentive Awards » sur deux colonnes), `THRY` et `BB` (« Equity Awards »), `GDRZF` (nombre de
titres et dollars en colonnes jumelles), et 45 non cherchées.

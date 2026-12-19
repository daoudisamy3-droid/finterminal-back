# D210-9 : des administrateurs sans aucune paie (Marvell, Darling, PTC), ou avec un total faux (TETRA)

Constat, règle et critères écrits le 2026-12-19, après lecture des sociétés nommées par la dette et **avant** celle du
panel neuf. Rejouer : `python -m scripts.measure_administrateurs_derniers_vides`.

## Constat

Les vingt-cinq circulaires nommées, relues à la SEC. Les grilles gelées étaient périmées pour `PPL`, `LINC`, `GDRZF`,
Longeveron et INmune Bio : ces cinq-là sont justes aujourd'hui.

| Titre | Ce qui était servi | Cause |
|---|---|---|
| `TTI` | 135 426 $ pour **total** de Thomas Bates, qui est de 240 426 $ : ce sont ses actions | colonnes décalées d'une case |
| `AII` | le total sans les jetons | appel de note en exposant, « 56,863⁽¹⁾ » |
| `ATRO` | rien | deux notes derrière un nom, « Fay West(1),(3) » : la ligne se perd, donc le tableau |
| `DAR`, `PETV`, `SQFT` | rien | l'émetteur additionne mal UNE ligne, et tout le tableau est refusé |
| `MRVL` | rien | la colonne des noms s'intitule « Board Members » |
| `PTC` | rien | « Janice Chaffin \| Board Chair » est pris pour un poste |
| `PARR` | rien | « Restricted Stock or Restricted Stock Unit Awards » |
| `SLRC` | rien | « Total Compensation from the Company », à côté de celui de tout le groupe de fonds |
| `IVDA` | rien | « 2025 Options Awards » |

L'émetteur additionne mal lui-même, et rien n'est à corriger : `WTRG` (135 011 + 125 000 publiés pour 260 111), `ONCY`,
`SSB`, `XOS`, `AMN`. Non repris, un cas chacun : `LBTYA` (une ligne par classe d'actions), `PRKA`, `AIM` (deux exercices
par personne), `TRCK` (circulaire de 2022). `OXLC` ne publie pas ce tableau.

## Règle

Une relecture en bout de chaîne, seulement si rien n'est servi ou si une ligne servie n'est pas sur son total.

1. Les six écritures ci-dessus sont ramenées à celle du règlement, puis les montants sont pris par leur case, ou à
   défaut par leur rang quand il y en a exactement autant que d'intitulés.
2. Le tableau est servi entier ou pas du tout : chaque ligne payée est une personne, et tombe sur son total.
3. Une ligne peut manquer son total si au moins trois lignes par ligne fausse tombent sur le leur, ET si tous ses
   montants imprimés sont servis : c'est alors l'émetteur qui additionne mal. `rows_off_total` la compte.
4. Une ligne déjà servie et juste ne change jamais. Un total servi ne change que s'il ne faisait pas la somme de sa ligne.

## Critères

- **C0** : `TTI`, `AII`, `ATRO`, `DAR`, `PETV`, `SQFT`, `MRVL`, `PTC`, `PARR`, `SLRC`, `IVDA` servent leurs administrateurs,
  montants égaux à l'imprimé ; `rows_off_total` vaut 1 pour `DAR`, `PETV` et `SQFT`, 0 pour les autres.
- **C1** : aucune ligne déjà servie sur son total ne change, sur les grilles gelées et sur le panel neuf.
- **C2** : panel neuf, chaque tableau gagné ou corrigé est relu contre l'imprimé : bonne personne, bonne colonne, bon
  montant. Aucune exigence sur le nombre, mais il est dit ; sous cinq tableaux, la preuve est dite mince.
- **C3** : `WTRG`, `ONCY`, `SSB`, `XOS`, `AMN` gardent leurs montants.
- **C4** : moins d'une seconde de plus par circulaire.
- **Refus** : un seul montant sous un intitulé qui n'est pas le sien, ou à une autre personne. Une règle retouchée après
  lecture du panel se juge sur un panel de plus.

Panel neuf : 240 circulaires du 6 mars au 4 juin 2023, une par société, par la recherche de D203-23. La liste est figée
dans `administrateurs-derniers-vides-panel.json` avant lecture. Panel de secours, même recherche : 2022.

## Résultats

| Lecture | Circulaires | Tableaux gagnés | Corrigés | Lignes justes changées | Le plus lent |
|---|---|---|---|---|---|
| sociétés nommées, en direct | 24 | 9 | 2 | 0 | 0,56 s |
| grilles gelées | 2 471 | 5 | 5 | 0 | 0,71 s |
| panel neuf 2023 | 240 | 0 | 1 | 0 | 0,52 s |
| panel de secours 2022 | 240 | 1 | 0 | 0 | 0,43 s |

- **C0, C1, C3 et C4 tenus.** Les grilles gelées gagnent `GTLB`, `METC`, `OCSL`, `PTC`, `SES` et corrigent `AII`, `PPLI`,
  `TTI` ; `ARCT` et `SOLS` y bougent dans le lecteur, mais la route sert la même chose qu'avant.
- **C2 tenu, preuve mince** : deux tableaux sur 480 circulaires neuves, tous deux relus contre l'imprimé.
  - WesBanco 2023 : 17 administrateurs retrouvent leur total. Reste Denise Snyder, 132 850 $ publiés pour 129 850 $ de détail.
  - Rocky Brands 2022 : dix administrateurs gagnés. Reste Mike Brooks, que l'émetteur additionne mal de 40 $.
- La règle n'a pas été retouchée après l'ouverture du premier panel.

## Limites

- Le gain est rare hors des sociétés nommées : la règle répare des cas repérés, elle n'élargit pas beaucoup la lecture.
- Deux exercices par personne, la fonction écrite sous le nom : `AIM`, et AgEagle au panel 2023. La forme se répète, elle
  part en D210-10.
- Un cas chacun, laissés sans suite : `LBTYA`, `PRKA`, `TRCK`, et Alexander's (« Fees … and Total Compensation », 2023).
- Dirigeants : `WAB` (Schweitzer 2023) sert les montants imprimés, dont le total imprimé ne fait pas la somme. `GETY` n'est
  plus dans la table des sociétés de la SEC. `AMN` (Laughlin 2025, Scott 2024) reste hors total et **n'a pas été relu
  contre l'imprimé** : il part aussi en D210-10.

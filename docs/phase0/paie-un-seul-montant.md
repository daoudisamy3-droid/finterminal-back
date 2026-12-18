# D203-21 : un tableau de paie où chacun n'a que son salaire reste vide (RMCO, NXTT, CAPS, ZEO)

Cause, règle et critères écrits le 2026-12-18, **avant** de lire le panel.
Rejouer : `python -m scripts.measure_paie_seul_montant`.

## Constat

Circulaires relues avec la chaîne de `main` (`605856a9`) : le tableau est reconnu, ses lignes sont lues, puis tout est
refusé.

| Titre | Pourquoi |
|---|---|
| `RMCO`, `NXTT` | aucune ligne n'a deux montants : le salaire est le total, et la garde exige une ligne à deux composantes |
| `CAPS` | « Other Annual Compensation » n'est pas reconnu |
| `ZEO`, `REED` | l'émetteur additionne mal plus d'une ligne sur quatre (Adams 2025 : 290 000 + 732 450 pour un total de 957 450) |

Laissés vides, causes lues : `TSGB` (la première personne, toute en tirets, passe dans l'en-tête), `BNC`, `RFIL`, `XTNT`
(l'émetteur additionne mal ou laisse un total vide), `NGNE` (« Equity Awards »), `BBLG`, `AMTX` et `ACCS` (« Option/
Warrant Awards »). **`ACCS` ne doit pas être ouvert par ce seul intitulé** : la paie 2014 de Wesley Pollard y sort sous
le nom de Steven Knerr.

## Règle

- **R1** : quand rien n'est servi et qu'aucune ligne n'a deux montants, le tableau est servi si chaque ligne payée
  imprime autant de montants et de tirets que l'en-tête a d'intitulés après l'exercice : le rang dit alors la colonne.
  Chaque montant servi doit être celui de son rang, chaque intitulé d'un montant être reconnu, chaque ligne payée être lue.
- **R2** : « Other Annual Compensation » est la colonne des autres avantages, à la relecture seulement (`_NEAR_TITLES`).
- **R3** : des lignes que l'émetteur additionne mal passent jusqu'à une pour deux justes (au lieu d'une pour trois) si
  **toutes** sont prouvées telles qu'imprimées (`_read_as_published`). Elles sont comptées par `rows_off_total`.
- **R4** (ajoutée sur `ZEO`, avant lecture du panel) : « GC » à la fin d'un nom est le poste (« Stirling Adams GC »).

## Critères (fixés avant lecture)

- **C0** : `RMCO` 3 lignes payées, `NXTT` 7, `CAPS` 8, `ZEO` 6, sans ligne non lue. `ACCS`, `ITP` restent vides.
- **C1** : toutes les grilles de dirigeants gelées sont rejouées : aucun montant servi ne change, aucune ligne ne
  disparaît.
- **C2** : panel neuf, les circulaires de 2023 à 2026 rendues par la recherche plein texte de la SEC (requêtes dans le
  script), la plus récente de chaque société, aucune société des trois panels de D203-20. Aucun montant déjà servi ne
  change.
- **C3** : chaque société gagnée, grilles et panel, est relue contre son tableau : des dirigeants, la bonne personne, la
  bonne colonne, le bon exercice.
- **C4** : le compte des lignes non lues tombe à 0 chez les sociétés gagnées.
- **C5** : aucune lecture ne dépasse 9 s.
- **Refus** : un seul montant servi faux ou sous un autre nom. Aucune règle retouchée après lecture sans un panel de plus.

## Résultat (2026-12-18)

Panel : 138 circulaires neuves, 132 servies après le lot. Aucune règle n'a été retouchée après lecture.

| Critère | Résultat |
|---|---|
| C0 | tenu : `RMCO` 3, `NXTT` 7, `CAPS` 8, `ZEO` 6, aucune ligne non lue ; `ACCS` et `ITP` restent vides |
| C1 | tenu : 2 653 grilles gelées rejouées, trois changent, aucun montant servi ne bouge. `SYBT` (0 → 15 lignes) et `CBNK` (0 → 6) par R3, `DSNY` par R2 (deux cases vides remplies, les deux lignes tombent alors sur leur total) |
| C2 | tenu : aucun montant déjà servi ne change ; `BTOC` gagne 8 lignes par R1, `DSNY` ses deux cases |
| C3 | tenu : les quatre tableaux relus case par case. `SYBT` imprime 938 882 sous des cases qui font 939 884 (Dishman 2025) ; `CBNK` imprime 30 000 $ de plus que ses cases pour Barry et Poynot en 2025. Servis tels quels |
| C4 | tenu : 0 ligne non lue chez toutes les sociétés gagnées |
| C5 | **manqué** : `FOCL` prend 14 s. Le défaut est antérieur (13,3 et 14,5 s avant le lot, 14,2 et 14,0 s après, mesurés seuls). Les autres sont sous 4,5 s |

**Preuve mince hors du gel** : un seul cas neuf pour R1 (`BTOC`), un pour R2 (`DSNY`, aussi dans le gel), aucun pour R4 ;
R3 n'a de cas neufs que dans le gel (`SYBT`, `CBNK`), pas dans le panel.

R3 change une décision de D203-5, tenue par un test : une ligne sur trois au plus peut manquer son total, au lieu d'une
sur quatre, et seulement si toutes sont prouvées telles qu'imprimées. L'ancienne limite vidait `SYBT` et `CBNK`.

## Restent

- `EVFM`, `FOCL`, `SURG` : un tableau reconnu, aucune ligne servie, cause non cherchée. `REED` : un total laissé vide.
- `SYBT`, administrateurs : les jetons d'Arvin sont servis à 71 $ pour un total de 126 565 ; circulaire non relue.

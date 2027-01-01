# R149-2 / P25-2 — réserves de change et or des États : ce que le FMI sert, et si l'or concorde avec un cours servi

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Spécification : S23 (`docs/parallele/specs.md`), bloc
« Réserves ». Lot P25, après R149 (`etats-budget-dette.md`) et R149-1
(`etats-frontiere-estimation.md`).

**Critères écrits AVANT la lecture.** Le premier commit de la branche
`lot/r149-2-reserves-or` les fige ; ce qui suit « Résultat » est écrit après,
et tout écart entre l'annonce et le fait est déclaré là plutôt que corrigé ici.

## Ce qui est déjà tranché

- R149 : le flux FMI `IMF.STA,IL` sert l'or en volume (`RGV_REVS`), l'or en
  valeur de marché (`RGOLDMV_REVS`) et les réserves totales or compris
  (`TRGMV_REVS`) pour 37, 37 et 39 pays sur 40, 1950 → 2025 ; l'or est servi
  **en onces malgré `SCALE=6`** ; le cours implicite valeur / volume vaut
  3 189,33 DTS l'once pour les 34 pays qui servent les deux en 2025.
- R149 n'a lu que l'unité DTS (`XDR`) pour les valeurs. Ce lot lit **toutes
  les unités** servies, pour savoir si un dollar est servi par le FMI
  lui-même (sinon la confrontation à un cours en dollars demande un change).
- Même panel, même client, mêmes règles qu'en R149-1 : une requête, le panel
  dans la clé, XML SDMX 2.1.

## Le cours de l'or de référence, relu au MCP avant la mesure

`commodities_pink_sheet_series(keys="gold")`, relu le 2027-01-01 (classeur
« CMO Historical Data Monthly » du 2026-12-02) : **décembre 2025 : 4 309 $
l'once** (moyenne du mois, Banque mondiale). Figé dans le gel sous
`cours_reference`. C'est une MOYENNE mensuelle ; le FMI valorise en fin de
période : l'écart attendu est de quelques pour cent, d'où la tolérance.

## Critères, fixés d'avance

- **C1 — couverture** : par grandeur et par unité, nombre de pays du panel
  avec une valeur en 2023-2025. Utilisable à 30 sur 40 ou plus.
- **C2 — unités** : la liste des `UNIT` servies par grandeur. Si `USD` est
  servi pour la valeur de l'or, le cours implicite en dollars se calcule sans
  change ; sinon c'est écrit et le cours se confronte par le ratio
  réserves USD / réserves DTS servi par le FMI lui-même, s'il existe.
- **C3 — concordance tonnes / valeur / cours (test S23)** : cours implicite
  2025 en dollars contre 4 309 $. **Concordance si l'écart médian est sous
  5 %** ; au-delà, la valeur de l'or servie ne se réconcilie pas avec un cours
  servi, c'est écrit et la valeur n'est pas servie comme « valeur de marché ».
- **C4 — part de l'or** : valeur de l'or / réserves totales, même unité, même
  année. Chaque ratio doit tomber dans [0, 1] ; un seul hors de l'intervalle
  et la part n'est pas servie (les deux grandeurs ne couvrent pas la même
  chose).
- **C5 — marquage de l'estimation** : les attributs de série et de groupe
  servis par IL. S'il n'y a aucune frontière, les années ne sont pas
  marquées et c'est dit (`not_marked_by_source`, comme le GDD).
- **C6 — poids** : la réponse d'un pays, tout l'historique, sous 60 Ko en
  JSON compact (la moitié de ce que sert R149-1 au plus).

## Ce que ce lot ne fait PAS

- Pas de fonds souverains ni de mois d'importations : la Banque mondiale
  (WDI) est un autre flux et un autre travail, R149-2b.
- Aucun verdict de solvabilité, aucune note de pays.
- Aucune clé, aucune aspiration en masse : une requête au FMI.

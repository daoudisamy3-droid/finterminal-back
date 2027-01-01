# R149-3 / P25-3 — dépenses des États par fonction (COFOG) : ce que le FMI sert, et si la somme recompose le total

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Spécification : S23 (`docs/parallele/specs.md`). Lot P25, après
R149 (`etats-budget-dette.md`), R149-1 et R149-2.

**Critères écrits AVANT la lecture.** Le premier commit de la branche
`lot/r149-3-cofog` les fige ; ce qui suit « Résultat » est écrit après, et
tout écart entre l'annonce et le fait est déclaré là plutôt que corrigé ici.

## Ce qui est déjà tranché

- R149 : le flux `IMF.STA,GFS_COFOG`, clé
  `<panel>.S13.G2MF.GF01_T+…+GF10_T.POGDP_PT.A` (administrations publiques,
  dix fonctions, % du PIB), sert 27 pays sur 40 avec une valeur récente,
  1972 → 2024 ; manquent l'Inde, le Mexique, l'Arabie saoudite, l'Argentine,
  le Vietnam, les Philippines, la Malaisie, la Colombie et le Bangladesh ; la
  Corée s'arrête en 2010, l'Iran en 2009.
- R149 : « le flux ne sert pas de total » ; la somme des dix fonctions contre
  les dépenses du WEO (`GGX_NGDP`) en 2022 : écart médian 0,35 pt, le plus
  grand 8,97 pt (Afrique du Sud), 27 pays.
- Même panel, même client, même job (`imf_fiscal`) qu'en R149-1 : une
  requête par flux, le panel dans la clé, XML SDMX 2.1.

## Critères, fixés d'avance

- **C1 — couverture** : par fonction, nombre de pays du panel avec une valeur
  en 2022-2024. Le lot sert le flux si la moyenne des dix est d'au moins
  20 pays ; chaque absent est nommé dans la réponse, jamais rempli.
- **C2 — le total existe-t-il ?** Une requête sur la France seule, dimension
  de la fonction LAISSÉE VIDE, liste les codes servis. Si un code de total
  (dépense totale par fonction, `GF_T`, `G2M` ou voisin) est servi, il est
  lu et l'écart se mesure contre lui ; sinon l'affirmation de R149 est
  confirmée et l'écart se mesure contre le WEO, un autre flux.
- **C3 — somme contre total** : pour chaque (pays, année) où les dix
  fonctions sont servies, somme − total ; médiane et maximum en valeur
  absolue, le pays et l'année du maximum. **L'écart est servi, jamais
  corrigé** ; une année où manque une fonction n'a PAS de somme (`null`),
  jamais une somme partielle.
- **C4 — marquage** : attributs de série, de groupe et d'observation servis
  (frontière d'estimation, `STATUS`, ruptures). Aucune frontière → les années
  ne sont pas marquées et c'est dit (`not_marked_by_source`, comme le GDD).
- **C5 — poids** : la réponse d'un pays, tout l'historique, les dix fonctions,
  sous 60 Ko en JSON compact.

## Ce que ce lot ne fait PAS

- Pas les sous-fonctions (GF0101…) ni l'administration centrale seule
  (`S1311`) : le panel mesuré est `S13`, l'ajout d'un autre secteur se
  mesure à part.
- Aucun verdict sur la structure d'un budget, aucune note de pays.
- Aucun écran : route et outil MCP en lecture.

## Résultat

*(écrit après la mesure)*

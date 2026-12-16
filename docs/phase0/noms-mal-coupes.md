# D197-2 : des noms de dirigeants mal coupés

Causes, règles et critères écrits le 2026-12-16, **avant** la retouche et avant de
lire le panel neuf. Rejouer : `python -m scripts.measure_noms_mal_coupes`.

## Constat

Tous les tableaux de dirigeants gelés ont été relus avec la chaîne de l'application, et
chaque nom suspect regardé. Deux paies sont servies sous un faux nom, les autres noms
gardent un morceau de poste ou de ponctuation.

| cause | exemples | servi |
|---|---|---|
| la suite d'un nom ou d'un poste prise pour une personne | `CALM` « Jr., VP/General », `SBFG` « of the Company and State Bank » | une ou deux paies sous ce « nom » |
| un séparateur entre le nom et le poste | `FND` « Paulsen – », `HY` « Prasad; », `SATL`, `CW`, `AIV`, `TBLA` | le séparateur reste au nom |
| un poste collé à une majuscule | `DRS` « IIIFormer », `PFGC` « HOLMExecutive », `BLLN` « PhDChief » | le mot entier reste au nom |
| le début du poste n'est pas reconnu | `CRL` « Corporate », `LPLA` « Group », `PVH` « Global Brand », `INRE` « Treasurer and » | le début reste au nom |
| appels de note, points de conduite, signes invisibles | `FF` « (a) », `AMG` « Horgen ........ », `WDFC` « † », `RDI` | ils restent au nom |

## Règles

- **R1** : une case qui commence par « Jr. » ou « of » est la suite de la ligne du dessus.
- **R2** : après au moins deux mots, un tiret détaché, « ; », « : » ou « , age 71 » finit le nom.
- **R3** : un mot de poste collé à une majuscule, à une parenthèse ou à une virgule finit le
  nom ; de même « Corporate », « Group », « Global », « Division », « Segment »,
  « Regional », « Treasurer and », « Director and »… **seulement** devant le mot qui en fait
  un poste (« Corporate Executive », « Group Vice »).
- **R4** : appels de note en liste, points de conduite, « † » et signes invisibles se retirent.

Aucun mot seul ne coupe : `CHPT` emploie David Vice, `ADV` Dean General.

## Critères

Sans et avec les règles, sur tous les tableaux gelés, puis sur un panel neuf (rangs SEC
5301 à 5600, absents de tout gel, figé avant la retouche et non lu).

- **C0** : `CALM` sert les trois paies de Robert L. Holladay sous son nom, `SBFG` les deux
  de Mark A. Klein.
- **C1** : aucun montant, aucun exercice, aucune ligne ne change, ni aucun tableau
  d'administrateurs.
- **C2** : chaque mot d'un nom changé est écrit dans le tableau.
- **C3** : aucun couple (nom, exercice) en double n'est créé.
- **C4** : chaque nom changé est relu à la main.
- **C5** : `HE`, `WERN`, `MRVI` et `GEO`, dont les gels ne portent pas le tableau de paie,
  sont relus en direct à la SEC avec la chaîne de l'application.
- **Refus** : une personne qui disparaît ou une paie donnée à un autre ; la règle fautive
  n'est pas appliquée. Aucune règle n'est retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_noms_mal_coupes.py`, 2026-12-16)

| | gelés | panel neuf (rangs 5301 à 5600) |
|---|---|---|
| tableaux (dirigeants et administrateurs) | 4 575 | 192 |
| tableaux changés | 86 | 1 |
| noms corrigés | 146 | 1 |

- **Le défaut dépassait les noms.** Chez `SSB` (SouthState), « William E. Matthews VChief
  Financial Officer » n'était pas vu comme une personne : ses trois paies sortaient sous le
  nom du directeur général, John C. Corbett, en double. Vu au MCP le 2026-12-16 peu
  avant 04:06 UTC, corrigé.
- **C0 tenu** pour `CALM` et `SBFG`.
- **C1 échoue tel qu'écrit, sur `ORCL` et `OKTA`** : leurs tableaux passent de 0 à 14 et 13
  lignes. Un seul nom mal coupé (« Magouyrk (1) Director and ») faisait refuser le tableau
  entier, que la production sert vide. Aucun montant déjà servi ne change. Chez `ORCL`, les
  totaux de Magouyrk, Sicilia et Catz (627 472 419, 256 606 752 et 10 141 063 $) sont ceux
  que l'émetteur balise. Aucun tableau d'administrateurs ne change.
- **C2 et C3 tenus** sur les deux panels.
- **C4 tenu** : les 147 noms relus, aucune personne ne disparaît. Deux points ajoutés après
  le premier passage sur les gels et **avant** le panel neuf : les sigles collés
  (« AddisonCRO ») et l'âge retiré du poste (`ASRV`).
- **C5 tenu** : `HE`, `WERN`, `MRVI`, `GEO`, et `CALM`, `SSB`, `ORCL`, `OKTA` lus en direct à
  la SEC avec la chaîne de l'application. `EOG`, détenu, est complet et juste.
- **Limite** : le panel neuf ne porte qu'un cas (« David Somo(4) »). Il montre l'absence de
  casse, pas que toutes les formes sont couvertes.

## Restent (D211)

- `UG` « Production Manager » et `REA` « Statutory Manager » portent la paie 2024 d'une
  personne ; `THFF` « First Financial CorporationRodger A. McHargue » ; `AP` « PEO—J. Brett
  McBrayer » ; `UFI` « Hongjun » et `LOAR`, dont le nom tient sur deux lignes.
- `SSB`, administrateurs : seules les actions sont lues, leurs lignes ne tombent pas sur leur
  total (David R. Brooks : 100 706 $ lus pour 12 960 706 $).

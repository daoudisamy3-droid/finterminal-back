# D211 : un poste à la place du nom, et les administrateurs de SouthState

Causes, règles et critères écrits le 2026-12-16, **avant** la retouche et avant de
lire le panel neuf. Rejouer : `python -m scripts.measure_noms_restants`.

## Constat

Formes cherchées dans tous les tableaux de dirigeants gelés, avant toute retouche.

| cause | titres | servi |
|---|---|---|
| un poste de deux mots en « Manager » sur la ligne de l'exercice antérieur | `UG` « Production Manager », `REA` « Statutory Manager (10) » | la paie 2024 d'une personne sous ce « nom » |
| le prénom et le nom sur deux lignes, un mot chacun | `UFI` « Hongjun » / « Ning », `LOAR` « Dirkson » / « Charles » et « Glenn » / « D'Alessandro » | la moitié du nom ; chez `LOAR`, deux personnes pour une |
| un sigle ou la société collés devant le nom | `AP` « PEO—J. Brett McBrayer », `SCIA` « PEO Jeremiah R. Young », `THFF` « First Financial CorporationRodger A. McHargue » | ils restent au nom |
| administrateurs : l'en-tête est sur deux lignes, et deux lignes publiées ne tombent pas sur leur propre total | `SSB` (Metz : 92 917 + 100 706 pour un total publié de 180 706 ; Cofield : 270 d'écart) | les actions seules ; D199 refusait la relecture à cause de ces deux lignes |

## Règles

- **R1** : une case de deux mots qui finit par « Manager » est un poste.
- **R2** : deux cases d'un seul mot qui se suivent, aucune n'étant un poste, sont un nom,
  **seulement** si la seconde est sur l'exercice qui suit celui de la première, ou si la
  première est seule sur sa ligne et la seconde sur le dernier exercice. `FOSL`, qui ne publie
  que des noms de famille, ne doit pas bouger.
- **R3** : « PEO » ou « PFO » devant un nom se retire ; une société collée devant un nom est la
  fin du poste de la personne d'avant.
- **R4** : la relecture de D199 est gardée si au plus une ligne complétée sur cinq ne tombe pas
  sur son total et si huit au moins y tombent. Une ligne nouvelle y tombe toujours. Les
  montants sont servis tels que publiés, jamais corrigés.
  **Réécrite après le premier passage sur les gels et avant la lecture du panel neuf** :
  `SSB` a trois lignes en écart et non deux (Snively, 2 500 $), et chez `VNOM` la règle
  servait 1 095 400 $ d'actions à Austen Gilfillian en laissant 504 307 $ de côté. Une
  ligne en écart n'est donc tolérée que si ses cases **dépassent** son total (une colonne
  oubliée fait l'inverse), pour une ligne complétée sur quatre au plus.

## Critères

Sans et avec les règles, sur tous les tableaux gelés, puis sur un panel neuf (rangs SEC
5601 à 5900, absents de tout gel, non lu avant la retouche).

- **C0** : Peter A. Hiltunen (`UG`) porte 232 872 en 2024 ; Gonzaga et da Veiga (`REA`)
  36 109 et 14 563 ; « Hongjun Ning », « Dirkson Charles », « Glenn D'Alessandro »,
  « J. Brett McBrayer » et « Rodger A. McHargue » sont servis ; David R. Brooks (`SSB`) porte
  60 000 de jetons et 12 800 000 d'autres montants.
- **C1** : aucun montant déjà servi ne change et aucune ligne ne disparaît, dirigeants et
  administrateurs.
- **C2** : chaque mot d'un nom changé est écrit dans le tableau.
- **C3** : aucun couple (nom, exercice) en double n'est créé.
- **C4** : chaque nom changé et chaque tableau d'administrateurs changé est relu à la main.
- **Refus** : une personne qui disparaît ou une paie donnée à un autre ; la règle fautive n'est
  pas appliquée. Aucune règle n'est retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_noms_restants.py`, 2026-12-16)

| | gelés | panel neuf (rangs 5601 à 5900) |
|---|---|---|
| tableaux (dirigeants et administrateurs) | 4 767 | 178 |
| tableaux changés | 9 | 0 |

- **C0 tenu.** Chez `UG`, la paie 2024 rendue à Peter A. Hiltunen se recoupe : la moyenne
  de 209 028 et 232 872 est 220 950, celle que l'émetteur balise pour ses autres dirigeants.
- **C1, C2 et C3 tenus** sur les deux panels : aucun montant déjà servi ne change.
- **C4 tenu** : les neuf titres relus à la main, `UG`, `REA`, `UFI`, `LOAR`, `AP`, `THFF`,
  `SCIA`, les administrateurs de `SSB` et ceux de `FNMA` (onze lignes complétées, dix sur
  leur total).
- **Servi tel que publié** : Metz, Cofield et Snively (`SSB`), dont les cases dépassent le total
  imprimé de 12 917, 270 et 2 500 $.
- **Limites** : le panel neuf ne porte aucun cas. Il montre l'absence de casse, pas que
  toutes les formes sont couvertes. Duberstein (`FNMA`) garde des actions à `null` : son
  montant publié est négatif (−26 090) et sa parenthèse est dans la case d'à côté.
- **Vu, non traité** : `VNOM` publie ses actions sous « Performance Based » et « Time Vested » ;
  elles restent absentes. Ajouté à D208.

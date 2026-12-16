# D210 : le tableau des administrateurs publié, et jamais trouvé

Causes et règles tirées du panel de travail le 2026-12-16 ; critères écrits le même jour,
règles figées, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_administrateurs_sans_titre`.

## Constat

`ticker_governance("WU")` sert `director_compensation.rows: []` (relu au MCP le 2026-12-16),
alors que sa circulaire publie dix administrateurs. Le défaut dépasse `WU` : 1 535 sociétés
gelées n'ont aucune grille d'administrateurs. Beaucoup n'en publient pas (fonds, sociétés
sans activité) ; sur une tranche d'une sur six, une soixantaine en publient une, dont
`KO`, `PG`, `ON`, `CTAS` et `PFG`.

La lecture cherche la phrase « director compensation » AVANT le tableau. Or :

| cause | exemples |
|---|---|
| le titre est la première ligne du tableau lui-même | `WU` |
| le titre est écrit autrement : « Compensation of Directors », « Trustee Compensation », « Board Compensation », « Directors' Compensation » | `ON`, `ACRE`, `SEVN`, `SINT`, `NBBK` |
| le tableau n'a pas de titre, ou le titre est trop loin | `ARES`, `VAC`, `ACLS`, `ORGO` |
| l'en-tête tient sur plus de huit lignes, lignes vides comprises | `KO`, `USLM`, `ERIE` |
| l'en-tête dit « Fee Earned », au singulier, ou « Other » seul | `LFCR`, `BCML`, `PHIO` |

Le titre varie trop pour en dresser la liste. L'en-tête, lui, est fixé par le règlement de
la SEC (item 402(k)) : « Fees Earned or Paid in Cash » et « Total ».

## Règles

Elles ne jouent qu'en **dernier**, quand toutes les autres lectures ne rendent **aucun**
administrateur.

- **R1** : tout tableau de la circulaire dont l'en-tête, lignes empilées, porte une colonne
  « Fees Earned » ou « Fees Paid », un « Total », un nom, et pas de « Salary », est essayé,
  dans l'ordre du document.
- **R2** : il est servi **entier ou pas du tout**. Chaque ligne retombe sur son total
  publié ; chaque nom a deux mots et n'est pas un poste ; il n'y a pas plus de lignes
  payées publiées que servies.
- **R3** : un en-tête en milliers (« ($000) ») est contrôlé en dollars, puis rendu dans
  l'unité publiée : D200 la reconnaît et convertit (`published_in_thousands: true`).
- **R4** : une colonne « Other » seule est celle des autres rémunérations.

## Critères

Sans et avec les règles, sur le panel de travail (rangs `[0::6]` des 1 535), puis sur un
**panel neuf** (rangs `[1::6]`), jamais lu.

- **C0** : `WU` sert dix administrateurs, Julie M. Cameron-Doe à 315 000 $.
- **C1** : aucun titre déjà servi ne change, ni dirigeants ni administrateurs.
- **C2** : tout montant servi est écrit sur la ligne publiée de la même personne.
- **C3** : chaque tableau gagné est relu contre sa grille : c'est la paie des
  administrateurs de la société, chaque montant est sous son intitulé, chaque nom est une
  personne.
- **C4** : aucune ligne payée ne manque ; si le tableau suivant continue le premier sans
  en-tête, c'est dit.
- **C5** : la lecture la plus lente ajoute moins de 3 s (plafond de 18 s de la route).
- **Refus** : un montant mal rangé, une personne qui n'est pas administrateur, ou un
  tableau qui n'est pas celui de leur paie. Aucune règle n'est retouchée après lecture du
  panel neuf sans un panel de plus.

## Résultats (`scripts/measure_administrateurs_sans_titre.py`, 2026-12-16)

| | panel de travail | panel neuf |
|---|---|---|
| circulaires lues | 264 | 256 |
| titres avec administrateurs, avant → après | 91 → 138 | 81 → 114 |
| dirigeants servis | 140 → 140 | 134 → 134 |
| lignes payées hors de leur total | 0 | 0 |

- **C0 tenu** : `WU` sert dix administrateurs. Chaîne complète rejouée en direct : Julie M.
  Cameron-Doe à 315 000 $, `published_in_thousands: true`. `KO` en sert onze (Herb Allen,
  311 229 $).
- **C1 tenu** : aucun titre déjà servi ne change, sur les 520 circulaires.
- **C2 tenu** : aucun montant n'est servi hors de la ligne publiée de la même personne.
- **C3 tenu** : les 33 tableaux du panel neuf (`D`, `MKC`, `FITB`, `IFF`, `SIRI`, `RMBS`…)
  ont été relus, intitulés, noms et montants ; pour les 47 du panel de travail, la relecture
  a porté sur les noms, les montants et les premières lignes du tableau. Aucun n'est un
  autre tableau.
- **C4 tenu** : `NTWK` ressort, c'est une ligne de sommes sans nom. Huit tableaux sont suivis
  d'un tableau sans en-tête de jetons ; aucun ne continue le premier (honoraires d'audit,
  options en circulation, dirigeants).
- **C5 tenu** : relus seuls, les titres les plus lents prennent 0,12 s de plus au pire
  (`CITR`). Les durées du gel (34 s au pire, chez les dirigeants que ce lot ne touche pas)
  sont prises à trois lectures en parallèle et ne se comparent pas à la route.
- **Une retouche pendant le gel, hors des règles** : l'unité « en milliers » se cherche aussi
  dans le texte aux cases séparées. Sans cela, une page sans espace entre deux cases aurait
  servi 305 $ pour 305 000 $. `WU` était juste sans elle ; aucun cas réel n'a été vu.
- Le changement du motif de D200 (« 315.0 » reconnu pour 315) ne modifie rien sur ses gels.

## Limites

- Un titre sur six environ gagne son tableau ; les mille autres sociétés gelées sans grille
  n'ont pas été relues. Les refus du panel neuf n'ont pas été dénombrés.
- Une circulaire ancienne reste servie avec sa date : celle d'`ERIE` publie l'exercice 2007,
  celle d'`EACO` l'exercice 2018.
- Refusés (D210-2) : `PG` (intitulés décalés, jetons en deux colonnes et leur total),
  `KRMN` (« David Stinnett, Chairman »), `RMNI` et `FRT` (jetons en plusieurs colonnes),
  `PRKA` (deux noms dans l'en-tête), `GECC` (en-tête abîmé), `BIRD` (total publié qui ne
  tombe pas sur ses cases). `FA` et `VIRT` intitulent « Equity Awards » : D208-2.

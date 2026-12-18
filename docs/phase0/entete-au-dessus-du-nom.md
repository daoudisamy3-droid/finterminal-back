# D203-13 : l'en-tête au-dessus de « Name / Year », et la colonne « Stock » (Nutex Health)

Cause, règle et critères écrits le 2026-12-18, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_entete_au_dessus_du_nom`.

## Constat

Lu en direct à la SEC le 2026-12-18 (circulaire 2026 de `NUTX`, `0001628280-26-017681`), avec la
chaîne de `main` (`7d09a78c`). Aucune ligne servie, 16 lignes payées non lues ; au MCP le même jour,
`rows_not_read: 16`.

Le tableau est trouvé, mais son en-tête tient sur deux lignes, dans l'ordre inverse de l'usage :

```
                              Salary  Stock (8)  Bonus  Option Awards  All Other Compensation (7)  Total
Name and Principal Position   Year    ($)        ($)    ($)            ($)                         ($)
```

edgartools retient la première ligne (« salary » et « total » y sont) : la colonne de l'exercice,
sur la seconde, n'est jamais vue, et toute ligne sans exercice est sautée. La relecture d'en-tête
empilé de D191 trouve bien les deux lignes, mais elle exige que chaque ligne tombe sur son total :
« Stock (8) » n'est reconnu par aucun intitulé (edgartools veut « Stock Awards »), donc les actions
manquent à toutes les lignes qui en ont.

Une ligne reste hors de son total chez l'émetteur : Jon Bates 2025, publiée **923 205** sous des
cases qui font 350 000 + 239 669 + 279 880 + 54 656 = **924 205** (1 000 $ d'écart).

`BB` (BlackBerry), versé avec `NUTX` à D203-13, a une autre cause (appels de note collés aux montants,
« 304,0868 » pour 304 086 et la note 8 ; colonne « Equity Awards » ; nom collé au poste) : la règle
ci-dessous ne le change pas (vérifié avant lecture des panels), il passe à D203-14.

## Règle

Dans la relecture de D203-2 (`read_rows_under_year`), qui ne joue que quand une ligne ne tombe pas
sur son total ou que rien n'est servi, et seulement **quand rien n'est servi** :

- **R1** : l'en-tête étalé sur plusieurs lignes est empilé en une (`_stacked_grid` de D191) avant
  le recalage des exercices.
- **R2** : un intitulé qui, appels de note et « ($) » ôtés, se réduit à « Stock » est la colonne
  des actions attribuées (ajouté à `_NEAR_TITLES`, qui ne sert que dans cette relecture).

Le tableau relu n'est servi que si `_proven_table` le tient : chaque nom est une personne, chaque
ligne payée tombe sur son total, une sur quatre au plus le dépasse quand huit autres prouvent les
colonnes. Aucune garde n'est desserrée.

## Critères (fixés avant lecture)

Deux panels neufs, sans aucun titre gelé ni relu par un lot de paie : `neuf`, le tirage des lots
précédents (60 au plus) ; `cible`, les circulaires 2026 que la recherche plein texte de la SEC rend
pour « Salary Stock » (une colonne d'actions à l'intitulé nu juste après le salaire).

- **C0** : en direct, `NUTX` sert 16 lignes, lignes non lues 0 ; Vo 2025 : 2 197 420 (total publié
  du tableau), Vo 2023 : 1 020 395 (le total du directeur général que la société balise) ; Bates 2025
  servie telle que publiée et comptée hors total (1).
- **C1** : sur les grilles de dirigeants gelées, aucune ligne juste ne change, aucune ne disparaît.
- **C2** : sur les grilles d'administrateurs gelées, aucun montant servi ne change.
- **C3** : chaque société changée du gel est relue à la main, trois lignes au plus.
- **C4** : sur les deux panels, aucun montant juste ne change ; chaque tableau gagné est dit et relu.
- **C5** : aucune lecture au-delà de 12 s (plafond de la route : 18 s).
- **Refus** : un seul montant servi faux. Aucune règle retouchée après lecture sans un panel de plus.

## Résultats (2026-12-18)

Règle non retouchée après lecture (`entete-au-dessus-du-nom.json`). Le premier panel n'a rendu que
six circulaires neuves (40 titres tirés, 34 sans circulaire) : un second (`neuf_2`, `cible_2`,
circulaires de 2025, recherche « Salary Stock » et « Stock Bonus ») a été lu, sans rien changer à la
règle. 29 circulaires neuves au total.

| Critère | Résultat |
|---|---|
| C0 | tenu : `NUTX` 16 lignes, lignes non lues 0 (16 avant). Vo 2025 : 2 197 420 ; Vo 2023 : 1 020 395, le total du directeur général que la société balise ; Bates 2025 servie telle que publiée, seule ligne hors total |
| C1 | tenu : 2 653 grilles de dirigeants gelées, aucune ligne servie ne change, aucune perdue. Deux sociétés servies vides gagnent leur tableau : `LMAT` (13 lignes) et `VSH` (15) |
| C2 | tenu : 2 471 grilles d'administrateurs gelées, aucun changement |
| C3 | tenu : `LMAT`, `VSH` relues ci-dessous, chaque ligne sur son total publié |
| C4 | tenu : 29 circulaires neuves sur deux panels, aucune lecture ne change. Parmi les témoins, `FTK` (6 lignes) et `TRON` (6) passent de vide à servi, relus ci-dessous ; `VAC`, `OFIX`, `LHX`, `ANDE`, `KO`, `EOG`, `CRWD`, `TMDX`, `PODD`, `ALNT` inchangés |
| C5 | **non tenu au sens strict, et pas du fait de la règle** : `SMR` (servi vide avant comme après) lu en 12,19 s au premier panel, 13,42 s au second. Sur la même page, trois fois chacun : 10,92 / 12,76 / 12,22 s avant, 13,55 / 11,84 / 10,81 s après (le second panel tournait en même temps). D203-12 l'avait mesuré à 11,26 s. Le plafond de la route (18 s) tient ; la durée de `SMR` est un défaut antérieur, versé à D203-14 |

**Relus à la main contre la circulaire** (trois lignes par société) :

- `LMAT` : « Stock Awards » et « Option Awards » valent tous deux 1 050 000 en 2025 (LeMaitre) ;
  806 347 + 1 050 000 + 1 050 000 + 680 015 + 194 628 = 3 780 990, le total publié. 2024 :
  3 235 558, juste. Même en-tête sur deux lignes que `NUTX` (« Name and Principal » / « Position Year »).
- `VSH` : Zandman 2025, 1 319 383 + 500 000 + 1 805 615 + 845 517 (retraite) + 444 341 =
  4 914 856 ; 2024 et 2023 justes, la prime au résultat (656 520, 3 421 960) dans sa colonne.
- `FTK` : Ezell 2025, 561 994 + 1 356 750 + 662 805 + 22 827 = 2 604 376 ; Clement et Blakeway justes.
- `TRON` : Miller 2025, 537 288, le total que la société balise. **Une ligne hors total chez
  l'émetteur** : McKinnon 2024, imprimé 181 500 + 113 930 (options) + 25 000 sous un total de
  **206 500**, qui omet les options. Servie telle que publiée, comptée dans `rows_off_total`.

Aucun montant servi n'est faux. Les écarts (`NUTX` Bates 2025, `TRON` McKinnon 2024) sont imprimés
par l'émetteur.

## Limites

- **La règle ne joue que quand rien n'est servi** : un tableau déjà servi en partie avec cet en-tête
  n'est pas relu par elle.
- **Versé à D203-14** : `BB` (notes collées aux montants, « Equity Awards », nom collé au poste),
  `VUZI`, `PED` (aucun tableau trouvé), `SMR`, `HCAT`, `ESCA`, `TXMD` (vides, tableau présent, cause
  non cherchée), `CMTL` (2 lignes non lues sur 10), et la durée de lecture de `SMR`.

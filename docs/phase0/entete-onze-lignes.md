# D203-10 : un en-tête de paie plus haut que huit lignes (L3Harris, Andersons)

Causes, règle et critères écrits le 2026-12-17, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_entete_onze_lignes`.

## Constat

Lu en direct à la SEC le 2026-12-17. Les deux tableaux sont là, sous leur titre, et rien n'est servi ;
le compte des lignes non lues est `null`, parce qu'aucune ligne chiffrée n'est vue dans les neuf
premières lignes de la grille (`MAX_HEADER_ROWS = 8`, plus une) :

| Titre | Lignes de la grille avant la première ligne chiffrée | Forme |
|---|---|---|
| `LHX` | 11 : deux vides, huit d'intitulés (« Change in / Pension / Value and / Nonqualified / Deferred / Compensation / Earnings »), une vide | première ligne chiffrée en 12ᵉ position |
| `ANDE` | 10 : une vide, sept d'intitulés et de lettres de colonne, puis le nom seul sur sa ligne et le poste sur la suivante | première ligne chiffrée en 11ᵉ position |

Mesuré avec la limite seule changée, rien d'autre : à 11, `LHX` sert 15 lignes (Kubasik 2025 :
total 25 617 590) et `ANDE` 16 (Krueger 2025 : total 5 472 539), les montants publiés. À 10, `LHX`
reste vide. Aucun des autres titres de la dette ne bouge à 12 (`VAC`, `ALNT`, `OFIX`, `VUZI`, `PED`,
`SMR`, `NUTX`, `BB`, `HCAT`, `FTK` restent vides, `CMTL` garde ses 8 lignes) : chacun a sa propre
cause, versée à D203-11.

## Règle

- **R1** : `MAX_HEADER_ROWS` passe de 8 à **11**, le plus petit nombre qui lit `LHX`. La limite sert à
  toutes les lectures qui cherchent où l'en-tête finit (dirigeants, administrateurs, compte des
  lignes non lues) : une seule valeur, pas une limite par lecture.
- **R2** : rien d'autre ne change. Chaque lecture garde ses contrôles : un tableau n'est servi que si
  ses lignes tombent sur leur total.

## Critères (fixés avant lecture)

Deux panels neufs, sans aucun titre gelé ni relu par un lot de paie : `neuf`, le tirage des lots
précédents (60 au plus) ; `cible`, les circulaires 2026 que la recherche plein texte de la SEC rend pour
« Name and Principal Position » ou « Change in Pension Value » (60 au plus).

- **C0** : en direct, `LHX` sert 15 lignes et `ANDE` 16, avec les deux totaux publiés ci-dessus ; le
  compte des lignes non lues n'est plus `null` chez eux.
- **C1** : sur les grilles de dirigeants gelées, aucune ligne juste ne change, aucune ne disparaît.
- **C2** : sur les grilles d'administrateurs gelées, aucun montant servi ne change ; chaque changement
  est relu.
- **C3** : chaque société changée du gel est relue à la main, trois lignes au plus.
- **C4** : sur les deux panels, aucun montant juste ne change ; chaque tableau gagné est dit et relu.
- **C5** : aucune lecture au-delà de 12 s (plafond de la route : 18 s).
- **Refus** : un seul montant servi faux. Aucune règle retouchée après lecture sans un panel de plus.

## Résultats (2026-12-18)

Règle non retouchée après la lecture des panels (`entete-onze-lignes.json`) :

| Critère | Résultat |
|---|---|
| C0 | tenu : `LHX` 15 lignes, `ANDE` 16, totaux publiés ; lignes non lues 0 chez les deux (`null` avant) |
| C1 | tenu : 2 653 grilles de dirigeants gelées, aucun changement, aucune ligne perdue |
| C2 | tenu : 2 471 grilles d'administrateurs gelées, aucun changement |
| C3 | sans objet : aucune société du gel ne change |
| C4 | tenu : aucun montant servi ne change. `neuf` (44 titres, 36 sans circulaire) : rien. `cible` (52 circulaires) : **six tableaux gagnés**, `ABBV` 13 lignes, `INDB` 13, `SEB` 13, `GATX` 15, `PAHC` 14, `KO` 15. Les 99 lignes gagnées (avec `LHX` et `ANDE`) tombent sur leur total publié, à 1 $ près pour trois lignes ; chez les huit, le total le plus récent du dirigeant est celui que la société balise |
| C5 | **manqué, comme avant le lot** : `SMR` 13,3 s au panel, lu pendant que la suite de tests tournait ; mesuré seul, 9,5 à 11,3 s avec 8 et 10,8 à 11,6 s avec 11. `HCAT` 11,4 à 11,8 s contre 11,5 à 12,5 s. Ni l'un ni l'autre ne gagne de ligne. `LHX` passe de 6,3 à 6,6 s à 0,9 s |

Le gel ne gagne rien : aucune de ses grilles ne porte un en-tête de plus de huit lignes. Le gain est
donc prouvé hors du gel, sur `cible`, et c'est `KO` (Coca-Cola) qui était resté vide à D212-5, cause
non cherchée.

## Limites

- Un en-tête de plus de onze lignes reste illisible (test `..._taller_than_the_limit_...`) ; aucun vu.
- **Versé à D203-11** : `VAC` (exercice sous le nom, pas de colonne d'année), `ALNT`, `OFIX`, `VUZI`,
  `PED`, `SMR`, `NUTX`, `BB`, `HCAT`, `FTK`, une cause par titre ; `PCAR`, `LKFN`, `PGY`, `MOD`, `FORM`,
  `RBC`, `COFS`, `CVGI` sans tableau trouvé ; `CMTL` (2 lignes non lues sur 10).

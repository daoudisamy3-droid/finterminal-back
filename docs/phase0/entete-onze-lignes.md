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

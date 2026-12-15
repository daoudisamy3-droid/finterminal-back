# D204 : une seconde colonne « Total … » prend la place de la paie totale

Constat, règle et critères écrits le 2026-12-15, **avant** la retouche et avant la
lecture du panel neuf. Rejouer : `python -m scripts.measure_second_total`.

## Constat

Quand deux en-têtes contiennent « Total », edgartools garde le **dernier**. Sur 4 107
grilles gelées, douze sont dans ce cas sans retomber sur leurs totaux :

| titre | tableau | lu | paie totale publiée |
|---|---|---|---|
| `HGV` | administrateurs | « Total Number of Outstanding Equity Awards » : 5 256 | « Total($) » : 415 334 |
| `ES` | dirigeants | « Adjusted SEC Total » : 11 389 421 | « SEC Total » : 13 578 154 |
| `FIG` | dirigeants | « 2024 Total Excluding Amounts… » | « Total per SEC Rules » |
| `FSK`, `OTF`, `FSCO`, `OBDC` | administrateurs | « … from the Fund Complex » | « … from the Company » |
| `PPL`, `CUZ` | administrateurs | « Total » | le même : le premier est un sous-total des honoraires |
| `PATK`, `ESE`, `NRG` | dirigeants | — | ce n'est pas le tableau de paie (D201, D203) |

`ES` relu au MCP le 2026-12-15 vers 12:10 UTC : `executive_compensation` sert 11 389 421
pour 2024 quand `pay_vs_performance` de la même réponse porte 13 578 154, balisé par
l'émetteur. Les exercices 2025 y manquent aussi.

Ni le rang ni le libellé ne tranchent : `PPL` et `CUZ` publient la paie en dernier,
`HGV` et `ES` en premier.

## Règle

Quand plusieurs en-têtes sont classés « total », la colonne retenue est celle où le plus
de lignes retombent sur la somme de leurs composantes. Le choix d'edgartools reste en
place si aucune autre ne fait strictement mieux. L'autre total borne alors la
lecture : son montant n'est ni pris pour la paie, ni compté dans la somme.

## Critères (fixés avant lecture)

- **C0** : `HGV` sert 415 334 pour Potter, `ES` 13 578 154 pour Nolan en 2024.
- **C1** : aucune ligne qui retombait sur son total ne change ; `PPL` ne change pas.
- **C2** : tout montant neuf est sur une ligne qui retombe sur son total.
- **C3, panel neuf** : circulaires 2026 jamais gelées que la recherche plein texte de la SEC
  rend pour « total compensation from the fund complex », « SEC total » et « total number of
  outstanding » (40 titres au plus par recherche, dans l'ordre rendu). C1 et C2 y tiennent,
  et chaque tableau changé est relu.
- **Refus** : une seule ligne juste perdue ou changée. La règle n'est pas retouchée après
  lecture du panel neuf sans un second panel.

## Résultats (`scripts/measure_second_total.py`)

| | tableaux gelés | panel neuf |
|---|---|---|
| titres / tableaux | 4 110 tableaux | 48 titres, 61 tableaux, 0 erreur |
| lignes justes avant → après | 33 489 → 33 535 | 271 → 284 |
| tableaux changés | 6 | 1 |
| lignes justes perdues ou changées | 0 | 0 |
| montants neufs sur une ligne qui ne retombe pas sur son total | 0 | 0 |

- **C0 passe** : `HGV` Potter 415 334 ; `ES` Nolan 13 578 154 en 2024, et ses cinq lignes 2025
  reviennent (14 987 168 pour Nolan, le montant balisé).
- **C1 et C2 passent** : `PPL` et `FIG` ne changent pas. `FSK` passe de 2 à 11
  administrateurs ; `OTF`, `OBDC` (5 chacun) et `FSCO` (6), vides avant, sont servis : la paie
  de CE fonds, pas celle du groupe.
- **C3 passe** : le seul tableau changé est `D` (Dominion Energy), dont la dernière colonne est
  « Realized Pay (Non-SEC Total) ». La production sert 9 089 038 $ pour son directeur général en
  2025 (relu au MCP le 2026-12-15 vers 12:09 UTC) ; la règle rend 16 037 850 $, et 12 904 625 et
  6 278 835 $ pour 2024 et 2023 : les trois montants balisés par l'émetteur.

Le comptage a été retouché **avant** la lecture du panel neuf : lu par blocs, il ne voyait
pas les grilles à une case par colonne ; il compte désormais ce qui sera servi.

Ce que le panel ne prouve pas : il vient de trois recherches, dont deux rendent peu de titres
jamais gelés (6 et 2). Un tableau dont aucune ligne ne retombe sur un total garde le choix
d'edgartools, donc peut encore servir un faux total ; aucun n'a été vu sur les grilles lues.

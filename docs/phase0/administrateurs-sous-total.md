# D210-6 : les administrateurs servis sous leur total (Schwab, CRH, Middlesex Water)

Causes et règles tirées de la lecture en direct le 2026-12-17 ; critères écrits le même jour, **avant** de lire les panels.
Rejouer : `python -m scripts.measure_administrateurs_sous_total`.

## Constat

Les vingt sociétés que la dette nomme, relues en direct contre leur tableau publié :

| Cause | Titres |
|---|---|
| **le total publié est faux, ou compte ce que les cases ne disent pas** : nos montants sont ceux du document | `PODD`, `AMN`, `RPRX`, `AR`, `BLK`, `MRSH`, `SO`, `WOLF`, `FLZH`, `LQDT`, `MDT`, `SDOT`, `SQFT` |
| déjà sur leur total depuis D208-5 (attributions non précisées comprises) | `EXC`, `BRX`, `CDP`, `MAMO` |
| une colonne tue chez nous | `SCHW`, `MSEX`, `CRH` |

`PODD` (suivie) écrit 14 443 $ et 149 306 $ pour Robert L. Huffines, et un total de 149 306 $. Rien à corriger chez nous.

Les trois vrais défauts :

- `SCHW` : « Fees Earned or Paid in Cash » coiffe deux colonnes, « Cash » et « Deferred into Restricted Stock Units or
  Options » ; aucun jeton n'était servi, pour quatorze administrateurs.
- `MSEX` : la colonne d'actions s'intitule « Common Stock ($) ».
- `CRH` : « Share Awards (i) $’000 », l'unité écrite dans l'intitulé.

La lecture par groupes de colonnes de D210-2 sait lire ces tableaux. Elle ne jouait que si **rien** n'était servi.

## Règles

- **R1** : quand une ligne servie est **sous** son total de plus de 2 $, chaque tableau est relu par groupes de colonnes.
- **R2** : la relecture n'est gardée que si les personnes et les totaux sont les mêmes, et si chaque ligne qu'elle change
  tombe sur son total (garde de D210-5). Un total publié faux ne change donc rien.
- **R3** : dans cette lecture, « Common Stock » seul est une colonne d'actions, et l'unité « $’000 » est ôtée de l'intitulé.
- Ce que l'émetteur range sous « Fees Earned or Paid in Cash » y reste, même différé en actions ou options (`SCHW`).

## Critères (fixés avant lecture)

Panels lus en direct à la SEC : `controle` (les vingt, et les dix-sept titres témoins de D208-5) ; `juste` (une société sur
douze de celles que D210-5 servait sur leur total, décalées de six rangs par rapport à D208-5) ; `neuf` (recherche plein
texte de huit intitulés, sociétés jamais gelées ni relues).

- **C0** : `SCHW`, `MSEX` et `CRH` servent chaque administrateur sur son total ; `SCHW`, Brown : jetons 185 000.
- **C1** : aucune ligne déjà sur son total ne change, sur les gels comme en direct.
- **C2** : chaque tableau changé est relu contre ses colonnes publiées.
- **C3** : aucun total servi ne change, aucune personne n'apparaît ni ne disparaît d'un tableau servi.
- **C4** : le nombre de gains hors des trois est dit, même nul ; moins de trois, la règle n'est pas prouvée.
- **C5** : moins de 3 s de plus au pire.
- **Refus** : un seul montant faux ajouté. Aucune règle retouchée après lecture sans un panel de plus.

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

## Résultats (2026-12-17)

| Critère | Mesure | Verdict |
|---|---|---|
| C0 | `SCHW` 14 sur 14, `MSEX` 9 sur 9, `CRH` 12 sur 12 sur leur total ; Brown : jetons 185 000 | tenu |
| C1 | 2 471 grilles et 1 193 circulaires gelées, 120 circulaires en direct : aucune ligne juste ne change | tenu |
| C2 | les dix sociétés changées sont relues en direct, ligne à ligne, contre leurs colonnes publiées | tenu |
| C3 | aucun total, aucune personne ne change | tenu |
| C4 | **sept sociétés de plus, toutes dans les gels** ; aucune dans les panels `juste` (75) et `neuf` (9) | tenu |
| C5 | 0,25 s au pire (`BLK`), un titre à la fois | tenu |

Les sept que la dette ne nommait pas :

| Titre | Cause | Avant |
|---|---|---|
| `EPAC` | provision, comités et présidence en trois colonnes | 70 000 $ de jetons pour 95 000 (Altavilla) |
| `GEF`, `CTGO`, `REPX` | « Fees ($) », « Fees or paid in cash », « Board Fees » | aucun jeton |
| `GETY` | « Total Fees earned or paid in cash » | aucun jeton |
| `SOTK`, `MGNI` | une note collée au montant, « 50,0001 », « $75,7505 » | aucune option ; une ligne sans jetons |

Le premier relevé donnait 2,9 s de plus pour `BRX`. Les tableaux qui ne portent aucun des totaux servis sont depuis
sautés : c'est une économie, pas une règle (R2 exige les mêmes totaux), et les dix titres relus après rendent les mêmes
lignes que le gel. Les gels ont été rejoués en entier avec le code final.

## Limites

- Le panel `neuf` est mince : neuf circulaires, dont quatre servies. La preuve du gain vient des gels.
- **Un total publié faux n'est pas signalé.** `PODD`, `AMN`, `RPRX` et dix autres sont servis tels que publiés, et rien ne dit
  au lecteur que la somme ne tombe pas. Versé à D210-7.
- `SQFT` reste sans administrateur : le tableau est servi entier ou pas du tout, et l'émetteur additionne mal une ligne.
- Des notes restent collées à des noms : `SCHW` « Brian M. Levitt6 », `SOTK` « Philip Strasburg6 », `CRH` « P. Decker (iii) »,
  `MSEX` « Dennis W. Doll* ». Antérieur au lot, versé à D210-7.

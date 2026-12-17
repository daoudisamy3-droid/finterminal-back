# D216 : une paie totale servie plus basse que le salaire

Causes et règles tirées des gels le 2026-12-17 ; critères écrits le même jour, règles figées,
**avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_total_sous_salaire`.

## Constat

`ticker_governance("CINF")`, relu au MCP le 2026-12-17 : `total` **40 027** pour Stephen M. Spray,
salaire 1 130 250 ; le montant balisé de la même réponse est 5 943 492. Sur les 2 836 grilles de
dirigeants gelées, sept titres servent un total inférieur à l'une de ses composantes :

| titre | cause | lu dans la grille |
|---|---|---|
| `CINF` | la ligne a 36 cases, l'en-tête 30 : « Autres avantages » tombe sous « Total » | 40 027 est « Autres avantages » ; les exercices 2024 et 2023 ne sont pas servis |
| `AROW` | même cause, dès la colonne des actions | chaque montant est servi sous l'intitulé d'à côté : les actions en options, la prime en retraite |
| `HY` | l'émetteur tape « $3,484.122 » | les cases font 3 484 122 |
| `WLKP` | aucune : le total imprimé est la quote-part de 10 % | 125 600 pour 1 256 000 |
| `ONMD`, `HWM`, `UTSI` | aucune : l'émetteur imprime ce total | Marchuk 2024 (`HWM`) : 4 459 105 sous des actions de 6 352 858 |

**Le défaut dépasse les totaux bas.** La même relecture, essayée sur toute ligne gelée hors de son
total, change 24 titres. Relus en direct à la SEC, quinze sont déjà justes ou inchangés sur leur page
(`COF`, `KEY`, `NDSN`… : c'est la grille gelée qui a perdu des cases, pas la production) et six
s'ajoutent aux trois de la dette : `ASAN` sert les actions en **prime** et le total en « Autres
avantages » ; `SCI` un total de 1 280 330 pour 13 222 269 ; `ENPH`, `ARLP`, `PI` et `SCIA` des
montants vides. La règle est donc élargie, avant toute lecture d'un panel neuf.

## Règles

- **R1** : quand une ligne servie ne tombe pas sur son total publié, les montants de chaque ligne
  sont rangés sous les intitulés **par leur rang**, seulement si la ligne porte, après l'exercice,
  autant de montants et de tirets que l'en-tête a d'intitulés.
- **R2** : à cette relecture, un montant dont la dernière virgule est un point (« 3,484.122 ») est lu
  comme un nombre entier.
- **R3** : la relecture n'est gardée que si plus de lignes tombent sur leur total, si aucun exercice
  servi ne disparaît, si une ligne déjà juste ne bouge pas, si chaque ligne changée devient juste, et
  si le tableau tient tout entier (`_proven_table`). Sinon
  rien ne change : le total bas de `WLKP`, `ONMD`, `HWM` et `UTSI` est celui que l'émetteur imprime.

## Critères

Deux panels neufs, aucun tableau de dirigeants de ces sociétés n'ayant jamais été gelé : `forme`,
toutes les sociétés dont une circulaire du 2025-12-17 au 2026-12-16 coupe « Compen-sation »
(recherche plein texte de la SEC) ; `neuf`, la suite du panel de D203-4, choisie sans regard pour
la forme.

- **C0** : lus en direct à la SEC, `CINF`, `AROW`, `HY`, `ASAN`, `SCI`, `ENPH` et `PI` servent chaque ligne sur son total, et le
  total du dirigeant principal est le montant balisé.
- **C1** : aucune ligne qui tombait sur son total ne change, gels et panels.
- **C2** : `WLKP`, `ONMD` et `HWM` restent tels que publiés.
- **C3** : chaque tableau changé hors de C0 est relu contre sa circulaire, montant par montant.
- **C4** : sur les panels neufs, chaque total encore inférieur à une composante est relu ; aucun
  n'est une erreur de lecture.
- **C4 bis** : sur les panels neufs, chaque ligne ajoutée ou changée tombe sur son total.
- **C5** : les panels portent au moins deux titres corrigés ; sinon la règle n'est pas prouvée hors
  des gels, et c'est dit.
- **C6** : la lecture reste sous 18 s, plafond de la route.
- **Second panel** (`neuf_2`), écrit après la lecture de `forme` et `neuf` et avant d'être lu, règles
  **inchangées** : les deux premiers ne portaient que 53 tableaux servis et aucun cas. Celui-ci prend
  toutes les sociétés dont un lot précédent servait déjà les dirigeants sans geler leur tableau :
  cette règle ne les a jamais vues. Mêmes critères C1 à C6, et les lignes hors de leur total d'un
  titre inchangé sont gelées aussi, pour juger C4.
- **Refus** : un seul montant faux ajouté. Aucune règle n'est retouchée après lecture d'un panel neuf
  sans un panel de plus.

## Résultats (`scripts/measure_total_sous_salaire.py`, 2026-12-17)

| | gels | en direct (contrôle et témoins) | `forme` | `neuf` | `neuf_2` |
|---|---|---|---|---|---|
| tableaux ou circulaires lus | 2 836 | 29 | 15 | 86 | 437 |
| servis | | 29 | 14 | 39 | 437 |
| titres corrigés | 12 | 9 | 0 | 0 | 0 |

- **C0 tenu** : `CINF` (5 lignes puis 15), `AROW` (6 puis 13), `HY`, `ASAN`, `SCI`, `ENPH` (2 puis 6),
  `PI`, et aussi `ARLP` et `SCIA`. 65 lignes corrigées ou ajoutées, toutes sur leur total. Le montant
  balisé du dirigeant principal est retrouvé partout où il existe : `CINF` 5 943 492, `AROW`
  1 572 406, `SCI` 13 222 269, `ENPH` 9 601 958, `PI` 7 108 558.
- **C1 tenu** : aucune ligne juste ne change. Les témoins (`EOG`, `CRWD`, `TMDX`, `TTAN`, `ARDX`,
  `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`…) sont identiques.
- **C2 tenu** : `WLKP`, `ONMD`, `HWM` inchangés.
- **C3 et C4 bis** : sans objet, aucun titre des panels neufs ne change.
- **C4 tenu sur `neuf_2`** : 9 titres sur 437 ont une ligne hors de son total, aucune n'a un total
  sous une composante ni un total absent. **Non jugé sur `forme` et `neuf`**, dont les lignes
  inchangées n'ont pas été gelées.
- **C5 MANQUÉ** : aucun cas sur 490 tableaux servis jamais vus par la règle. Le défaut est rare, et la
  règle n'est prouvée que sur les neuf titres qui l'ont fait écrire. R3 borne le risque : rien ne
  change sans retomber sur le total publié.
- **C6 tenu, après correction** : la relecture se déclenchait aussi pour un exercice de tirets et
  doublait le temps de `KXIN` (8,1 s puis 16,1 s). Limitée aux lignes qui portent un montant, elle
  coûte 4 s de plus au pire (`JCI`), et le plus lent est à 8,7 s. Ce correctif ne peut que retirer
  des relectures ; les gels et les neuf titres ont été relus après lui, à l'identique.

## Limites

- La relecture ne joue pas si une case de la ligne est vide au lieu d'un tiret : le compte ne tombe
  plus, et rien ne change.
- `ARLP` n'a pas déposé de circulaire depuis 2022 : ses montants sont justes mais anciens.
- `PHM` (PulteGroup), vu en passant : aucun dirigeant servi en direct, alors que sa grille gelée en
  porte un tableau. Cause non cherchée, laissée à D203-5.

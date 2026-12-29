# R89-3c — fins d'échéance et séances sans échange : rouvrir les cinq refusés ?

Sonde : `python -m scripts.measure_echeances_sans_echange` (`--fetch` relit
Yahoo et FRED ; sans option, rejoue le gel `echeances-sans-echange-gel.json`).

R89-3 (`docs/phase0/detail-matiere.md`) a refusé cinq contrats sur neuf, et
R89-3b les sert en refus nommé :

- **WTI** (`CL=F`) : un aller-retour au-delà de 15 % le 2008-09-22, et une
  clôture négative le 2020-04-20 ;
- **gaz naturel** (`NG=F`) : trois allers-retours, 2018-11-14, 2022-01-27 et
  2022-02-02 ;
- **platine** (`PL=F`) : un aller-retour le 2000-04-25, des barres plates
  (ouverture = plus haut = plus bas = clôture) jusqu'à 76 % des séances d'une
  année, et huit mois sans séance entre 2002 et 2007 ;
- **or** (`GC=F`) et **argent** (`SI=F`) : des barres plates, souvent à volume
  nul (or 14 % en 2018, argent 28 %).

R89-3 a rapproché **de mémoire** deux allers-retours (WTI 2008-09-22, gaz
2022-01-27) d'une fin d'échéance, sans calendrier lu. Ce lot lit le calendrier
publié et décide une règle.

## La source du calendrier

Les règlements des contrats, CME Group, déposés dans
`docs/sources/cme-fin-de-cotation-2026-12-29.md` (URL, SHA-256, passages
transcrits) :

- **WTI** (chapitre 200, règle 200102.F) : fin de cotation le **troisième jour
  ouvré avant le 25** du mois qui précède la livraison ; si le 25 n'est pas
  ouvré, le troisième jour ouvré avant le dernier jour ouvré qui précède le 25 ;
- **gaz** (chapitre 220, règle 220102.F) : le **troisième jour ouvré avant le
  premier jour** du mois de livraison ;
- **platine, or, argent** (chapitres 105, 113, 112) : le **troisième jour ouvré
  avant la fin** du mois de livraison.

Ce sont les règlements **en vigueur** : les appliquer à 2000 ou 2008 est une
hypothèse, et elle est dite à chaque date.

**Jour ouvré** : une séance que Yahoo sert pour le symbole lui-même. Aucun
calendrier des jours fériés de la bourse n'est déposé ; une séance servie un
jour férié, ou manquante, décalerait une fin de cotation d'une séance, et la
mesure le dirait par une distance de 1.

**Séance de changement** : la première séance après une fin de cotation. D118
(`docs/phase0/matieres-echeances.md`) a vu la série continue rejoindre le
contrat suivant exactement à cette séance, pour le WTI (23/11/2026) et le gaz
(27/11/2026).

## Critères, posés le 2026-12-29 AVANT toute lecture des cours

Seuils de R89-3 inchangés : saut au-delà de **15 %** en une séance,
aller-retour si la séance suivante en efface au moins **80 %**.

- **E1 — les cinq allers-retours contre le calendrier publié.** Pour chacun,
  la fin de cotation du contrat qui expire le mois du saut (WTI : le contrat du
  mois M+2 expire en M ; gaz : celui de M+1 ; platine : celui du mois même), et
  la distance en séances entre le saut et cette fin de cotation. **Un
  aller-retour est « en fin d'échéance » si et seulement si le saut tombe LE
  jour de la fin de cotation (distance 0)**, puisque la série suit le contrat
  qui expire jusqu'à ce jour-là inclus. Une distance de 1 se nomme, elle ne
  qualifie pas.
- **E2 — le poids des fins d'échéance dans tous les sauts.** Sur tous les sauts
  au-delà de 15 % du WTI et du gaz (15 et 35 selon R89-3), la part qui tombe une
  séance de fin de cotation ou de changement, contre la part de ces séances dans
  la série. Descriptif : au-delà de **trois fois** leur part, la note de base de
  la vue le chiffre.
- **E3 — une seconde lecture des allers-retours que E1 n'explique pas**,
  descriptive et qui ne décide rien (R89-2c n'a pas adopté de règle à deux
  sources) : la variation du même jour du prix comptant publié par l'EIA via
  FRED (`DCOILWTICO` pour le WTI, `DHHNGSP` pour le Henry Hub) ; pour le platine,
  la barre du jour et des deux voisines (ouverture, plus haut, plus bas,
  clôture, volume).
- **E4 — l'aller-retour inexpliqué pèse-t-il sur ce que la vue sert ?** Pour
  chaque aller-retour qui n'est pas en fin d'échéance, le moteur commun
  (`market_detail.compute`, tel quel) avec et sans la séance du saut : pire
  baisse (valeur, date du plus haut, date du plus bas), meilleur et pire mois.
  **Tenu si rien de cela ne change.**
- **S1 — la barre plate répète-t-elle la veille ?** Pour l'or, l'argent et le
  platine : nombre de barres plates, part à volume nul, et part dont la clôture
  est **exactement** celle de la séance précédente. **Tenu si au plus 10 %
  des barres plates répètent la veille** : une barre plate qui porte un cours
  neuf est un cours de compensation publié sans échange, pas un cours figé.
- **S2 — la barre plate suit-elle le marché ?** Rendement quotidien du contrat
  contre celui du fonds coté adossé au métal physique, lu chez Yahoo (`GLD`
  depuis 2004, `SLV` depuis 2006, `PPLT` depuis 2010), sur les dates communes
  consécutives dans les deux séries. Corrélation sur les séances à barre plate,
  et sur les séances échangées (barre non plate, volume positif). **Tenu si la
  corrélation des barres plates est d'au moins 0,8 ET d'au plus 0,1 sous celle
  des séances échangées.** Le fonds clôture à 16 h à New York, le contrat
  compense plus tôt : ce décalage touche les deux groupes, d'où la comparaison
  relative. Avant l'existence du fonds, les barres plates ne sont pas testées, et
  c'est dit.

## Règle de décision, fixée avant lecture

1. **Un aller-retour ne bloque plus une vue à lui seul.** Il est servi tel
   quel, nommé avec sa date et ses deux variations — la règle de R89-2d pour le
   change : nommer, ne jamais couper, ne jamais qualifier sans source. Il porte
   la qualification « fin d'échéance » **seulement** si E1 le place à distance
   0, avec la règle du chapitre citée. **Sauf si E4 manque** : un aller-retour
   inexpliqué qui fixe la pire baisse ou un mois extrême ferait servir un
   chiffre tenu par un point que rien n'explique, et la vue de ce symbole reste
   refusée.
2. **Les barres plates** : S1 et S2 tenus, la vue s'ouvre, et la part de
   séances sans échange se sert par année, nommée, comme une information et non
   un refus. S1 ou S2 manqué, le refus reste, avec la mesure.
3. **La clôture négative du WTI** (2020-04-20) : servie nommée, et la vue dit
   que la pire baisse se calcule sans elle (le moteur l'écarte, `dropped_rows`).
4. **Les mois manquants du platine** : le moteur les nomme (`missing_months`),
   il ne les comble pas ; ils ne sont pas une raison de refus.

Ce lot ne touche pas `app/`. Les symboles rouverts le seront par une ligne
suivante (route et outil inchangés de forme, refus retirés).

## Mesures du 2026-12-29 (21:50 et 21:51 UTC, depuis le poste, sans clé)

Protocole poussé au commit `4cc8ccde` avant la lecture, critères inchangés.
Deux lectures, chiffres identiques ; la seconde ajoute au gel le contrôle du
calendrier et **c'est le gel commité**.

**Contrôle du calendrier, avant toute conclusion** : sur les séances de Yahoo,
la règle donne pour novembre 2026 une fin de cotation le **20/11 (WTI)** et le
**25/11 (gaz, Thanksgiving absent des séances)**, donc des changements le 23/11
et le 27/11 — **exactement** les dates où D118 a vu la série rejoindre le
contrat suivant. Le calendrier tiré des règlements et des séances décrit donc
bien le changement de contrat de la série, pour ces deux-là.

### E1 à E4 : les cinq allers-retours

| symbole | aller-retour | fin de cotation la plus proche | distance | E1 | E3 (descriptif) | E4 |
|---|---|---|---|---|---|---|
| WTI | 2008-09-22, +15,66 % puis −11,83 % | 2008-09-22 (contrat d'octobre) | **0** | **fin d'échéance** | comptant WTI +17,84 % puis −12,04 % | sans objet |
| gaz | 2018-11-14, +17,95 % puis −16,52 % | 2018-11-28 | −9 | non expliqué | comptant Henry Hub 0,0 % puis +14,39 % | **tenu** |
| gaz | 2022-01-27, +46,48 % puis −25,95 % | 2022-01-27 (contrat de février) | **0** | **fin d'échéance** | comptant 0,0 % puis +28,44 % | sans objet |
| gaz | 2022-02-02, +15,79 % puis −11,14 % | 2022-01-27 | +4 | non expliqué | comptant +22,94 % puis −12,84 % | **tenu** |
| platine | 2000-04-25, +37,10 % puis −43,47 % | 2000-04-26 | **−1** | non expliqué | barres : volume 82, 1 382, 1 875 | **tenu** |

- **Les deux rapprochements de mémoire de R89-3 sont confirmés par le
  règlement** : le WTI le 2008-09-22 et le gaz le 2022-01-27 tombent le jour même
  de la fin de cotation du contrat qui expire.
- **Les trois autres ne sont pas des fins d'échéance.** E3, sans rien décider :
  le comptant Henry Hub bouge dans le même sens, le jour même (+22,94 % le
  2022-02-02) ou la séance suivante (+14,39 % après le 2018-11-14) ; la date
  d'une valeur EIA (jour de négoce ou de livraison) n'est pas lue ici, l'écart
  d'un jour n'est donc pas tranché.
- **Le platine est à UNE séance de sa fin de cotation, et ne se qualifie pas.**
  La barre du 26/04/2000 (438,1, volume 1 875) porte déjà un autre niveau que
  celle du 25 (775) : tout se passe comme si le contrat d'avril avait cessé de
  coter le 25, ce qui demanderait une règle de 2000 différente de celle
  d'aujourd'hui (le quatrième dernier jour ouvré, par exemple). Ce n'est pas lu
  dans un règlement de 2000 : la distance −1 est nommée, la qualification n'est
  pas donnée — le critère disait « distance 0 », il n'est pas réécrit.
- **E4 tenu sur les trois** : avec ou sans la séance du saut, le moteur commun
  sert la même pire baisse (gaz −90,3629 % du 2005-12-13 au 2020-06-25 ;
  platine −73,5285 % du 2008-03-05 au 2020-03-19) et les mêmes meilleur et pire
  mois. Aucun chiffre servi n'est tenu par un point inexpliqué.

### E2 : ce que pèsent les fins d'échéance dans tous les sauts

| symbole | sauts > 15 % | le jour de la fin de cotation | à la séance de changement | part | part de ces séances |
|---|---|---|---|---|---|
| WTI | 15 | 2 | 2 | 26,7 % | 9,5 % (×2,8, sous le seuil ×3) |
| **gaz** | 35 | 3 | 17 | **57,1 %** | 9,5 % (**×6,0**) |

**Plus de la moitié des grands sauts du gaz sont des changements de contrat**,
dont 17 à la séance de changement : l'écart entre le contrat qui expire et le
suivant, que la série continue enregistre comme une variation de prix. La note
de base de la vue du gaz le chiffrera. Pour les métaux, E2 ne veut rien dire :
Yahoo y change de contrat avant le mois de livraison (D118 : l'or a rejoint le
contrat de février le 30/11), donc la fin de cotation réglementaire n'est pas le
changement de la série.

### S1 et S2 : les barres plates de l'or, de l'argent et du platine

| symbole | barres plates | dont volume nul | répètent la veille (S1) | fonds | corrélation barres plates / échangées (S2) | barres plates avant le fonds |
|---|---|---|---|---|---|---|
| or | 751 sur 6 608 | 324 | 14 = **1,9 %** | `GLD` (2004-11-18) | **0,8209** / 0,8910, 369 et 5 134 paires | 375 |
| argent | 1 683 sur 6 609 | 660 | 10 = **0,6 %** | `SLV` (2006-04-28) | **0,9079** / 0,8961, 1 005 et 4 167 paires | 675 |
| platine | 3 070 sur 6 635 | 1 752 | 17 = **0,6 %** | `PPLT` (2010-01-08) | **0,9155** / 0,9167, 2 758 et 1 485 paires | 310 |

- **S1 tenu sur les trois** : une barre plate porte presque toujours un cours
  NEUF — 0,6 % à 1,9 % seulement répètent la veille, à peine plus que les
  séances échangées (14 à 35 répétitions, le hasard d'un cours inchangé). Ce
  n'est pas un cours figé : c'est un **cours de compensation publié sans
  échange**, la bourse fixant un prix au contrat même quand personne ne l'a
  traité.
- **S2 tenu sur les trois**, et ces cours suivent le métal : sur le platine, la
  corrélation au fonds est la même avec ou sans échange (0,9155 contre 0,9167),
  l'argent fait mieux sur ses barres plates. **L'or passe de justesse** : 0,8209
  pour un plancher à 0,8, sur 369 paires seulement ; son écart médian au fonds
  est pourtant plus petit sur les barres plates (0,166 point) que sur les séances
  échangées (0,212).
- **Non testé** : les barres plates antérieures au fonds (375 pour l'or, 675
  pour l'argent, 310 pour le platine). S1 les couvre, S2 non.

## Ce que ça tranche

Application de la règle fixée avant lecture : **les cinq refus tombent.**

1. **WTI** : sa vue s'ouvre. L'aller-retour du 2008-09-22 est servi qualifié
   « fin d'échéance » (règle 200102.F citée) ; la clôture négative du
   2020-04-20 (−37,63 $) est nommée, et la pire baisse se calcule sans elle.
2. **Gaz** : sa vue s'ouvre. Le 2022-01-27 est servi qualifié « fin
   d'échéance » (220102.F) ; les 2018-11-14 et 2022-02-02 sont nommés sans
   qualification ; la base chiffre le poids des changements de contrat (20 des
   35 sauts au-delà de 15 %).
3. **Or, argent** : leurs vues s'ouvrent, la part de séances sans échange
   servie par année, comme une information.
4. **Platine** : sa vue s'ouvre, avec l'aller-retour du 2000-04-25 nommé sans
   qualification (distance −1 dite), les séances sans échange par année, et les
   mois manquants nommés par le moteur.

Étape suivante, inscrite dans la file : **R89-3d**, la route et l'outil MCP
servent les neuf, chaque aller-retour et chaque séance sans échange nommés comme
ci-dessus.

## Ce que cette mesure ne fait pas

- Elle applique les règlements **d'aujourd'hui** au passé ; le cas du platine
  en 2000 suggère qu'une règle a pu changer, et rien n'est lu là-dessus.
- Un jour ouvré est une séance servie par Yahoo, pas un jour du calendrier de
  la bourse : il retrouve novembre 2026, il n'est pas vérifié sur 26 ans.
- E3 ne décide rien, et la datation des valeurs EIA n'est pas lue.
- Les barres plates d'avant les fonds cotés ne sont pas confrontées à un second
  prix.

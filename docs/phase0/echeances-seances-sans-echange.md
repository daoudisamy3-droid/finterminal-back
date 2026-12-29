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

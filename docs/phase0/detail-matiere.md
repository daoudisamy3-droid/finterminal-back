# R89-3 — la vue détaillée d'une matière première (Phase 0)

Sonde : `python -m scripts.measure_detail_matiere` (`--fetch` relit Yahoo et le
classeur de la Banque mondiale ; sans option, rejoue le gel
`detail-matiere-gel.json`).

R89-1c sert la vue détaillée d'un indice, R89-2d celle d'une paire de devises,
avec le moteur commun `app/services/market_detail.py`. La ligne de R89-3 nomme
deux sources candidates et demande de **trancher laquelle sert quoi** :

- la série continue de Yahoo (`YAHOO_COMMODITIES`, `…=F`), quotidienne depuis
  2000 environ ;
- les prix mensuels de la Banque mondiale (« Pink Sheet »), déjà servis par
  `commodities_pink_sheet_series`, depuis 1960.

Trois choses déjà mesurées dans le dépôt rendent la question non triviale :

- **la série continue change d'échéance sans raccord** (D118,
  `docs/phase0/matieres-echeances.md`) : le gaz naturel y gagnait 23,8 % sur un
  mois quand son contrat en gagnait 5,7. Une baisse depuis le plus haut ou un
  rendement sur dix ans y mêlent donc des sauts de changement de contrat ;
- **le Pink Sheet n'est pas un prix de fin de mois** : c'est une moyenne
  mensuelle (`docs/phase0/parallele-pink-sheet.md`, §6, le raccord à FRED se
  mesure « contre la moyenne mensuelle des séries quotidiennes »). Un rendement
  « mois sur mois » tiré de moyennes est lissé, et ce n'est pas le rendement
  que le moteur appelle mensuel (`MONTH_DEFINITION` : dernière séance sur
  dernière séance) ;
- **une clôture Yahoo n'est pas toujours une clôture** (R89-2 : sur les paires
  de devises, la « clôture » est le cours d'ouverture depuis 2011).

## Critères, posés le 2026-12-29 AVANT toute lecture

Panel : les neuf symboles de `YAHOO_COMMODITIES`, aucun écarté d'avance, chacun
apparié à la série du Pink Sheet du même produit, choisie AVANT lecture par son
libellé :

| Yahoo | Pink Sheet | réserve écrite d'avance |
|---|---|---|
| `GC=F` or | `gold` | |
| `SI=F` argent | `silver` | |
| `CL=F` WTI | `crude_oil_wti` | |
| `BZ=F` Brent | `crude_oil_brent` | |
| `NG=F` gaz naturel | `natural_gas_us` | |
| `HG=F` cuivre | `copper` | Pink Sheet en $/t, Yahoo en $/livre : 1 t = 2 204,62 lb |
| `ZW=F` blé (Chicago, SRW) | `wheat_us_srw` | Pink Sheet en $/t, Yahoo en cents/boisseau : 1 t = 36,744 boisseaux |
| `ZC=F` maïs | `maize` | Pink Sheet en $/t, Yahoo en cents/boisseau : 1 t = 39,368 boisseaux |
| `PL=F` platine | `platinum` | |

Les facteurs d'unité sont des constantes de conversion publiées (livre avoirdupois,
boisseau de 60 lb pour le blé, 56 lb pour le maïs), pas des ajustements : s'ils
sont faux, C4 le dira par un écart constant, et ils ne seront pas recalés.

- **C0 — la base.** `auto_adjust=True` et `auto_adjust=False` doivent coïncider
  (un contrat à terme n'a ni dividende ni division). Quelle que soit l'issue, la
  base servie par une vue sur Yahoo porte la mention « contrat à terme le plus
  proche, changements d'échéance sans raccord » : un rendement long sur cette
  série n'est ni celui du comptant ni celui d'un placement qui roule ses
  contrats.
- **C1 — profondeur et trous.** Pour chaque source : premier mois, mois
  manquants ensuite (nommés, jamais comblés). Pour Yahoo en plus : séances datées
  d'un samedi ou d'un dimanche (plus de 1 % : la définition du mois est à revoir).
- **C2 — prix nuls ou négatifs.** Compter les séances Yahoo à clôture ≤ 0 et les
  mois Pink Sheet ≤ 0. Le moteur les écarte (`clean_rows`, `dropped_rows`) ; une
  série qui en porte un a sa date nommée, et la vue devra dire que la baisse
  maximale se calcule SANS cette séance (une baisse de plus de 100 % n'a pas de
  sens, un rendement depuis un prix négatif non plus).
- **C3 — séries figées, sauts, allers-retours.** Seuils de matière première,
  plus larges que ceux du change : série figée à **5** clôtures identiques
  consécutives ; saut à plus de **15 %** en une séance ; aller-retour si la
  séance suivante en efface au moins **80 %**. Chaque saut est listé avec sa
  date. **Un seul aller-retour** sur un symbole, et la vue Yahoo de ce symbole
  attend une règle de traitement (comme R89-2c) ; cette Phase 0 ne la décide pas.
- **C4 — Yahoo raconte-t-il le même prix que la référence publiée ?** Sur les
  mois communs, moyenne des clôtures quotidiennes Yahoo du mois (unité
  convertie) contre la valeur Pink Sheet. Écart relatif : médiane absolue,
  95e centile, maximum et son mois. **Tenu si la médiane absolue est sous 3 % et
  le 95e centile sous 10 %.** Au-delà, la série Yahoo décrit un autre prix (une
  autre place, une autre qualité, un autre terme), et la vue doit le dire dans sa
  base plutôt que de passer pour « le prix » du produit.
- **C5 — la moyenne mensuelle lisse-t-elle les rendements ?** Sur les mois
  communs, écart-type des rendements mois sur mois tirés du Pink Sheet, divisé
  par celui des rendements fin de mois sur fin de mois tirés de Yahoo. **Sous
  0,85 sur au moins cinq symboles sur neuf**, le Pink Sheet ne sert ni le bloc
  `monthly_returns`, ni `rolling_returns`, ni `drawdown` du moteur sous ces
  noms : un rendement de moyennes n'est pas un rendement. Il reste servable
  comme **niveau historique mensuel**, avec sa définition.
- **C6 — la « clôture » Yahoo en est-elle une ?** Part des séances dont la
  clôture est à moins de 0,05 % de l'ouverture, par année. **Au-delà de 20 %
  sur une année depuis 2011**, ce symbole porte le défaut des devises et sa vue
  ne s'ouvre pas sur Yahoo.
- **C7 — saisonnalité.** Même test que R79, R89-1 et R89-2 (variance des douze
  moyennes par mois du calendrier contre 2 000 mélanges, graine 89), sur les
  rendements fin de mois Yahoo. Ici la saisonnalité a une cause physique connue
  pour le gaz naturel et les grains (chauffage, récoltes) : un p sous 5 % sur ces
  trois-là ne surprendra pas, et la note donnera les symboles, pas seulement un
  nombre. Les neuf essais ne sont pas indépendants (deux pétroles).
- **C8 — le coût.** Lecture à froid de la série quotidienne complète : au plus
  5 s par symbole. Réponse du moteur commun (`market_detail.compute`, tel quel)
  en JSON compact : au plus **102 400 octets** pour le symbole le plus lourd,
  même plafond que R89-2.

## Règle de décision, fixée avant lecture

1. **Yahoo sert la vue détaillée** d'un symbole si C0, C3 (aucun aller-retour) et
   C6 tiennent, et si C8 tient. C4 manqué ne l'empêche pas, mais impose que la
   base dise quel prix c'est (place et terme), et la vue ne s'appelle pas « le
   prix de l'or ».
2. **Le Pink Sheet ne s'épisse jamais à Yahoo** : le dépôt a déjà refusé le
   raccord à FRED (écarts jusqu'à 26,8 %). Sa profondeur (1960) se sert, si elle
   se sert, comme un **bloc séparé** nommé.
3. Si C5 tient (lissage), ce bloc séparé est un niveau mensuel moyen, sans
   rendement, sans baisse ; s'il ne tient pas, la question reste ouverte et
   l'étape suivante la remesure.
4. Un symbole qui manque C3 ou C6 est nommé, et sa vue attend.

## Mesures du 2026-12-29 (19:12 et 19:14 UTC, depuis le poste, sans clé)

Protocole poussé au commit `4145f9a6` avant la lecture, critères inchangés.
Deux lectures : celle de 19:12 UTC, puis celle de 19:14 UTC qui ajoute le
diagnostic plus bas (barres plates, volume nul) et **qui est le gel commité**.
Les chiffres de C1 à C7 sont identiques dans les deux (comparés ligne à ligne) ;
seuls diffèrent la lecture à froid (C8) et l'unique écart C0 du gaz, dits à
leur place. Pink Sheet : millésime « December 02, 2026 », URL découverte sur la
page d'atterrissage, dernier mois 2026-11.

| symbole | Yahoo depuis | séances | C3 sauts > 15 % (allers-retours) | C4 écart de niveau au Pink Sheet : médiane abs. / p95 / pire | C5 écart-type Pink / fin de mois | C6 pire année depuis 2011 | C7 p | C8 octets |
|---|---|---|---|---|---|---|---|---|
| `GC=F` or | 2000-08-30 | 6 608 | 0 | 0,13 % / 0,75 % / 1,61 % | **0,785** | **25,2 %** (2018) | 0,224 | 52 606 |
| `SI=F` argent | 2000-08-30 | 6 609 | 2 (0) | 0,29 % / 1,15 % / 3,59 % | **0,828** | **36,0 %** (2018) | 0,367 | 53 175 |
| `CL=F` WTI | 2000-08-23 | 6 616 | 15 (**1**) | 0,11 % / 0,67 % / 17,67 % (2020-04) | 0,909 | 5,2 % | 0,546 | 53 176 |
| `BZ=F` Brent | 2007-07-30 | 4 834 | 3 (0) | 0,80 % / 3,21 % / −14,90 % (2026-04) | 0,922 | 11,5 % (2013) | 0,685 | 40 485 |
| `NG=F` gaz US | 2000-08-30 | 6 613 | 35 (**3**) | 1,86 % / **15,42 %** / −43,69 % (2026-01) | 1,012 | 3,2 % | **0,046** | 53 254 |
| `HG=F` cuivre | 2000-08-30 | 6 612 | 1 (0) | 0,60 % / 3,34 % / 22,49 % (2025-07) | **0,833** | 15,3 % (2026) | 0,739 | 53 015 |
| `ZW=F` blé | 2000-07-17 | 6 631 | 1 (0) | **9,23 %** / **16,48 %** / −33,77 % (2022-12) | **0,825** | 9,2 % (2025) | 0,252 | 53 432 |
| `ZC=F` maïs | 2000-07-17 | 6 619 | 3 (0) | **11,49 %** / **18,02 %** / −22,42 % (2006-08) | **0,735** | 4,0 % | **0,017** | 53 347 |
| `PL=F` platine | 1997-10-29 | 6 635 | 6 (**1**) | 0,31 % / 2,73 % / −14,53 % (2008-09) | 0,906 | **77,6 %** (2023) | 0,132 | 54 891 |

- **C0 tenu** : 0 écart entre cours ajusté et brut sur huit symboles ; le gaz en
  porte **un** sur 6 613 à 19:12, **zéro** à 19:14 — même instabilité de la
  source que l'USD/JPY de R89-2, pas une propriété du contrat. La mention
  « contrat le plus proche, changements d'échéance sans raccord » reste
  obligatoire.
- **C1 tenu sur huit, manqué sur le platine** : aucun mois manquant, aucune
  séance de week-end, sauf `PL=F` qui perd au moins **huit mois** entre 2002 et
  2007 (2002-02, 2003-11, 2004-05, 2004-06, 2006-02, 2006-08, 2007-05,
  2007-11, la sonde n'en liste que les huit premiers). Pink Sheet : aucun trou
  sur les neuf séries appariées (or, argent, Brent, gaz, cuivre, maïs, platine
  depuis 1960 ; blé SRW depuis 1979 ; WTI depuis 1982).
- **C2 : une séance négative**, `CL=F` le **2020-04-20 à −37,63 $**. Le moteur
  l'écarte (`dropped_rows: 1`), et la baisse maximale servie (−93,11 % du
  2008-07-03 au 2020-04-21) se calcule donc **sans** elle. La vue devra le dire.
- **C3 : cinq allers-retours sur trois symboles.** `CL=F` le 2008-09-22
  (+15,66 % puis −11,83 %), `NG=F` les 2018-11-14, 2022-01-27 (+46,48 % puis
  −25,95 %) et 2022-02-02, `PL=F` le 2000-04-25 (+37,10 % puis −43,47 %).
  **Deux au moins ne ressemblent pas aux points aberrants du change** : le
  22 septembre 2008 est le dernier jour de cotation du contrat d'octobre du WTI,
  le 27 janvier 2022 celui du contrat de février du gaz, et la série continue
  suit le contrat qui expire jusqu'à son dernier jour — la signature d'une
  **fin d'échéance**. Ces deux dates sont rapprochées de mémoire du calendrier
  des échéances, pas lues dans un calendrier : R89-3c devra les relire. Les
  trois autres (gaz 2018-11-14 et 2022-02-02, platine 2000-04-25) ne sont pas
  expliqués ici. Le protocole ne qualifie pas : la vue de ces trois symboles
  attend une règle (comme R89-2c pour le change).
- **C4 tenu sur six, manqué sur trois.** Or, argent, WTI, Brent, cuivre et
  platine racontent le même prix que la référence publiée, à moins de 1 % en
  médiane. **Le blé et le maïs sont sous la référence de 9,2 % et 11,5 % en
  médiane, et c'est un écart de nature, pas d'unité** (médiane signée −8,95 % et
  −11,49 % ; Yahoo sous la référence **92,4 %** des mois pour le blé et
  **100 %** pour le maïs) : le Pink Sheet publie un
  prix à l'**export, port du golfe du Mexique**, Yahoo le contrat de
  **Chicago** ; la différence est le transport et la prime de livraison. Le gaz
  a une médiane basse (1,86 %) mais un p95 de 15,42 % : en hiver, la moyenne du
  contrat le plus proche et celle du comptant Henry Hub s'écartent. Le pire écart
  du cuivre (+22,49 % en 2025-07) est la prime du COMEX sur le LME pendant
  l'annonce des droits de douane américains, puis le saut de −22,25 % du
  2025-07-31, à l'exemption du cuivre raffiné : deux places, deux prix, un
  événement daté (rapproché de mémoire, pas d'une source déposée).
- **C5 : le lissage est établi** (5 symboles sur 9 sous 0,85 : or, argent,
  cuivre, blé, maïs). **Et la cause est isolée par Yahoo lui-même** : la moyenne
  mensuelle des clôtures Yahoo, comparée à ses propres fins de mois, donne un
  ratio de 0,786 à 0,883 **sur les neuf** — c'est la moyenne qui lisse, pas la
  source. Le Pink Sheet colle à cette moyenne Yahoo (corrélation des rendements
  0,931 à 0,995 sur sept symboles ; 0,888 blé, 0,832 gaz). Le pétrole, le gaz et
  le platine passent le seuil (0,906 à 1,012) : l'écart entre deux sources y
  ajoute du bruit qui compense le lissage, ce qui ne fait pas d'un rendement de
  moyennes un rendement.
- **C6 manqué sur trois : or, argent, platine — et ce n'est pas le défaut des
  devises.** Le diagnostic (ajouté à la seconde lecture, hors critères) sépare
  deux causes. Sur le change, la clôture valait l'ouverture alors que la barre
  avait un plus haut et un plus bas. Ici, c'est la **barre plate** (ouverture =
  plus haut = plus bas = clôture), souvent à **volume nul** : une séance où le
  contrat suivi n'a pas échangé, le cours répété. Platine : **49 % à 76 %** de
  barres plates chaque année depuis 2011, volume nul jusqu'à 58 % ; argent :
  jusqu'à 28 % (2018) ; or : 14 % en 2018 et 11 % en 2019, rien depuis 2021.
  Les clôtures « collées sans être plates » sont au plus à 13,1 % (or, 2017). Le critère
  fixé est manqué tel qu'écrit, et il n'est pas réécrit : la vue de ces trois
  symboles attend une règle sur les séances sans échange.
- **C7 : deux symboles sur neuf sous 5 %**, le gaz (p = 0,046) et le maïs
  (p = 0,017), ceux qu'on attendait (chauffage, récolte). Le blé, troisième
  attendu, ne sort pas (p = 0,252). Les neuf essais ne sont pas indépendants
  (deux pétroles).
- **C8 : taille tenue, lecture manquée au premier appel.** Le plus lourd,
  `PL=F`, pèse **54 891 octets**, 54 % du plafond (le bloc `drawdown` en fait
  62 %). La lecture la plus longue est **14,08 s**, au tout premier appel de la
  session de 19:12 (`GC=F`) ; les huit suivantes entre 0,14 et 0,22 s, et
  0,5 s au plus à 19:14. Même effet qu'en R89-1 (3,97 s) et R89-2 (5,01 s),
  plus marqué : le critère est manqué tel qu'écrit, et la route devra relire ce
  temps en production.

## Ce que ça tranche

Application de la règle fixée avant lecture :

1. **Yahoo sert la vue détaillée de quatre symboles sur neuf : Brent, cuivre,
   blé, maïs** (C0, C3, C6 et C8 tenus). Pour le blé et le maïs, C4 manqué
   impose une base qui nomme le prix : « contrat à terme de Chicago le plus
   proche », jamais « le prix du blé » — la référence à l'export est 9 à 11 %
   plus haute.
2. **Cinq attendent une règle** : le WTI et le gaz (fins d'échéance, C3 ; plus
   la séance négative du WTI, C2), le platine (C3, C6, et huit mois manquants),
   l'or et l'argent (séances sans échange, C6).
3. **Le Pink Sheet ne s'épisse pas à Yahoo**, et le lissage étant établi (C5),
   il ne sert **ni rendement mensuel, ni rendement glissant, ni baisse** sous
   ces noms. Sa profondeur (1960) peut se servir comme **bloc séparé de niveau
   mensuel moyen**, avec sa définition, son unité et son millésime — y compris
   pour les cinq symboles dont la vue Yahoo attend.

Étapes suivantes, inscrites dans la file : **R89-3b** (la route et l'outil MCP
pour les quatre symboles, plus le bloc de niveau Pink Sheet pour les neuf, les
cinq autres refusés avec leur raison nommée) puis **R89-3c** (la règle des fins
d'échéance et des séances sans échange, mesurée, pour rouvrir les cinq).

## Relu en livrant R89-3b (2026-12-29, 20:50 UTC, depuis le poste)

`GET /api/v1/markets/commodities/{symbol}` et l'outil `markets_commodity_detail`,
relus avec les vrais clients Yahoo et Banque mondiale sur les neuf contrats
(`mesures/relecture_r89_3b.py`, hors dépôt) :

- **les quatre servis** (Brent, cuivre, blé, maïs) : niveau mensuel servi
  contre les fins de mois du gel, en ratio, **écart au plus 1e-6** (arrondi à
  4 décimales) sur 233 à 317 mois ; pire baisse **identique** au gel sur les
  quatre (Brent −86,7675 %, cuivre −69,4053 %, blé −71,7969 %, maïs −63,7293 %) ;
- **les cinq refusés** ne lisent pas Yahoo et rendent leurs raisons ;
- **la référence mensuelle** : 803 mois (575 pour le blé depuis 1979, 539 pour
  le WTI depuis 1982), millésime « December 02, 2026 », **0 écart** au gel ;
- **taille** : 69 858 octets au plus lourd (cuivre, avec ses 803 mois de
  référence), sous les 102 400 ; 10 316 à 15 717 pour un refus ;
- **temps** : 0,69 à 1,47 s par appel, cache vide pour Yahoo mais classeur de la
  Banque mondiale lu une fois. Le premier appel en production reste à relire
  (14,08 s au poste en R89-3).

**Une raison écrite autrement que dans la file** : la file nommait
`expiry_round_trips`. La route sert `round_trips`, parce que deux dates sur
cinq seulement ressemblent à des fins d'échéance, rapprochées de mémoire ;
nommer la cause aurait été une explication non mesurée (même règle que R89-2c).
R89-3c la lira dans un calendrier publié.

## Ce que cette Phase 0 ne fait pas

Elle ne touche pas `app/`. Elle ne mesure pas le rendement d'un placement qui
roule ses contrats (il faudrait l'historique de chaque échéance, que Yahoo ne
sert pas pour le passé), ni le calendrier exact des changements d'échéance de
la série continue : les fins d'échéance de C3 sont rapprochées de dates de
dernière cotation connues, pas d'un calendrier lu.

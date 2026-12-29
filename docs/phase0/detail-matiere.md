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

## Mesures

À remplir après la lecture, sans toucher aux critères ci-dessus.

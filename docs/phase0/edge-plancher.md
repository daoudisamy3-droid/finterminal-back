# Phase 0 de D232 — le plancher de l'écart estimé, sur une volatilité variable

Rejouable : `python -m scripts.measure_edge_plancher`. Suite de
`docs/phase0/edge-fenetre.md`, dont le plancher fixe de 0,20 % vient d'une
simulation à volatilité constante de 2 % par jour, sans écart de nuit.

## 1. Protocole, écrit et commité avant toute lecture

**Le défaut.** `SPY` reçoit 0,28 % d'écart estimé quand son émetteur publie
0,00 % (`docs/phase0/audit-donnees-2026-12-19.md`, n° 10). L'estimateur calcule
le CARRÉ de l'écart, et le bruit de ce carré suit la volatilité du titre : un
plancher unique ne peut pas convenir à un titre à 1 % et à un titre à 4 % par jour.

**Trois règles candidates**, chacune à une constante :

- **A** — plancher fixe : servi si l'écart estimé ≥ `a` ;
- **B** — plancher proportionnel à la volatilité : servi si l'écart estimé ≥ `b` × σ
  de clôture à clôture de la fenêtre ;
- **C** — plancher tiré de l'incertitude de l'estimation elle-même : servi si le
  carré estimé, SIGNÉ, dépasse `z` fois son erreur type sur la fenêtre. Le
  plancher du titre est alors √(z × erreur type).

Pour A et B comme pour C, un carré négatif n'est jamais servi.

**Simulation**, 252 séances de 390 transactions, trois schémas :

- `S0` volatilité constante, celui du lot 8b-3 ;
- `S1` volatilité variable : logarithme de σ en AR(1), persistance 0,97, écart
  type 0,5, et un quart de la variance du jour la nuit ;
- `S2` = `S1` plus quatre sauts de nuit par an, de 5 σ (des résultats trimestriels).

σ quotidien moyen de 1, 2 et 4 %. Écarts vrais de 0 ; 0,02 ; 0,1 ; 0,3 ; 0,5 ; 1 ;
2 %.

**Séries réelles**, fenêtres de 252 séances qui ne se chevauchent pas, sur dix
ans, pour des titres dont l'écart coté vaut un centime ou quelques centimes (donc
moins de 0,05 %, ordre de grandeur non relevé auprès d'une source) :

- réglage : `SPY QQQ IWM AAPL MSFT NVDA AMZN GOOGL JPM XOM JNJ PG KO BAC WMT INTC` ;
- jugement : `IVV VOO DIA TLT GLD META TSLA V MA HD UNH PFE CSCO MRK CVX DIS`.

**Réglage** (graine 20261220) : pour chaque règle, la plus petite constante de sa
grille qui sert au plus 4 % des fenêtres dans CHAQUE case simulée à 0 et 0,02 %
d'écart vrai (trois schémas, trois σ), et au plus 8 % des fenêtres réelles de
réglage.

**Jugement** (graine 20261221 et panel de jugement, jamais lus avant) :

- **C1** — au plus 5 % de fenêtres servies dans chaque case à 0 et 0,02 % ;
- **C2** — sous `S1` à σ 2 % : au moins 90 % servies à 1 % d'écart vrai, et au
  moins 50 % à 0,5 % ;
- **C3** — sous `S1` à σ 2 %, à 0,5, 1 et 2 % : au plus 10 % des nombres servis
  à plus de moitié au-dessus ou au-dessous de l'écart vrai ;
- **C4** — au plus 10 % des fenêtres réelles de jugement servies.

**Choix** : parmi les règles qui passent les quatre critères, celle qui sert le
plus à 0,5 % d'écart vrai (`S1`, moyenne des trois σ). Si aucune ne passe, rien ne
change dans `app/` et l'échec s'écrit ici.

**Limite annoncée** : aucune source du dépôt ne donne un écart coté, donc que la
règle garde les titres à écart LARGE ne se juge que par simulation.

## 2. Premier protocole : aucune règle ne passe

Trace : `docs/phase0/edge-plancher-mesure.md`, deux fois 1 000 tirages par case,
288 fenêtres réelles.

- **Aujourd'hui**, 82 % et 71 % des fenêtres réelles de titres à écart presque nul
  reçoivent un nombre. En simulation, 84 % sous `S1` à σ 2 %.
- **A** (fixe) devrait monter à 1,79 % : il ne sert plus rien. Un plancher fixe
  est donc refusé, celui de 0,20 % compris.
- **B** (0,46 × σ) et **C** (z = 2,2) tiennent C1 et C4 : C sert 2,2 % au pire en
  simulation et 3,5 % des fenêtres réelles de jugement.
- **C2 et C3 tombent** pour les deux. C : 83,8 % servis à 1 % d'écart vrai (90
  demandés), 22,4 % à 0,5 % (50 demandés) ; et à 0,5 %, 21 % des nombres servis
  sont faux de plus de moitié (10 tolérés).

Lecture : à σ 2 % et volatilité variable, un an de bougies ne MESURE pas un écart
de 0,5 %. C2 demandait à la règle une puissance que l'estimateur n'a pas.

## 3. Second protocole, écrit après cette lecture et avant la suivante

Les critères changent **après** avoir vu les nombres du § 2 ; c'est dit, et ils se
jugent sur des tirages et des titres jamais lus. La règle est figée : **C,
z = 2,2**, sans nouveau réglage.

Ce que la fiche doit garantir n'est pas de servir souvent, c'est de ne pas
montrer un nombre faux. Un nombre « faux » est à plus de moitié au-dessus ou
au-dessous de l'écart vrai ; à 0 et 0,02 %, tout nombre servi est faux.

Graine 20261222, 1 000 tirages par case, `S1`, `S2` et un schéma neuf `S3` (comme
`S2`, écart type du logarithme de σ porté de 0,5 à 0,7). Panel réel neuf :
`AVGO LLY COST NFLX AMD CRM ORCL ABBV MCD TXN QCOM CAT LOW UNP XLK XLF`.

- **G1** — dans CHAQUE case (trois schémas, trois σ, sept écarts vrais), au plus
  5 % des fenêtres reçoivent un nombre faux ;
- **G2** — au plus 10 % des fenêtres réelles neuves servies ;
- **G3** — sous `S1`, au moins 90 % servies quand l'écart vrai vaut σ (1 % à
  σ 1 %, 2 % à σ 2 %) : la règle ne se tait pas partout. Déjà vu au § 2 (100 %),
  donc un garde-fou, pas une preuve.

Les trois tenus, la règle entre dans `app/` ; sinon rien ne change. La bande servie
à côté du nombre est alors celle de `S1` au σ le plus proche du titre, sur les
seuls nombres servis, cases d'au moins 100 nombres.

## 4. Second protocole : refusé, de peu

Trace : `docs/phase0/edge-plancher-mesure-2.md`. G2 tient (9,7 % des fenêtres
réelles servies, contre 83 % avec la règle d'aujourd'hui) et G3 aussi (100 %).
**G1 tombe** : 6,8 % de nombres faux dans la pire case (`S2`, σ 2 %, écart vrai de
0,5 %), pour 5 % tolérés. z = 2,2 avait été réglée sur les seules cases sans écart.

## 5. Troisième protocole, écrit avant la lecture suivante

**Les critères G1, G2 et G3 ne bougent pas.** Seule la constante est réglée de
nouveau, cette fois sur ce que G1 regarde : la plus petite valeur de z (grille de
0,05) qui laisse au plus 4 % de nombres faux dans chaque case du tirage 20261222,
et au plus 8 % de fenêtres servies sur les 432 fenêtres réelles déjà lues.

Jugée sur la graine 20261223 et un panel neuf :
`PEP TMO ABT LIN HON AMGN IBM GE AXP GS MS VZ SCHW DE XLE XLV`.

Refusée, on s'arrête là : pas de quatrième essai, la dette reste ouverte avec ces
nombres.

## 6. Troisième protocole : la règle passe, et entre dans `app/`

Trace : `docs/phase0/edge-plancher-mesure-3.md`. Constante réglée : **z = 2,6**.

| critère | demandé | mesuré |
|---|---:|---:|
| G1, nombres faux, pire case | 5 % au plus | 4,0 % |
| G2, fenêtres réelles neuves servies | 10 % au plus | 3,5 % (76 % avec l'ancienne règle) |
| G3, servies quand l'écart vaut σ | 90 % au moins | 100 % et 100 % |

Effet par le code servi, séances jusqu'au 18/12/2026 :

| titre | avant | après | plancher du titre |
|---|---:|---|---:|
| `SPY` | 0,28 % | `null` | 0,50 % |
| `EOG` | 0,39 % | `null` | 0,70 % |
| `RIO` | 0,54 % | `null` | 0,74 % |
| `AIXA.DE` | 0,72 % | `null` | 1,72 % |
| `CRWD` | 1,03 % | `null` | 1,61 % |
| `TMDX` | 0,80 % | `null` | 1,46 % |
| `PRT` | 1,54 % | 1,54 % | 1,29 % |
| `KOSS` | 1,91 % | 1,91 % | 1,34 % |

**Le prix.** Aucun des titres du portefeuille relevés ici ne garde son nombre : un
an de bougies quotidiennes ne mesure pas un écart de cet ordre. « Sous le
plancher » ne veut pas dire « écart nul » : à σ 2 %, un écart vrai de 0,5 % n'est
servi qu'une fois sur sept.

**Ce que la mesure ne dit pas.** Les critères G1 à G3 ont été écrits après l'échec
du premier protocole. La constante n'est jugée que sur 252 séances ; entre 63 et
251, la règle s'applique sans l'avoir été. Aucun écart coté n'a servi de témoin
pour `PRT` ni `KOSS`.

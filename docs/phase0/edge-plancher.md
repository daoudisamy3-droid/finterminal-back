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

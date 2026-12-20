# Phase 0 du lot 8b-3 — la fenêtre d'EDGE, et pourquoi on n'écarte PAS les sauts

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence des
mesures** du lot 8b-3. Trace brute et rejouable :
`docs/phase0/edge-fenetre-mesure.md`, par
`python -m scripts.measure_edge_fenetre`. Graine `20261109`, celle du lot 8a,
pour que les deux tables se comparent ligne à ligne.

La Phase 0 du lot 8a (`docs/phase0/fiche-ordre.md`) a porté l'estimateur
d'Ardia, Guidotti & Kroencke (JFE 2024) et l'a jugé **sur une fenêtre de 21
séances**. Elle a laissé deux choses ouvertes, que la cellule du lot nomme :
quelle fenêtre servir, et quel seuil de saut appliquer. Les voici tranchées.

## 1. La fenêtre : 252 séances, et c'est la seule qui tient le critère

Critère **écrit avant de regarder les nombres** : la plus courte fenêtre dont la
demi-bande p10-p90 reste sous **25 %** de l'écart vrai à **0,50 %**. En dessous
de cette précision, l'estimation ne distingue pas un titre liquide d'un titre
deux fois moins liquide, et servir un tel nombre sous le nom « écart estimé »
serait servir du bruit.

| fenêtre | demi-bande / écart à 0,50 % | médiane à 0,50 % | demi-bande à 1,00 % |
|---:|---:|---:|---:|
| 21 | **55 %** | 0,49 % | 36 % |
| 63 | **40 %** | 0,50 % | 20 % |
| **252** | **19 %** | 0,50 % | 10 % |

> **Le plancher de 0,20 % et la bande ci-dessous sont remplacés** par D232
> (`docs/phase0/edge-plancher.md`) : ils supposaient une volatilité constante.
> La fenêtre de 252 séances et le refus d'écarter les sauts restent.

200 tirages par case, même schéma que le lot 8a (prix efficace en marche
aléatoire, σ quotidien 2 %, 390 transactions par séance, chaque transaction au
bid ou à l'ask).

**À 0,10 %, aucune fenêtre ne tient** : 138 % à 21 séances, 105 % à 63, **76 %
à 252**, et la médiane reste biaisée vers le haut (0,13 % pour 0,10 % vrai).
Conséquence pour le service : **sous 0,20 % l'estimation n'est pas servie comme
un nombre** — c'est la borne où le biais de l'estimateur et sa bande se
rejoignent. Un titre très liquide rend donc « sous le plancher de mesure », pas
« 0,13 % ».

Le prix de 252 séances est nommé : l'estimation est un écart **moyen sur un
an**, pas l'écart du jour. Elle vieillit lentement, elle ne réagit pas à un
changement de liquidité récent, et c'est l'arbitrage que la précision impose.
Une fiche d'ordre sert un ordre de grandeur de coût, pas un écart coté — et
**aucun écart coté n'existe dans le dépôt pour recouper** (`ticker_quote` ne
sert ni bid ni ask, vérifié le 2026-11-09 sur les deux titres du panel).

## 2. Le seuil de saut : AUCUN, et la mesure l'a renversé

La cellule du lot demandait « un seuil de saut N à fixer sur mesure ». La
mesure dit de n'en fixer aucun, et c'est le résultat le plus utile de cette
Phase 0.

Sur les séries réelles, en écartant les séances dont le rendement de clôture à
clôture dépasse le seuil :

| symbole | EDGE sur 252 séances | seuil 8 % | 10 % | 12 % | 15 % | 20 % |
|---|---:|---:|---:|---:|---:|---:|
| AIXA.DE | 0,28 % | **0,83 %** | **1,01 %** | 0,62 % | **0,14 %** | 0,28 % |
| CRWD | 0,34 % | 0,84 % | 0,54 % | 0,83 % | 0,83 % | 0,34 % |
| NVO | 0,73 % | 0,32 % | 0,22 % | 0,22 % | 0,22 % | 0,73 % |
| TTAN | 1,61 % | 1,22 % | 1,22 % | 1,23 % | 1,15 % | 1,15 % |
| RIO.L | 0,55 % | 0,55 % | 0,55 % | 0,55 % | 0,55 % | 0,55 % |
| EOG | 0,43 % | 0,43 % | 0,43 % | 0,43 % | 0,43 % | 0,43 % |

**L'estimation ne se stabilise pas quand on retire les sauts : elle part dans
tous les sens.** AIXA.DE passe de 0,28 % à 1,01 % puis à 0,14 % selon le seuil
choisi, soit un facteur 7 entre deux seuils voisins. Un paramètre dont la
sortie varie de 0,14 % à 1,01 % n'est pas un réglage, c'est un choix de
résultat.

**La cause est dans l'arithmétique de l'estimateur, pas dans les données.**
EDGE lit des relations entre séances **consécutives** : `open_t − mid_{t-1}`,
`mid_t − close_{t-1}`, `open_t − close_{t-1}`. Retirer une séance du milieu de
la série rend adjacentes deux séances qui ne le sont pas et **fabrique un écart
de nuit** là où il n'y en avait pas. On ne corrige pas un saut, on en invente
un autre. Les deux titres sans aucune séance écartée (RIO.L, EOG) rendent la
même valeur à tous les seuils, ce qui confirme que la variation vient bien de
l'exclusion et de rien d'autre.

### Ce qui absorbe le saut, c'est la LONGUEUR de la fenêtre

TTAN est le témoin du lot 8a : la séance du 2026-09-09 (ouverture 67,13 après
une clôture 81,58) faisait lire **5,00 %** à une fenêtre de 21 séances qui la
contenait, contre 3,01 % sur trois mois. **Sur 252 séances, EDGE rend 1,61 %**,
et l'écarter ne déplace le nombre que de 1,61 % à 1,15 % — dans la bande de
l'estimateur à ce niveau. Le saut pèse une séance sur 252 au lieu d'une sur 21 :
la fenêtre retenue au §1 règle le problème que le seuil devait régler, sans
toucher aux données.

### Donc : on NOMME le saut, on ne le retire pas

Le payload sert, à côté de l'estimation, **le pire rendement absolu quotidien de
la fenêtre** (`max_abs_daily_return`). Le lecteur voit qu'une séance à 35,6 %
est dans la fenêtre de TTAN et juge lui-même ; c'est la doctrine du dépôt — on
ne répartit pas, on ne retire pas, on nomme — déjà appliquée à
`rows_without_exchange`, `unpriced_lines` et `dates_skipped`.

## 3. Ce que le service doit porter, et ce qu'il ne doit pas

**À servir** : l'estimation, `sessions` (le nombre réel de séances, qui peut
être inférieur à 252 sur un titre jeune), les dates de début et de fin de la
fenêtre, `max_abs_daily_return`, et la bande de simulation du §1 **à l'écart
estimé le plus proche** — sans quoi un 0,55 % se lit comme une précision qu'il
n'a pas.

**À ne pas servir** : aucun verdict de liquidité, aucun mot comme « étroit » ou
« large ». Un écart estimé est une mesure avec sa bande, pas un classement —
même doctrine que les scores de qualité, qui servent une position sans jamais
dire « zone de détresse ».

**`null` honnête dans trois cas**, chacun avec sa raison nommée :

- **moins de séances que le plancher de mesure** — une fenêtre trop courte rend
  une estimation dont la bande dépasse le nombre (voir §1) ;
- **estimation sous 0,20 %** — le plancher de mesure du §1 ;
- **série muette** : `VOXR.DE`, ligne du portefeuille réel, lève chez yfinance
  (`AttributeError` sur le parse, mesuré ici et déjà vu sur les six attributs
  de la sonde du lot 7a). Deux mesures indépendantes, même constat : ce titre
  n'a pas de série Yahoo exploitable, et sa fiche d'ordre servira `null` avec
  cette raison, jamais un écart.

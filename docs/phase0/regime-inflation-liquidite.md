# Phase 0 du lot 10c — inflation et liquidité, sans seuil : quelles séries, et quel passé pour le percentile

Arbitrage `#204` (2026-11-15, option A) : **aucun seuil, aucun régime étiqueté**.
Chaque axe sert sa grandeur, son **percentile historique** et sa date — la
doctrine de `multpl.describe_position`, qui sert une coordonnée et jamais un
verdict. Cette Phase 0 fixe ce qui reste à fixer avant une ligne dans `app/` :
quelles séries portent chaque axe, et sur quel passé se calcule le percentile.

## 0. Protocole — écrit et commité AVANT toute lecture de série

Ce paragraphe est commité seul, avant que le script de mesure existe. Aucune
position actuelle n'a été lue pour l'écrire.

### 0.1 Les séries, prises dans les registres du dépôt, aucune clé ajoutée

| axe | clé | identifiant FRED | fréquence | grandeur percentilée |
|---|---|---|---|---|
| inflation | `CPI` | `CPIAUCSL` | mensuelle | variation sur 12 mois, % |
| inflation | `CORE_CPI` | `CPILFESL` | mensuelle | variation sur 12 mois, % |
| inflation | `PCE` | `PCEPI` | mensuelle | variation sur 12 mois, % |
| inflation | `BREAKEVEN_5Y` | `T5YIE` | quotidienne | niveau, % |
| inflation | `BREAKEVEN_10Y` | `T10YIE` | quotidienne | niveau, % |
| inflation | `FORWARD_INFLATION_5Y5Y` | `T5YIFR` | quotidienne | niveau, % |
| liquidité | `NET_LIQUIDITY` | `WALCL − WDTGAL − RRPONTSYD` | hebdomadaire | variation sur 52 semaines, % |
| liquidité | `FED_BALANCE_SHEET` | `WALCL` | hebdomadaire | variation sur 52 semaines, % |
| liquidité | `RESERVES` | `WRESBAL` | hebdomadaire | variation sur 52 semaines, % |
| liquidité | `M2` | `M2SL` | mensuelle | variation sur 12 mois, % |

**La transformation ne se choisit pas série par série : elle se lit dans le
registre.** `SeriesSpec.rate_like` vaut `True` pour un taux, un écart ou un
pourcentage — le niveau se percentile tel quel ; il vaut `False` pour un stock
en dollars ou un indice de prix — un niveau qui croît avec le temps serait
toujours en haut de sa propre histoire, donc on percentile sa variation
annuelle. Les clés de `CORE_SERIES` (`CPI`, `CORE_CPI`, `PCE`, `M2`) n'ont pas de
`SeriesSpec` : ce sont des niveaux d'indice ou de stock, donc `False`.

Variation annuelle : la valeur à `t` contre celle de `t − 12 mois` (mensuelle)
ou de `t − 364 jours`, même jour de semaine (hebdomadaire). **Une valeur absente
à l'une des deux dates écarte le point**, sans report. La liquidité nette se
calcule par `compute_net_liquidity` du dépôt, et seulement depuis
`NET_LIQUIDITY_MIN_START` (2014-01-01) : avant, l'ON RRP est un gruyère que
`null ≠ 0` interdit de combler.

**Écartées, et pourquoi :**

- `RECESSION_PROBABILITY`, `NBER_RECESSION` : des SORTIES (Phase 0 du lot 10, §3) ;
- l'inflation sous-jacente PCE (`PCEPILFE`) : **absente du registre**, absence
  nommée — l'ajouter est une clé et un `Literal`, une autre étape ;
- `TIPS_*` : un taux réel n'est pas une inflation ;
- `TGA_*`, `RRP_ON` : composantes de la liquidité nette, comptées une fois, dans
  elle ;
- les taux directeurs et le crédit : une orientation et un stress, pas une
  quantité de liquidité ; l'axe stress a déjà `NFCI` (lot 10a).

### 0.2 Le percentile : celui de `describe_position`, sans variante

Part des observations de la base dont la valeur est **inférieure ou égale** à
la valeur lue, en pourcentage — la définition de `multpl.describe_position`,
pour que deux percentiles du dépôt se comparent. Observations à la fréquence
native de la série, jamais rééchantillonnées.

### 0.3 La base : deux candidates, et la règle qui tranche entre elles

- **H — toute l'histoire** de chaque série transformée, chacune depuis son
  premier point ;
- **C — la fenêtre commune de l'axe** : depuis le premier point de la série la
  plus courte de l'axe, la même pour toutes. C'est la « fenêtre fixe » de la
  cellule.

**Une fenêtre GLISSANTE (les dix dernières années, par exemple) n'est pas
candidate** : elle change le percentile d'une même valeur sans aucune
information nouvelle, du seul fait que des points anciens sortent — c'est le
défaut du lissage du lot 10a, réétiqueter le passé, porté sur la base.

Un percentile ne dit quelque chose que si la base a vu **plusieurs fois** la
série monter et redescendre : une série très persistante peut compter des
milliers de points et un seul épisode. On compte donc les **épisodes** :

> **épisode** = un passage de la série transformée au-dessus de la médiane de la
> base, depuis un point en dessous (franchissement montant de la médiane).

**Règle, fixée ici :**

1. Pour chaque axe, si **chaque** série compte **au moins 10 épisodes sur C**,
   la base est **C** : les percentiles de l'axe parlent du même passé et se
   comparent entre eux.
2. Sinon, la base est **H** pour chaque série de l'axe, son premier point servi
   avec elle, et l'axe doit dire que ses percentiles **ne partagent pas de
   base**.
3. Sous la base retenue, une série à **moins de 10 épisodes** est nommée
   (`few_episodes`) : son percentile reste une mesure vraie, mais faible.

Le seuil de 10 est un choix, et il est écrit ici avant de compter.

### 0.4 L'ordre de la mesure

1. lire les séries (FRED `fredgraph.csv`, sans clé : le poste n'en a pas),
   recouper une série par le MCP `macro_us_series` ;
2. profondeur de chaque série : premier point, dernier point, nombre
   d'observations, brut et transformé ;
3. épisodes sous H et sous C, et la décision de la règle 0.3 ;
4. **seulement alors** : les positions actuelles, sous la base retenue — et,
   pour information seulement, sous l'autre, sans revenir sur la décision.

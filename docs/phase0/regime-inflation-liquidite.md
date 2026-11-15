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

---

## 1. Mesures du 2026-11-15 — `python -m scripts.measure_regime_inflation_liquidite`

Trace : `docs/phase0/regime-inflation-liquidite.json` (empreinte SHA-256 de
chaque CSV dans `provenance`). Script écrit APRÈS le commit du protocole
(`e43640b`, poussé avant la première lecture).

### 1.1 Recoupement : le CSV public est la base que le dépôt sert

La variation annuelle du `CPI` calculée par le script a été comparée à celle que
FRED calcule lui-même (`units=pc1`), servie par le MCP `macro_us_series` :
**27 points sur 27 de 2024-06 à 2026-09, écart maximal 5·10⁻⁶** (l'arrondi du
script). La transformation et la source sont donc celles du service.

### 1.2 Profondeur

| clé | premier point brut | grandeur percentilée depuis | points | années |
|---|---|---|---:|---:|
| `CPI` | 1947-01 | 1948-01 | 944 | 78,7 |
| `CORE_CPI` | 1957-01 | 1958-01 | 824 | 68,7 |
| `PCE` | 1959-01 | 1960-01 | 801 | 66,7 |
| `BREAKEVEN_5Y` | 2003-01-02 | 2003-01-02 | 5 971 | 23,9 |
| `BREAKEVEN_10Y` | 2003-01-02 | 2003-01-02 | 5 971 | 23,9 |
| `FORWARD_INFLATION_5Y5Y` | 2003-01-02 | 2003-01-02 | 5 971 | 23,9 |
| `NET_LIQUIDITY` | 2014-01-01 (borne du dépôt) | 2015-01-07 | 600 | 11,8 |
| `FED_BALANCE_SHEET` | 2002-12-18 | 2003-12-17 | 1 196 | 22,9 |
| `RESERVES` | 2002-12-18 | 2003-12-17 | 1 196 | 22,9 |
| `M2` | 1959-01 | 1960-01 | 801 | 66,7 |

Fenêtres communes : **inflation depuis le 2003-01-02** (les points morts),
**liquidité depuis le 2015-01-07** (la liquidité nette, qui ne commence qu'en
2014 et perd un an à la variation annuelle). 11 mercredis écartés de la
liquidité nette faute des trois valeurs le même jour (fériés de l'ON RRP).

**Un trou qui n'est pas un défaut : octobre 2025 n'existe pas** dans `CPIAUCSL`
ni `CPILFESL` : FRED ne publie aucune valeur pour ce mois. Conséquence, déjà
servie par FRED lui-même (`pc1` rend « . » au 2026-10-01) : **la variation
annuelle d'octobre 2026 est absente**, et la dernière position de l'inflation
réalisée est celle de **septembre 2026**, alors que le niveau d'octobre 2026
existe. `null`, jamais comblée — le service devra le nommer.

### 1.3 Épisodes et décision (règle §0.3, appliquée telle qu'écrite)

| clé | épisodes sur H | épisodes sur C |
|---|---:|---:|
| `CPI` | 28 | 13 |
| `CORE_CPI` | 10 | **10** |
| `PCE` | 21 | 11 |
| `BREAKEVEN_5Y` | 48 | 48 |
| `BREAKEVEN_10Y` | 58 | 58 |
| `FORWARD_INFLATION_5Y5Y` | 101 | 101 |
| `NET_LIQUIDITY` | 20 | 20 |
| `FED_BALANCE_SHEET` | 27 | 10 |
| `RESERVES` | 66 | 14 |
| `M2` | 19 | **2** |

- **Inflation : base C, depuis le 2003-01-02, partagée par les six séries.**
  Chaque série y compte au moins 10 épisodes — **mais tout juste** : `CORE_CPI`
  en a exactement 10. La règle passe telle qu'elle est écrite ; un seuil de 11
  l'aurait fait basculer en H. Ce n'est pas une raison de la réécrire après
  coup, et c'est une raison de le dire.
- **Liquidité : base H, chaque série sur toute son histoire, sans base
  partagée.** `M2` ne compte que **2** épisodes depuis 2015 : en onze ans, la
  masse monétaire n'a franchi sa médiane vers le haut que deux fois (la vague de
  2020-2021 et sa retombée). Sous H, les quatre séries ont 10 épisodes ou plus :
  aucune n'est `few_episodes`. L'axe devra dire que ses quatre percentiles ne
  parlent pas du même passé (2015 pour la liquidité nette, 2003 pour le bilan
  et les réserves, 1960 pour `M2`).

**Limite du compteur, nommée** : sur une série quotidienne, le bruit autour de
la médiane fabrique des franchissements (101 sur le 5y5y). Elle ne change rien
ici, puisque les séries qui lient la décision sont mensuelles (`CORE_CPI`,
`M2`) ; elle compterait si un axe ne portait que des quotidiennes.

### 1.4 Positions actuelles — lues APRÈS la décision

| clé | valeur | au | percentile, base retenue | sous l'autre base (information) |
|---|---:|---|---:|---:|
| `CPI` | 3,72 % | 2026-09 | **82,33** (C, n 283) | 66,95 (H) |
| `CORE_CPI` | 2,57 % | 2026-09 | **75,97** (C) | 45,39 (H) |
| `PCE` | 3,65 % | 2026-09 | **89,08** (C) | 67,92 (H) |
| `BREAKEVEN_5Y` | 2,30 % | 2026-11-13 | **69,54** (C = H) | — |
| `BREAKEVEN_10Y` | 2,24 % | 2026-11-13 | **52,35** (C = H) | — |
| `FORWARD_INFLATION_5Y5Y` | 2,18 % | 2026-11-13 | **34,70** (C = H) | — |
| `NET_LIQUIDITY` | +3,46 % | 2026-11-04 | **74,33** (H = C) | — |
| `FED_BALANCE_SHEET` | +2,71 % | 2026-11-11 | **43,90** (H) | 72,70 (C) |
| `RESERVES` | +3,70 % | 2026-11-11 | **55,85** (H) | 71,89 (C) |
| `M2` | +5,71 % | 2026-09 | **36,95** (H) | 61,43 (C) |

**Le choix de la base n'est pas un détail : il déplace le même chiffre de 30
points.** L'inflation sous-jacente de septembre 2026 est au 76ᵉ percentile des
vingt-trois dernières années et au 45ᵉ depuis 1958 — les années 1970 sont dans
l'une et pas dans l'autre. C'est pour ça que la base a été écrite avant, et
qu'elle doit être SERVIE avec le percentile (`base`, `first_date`, `n`) : un
percentile sans son passé ne se lit pas.

Aucun verdict : un percentile de 89 n'est ni « inflation élevée » ni un
signal. C'est une coordonnée.

## 2. Ce qui en sort pour 10c-1

- un module pur qui prend les séries du §0.1, applique la transformation lue
  dans `rate_like`, et sert pour chaque série : valeur, date, percentile de
  `describe_position`, `base` (`common_window` ou `full_history`), son
  `first_date` et son `n` ;
- l'axe porte `shared_base: true` (inflation) ou `false` (liquidité) ;
- l'absence de variation annuelle (octobre 2026 du CPI) est un `null` nommé, et
  la position servie est alors la dernière qui existe, avec SA date ;
- le calcul tient à la requête (dix séries FRED déjà en cache par le client du
  dépôt) ou au rafraîchissement — **à mesurer en 10c-1** (temps de dix appels
  `FredClient`), sans présumer ; s'il se reconstruit, il part avec sa
  planification, son seuil `/health` et le `cron-watchdog`.

**Réserve ouverte, comme au lot 6b-2** : les séries sont lues au dernier
millésime. Le CPI désaisonnalisé est révisé chaque année ; ALFRED exige la clé.

---

## 3. Lot 10c-1b — le coût de lecture : protocole, écrit et commité AVANT la mesure

Question : `describe_axes` se calcule-t-il **à la requête** (les séries lues par
`FredClient`, cachées dans Redis) ou **au rafraîchissement** (un jeu reconstruit,
donc planification, seuil `/health` et `cron-watchdog`, les trois ou rien) ?

### 3.1 Ce qu'une requête lirait

Les lectures du chemin du dépôt, sans rien ajouter au client :
`get_series_history(<id>, last_n=FRED_MAX_LIMIT)` pour `CPIAUCSL`, `CPILFESL`,
`PCEPI`, `T5YIE`, `T10YIE`, `T5YIFR`, `WALCL`, `WRESBAL`, `M2SL` (toute
l'histoire), et `get_net_liquidity(NET_LIQUIDITY_MIN_START)` pour la liquidité
nette (trois lectures, `WALCL` y compris sous une autre clé de cache). **Douze
appels FRED à froid**, sous la rafale de 20 de `FRED_LIMITER` : aucun n'attend
le limiteur.

### 3.2 Ce qui se mesure, et d'où

Le poste n'a pas `FRED_API_KEY` : le temps de `FredClient` lui-même ne se mesure
pas ici. Trois grandeurs le bornent, chacune nommée pour ce qu'elle est :

1. **à froid, en production, par le MCP** : deux lectures longues dont la clé de
   cache n'a jamais été demandée (une date de début inédite), bornées par
   l'horloge du poste avant et après l'appel — une **borne haute**, qui compte
   aussi le transport MCP et le délai de l'agent ;
2. **à froid, depuis le poste** : les onze séries complètes par `fredgraph.csv`
   (la même base, §1.1), en série puis en parallèle — le temps de service de
   FRED pour une histoire entière ;
3. **à chaud, sur le poste** : la taille de l'entrée de cache au format de
   `series/observations` (reconstruit depuis le CSV : `realtime_start`,
   `realtime_end`, `date`, `value`), son `json.loads` comme le fait `Cache.get`,
   puis `describe_axes` sur les séries réelles — médiane de 20 passages.

### 3.3 La règle, fixée avant de lire un chiffre

**À la requête** si les trois tiennent :

- à froid (borne MCP comme parallèle du poste) **≤ 10 s**, le tiers du délai
  interne du MCP (`_INTERNAL_TIMEOUT_SECONDS = 30`) ;
- à chaud (onze `json.loads` + `describe_axes`) **≤ 0,3 s**, sous la seconde
  qui a fait passer l'axe stress au rafraîchissement (§5 de `regime-macro.md`) ;
- aucune entrée de cache au-dessus de **1 Mo** (une valeur Redis de cette taille
  se relit à chaque requête).

Sinon, **au rafraîchissement**, avec sa planification, son seuil `/health` et
le `cron-watchdog`.

## 4. Mesures du 2026-11-15 — `python -m scripts.measure_regime_inflation_liquidite_cout`

Trace : `docs/phase0/regime-inflation-liquidite-cout.json` ; bornes MCP figées
dans `docs/phase0/regime-inflation-liquidite-cout-mcp.json`.

**Un écart d'ordre à dire** : les deux sondes MCP (§3.2, point 1) ont été
faites **avant** le commit du protocole (`6ad7a04`), en explorant ce qui était
mesurable. Les seuils du §3.3 ne sont pas tirés d'elles — la borne de 10 s est
le tiers d'un délai du dépôt, et elle passe avec un facteur 3,7 — mais l'ordre
écrit au §3 n'a pas été tenu pour elles.

| grandeur | mesure | règle | |
|---|---:|---:|---|
| à froid, production (MCP), `macro_us_net_liquidity` depuis le 2014-01-03 — 3 lectures, 661 points | **≤ 2,59 s** | ≤ 10 s | tient |
| à froid, production (MCP), `FORWARD_INFLATION_5Y5Y` depuis le 2003-01-03 — 6 227 lignes, réponse de 590 845 o | **≤ 2,69 s** | ≤ 10 s | tient |
| à froid, poste, 11 CSV complets en parallèle | 0,11 s (1,48 s en série) | ≤ 10 s | tient |
| à chaud, 11 `json.loads` + parse + liquidité nette + `describe_axes` | **120 ms** médiane, 162 ms au pire, 20 passages | ≤ 0,3 s | tient |
| plus grosse entrée de cache (`T5YIE`, 6 227 lignes) | **641 Ko** | ≤ 1 Mo | tient |

Les onze entrées pèsent **3,3 Mo** ensemble dans Redis, dont 2,6 Mo pour les
quatre quotidiennes. `health(deep=true)` mesurait FRED à 304 ms le même soir
pour un appel court.

**Ce que la mesure du poste ne dit pas** : 0,11 s pour onze histoires
complètes, c'est un export servi depuis un cache de FRED, pas le temps de
`series/observations`. C'est la borne MCP, mesurée sur le chemin du dépôt en
production, qui lie la décision — et elle compte le délai de l'agent, donc le
vrai temps est plus court.

**Verdict de la règle : à la requête.** Aucun jeu reconstruit, donc ni
planification, ni seuil `/health`, ni `cron-watchdog` — et aucun cron à créer à
la main sur Railway (celui de l'axe stress, `cron-regime`, attend toujours :
`macro_regime_stress` est à `no_rows` dans `/health` ce soir).

**Ce que ça impose à 10c-1c** : les lectures sont exactement celles du §3.1,
au TTL de leur fréquence (`ttl_key_for` pour les clés du registre), pour que le passage à froid ne se paie
qu'une fois par TTL ; une série muette est servie `null` avec sa raison par
`describe_axes`, jamais la requête entière en erreur.

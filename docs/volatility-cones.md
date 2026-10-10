# Cônes de volatilité réalisée — `GET /api/v1/ticker/{symbol}/volatility-cones`

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Les mesures qui la justifient sont dans
> `docs/phase0/volatility-cones.md`, produites par
> `python -m scripts.measure_volatility_cones all` (mode **positionnel**).

Fiche titre › onglet **Risque**, à côté de la carte GARCH. Logique pure dans
`app/services/volatility_cones.py`, orchestration dans
`RiskService.compute_ticker_volatility_cones` (`app/services/risk.py`), route
dans `app/routes/ticker.py`, outil MCP `ticker_volatility_cones`.

## Ce que la case fait, et ce qu'elle ne fait pas

Pour huit longueurs de fenêtre — **10, 20, 30, 60, 90, 120, 180, 252 séances** —
elle sert la distribution de la volatilité réalisée glissante sur **tout
l'historique disponible** (`min`, `p25`, `médiane`, `p75`, `max`), la valeur
**courante** de cette même fenêtre, et le **percentile** de cette valeur dans sa
propre distribution.

C'est une mesure de **situation**. `params.is_forecast` vaut `false` et le champ
est servi même dans un payload entièrement refusé : rien ici n'estime un
paramètre, ne suppose une loi, ni ne projette un horizon. C'est la différence de
fond avec le bloc `garch` de `/ticker/{s}/volatility`, qui vit sur le **même
onglet** et sert une variance conditionnelle à H+1 sur cinq ans. Les deux ne se
remplacent pas et **ne se réconcilient pas** : sur AAPL, la fenêtre de 252
séances du cône vaut 24,6901 % et n'a aucune raison d'égaler le H+1 du GARCH.

**Aucun verdict, et le vocabulaire est la garantie.** Une volatilité au 95ᵉ
percentile de son histoire n'est ni un risque excessif ni une occasion : c'est
une coordonnée. Le cône est le **cinquième vocabulaire** du dépôt après
`ACCUMULATION`/`DISTRIBUTION` (insiders), `BREADTH_*` (13F), la position ouverte
du short interest et la position déclarée du CFTC — et c'est le seul qui n'a
aucun verdict du tout. `tests/test_volatility_cones.py` balaie les textes
RÉELLEMENT servis (les deux payloads, l'OpenAPI réelle, la description que
`list_tools()` rend) à la recherche de vingt-huit mots de jugement et de neuf
mots appartenant aux autres vocabulaires.

## D1 — On se branche sur l'existant, on n'ouvre pas un second chemin

| ce qui est réutilisé | d'où |
|---|---|
| chargement de la série | `RiskService._load_closes`, qui appelle `YFinanceService.get_history(..., interval="1d")` |
| parsing des clôtures | `risk.parse_closes` (clôture `NaN`, nulle ou négative = séance ABSENTE) |
| rendements | `risk.simple_returns` (un trou est enjambé, jamais interpolé) |
| annualisation | `risk.annualized_volatility_pct` — `ddof=1`, `√252`, ×100 |
| horloge de place | `risk.last_closed_session_date` et sa table `_MARKET_CLOSE_LOCAL` |
| règle de coupon | `total_return.adjustment_rule` / `adjustment_rule_block` |

`_load_closes` a gagné **un paramètre `period`** plutôt qu'un jumeau : les
cônes passent `max`, le GARCH garde `5y`, et le namespace de cache de
`get_history` porte déjà `period`, donc deux fenêtres ne peuvent pas partager
une entrée.

`rolling_annualized_volatility_pct` passe par numpy pour le temps de calcul (46
ans d'AAPL font ~8,8 millions de termes par appel en Python pur), et **un test
exige l'égalité avec la fonction partagée à `1e-12` près** sur trois tranches de
chacune des huit fenêtres. C'est la seule façon d'avoir la vitesse sans la
seconde construction de série : deux constructions divergeraient un jour sans
crier, et personne ne saurait laquelle `/portfolio/risk` lit.

`volatility_cones` importe de `risk`, jamais l'inverse : l'orchestration fait un
import **local** du module pour ne pas fermer le cycle. Un import circulaire en
tête de module ne casse pas une requête, il casse le boot — même famille de
piège que le `from __future__ import annotations` interdit dans les modules MCP.

## D2 — Le seuil de 1 000 séances n'est PAS hérité, et le cône porte le sien

`/ticker/{s}/volatility` rend **404 `out_of_coverage`** sous 1 000 séances parce
qu'à 500 observations la persistance d'un GARCH vaut 0,744 contre 0,991 sur la
série complète : elle n'est pas estimée, elle est bruitée. **Un cône n'estime
aucun paramètre.** Lui faire hériter de ce seuil refuserait huit fenêtres dont
plusieurs ont de quoi se servir.

Mesuré sur le panel au 2026-10-09 : **six cotations sur sept passent la gate des
1 000 séances** (AAPL 11 549, RIO.L 9 814, EOG 9 322, RIO 9 137, AIXA.DE 7 401,
TMDX 1 871) et **une tombe** — TTAN, 457 séances, dont le GARCH est déjà
entièrement `null` en `insufficient_history`. Avec son propre seuil, le cône
sert **cinq fenêtres sur huit** sur TTAN et en refuse trois, chacune avec ses
deux comptes. Un refus partiel informe ; un refus global n'informe pas.

### Le seuil se compte en fenêtres NON CHEVAUCHANTES

205 fenêtres glissantes de 252 séances tirées de 457 séances **ne sont pas 205
observations** : elles se recouvrent à 99,6 % et ne couvrent qu'une fois et
demie la fenêtre elle-même. Ce qui se compte est `k = ⌊rendements / W⌋`.

`MIN_INDEPENDENT_WINDOWS = 5`, traduit dans l'unité servie par
`observations_required = k·W − W + 1` :

| fenêtre | observations requises | séances d'historique requises |
|---:|---:|---:|
| 10 | 41 | 51 |
| 20 | 81 | 101 |
| 30 | 121 | 151 |
| 60 | 241 | 301 |
| 90 | 361 | 451 |
| 120 | 481 | 601 |
| 180 | 721 | 901 |
| 252 | 1 009 | 1 261 |

### Et le critère de calibration du dépôt a été mesuré INATTEIGNABLE

C'est la mesure la plus utile du lot, parce qu'elle réfute. Le critère
`CV ≤ 20 %` qui a produit `MIN_SESSIONS_DISPERSION` pour
`/portfolio/performance` a été rejoué ici dans sa forme exacte — 500 blocs
contigus par couple (fenêtre, `k`), les trois quantiles servis recalculés sur
chacun, pire cas d'un panel de sept cotations. **Il ne passe à aucun `k` jusqu'à
20 inclus**, soit 5 040 séances sur la fenêtre de 252 : le CV décroît de 56,3 à
20,1 sans jamais franchir la barre.

Ce n'est pas un défaut de la mesure, c'est une **erreur de catégorie** qu'elle
corrige. Ce que le CV capte ici n'est pas le bruit d'estimation d'un paramètre :
c'est la dispersion des **régimes** de l'historique. Deux blocs de vingt
fenêtres disjointes prélevés à trente ans d'écart décrivent deux marchés
différents, et leurs médianes diffèrent légitimement. Un cône n'est pas
l'estimateur d'une loi stationnaire — il décrit l'historique qu'il a. Annoncer
un seuil « mesuré par bootstrap » comme les cinq seuils de `/performance` aurait
été faux.

Le critère retenu est donc **arithmétique et vérifiable** : la fenêtre courante
est comparée à `N = k·W − W + 1` fenêtres dont `W` la recouvrent (elle-même
comprise, puisque le percentile l'inclut). Part recouvrante ≤ **25 %**,
c'est-à-dire au moins trois quarts du jeu de comparaison disjoint de l'objet
comparé. Tenu sur les huit fenêtres à partir de `k = 5` — 24,4 % sur la fenêtre
de 10, 25,0 % sur celle de 252 — et jamais avant : 33,3 % à `k = 4`, 99,6 % à
`k = 2`, 100 % à `k = 1`, où le jeu de comparaison EST la fenêtre courante.

Ce que ce seuil achète, lui, est mesuré : la part des tirages où la fenêtre
courante est l'extrême de sa propre distribution — donc où le percentile ne
range rien — tombe de 43,2 % à 12,4 % sur la fenêtre de 10, et de 23,4 % à
9,0 % sur celle de 252. Elle ne tombe jamais à zéro, et c'est normal : la
fenêtre courante **peut** être le plus haut de son histoire, et le dire est
l'objet de la case. Le seuil écarte le cas où elle l'est par construction.

**Le seuil est un plancher, pas un confort, et le payload le dit.** TTAN sert sa
fenêtre de 90 avec un percentile de 95,91 % sur exactement cinq fenêtres
disjointes : `independent_windows: 5` est servi à côté du chiffre, et un
consommateur qui veut une barre plus haute l'applique lui-même. On sert la
position, l'appelant décide — même doctrine que `max_roe` au screener.

## D3 — La devise est celle de COTATION, et elle ne se mélange pas

Aucune conversion de change, même arbitrage que `/volatility` : hors contexte
portefeuille, la part EUR/USD d'une ligne en euros est du bruit importé.
`params.fx_converted: false` et `params.measured_in: "quotation_currency"` le
disent dans le payload, `currency` porte la devise réelle (`EUR` sur AIXA.DE,
`GBp` sur RIO.L).

**Ce chiffre n'est donc pas comparable à `volatility_annualized_pct.eur` de
`/portfolio/risk`**, qui convertit pour que ses lignes soient combinables en une
covariance. Le dépôt a déjà mesuré l'écart sur AIXA.DE côté GARCH — 67,36 %
contre 67,73 % — et la règle est la même ici : deux chiffres justes, deux
questions différentes, **à ne pas réconcilier**.

## D4 — L'invariance d'unité est MESURÉE, pas supposée

Le cône de RIO.L sur la série en pence et sur la même série divisée par cent
coïncide à `1e-13` près sur les huit fenêtres, percentiles compris. L'invariance
d'échelle est donc vérifiée.

**Mais elle ne répond pas à la question qu'on croit.** Ce qui déplace le chiffre
sur une ligne en sous-unité n'est pas l'unité, c'est la **reconstruction du
coupon** : sur la fenêtre de 60, le cône de RIO.L passe de 23,9547 % (prix seul)
à 22,5108 % (série servie, rendement total), soit **1,4439 point**, contre
**0,0224 point** sur AAPL — un facteur 64. C'est exactement la ligne que
`docs/pence-total-return.md` protège, et c'est pourquoi le cône lit la série
ajustée de `get_history` sans jamais toucher `Adj Close`.

**`KWF` reste volontairement absente de `MINOR_UNIT_PARENT`** — sous-unité à
facteur mille — et un test épingle son absence de la liste servie : l'y ajouter
casserait la reconstruction du rendement total en silence.

## D5 — Le QUOTIDIEN seul, et c'est mesuré

Sur tout l'historique de RIO.L, **61 seaux hebdomadaires sur 1 998 — 3,05 % —
portent une ouverture qu'aucune séance du quotidien ne porte**, et les 61
tombent sur un premier jour de seau férié. **0 sur 2 392** pour AAPL. La
clôture, elle, **coïncide toujours des deux côtés**.

Le close-to-close ne lit que la clôture : l'hebdomadaire n'apporterait donc rien
et importerait une contradiction. `params.interval` vaut `1d` et
`params.interval_reason` porte la mesure dans le payload — un lecteur de l'API
n'a pas à ouvrir le dépôt pour l'apprendre.

Les mesures sont prises sur les séries **brutes** (`auto_adjust=False`) des deux
côtés, parce que le chemin ajusté du dépôt agrège déjà le quotidien pour les
lignes en sous-unité (`ohlcv_intervals.aggregate_records`) et masquerait la
contradiction de la source.

## D6 — Un seul estimateur, et le refus des autres est mesuré

`params.estimator` vaut `close_to_close`, et les estimateurs à fourchette
(Parkinson, Garman-Klass, Rogers-Satchell, Yang-Zhang) ne sont pas servis. Le
motif n'est pas doctrinal, il est dans les colonnes :

| cotation | séances | `High == Low` | `Close` hors `[Low ; High]` |
|---|---:|---:|---:|
| RIO.L | 9 814 | **1 970 (20,07 %)** | **9** |
| RIO | 9 137 | 257 (2,81 %) | 0 |
| AIXA.DE | 7 401 | 68 (0,92 %) | **1** |
| AAPL | 11 549 | 28 (0,24 %) | 0 |
| TMDX | 1 871 | 2 (0,11 %) | 0 |
| EOG | 9 322 | 9 (0,10 %) | 0 |
| TTAN | 457 | 0 (0,00 %) | 0 |

Une séance à `High == Low` rend une fourchette **nulle** : tout estimateur qui
divise par `ln(H/L)` y perd l'observation ou sort un zéro qui n'est pas une
volatilité nulle — la doctrine `null ≠ 0` appliquée à une colonne, sur un
cinquième des séances de RIO.L. Et dix séances du panel servent un `Close` hors
de sa propre fourchette, une contradiction interne entre deux colonnes de la
même ligne — le seul genre d'incohérence que le dépôt autorise à signaler.

S'y ajoute la raison de structure : ces estimateurs liraient `Open`, `High` et
`Low`, donc une **seconde construction de série** là où le dépôt n'en entretient
qu'une. Un cône à deux estimateurs servirait deux réponses à une question.

## D7 — L'horloge est injectée, lue une fois, jamais deux

`compute_ticker_volatility_cones(symbol, now=...)` lit l'instant **une seule
fois** et le passe à `last_closed_session_date` (donc à `as_of` et à la clé de
cache) **et** à `volatility_cones_payload` (donc à `computed_at`). C'est la
leçon de back #145, qui a trouvé un défaut de production parce que deux
appelants lisaient deux horloges — `datetime.now(timezone.utc).date()` contre
`date.today()`.

`as_of` suit la **série**, jamais l'horloge seule : c'est `max(closes)` après
bornage par `parse_closes(rows, cutoff)`. Un payload ne peut donc pas dater sa
séance de référence après la dernière clôture qu'il a réellement lue — même
famille de règle que le `fx_as_of` de `/portfolio/risk`.

Deux appels au même instant rendent un payload **identique au champ près** ; deux
appels à cinq minutes d'écart dans la même séance ne diffèrent que par
`computed_at`. Un test l'épingle sur les deux moitiés.

## D8 — Trois sorties, trois codes

| cas | code | corps |
|---|---|---|
| au moins une fenêtre servable | **200** | les huit lignes, les refus compris |
| aucune fenêtre servable | **404** | `error: "out_of_coverage"`, raison qui nomme la fenêtre la plus courte et ses deux comptes |
| symbole introuvable | **404** | `detail` nu, pas de champ `error` |
| source de prix en panne | **503** | `SOURCES_UNAVAILABLE_DETAIL` |

Le 404 de couverture **ne cite pas les 1 000 séances du GARCH** : ce n'est pas sa
raison, et servir une justification fausse dans une réponse d'API est
précisément ce que `_require_us_coverage` a appris à ne pas faire avec FINRA.

**Un payload refusé n'est jamais mis en cache** — il n'y a rien à cacher, et la
clé porte `as_of`.

## D9 — Cache : pas de nouvelle entrée dans `CACHE_TTL`, et c'est argumenté

Clé `ticker:VOLATILITY_CONES:{CONE_SHAPE_VERSION}:{SYMBOLE}:{as_of}`, TTL
`risk` de 7 jours. **L'invalidation est portée par la CLÉ, pas par le TTL** :
une séance close produit une clé neuve, le TTL ne fait que récupérer la
mémoire — exactement `/portfolio/risk`.

Ouvrir une entrée `volatility_cones` dans `CACHE_TTL` laisserait croire que
cette famille change à une autre cadence que les deux autres familles de risque,
ce qui serait faux : les trois lisent les mêmes clôtures quotidiennes. Un test
épingle l'absence de l'entrée, pour que le choix soit délibéré et pas oublié.

`CONE_SHAPE_VERSION = "v1"` est une constante **propre** à ce payload, à côté de
`TICKER_VOLATILITY_SHAPE_VERSION` (`v2`) et de `PORTFOLIO_SHAPE_VERSION` (`v6`).
Quatre payloads de formes différentes ne partagent pas une constante — sinon
bumper l'un prétend que les autres ont changé.

## D10 — Le poids : un cône est un RÉSUMÉ

Le plafond du relais MCP est `PAYLOAD_LIMIT_BYTES = 204 800` octets — 200 KiB,
**pas** 200 000 — et il borne le **payload**, pas le calcul interne. Mesuré,
enveloppe `{source, data, symbol, family}` comprise :

| cotation | séances en entrée | payload | part du plafond |
|---|---:|---:|---:|
| RIO.L | 9 814 | 7 637 o | 3,73 % |
| AAPL | 11 549 | 7 624 o | 3,72 % |
| RIO | 9 137 | 7 617 o | 3,72 % |
| EOG | 9 322 | 7 614 o | 3,72 % |
| AIXA.DE | 7 401 | 7 597 o | 3,71 % |
| TMDX | 1 871 | 7 592 o | 3,71 % |
| TTAN | 457 | 7 271 o | 3,55 % |

La première version de cette table annonçait **7 376 octets** sur AAPL, soit
250 de moins : la sonde bâtissait son payload avec `currency` et
`exchange_timezone` à `null`, deux champs que la route charge réellement. Une
mesure de poids qui sous-estime le poids ne mesure rien — c'est la règle « une
vérification ne doit jamais tronquer sa propre entrée » appliquée à une sonde,
et le défaut a été trouvé en comparant la sonde à un appel de bout en bout.

**Le poids ne dépend pas de la longueur de l'historique** : 46 ans et 22 mois
tiennent dans le même ordre de grandeur, parce que la sortie ne porte que huit
lignes. Aucun `narrow_with`, aucun paramètre de bornage — il n'y a rien à
borner. Un test épingle le rapport AAPL/TTAN sous 1,2.

Le corollaire du dépôt vaut quand même : **un champ ABSENT coûte plus cher qu'un
champ rempli** dans un payload où chaque absence porte sa raison. Les lignes
refusées portent donc **exactement les mêmes clés** que les lignes servies, à
`null`, et un test compare les deux jeux de clés. Un champ qui apparaît et
disparaît selon le cas force le consommateur à tester sa présence avant sa
valeur, et c'est là que naissent les `?? 0` que ce dépôt a déjà payés sur
`total_pnl_eur`.

## Compteur MCP

`mcp_tools_ticker.py` passe de **36 à 37** outils avec
`ticker_volatility_cones`. Le compteur épinglé est celui **du module**, jamais
le total global : un compteur global mesurerait le travail des autres chantiers
du lot. Les quatre compteurs globaux déjà présents dans `test_mcp_socle.py`,
`test_mcp_ticker_tools.py`, `test_mcp_data_tools.py` et `test_portfolio_dca.py`
sont mis à jour par nécessité (77 → 78), et ce sont eux qui porteront le conflit
de merge si une branche voisine ajoute un outil — un conflit visible, qu'on
préfère à un test rouge.

Et aucun nom d'outil n'est interdit par DEVINETTE : le test **balaie** les noms
réellement enregistrés et vérifie qu'il n'existe qu'un seul outil de cette
famille, quel que soit son nom. Un nom qu'on pense à interdire est précisément
celui que personne n'écrira.

## Fixtures

`tests/fixtures/cones/`, figées par `python -m scripts.extract_cone_fixtures` au
2026-10-09, historiques **complets** et non tronqués — une fixture tronquée ne
testerait pas la grandeur servie. 916 Ko pour quatre cotations, du même ordre
que `tests/fixtures/pence_total_return/`. Chacune protège une décision nommée :

| fixture | séances | décision protégée |
|---|---:|---|
| `closes_AAPL.json` | 11 549 | témoin positif, poids du payload sur 46 ans, huit fenêtres servies |
| `closes_RIO_L.json` | 9 814 | sous-unité GBp, série reconstruite, place de Londres |
| `closes_AIXA_DE.json` | 7 401 | EUR, devise de cotation servie sans conversion |
| `closes_TTAN.json` | 457 | **cas de refus** : 5 fenêtres servies sur 8, GARCH entièrement `null` |

Les ré-extraire fait bouger les nombres attendus de
`tests/test_volatility_cones.py`, et c'est voulu : un nombre attendu qui ne
bouge pas quand la donnée bouge ne teste rien.

## Ce qui n'est PAS servi

- **Aucun estimateur à fourchette** (cf. D6), et il n'est pas « reporté en
  v2 » : il demanderait une seconde construction de série et des colonnes dont
  un cinquième est dégénéré sur RIO.L.
- **Aucune fenêtre en jours calendaires.** Les huit longueurs sont en séances,
  comme `MIN_SESSIONS_GARCH` et comme les cinq seuils de `/performance`. Mêler
  les deux unités dans une même famille est la faute que
  `daysToCoverQuantity` a déjà coûtée ailleurs.
- **Aucune pente ni aucune « forme » du cône résumée en un nombre.** Un chiffre
  unique qui prétendrait dire si le cône est « pentu » demanderait une
  convention de normalisation qu'on n'a pas mesurée, et serait lu comme un
  verdict.
- **Aucune volatilité implicite.** Un cône de volatilité réalisée confronté à
  une volatilité implicite est un autre chantier, avec une autre source et une
  autre doctrine de fraîcheur.

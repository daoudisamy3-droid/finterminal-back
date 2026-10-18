# `Close` porte trois sens selon le `timeframe` — décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures : `docs/phase0/ohlcv-close-trois-sens.md`, sonde
`scripts/measure_ohlcv_close_meanings.py`.

Base : `main@e3b2e71`, 2026-10-18.

## Le défaut

`GET /api/v1/ticker/{symbol}/ohlcv` servait le champ `Close` avec trois
significations selon le `timeframe`, et le bloc `adjustment_rule` qui les
explique n'était servi que sur l'une des trois :

| `timeframe` | ce que `Close` contient | bloc, avant |
|---|---|---|
| `1day` — **le DÉFAUT de la route** | `Adj Close` de la source, RECONSTRUIT sur une ligne cotée en sous-unité | **ABSENT** |
| `1hour` / `4hour` | cours **BRUT** — `auto_adjust` est sans effet en horaire | **ABSENT** |
| `1week` / `1month` | `Adj Close` de la source, agrégé | présent |

Et le `1day` est précisément la granularité que le front consomme : son hook
`useTickerOHLCV` appelle `fetchTickerData(symbol, 'ohlcv')` **sans jamais passer
de `timeframe`**, son propre `timeframe` (`'1A'`, `'MAX'`…) n'étant qu'un filtre
local sur la série déjà reçue. Les quatre consommateurs — `PriceChart`,
`PricesChart`, `PerformanceTable` et `TechnicalStats` — lisent donc tous la
branche qui ne portait rien.

## D1 — Le bloc est servi sur les CINQ granularités, et il DÉRIVE

`adjustment_rule_block(interval, source)`. Sans argument, la sortie est celle
d'avant **au bit près** : c'est le contrat des trois appelants déjà en place
(`/ticker/{s}/volatility`, `/portfolio/risk`, `/ticker/{s}/volatility-cones`),
qui posent `applied` eux-mêmes avant d'étaler le bloc par `**splat` — un
`applied` surgissant du bloc écraserait le leur. Un test épingle la sortie sans
argument, et un autre vérifie **sur la source** que ces deux modules n'en
passent toujours pas.

La règle par intervalle **dérive de `REBUILT_INTERVALS`**, la table que
`yfinance_service.get_history` lit déjà pour décider d'une reconstruction. Pas
une seconde table du même fait : elles divergeraient au premier ajout, et c'est
le piège que `total_return` nomme déjà pour `MINOR_UNIT_PARENT`.

Troisième nom de règle ajouté,
`UNADJUSTED_RULE = "dividend_unadjusted_close"` (cf. D7 : ce nom sort d'une
mesure). Les trois sont distincts, et un test le vérifie — deux noms égaux
rendraient le bloc muet.

## D2 — On NOMME, on n'ALIGNE pas. Le refus, avec son chiffre

**Aligner les trois séries a été mesuré avant d'être refusé.** Les deux séries
quotidiennes de la même source, même fenêtre, même titre :

| ligne | séances | points déplacés | médiane | MAX (point le plus ancien) |
|---|---:|---:|---:|---:|
| MPWR (USD) | 501 | **488** | **0,6666 %** | **−1,5220 %** |
| 6525.T (JPY) | 487 | **474** | **0,7014 %** | **−1,7987 %** |
| BHP.AX (AUD) | 508 | **476** | **3,9597 %** | **−7,9267 %** |

Aligner sur le prix brut déplacerait donc **488 des 501 points** de la seule
série que le front affiche, et jusqu'à 7,93 %. **Le signe tranche le reste** :
il est négatif partout, la série servie étant plus basse que le prix coté dans
le passé — réinvestir un dividende abaisse les cours antérieurs. Aligner
remonterait le passé, c'est-à-dire **retirerait le dividende de la performance**
que `PerformanceTable` calcule, ce qui est l'inverse de ce qu'un porteur à 3-10
ans veut lire.

L'alignement inverse — tout mettre en rendement total — est bloqué par une
mesure, pas par un arbitrage : `auto_adjust` est sans effet à l'intervalle
horaire (0 clôture déplacée sur 6 538 barres de RIO.L), donc la source n'expose
aucune série horaire ajustée. La reconstruire en appliquant les facteurs
quotidiens aux barres horaires serait une **construction neuve**, pas un
renommage, et ce lot ne change aucun chiffre servi.

**Zéro chiffre servi ne change.** Un test le vérifie sur les cinq timeframes.

## D3 — `applied` n'est servi que là où une règle UNIQUE existe

Sur un intervalle reconstruit, la règle dépend de la **devise de cotation**, qui
n'est pas dans la réponse servie : `applied` est donc **absent**, et les deux
champs `default` / `minor_unit_rule` disent la règle complètement. La deviner
serait inventer un champ. Sur l'intraday la règle ne dépend d'aucune devise —
la source n'ajuste rien — donc `applied` est servi, et c'est le seul cas.

## D4 — La SOURCE est un second axe, et l'ignorer aurait fait MENTIR le bloc

Trouvaille non prévue par le brief, et de la famille exacte que ce lot ferme.
`1day` a **trois jambes** (`_US_ROUTING["ohlcv"] = ["yfinance", "fmp",
"twelvedata"]`, yfinance en tête — la ligne de `CLAUDE.md` qui dit « FMP sert
`/ohlcv` avant yfinance » est périmée) et elles ne servent pas la même
grandeur :

- **yfinance** — la règle mesurée, celle de D1 ;
- **TwelveData** — série ajustée des **splits** et **pas des dividendes**,
  mesuré le 2026-09-18 et déjà écrit dans
  `normalize.twelvedata_time_series_to_ohlcv` ;
- **FMP** — `/stable/historical-price-eod/full`, dont l'ajustement **n'a jamais
  été mesuré**.

Servir `source_adj_close` parce que le timeframe vaut `1day`, quand c'est
TwelveData qui a répondu, aurait remplacé une absence par une affirmation
fausse. Hors jambe yfinance, `applied` vaut donc `None` et
`applied_unavailable_reason` dit ce qui est su et ce qui ne l'est pas, avec un
message distinct pour la source mesurée-mais-autre, la source non mesurée, et
`source: "none"`.

**Le vocabulaire de règle n'est PAS étendu pour l'occasion.** Nommer la série de
TwelveData demanderait d'arbitrer un quatrième nom, et le dépôt porte déjà deux
mots pour des séries voisines (`close_split_adjusted_only`,
`close_total_return`, dans `price_series`) qui ne sont pas du même vocabulaire
que `applied`. **Arbitrage laissé OUVERT**, nommé ici plutôt que tranché à la
va-vite.

## D5 — Aucun bump de version de forme, et l'absence est écrite

Le payload de `/ohlcv` n'est pas caché — ce qui est caché est la **série**, dans
le namespace du service, et son invalidation est structurelle. Les trois
appelants partagés ne passent pas d'argument, donc leur sortie est inchangée au
bit près : il n'y a rien à invalider chez eux non plus. Aucune
`*_SHAPE_VERSION` n'est donc due, et c'est écrit pour que personne ne le
« répare ».

## D6 — La réserve de M6.e est LEVÉE, et elle s'INVERSE

`docs/phase0/ohlcv-intraday-hourly.md` M6.e concluait « deux causes empilées, et
c'est la première [la barre de clôture] qui domine », sur **RIO.L cotée en
GBp**, en portant la réserve « cette répartition n'est pas transportable ». Elle
ne l'est pas : sur une ligne non sous-unitaire, l'ajustement fait **75 à 100 %**
de l'écart, et sur BHP.AX la médiane contre le prix brut est **exactement
0,0000 %**. Le détail est dans le document de mesure.

Les trois lignes qui lèvent la réserve étaient **déjà dans la table M4.a du même
document** : la réserve a été écrite comme si le partage n'existait que sur
RIO.L. Et la variable cachée n'est pas que la devise — c'est aussi la **place**,
Sydney incluant son enchère de clôture dans sa série horaire là où Londres ne
l'inclut pas.

## D7 — Le NOM de la troisième règle sort d'une MESURE, pas d'une prudence

La v1 de ce lot servait `unadjusted_close`. Ce nom nommait ce qui avait été
mesuré sur l'axe des DIVIDENDES (M6.a du lot horaire : `auto_adjust` sans
effet, 0 clôture déplacée sur 6 538 barres), et **rien** sur l'axe des SPLITS,
qui n'avait jamais été mesuré. La relecture avant merge a posé la question dans
le bon ordre : **un nom servi est une affirmation, exactement comme un chiffre
servi**, donc il tombe sous la même règle — pas de nom servi sans sa mesure.

Le réflexe était de renommer par prudence, en nom plus faible. **C'eût été
choisir un nom sur une ignorance**, c'est-à-dire la même faute d'un cran plus
bas. M4 mesure donc l'axe manquant, et il tranche : la série horaire **est**
ajustée des splits — rapport **exactement 1,0000** à la série quotidienne sur
les 426 séances précédant le 4:1 de CRWD, 0,9999 sur ANET, aucun saut au
passage du split, et `auto_adjust` ne déplace **0 séance sur 730**.

Donc `unadjusted_close` n'était pas seulement imprécis : il affirmait le
**contraire** de la mesure sur cet axe, dans le champ même qui existe pour
empêcher ça. Le nom servi est **`dividend_unadjusted_close`**, et la raison
servie dit désormais les deux axes — elle disait « la série est le cours BRUT »,
ce qui portait la même prétention que le nom.

**Zéro chiffre servi ne change** : c'est un nom et une phrase.

Trois effets de bord, tous nommés :

- **Un test épinglait le mot « BRUT »** dans la docstring du module, donc le
  vocabulaire du défaut. Un test qui verrouille les mots d'une erreur la rend
  plus coûteuse à corriger que si personne ne l'avait écrite ; il porte
  maintenant sur la distinction des deux axes.
- **La réserve de M4 est nommée et NON levée** : les deux lignes retenues sont
  à New York, douze candidats sur quatorze n'ayant aucun split dans la fenêtre
  horaire de deux ans. Ce qui autorise quand même le renommage est que le
  nouveau nom **retire** une affirmation au lieu d'en ajouter une — tout ce
  qu'il affirme encore est mesuré, sur Londres.
- **Aucun bump de version de forme**, pour la raison de D5, inchangée.

## Hors périmètre, non touché

- Le défaut **GBp ×100** : fermé, mesuré, non rouvert.
- `/portfolio/history` contre `/portfolio/benchmark` : leurs deux séries sont
  **volontairement opposées**. Non harmonisées.
- Les cases « à faire » de l'arborescence : ce lot n'en livre **aucune**, et la
  barre ne doit pas bouger. C'est de la justesse, pas une fonction.
- Le front : **non touché**, et c'est vérifiable — il ne lit pas
  `adjustment_rule`.

## Restes ouverts, nommés

1. Le quatrième nom de règle pour la jambe TwelveData (D4).
2. L'ajustement de la jambe FMP, **jamais mesuré** — il demande une clé, donc
   une mesure à part.
3. ~~Les splits de la série horaire.~~ **FERMÉ par M4** : la série horaire
   est ajustée des splits, le nom servi devient `dividend_unadjusted_close`
   (cf. D7). **Reste ouvert, plus étroit et nommé** : la mesure ne porte que
   sur **New York**, aucune ligne hors US du panel n'ayant splitté dans la
   fenêtre horaire de deux ans. Le jour où l'une le fait, la mesure se rejoue
   en ajoutant son symbole à `SPLIT_CANDIDATES`.
4. ~~Le `CACHE_DIR` en dur de `scripts/measure_ohlcv_hourly.py`.~~ **FERMÉ** :
   il prend le même `--cache-dir` / `OHLCV_MEASURE_CACHE` que la sonde de ce
   lot, avec le même défaut stable, et les deux partagent déjà leur convention
   de nom de fichier — pointer l'une sur le cache de l'autre rejoue les mêmes
   séries sans un appel.

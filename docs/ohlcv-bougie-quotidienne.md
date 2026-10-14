# La bougie du jour sur le timeframe PAR DÉFAUT de `/ohlcv`

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision.** Mesures : `docs/phase0/ohlcv-bougie-quotidienne.md`. Sonde :
`scripts/measure_ohlcv_daily_partial_candle.py`. Tests :
`tests/test_ohlcv_daily_partial_candle.py`.

Mesuré le **mercredi 2026-10-14 à 17:02 à New York**, 62 minutes après la
cloche — et cette précision n'est pas décorative : le lot précédent (« le 3e
bord de la bougie partielle ») a été livré et vérifié **un dimanche**, le seul
jour où ses gardes ne peuvent rien déplacer.

## Le défaut : le seul module dont la doctrine est de NOMMER ne nommait rien

`/ticker/{symbol}/ohlcv` ne borne pas sa série, **par conception** : il sert la
bougie en cours et la NOMME, dans un bloc `partial_candles`. C'est l'autre
doctrine du dépôt, face à celle de `watchlist` et de `/portfolio/risk`, qui
EXCLUENT.

Sauf que, mesuré :

| timeframe | `partial_candles` | `adjustment_rule` |
|---|---|---|
| `1day` **(défaut)** | **absent** | absent |
| `1hour` | absent | absent |
| `4hour` | absent | absent |
| `1week` | présent | présent |
| `1month` | présent | présent |

**Trois intervalles sur cinq ne portaient aucun bloc, dont celui que tout le
monde emprunte.** Et `partial_candles(rows, "1d", …)` ne rendait pas un bloc
vide : elle **levait** `ValueError: intervalle sans seau : 1d`.

## Ce que le texte SERVI promettait, et la part où je me suis trompé

Dans l'OpenAPI réellement construit par FastAPI, la description du paramètre
`timeframe` — celui qui énumère les cinq intervalles — portait :

> Deux réserves MESURÉES, et elles ne sont pas des détails : (1) la dernière
> bougie est la période EN COURS, servie comme une période pleine par la
> source — le bloc `partial_candles` la nomme

Aucun délimiteur ne restreignait cette phrase. **Promesse non bornée, donc
fausse sur trois intervalles.**

**La formulation « un texte servi faux » était néanmoins trop large, et la
mesure m'a corrigé.** Dans la description MCP, la même phrase est à l'intérieur
d'un bloc explicitement fermé (« LES BOUGIES HEBDOMADAIRES ET MENSUELLES … FIN
DU BLOC HEBDO ») et son exemple est une bougie `1month` : un lecteur attentif la
restreint. Elle était **ambiguë**, pas franchement fausse. Un seul des deux
textes servis mentait vraiment.

## Pourquoi l'absence du bloc était un REFUS, et pourquoi le remède évident est pire

La règle de `partial_candles` est **calendaire** : un seau est incomplet tant
que sa date de fin n'est pas passée. Le réflexe est d'ajouter
`"1d": "jour civil"` à `BUCKET_RULES` et de laisser `bucket_end(jour) == jour`.

Mesuré sur les 13 instants de séance d'une journée américaine : cette règle
nomme la bougie du jour **0 fois sur 13**. Elle ne la nommerait que si l'horloge
UTC était encore à la veille, c'est-à-dire **avant que la séance ait commencé**.

Donc ce « correctif » servirait un **faux négatif pendant les 6 h 30 de chaque
séance**, et ce serait strictement pire que le silence : un bloc qui dit « rien
de partiel » se lit comme une garantie, là où une absence de bloc se voit.
**Le `ValueError` tenait lieu de garde**, et il a été conservé pour
`bucket_start` et `aggregate_records`, qui n'ont toujours aucun seau quotidien à
agréger.

## La règle retenue : la SÉANCE, sans aucune table d'heures de clôture

C'était le mur du lot précédent. `_MARKET_CLOSE_LOCAL` (`app/services/risk.py`)
ne tabule que New York (16:00) et Berlin (18:00), et le dépôt **refuse**
d'approximer la clôture d'une place qu'il ne connaît pas. Une règle de séance
pour `1day` semblait donc demander soit une table à élargir sans mesure, soit un
`get_info` par symbole.

Elle n'en demande aucun des deux : **la ligne servie porte déjà le décalage de
sa place** (`2026-10-14T00:00:00-04:00` sur XNAS, `+09:00` sur `6525.T`,
vérifié sur les payloads réels), et `_offset_suffix` dit depuis l'origine que ce
décalage est **RECOPIÉ de la source, jamais recalculé**. D'où
`DAILY_SESSION_RULE` :

```
date locale de la place = (maintenant UTC + décalage de la ligne).date()
si la date de la dernière ligne == cette date  ->  bougie NOMMÉE en cours
```

Aucune table, aucun nom de place, **aucun appel réseau**.

### Ce qu'elle coûte, et dans quel sens elle se trompe

| place | justes | excès prudents | **faux négatifs** |
|---|---|---|---|
| New York (−04:00) | 32 / 48 | 16 (= 8 h/jour) | **0** |
| Tokyo (+09:00) | 30 / 48 | 18 (= 9 h/jour) | **0** |
| Sydney (+11:00) | 32 / 48 | 16 (= 8 h/jour) | **0** |

**Zéro faux négatif** : la règle ne déclare jamais complète une barre qui bouge
encore. Son seul coût est de continuer à signaler « en cours » une barre
devenue finale, de la cloche à minuit local — un excès **prudent**, et c'est
exactement la direction que le dépôt assume déjà pour l'hebdomadaire (« un
samedi la bougie de la semaine est signalée incomplète par excès »).

### Décalage absent : `null` avec sa raison, jamais un repli sur UTC

Les chemins FMP et TwelveData de cette route peuvent servir une date nue. On ne
retombe pas sur UTC — ce serait inventer un fuseau, précisément ce que
`_offset_suffix` refuse. Sortie : `last: null` et
`last_unavailable_reason: "decalage_de_place_absent_de_la_ligne"`, distinct du
`last: null` qui signifie « rien de partiel ». Le champ
`last_unavailable_reason` est **additif** et vaut `null` sur le chemin
calendaire : sans lui, les deux `null` seraient indiscernables.

## Pourquoi AUCUN bump de version de forme

`/ohlcv` n'a pas de `shape_version`, et **son payload n'est pas caché** : `_route`
n'écrit rien, c'est la SÉRIE qui est cachée (`ohlcv_daily`, 86 400 s, clé
`history_…_session_<date>` depuis back #163). Le bloc ajouté est reconstruit à
chaque appel depuis la série, donc aucune entrée de cache ne porte l'ancienne
forme. La doctrine du bump protège un **cache** ; ici il n'y en a pas à
protéger. Le contraire a été vérifié dans le code avant d'être écrit ici, pas
supposé.

## Ce qui n'est PAS fait, et pourquoi

- **`1hour` / `4hour` ne portent toujours aucun bloc**, et les deux textes
  servis le disent maintenant **nommément**. Leur seau n'est pas une séance et
  cette règle n'y a pas été mesurée. On ne promet pas ce qu'on ne sert pas.
- **`adjustment_rule` n'est pas ajouté à `1day`.** Le bloc décrit la
  reconstruction du rendement total, qui est une propriété du chemin
  **yfinance** ; `1day` peut être servi par FMP ou TwelveData, où elle ne
  s'applique pas. Le servir inconditionnellement reproduirait exactement le
  défaut que ce lot referme. Point ouvert, nommé, non traité.
- **`_MARKET_CLOSE_LOCAL` n'est pas élargie.** Ce lot n'en avait pas besoin, et
  c'est son principal intérêt : il montre qu'une règle de séance peut se passer
  de cette table. Le seuil de New York reste à **16:00 pile**, sans marge, face
  à un dernier print régulier mesuré à **16:00:03** — nommé, non élargi.
- **La barre, une fois la cloche passée, est-elle figée chez la source ?**
  Mesuré le 2026-10-14 de 17:04:31 à 17:28:46 à New York — 25 lectures hors
  cache sur six titres, soit 24 comparaisons champ par champ : **zéro
  mouvement**, témoin de Tokyo compris. La fenêtre
  réellement ouverte entre 16:00:00 et le figeage reste donc **bornée par le
  bas à 3 s et non mesurée par le haut** — la sonde `fige` est faite pour être
  tirée un jour de bourse entre 15:50 et 16:40, ce qui n'a pas été fait ici.

## Les consommateurs, parce qu'un défaut sans consommateur n'est pas un défaut

Le front appelle cette route sur le timeframe par défaut (`useTickerOHLCV`
n'envoie aucun `timeframe`) en **quatre** endroits :
`overview/PriceChart.jsx`, `prices/PricesChart.jsx`,
`prices/PerformanceTable.jsx` et `prices/TechnicalStats.jsx`. Le plus exposé est
`calculatePeriodPerformance` (`src/utils/technicalIndicators.js:117`), qui prend
`data[data.length - 1].close` comme **prix de fin** de chaque période affichée,
et `calculateATR(ohlcv, 14)`, qui fait entrer une amplitude incomplète dans sa
moyenne.

Ampleur, mesurée sur les vraies barres du 14/10 : l'amplitude intra-séance de la
bougie du jour vaut de **1,80 %** (KEX) à **5,83 %** (ARDX) de sa clôture, et
**66,40 points** sur MPWR. C'est une borne **inférieure** de l'erreur possible —
en séance, `Close` vaut le dernier print, quelque part dans cet intervalle.

**Le front n'est pas modifié par ce lot** : le bloc est additif et il a
maintenant de quoi afficher un avertissement. C'est un lot à part.

## L'asymétrie entre les deux doctrines, enfin chiffrée

Le même instant, le même titre, deux routes :

| | `/watchlist` | `/ticker/valuation-bands` |
|---|---|---|
| borne | `exclude_sessions_dated_on_or_after_today_utc` | `exclude_closes_dated_after_the_last_closed_new_york_session` |
| date servie | 2026-10-13 | 2026-10-14 |
| MPWR | 1 319,55 | 1 243,11 |

**5,79 % d'écart**, chacune nommant sa base et sa date, donc aucune ne mentant.
Et sur 6525.T, la règle calendaire UTC coûte une séance entière : clôture réelle
du 14/10 à **8 918**, `/watchlist` sert **9 128** (du 13/10), soit **2,30 %**,
pour une place fermée depuis 15 heures. C'est le prix, désormais chiffré, de la
règle qui n'a pas besoin de table.

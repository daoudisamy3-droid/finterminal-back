# D54-0 — Pourquoi la courbe de valeur s'arrêtait au 25/11 (mesuré le 2026-11-27)

Constat de départ (file, D54, 19:22 UTC) : `portfolio_history` sert `to`
**2026-11-25**, 191 séances, alors qu'`AIXA.DE` (ligne détenue) a coté le 26
(26,02) et le 27 (26,89), et que `ticker_ohlcv` sert ces deux clôtures au même
instant.

## 1. Ce que la courbe lit, et quand elle le relit

- Chaque ligne est lue par `get_history(symbol, "1y", "1d", auto_adjust=False)`
  (`portfolio_service._load_close_series`), puis `parse_closes` écarte les
  `NaN`. `build_history` ne filtre aucune date : son calendrier est l'UNION des
  dates des séries, bornée à `until` (date UTC du jour). Lu dans le code, rien
  d'autre ne retire de séance entre la série et la courbe.
- La série vit dans Redis sous `history_1y_1d_raw_session_<S>`, où `S` est
  `last_closed_session_date()` à l'horloge de **New York** (seuil 16:00), TTL
  86 400 s (`docs/bougie-partielle-cache.md`). La clé tourne donc à **21:00 UTC**
  en hiver, et **la première lecture après la rotation fige ce que Yahoo sert à
  cet instant jusqu'à la rotation suivante.**
- Le 26/11 est férié à New York (Thanksgiving) : aucune ligne américaine ne
  porte cette date. Seules les lignes européennes peuvent faire exister le
  point du 26 dans le calendrier UNION.

## 2. Reproduction : la courbe se rattrape à la rotation, sans rien changer

| lecture MCP `portfolio_history` | `to` | `sessions` | dernier point |
|---|---|---|---|
| 2026-11-27 19:36 UTC (clé `session_2026-11-26`) | 2026-11-25 | 191 | 305,88 € |
| 2026-11-27 21:01 UTC (clé `session_2026-11-27`, première lecture après rotation) | **2026-11-27** | **193** | 313,68 € |

À 21:01 UTC le point du **26/11** existe (306,72 €, `stale_lines` = les quatre
lignes américaines, reportées du 25 — le férié est dit, pas subi) et celui du
**27/11** aussi, complet. Aucune ligne du dépôt n'a changé entre les deux
lectures : seule la clé a tourné. **Le défaut est donc l'instantané figé sous
la clé du 26, pas un filtre de la courbe.**

## 3. Ce que Yahoo servait pendant ce temps (sonde du poste)

`scripts/measure_courbe_derniere_seance.py` (même appel que la courbe), toutes
les 5 min de 19:39 à 20:59 UTC, sur AIXA.DE, ISDW.L, EOG, TMDX :
**68 lectures, 0 `NaN`, 0 erreur** (`courbe-derniere-seance.jsonl`). AIXA.DE
rend 25,51 / 26,02 / 26,89 pour le 25, le 26 et le 27 à chaque lecture.

## 4. Ce qui est établi, et ce qui ne l'est pas

**Établi.** Une série lue juste après la rotation de 21:00 UTC est servie telle
quelle pendant 24 h. Si elle ne porte pas encore la séance européenne du jour,
la ligne européenne est reportée (jour ordinaire : `stale_lines` sur le dernier
point) ou le point DISPARAÎT (jour férié à New York : aucune autre ligne ne
porte la date) — et le point du lendemain manque aussi jusqu'à la rotation
suivante, puisque l'instantané lui est antérieur.

**Non reproduit.** Ce que l'instantané du 26/11 portait exactement — clôture du
26 en `NaN` (cas déjà mesuré le 2026-08-21 sur AIXA.DE et ISDW.L, à 21:29 UTC,
donc APRÈS la rotation d'été de 20:00 UTC, `phase0_portefeuille.md`) ou ligne
absente. Ce soir, de 19:39 à 20:59 UTC, Yahoo a servi la séance européenne du
jour sans défaut. Redis n'est pas lisible du pilote ; la cause du CONTENU reste
une hypothèse, celle du `NaN` étant la seule déjà mesurée.

## 5. Ce que la correction doit respecter (D54-1)

1. Critère de la file : quand `ticker_ohlcv` sert une clôture d'une séance
   terminée pour une ligne détenue, la courbe ne reste pas sans elle 24 h.
2. **Ne pas baisser le TTL à l'aveugle** : un TTL court laisserait l'entrée
   expirer en séance et y figerait une bougie partielle
   (`docs/bougie-partielle-cache.md` §6). Un TTL court réservé à une série dont
   la dernière ligne est `NaN` n'est sûr que si Yahoo, PENDANT la séance
   XETRA, sert la ligne du jour en `NaN` et non en valeur partielle — **ce n'est
   pas mesuré**. La sonde ci-dessus, lancée un jour ouvré entre 09:00 et 17:30
   (Paris), le tranche :
   `python -m scripts.measure_courbe_derniere_seance --fin 16:30 --pas 600 --sortie docs/phase0/courbe-derniere-seance.jsonl`.
3. Une ligne absente (et non `NaN`) ne serait pas attrapée par ce test-là : si
   la sonde de séance montre des lignes absentes, la règle doit porter sur la
   date de la dernière ligne, pas sur sa valeur.
4. `transactions` n'est pas touchée ; aucune valeur n'est fabriquée.

## 6. La sonde de séance (D54-1, 2026-12-01) : valeur partielle, jamais `NaN`

Même sonde, depuis le poste, pendant XETRA, toutes les 5 min de 11:55 à
12:55 UTC (`courbe-derniere-seance.jsonl`, lignes du 2026-12-01) :
**52 lectures, 0 `NaN`, 0 erreur.**

| symbole | dernière ligne servie | clôture servie (min – max) |
|---|---|---|
| AIXA.DE | 2026-12-01 (séance en cours) | 28,61 – 28,80, bouge d'une lecture à l'autre |
| ISDW.L | 2026-12-01 (séance en cours) | 64,21 – 64,30, bouge |
| EOG | 2026-11-30 (close) | 151,52, fixe |
| TMDX | 2026-11-30 (close) | 95,97, fixe |

**Tranché.** Yahoo sert la séance européenne en cours en VALEUR PARTIELLE.
Le remède « TTL court si la dernière ligne est `NaN` » seul est donc faux :
relue en séance sous la même clé, la série porterait une bougie partielle
(sans `NaN`) et la garderait 24 h, jusqu'après la clôture.

**Règle retenue** (`yfinance_service.last_row_is_closed`) : une série
quotidienne ne vit 24 h (`ohlcv_daily`) que si sa dernière ligne est datée au
plus tard de la séance de la clé ET porte une clôture. Sinon — `NaN` (cas du
26/11) ou séance encore ouverte (cas de ce jour) — elle vit 600 s
(`ohlcv_daily_open`). Appliquée aux séries servies à 11:58 UTC : AIXA.DE et
ISDW.L « ouvertes », EOG, TMDX, RIO et NVO « closes ».

**Prix.** Une série écrite à la rotation (cas ordinaire, séance close) ne
coûte aucun fetch de plus. Une série relue en séance coûte un fetch par
tranche de dix minutes de consultation, à la demande seulement ; une ligne de
Tokyo, close à 06:00 UTC mais datée après la clé jusqu'à 21:00 UTC, aussi.

**Ce que la règle n'attrape pas.** Une ligne européenne ABSENTE à la rotation
(ni `NaN` ni valeur) : la dernière ligne serait celle de la veille, close, et
garderait 24 h. Jamais observée (0 sur 120 lectures, D54-0 et D54-1) ; §5.3
reste l'hypothèse à mesurer si le défaut revient.

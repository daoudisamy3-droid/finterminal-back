# Mesure — la bougie partielle du jour dans la watchlist

`CLAUDE.md` n'est pas versionné : ce fichier porte les **mesures** qui
justifient `docs/watchlist-cloture.md`. Sonde :
`scripts/measure_watchlist_partial_candle.py`.

Date des mesures : **2026-10-11**, un **samedi** — toutes les places fermées,
aucune bougie partielle en circulation. **Tout se mesure donc par INJECTION**,
et c'est ce qui rend la mesure rejouable sans réseau.

---

## 0. Comment rejouer

```bash
# une fois, avec réseau : fige les séries réelles
python -m scripts.measure_watchlist_partial_candle collecte \
    --out trace.txt --series series.json

# les cinq autres, SANS réseau, depuis le même fichier
python -m scripts.measure_watchlist_partial_candle all \
    --out trace.txt --series series.json
```

La sous-mesure est le **premier argument positionnel**, comme dans
`measure_cvm_bresil.py` et `measure_devise_dcf.py` — les deux plus gros
`measure_*` du dépôt. `collecte` est la seule à toucher le réseau et n'entre
pas dans `all`.

### Le protocole d'injection, et ce qu'il n'invente pas

1. **`SERVI`** = `build_metrics(parse_closes(série réelle))` **sans borne**,
   vérifié identique au payload que la production servait ;
2. **`BORNÉ`** = la même série privée de sa dernière séance — ce qu'un lecteur
   qui borne aurait servi pendant cette séance ;
3. **`INJECTÉ`** = `BORNÉ` + **une** barre datée de cette séance, dont le
   `Close` est le prix intraséance **réellement coté** à cette heure-là
   (bougies `1h` de la source).

Sept bougies horaires par ligne, six lignes : **42 instants réels**. Aucun prix
n'est fabriqué.

---

## 1. Le périmètre réellement servi

Les six lignes suivies, lues en production le 2026-10-11,
`window_end: 2026-10-09` partout :

| symbole | place | fuseau | séances |
|---|---|---|---|
| `6525.T` | XJPX (Tokyo) | `Asia/Tokyo` | 243 |
| `RS` | XNYS | `America/New_York` | 251 |
| `MPWR` | XNAS | `America/New_York` | 251 |
| `KEX` | XNYS | `America/New_York` | 251 |
| `ARDX` | XNAS | `America/New_York` | 251 |
| `TTAN` | XNAS | `America/New_York` | 251 |

**Cinq places US sur six, et ZÉRO ligne européenne.** Conséquence directe : la
« protection accidentelle » par rejet des `NaN` — yfinance rend un `NaN` sur la
séance du jour des places européennes, mesuré sur AIXA.DE et ISDW.L — ne
protège **strictement aucune ligne servie**. Et la sixième, japonaise, est
celle dont l'injection produit le plus gros écart.

---

## 2. Les textes SERVIS, et lesquels mentaient

Balayage du **vrai** `app.openapi()` et du **vrai**
`build_server().list_tools()` (sous-mesure `textes`) :

```
OpenAPI        : 97 opérations balayées
list_tools()   : 80 outils balayés (build_server)
assemblée PARTIELLE (data+ticker seuls) : 70 outils, soit 10 MANQUANTS
```

**Le piège d'outillage, et il a été payé** : une sonde qui n'enregistre que
`mcp_tools_data.register` et `mcp_tools_ticker.register` balaie **70** outils en
croyant en balayer 80. Il en manque **dix** —
`mcp_tools_data.register_discovery` (9 outils) et `health`, déclaré dans
`app/mcp_server.py`. Comptes par module mesurés : **ticker 38, data 32,
discovery 9** (donc data+discovery = 41), **health 1**, total **80**. Seul
`build_server()` assemble ce que l'agent reçoit — et c'est ce que la fixture
`tools` de `tests/test_mcp_watchlist_tools.py` utilise déjà.

### La phrase mesurée fausse

> « Elle sort d'une série cachée 24 h, **donc elle ne bouge pas en séance**. »
> — description de l'outil MCP `watchlist`

Sous injection, `last_close` prend **7 valeurs distinctes** sur la séance du
2026-10-09, pour **chacune** des 6 lignes. Le cache ne fige pas la valeur *à
une clôture* : il la fige *à l'instant du miss*.

Après correctif, la sous-mesure `textes` trouve la phrase à **0 endroit** et
`session_boundary` à **4** (outil MCP, les deux `note`, le docstring du
module).

---

## 3. La contagion : 12 des 16 champs servis

Partage mesuré, identique sur les 6 lignes :

| champ | bouge ? | amplitude mesurée |
|---|---|---|
| `last_close` | **OUI 6/6** | écart maximal à la VRAIE clôture : **6525.T −347 JPY (−3,44 %)** ; MPWR −1,82 %, ARDX −1,37 %, KEX +1,22 %, TTAN +1,10 %, RS +0,65 % |
| `last_close_date` | OUI 6/6 | +1 jour |
| `previous_close` | **OUI 6/6** | **MPWR 1 425,98 → 1 369,80, soit −3,94 %**, sous le nom « clôture précédente » |
| `previous_close_date` | OUI 6/6 | +1 jour |
| `change_1d_pct` | **OUI 6/6** | écart maximal au borné **+5,070 pt** (MPWR) ; amplitude intraséance **3,434 pt** (6525.T) |
| `change_1mo_pct` | **OUI 6/6** | **TTAN +39,087 pt** (−10,60 % → +28,48 %) |
| `change_1mo_base_date` | OUI 6/6 | **+1 jour** — c'est ce décalage de base qui produit les 39 pt |
| `change_1y_pct` | OUI 6/6 | **+5,872 pt** (6525.T) |
| `change_1y_base_date` | **NON 6/6** | `closes[0]` : la tête de liste ne bouge pas |
| `high_52w` | **NON 6/6** | aucun prix intraséance du 09 n'a dépassé le plus-haut |
| `low_52w` | **OUI 1/6** | **ARDX 3,26 → 3,235, soit −0,767 %** à 10:30 : un plus-bas de 52 semaines **FABRIQUÉ** |
| `position_in_52w_pct` | **OUI 6/6** | **ARDX sert exactement `0.0` à 3 instants sur 7** |
| `coverage.sessions` | OUI 6/6 | +1 |
| `coverage.window_end` | OUI 6/6 | +1 jour |
| `coverage.span_days` | OUI 6/6 | +1 |
| `coverage.covers_one_year` | NON 6/6 | déjà `true`, marge de 14 à 15 j sur `MIN_SPAN_DAYS_FOR_ONE_YEAR = 350` |

**Les quatre champs qui ne bougent pas ne sont pas immunisés, ils sont
CONDITIONNELS.** `high_52w` et `low_52w` ne bougent que si le prix intraséance
sort de la bande, et c'est arrivé sur ARDX.

### 3.1 Le signe inversé : 11 instants sur 42, soit 26,2 %

| ligne | instants à signe inversé |
|---|---|
| MPWR | **4/7** |
| ARDX | **4/7** |
| TTAN | **2/7** |
| 6525.T | 1/7 |
| RS | 0/7 |
| KEX | 0/7 |
| **total** | **11/42 = 26,2 %** |

Exemple nu : **MPWR à 10:30 ET le 2026-10-09 servait `change_1d_pct = −0,642 %`
quand la séance a clôturé à `+1,204 %`.** Le lecteur voyait rouge sur un titre
qui a fini vert.

### 3.2 Le `0.0` fabriqué d'ARDX

Les trois premières bougies du 09 (09:30, 10:30, 11:30) font sortir
`position_in_52w_pct` à **exactement `0.0`**, c'est-à-dire « le titre clôture
sur son plus bas de 52 semaines » — précisément la mesure que le docstring de
`build_metrics` revendique comme un FAIT, et que
`tests/test_watchlist.py::test_zero_is_a_measurement_on_the_52_week_band`
verrouille sur TTAN. La bougie partielle transformait ce fait en fabrication, et
un `0.0` fabriqué viole la doctrine « `null` n'est JAMAIS `0` ».

C'est l'écart exact avec `markets_enrichment.build_enriched_quote`, que ce
module refuse de réutiliser précisément parce qu'il sert une variation de
**0,0 %** quand il n'a qu'une séance.

### 3.3 Une ligne pouvait naître de la seule bougie du jour

`build_row` calculait `has_series = bool(closes)` après un `parse_closes` non
borné. Une ligne dont la **seule** barre serait celle du jour passait donc de
`unavailable_reason: "no_price_series"` à une ligne servie avec un prix
intraséance et `source: "yfinance"` — une ligne d'apparence complète dont aucun
champ n'était une clôture.

---

## 4. Le prix de la bordure, par fuseau réellement servi

Sous-mesure `fenetre`. Règle mesurée :
`exclude_sessions_dated_on_or_after_today_utc`.

| place | fuseau | clôture locale | servie à partir de | retard |
|---|---|---|---|---|
| XJPX | `Asia/Tokyo` | 15:00 JST | 09:00 JST le lendemain | **18,00 h** |
| XNYS | `America/New_York` | 16:00 EDT | 20:00 EDT le même jour | **4,00 h** |
| XNAS | `America/New_York` | 16:00 EDT | 20:00 EDT le même jour | **4,00 h** |
| XNYS | `America/New_York` | 16:00 EST | 19:00 EST le même jour | **3,00 h** |
| XNAS | `America/New_York` | 16:00 EST | 19:00 EST le même jour | **3,00 h** |

Arrondis servis dans les textes de l'API : **18 h** sur XJPX, **4 h** sur
XNYS/XNAS à l'heure d'été, **3 h** à l'heure d'hiver — d'où la formule « de
3 h à 18 h selon la place » que portent la `note` des deux payloads et la
description de l'outil MCP.

Deux séances de référence, une par régime d'heure : 2026-10-09 (été) et
2026-01-15 (hiver). JST n'a pas d'heure d'été, donc les 18,00 h de Tokyo sont
invariantes — et la clôture de Tokyo apparaît **exactement à l'ouverture de la
séance suivante**.

**Sûreté vérifiée par assertion dans la sonde** : minuit UTC du lendemain est
postérieur à la clôture de la séance du jour sur les trois places, aux deux
régimes d'heure. Et la bascule est bien à minuit UTC —
`session_cutoff(2026-10-09T23:59Z)` rend `2026-10-08`,
`session_cutoff(2026-10-10T00:01Z)` rend `2026-10-09`.

### 4.1 LA MESURE QUI CONTREDIT L'HYPOTHÈSE DE DÉPART

On pouvait croire qu'une place **non tabulée** dans `_MARKET_CLOSE_LOCAL`
prendrait « un jour de retard permanent » avec
`risk.last_closed_session_date`. **C'est faux.** Mesuré sur la séance
2026-10-09 :

| garde | XJPX | XNYS |
|---|---|---|
| `last_closed_session_date`, horloge de la **place** | **9,00 h** | **0,00 h** |
| `last_closed_session_date`, horloge **New York** (défaut portefeuille) | **14,00 h** | **0,00 h** |
| **la bordure calendaire retenue** | **18,00 h** | **4,00 h** |

Le repli d'une place non tabulée est `now_local.date() − 1 jour`, donc la
séance du 09 est servie dès **minuit JST**, soit 9 h de retard — **moins** que
les 18 h de la bordure retenue.

**La garde de `risk` n'est donc pas refusée pour son retard.** Elle est refusée
pour trois autres raisons mesurées :

1. **le fuseau n'existe pas dans le chemin de la watchlist.** `universe` porte
   `mic` et `exchange`, **jamais `exchangeTimezoneName`** (vérifié colonne par
   colonne dans `app/db/models.py`) ; ce champ ne vit que dans `get_info`,
   c'est-à-dire **un second appel réseau par titre**, contre une Phase 0 qui
   chiffre tout le module à **0,44 s pour 25 titres** ;
2. **New York a ZÉRO seconde de marge** : retard mesuré **0,00 h**, la séance
   est servie à 16:00 pile, quand le commentaire de `risk.py` mesure lui-même un
   dernier print régulier à **16:00:03**, soit **3 s après** le seuil. Berlin a
   **1 800 s** de marge (18:00 pour une clôture à 17:30) ;
3. **l'asymétrie invalide / non tabulé**, mesurée au 2026-10-09 20:30 UTC :

```
last_closed_session_date(2026-10-09T20:30:00+00:00, 'Europe/Paris')    = 2026-10-08
last_closed_session_date(2026-10-09T20:30:00+00:00, 'Pas/Un/Fuseau')   = 2026-10-09
```

Un fuseau **invalide** retombe sur New York **avec son seuil de 16:00** ; un
fuseau **valide mais non tabulé** retombe sur « hier ». **Le nom cassé est
traité moins prudemment que le nom correct inconnu.**

---

## 5. `watchlist_chart` — la contagion au calendrier UNION

Sous-mesure `chart`. Bougie injectée : **RS à 400,965** (bougie de 09:30 ET du
2026-10-09), sur **une seule** série.

| cas | `from` | `to` | `sessions` |
|---|---|---|---|
| A / SERVI (sans borne) | 2025-10-09 | 2026-10-09 | 261 |
| B / BORNÉ (veille) | 2025-10-09 | 2026-10-08 | 260 |
| C / INJECTÉ (sans borne) | 2025-10-09 | 2026-10-09 | 261 |
| D / BORDURE (ce correctif) | 2025-10-09 | **2026-10-08** | **260** |

Dernier point et reports, série par série :

| série | A/SERVI | B/BORNÉ | C/INJECTÉ | D/BORDURE | reports (A B C D) |
|---|---|---|---|---|---|
| `6525.T` | 222,737 | 216,645 | 216,645 | 216,645 | 18 18 **19** 18 |
| `RS` | 147,916 | 145,880 | **147,370** | 145,880 | 9 9 9 9 |
| `MPWR` | 153,276 | 151,453 | 151,453 | 151,453 | 9 9 **10** 9 |
| `KEX` | 170,419 | 172,745 | 172,745 | 172,745 | 9 9 **10** 9 |
| `ARDX` | 66,397 | 66,194 | 66,194 | 66,194 | 9 9 **10** 9 |
| `TTAN` | 73,621 | 73,966 | 73,966 | 73,966 | 9 9 **10** 9 |
| `^GSPC` | 119,214 | 118,510 | 118,510 | 118,510 | 9 9 **10** 9 |

Le point de RS est rebasé de **145,880 à 147,370, soit +1,02 %**, et **6 séries
sur 7** reçoivent un point à la date ajoutée **par REPORT**.

Nuance qui porte la décision :

```
C/INJECTÉ  : 2026-10-09 dans le calendrier = True  ; reports NOMMÉS = 6
D/BORDURE  : 2026-10-09 dans le calendrier = False ; reports NOMMÉS = 0
```

**Les 6 reports étaient NOMMÉS** (date listée dans `carried_forward_dates`) ;
le seul point **non nommé** du graphe était celui de RS, la série qui portait
la bougie. Le payload disait la vérité sur 6 points fabriqués sur 7 et se
taisait sur le 7e. La bordure referme les 7.

**Piège de vocabulaire** : chaque série porte une clé `partial`, mais elle
qualifie le **DÉBUT** de la série, pas sa fin. Vérifié : aucune clé
`partial_candles`, `partial_candle`, `incomplete` ni `in_progress` n'existe
dans le payload du graphe.

---

## 6. Les TROIS `parse_closes` sur 26 cas identiques

Sous-mesure `parse`, borne neutralisée pour isoler les autres différences.

### Avant alignement : 6 divergences sur 26

| cas | `risk` | `watchlist` | `portfolio_history` |
|---|---|---|---|
| clé `index` | **rejeté** | accepté | accepté |
| `Close = +inf` | **rejeté** | **ACCEPTÉ** | **ACCEPTÉ** |
| `Close = −inf` | **rejeté** | **ACCEPTÉ** | **ACCEPTÉ** |
| `Close = 0.0` | **rejeté** | **ACCEPTÉ** | **ACCEPTÉ** |
| `Close = −12,5` | **rejeté** | **ACCEPTÉ** | **ACCEPTÉ** |
| `rows = None` | **LÈVE `TypeError`** | `{}` | `{}` |

Cause : `risk.py:461-462` teste `not math.isfinite(close) or close <= 0` quand
`watchlist` testait `value != value`, **c'est-à-dire le `NaN` et rien d'autre**.
Et son docstring annonçait « même rejet des `NaN` » : vrai à la lettre, et c'est
exactement pour ça que l'écart ne se voyait pas à la lecture.

### Après alignement : TOUJOURS 6 divergences, et l'intrus a changé de camp

```
20/26 cas identiques ; 6 DIVERGENTS
  DIFF | clé 'index'  intrus: risk
  DIFF | +inf         intrus: portfolio_history
  DIFF | -inf         intrus: portfolio_history
  DIFF | ZÉRO         intrus: portfolio_history
  DIFF | NÉGATIF      intrus: portfolio_history
  DIFF | rows = None  intrus: risk
```

**Le compte ne baisse pas**, et c'est la mesure honnête : les quatre cas de
valeur restent divergents parce que le **troisième** homonyme,
`portfolio_history.parse_closes`, **n'a pas été touché** — lot à part, nommé et
non corrigé. Ce qui change, c'est que `watchlist` a quitté le mauvais camp.

Les deux divergences **propres** à `watchlist` sont délibérées : la clé `index`
(que `reset_index()` produit sans nom, lue ici et pas par `risk`) et
`rows = None` (toléré ici, `risk` lève).

Les trois **TYPES** de retour, qui sont la raison de fond du non-fusionnement :

```
risk_parse(rows, 2026-10-08)   : {date(2026,10,8): 100.0}                      -> dict borné
parse_closes(rows, 2026-10-08) : [(date(2026,10,8), 100.0)]                    -> liste TRIÉE
ph_parse(rows)                 : {date(2026,10,8): 100.0, date(2026,10,9): 101.0} -> dict par date
```

Coût de la divergence au moment de la décision : **nul en observé** — aucune
des 6 lignes servies n'a de zéro, de négatif ni d'infini. **Non borné** le jour
où la source en sert un, et le dépôt a déjà mesuré yfinance servant un `NaN`
puis un close sur la **même séance**.

---

## 7. La mesure qui COÛTE à la bordure — TTAN, `change_1mo_pct`

C'est la seule mesure du chantier qui joue **contre** la bordure, et elle doit
être servie telle quelle.

| chiffre | valeur | base servie |
|---|---|---|
| `change_1mo_pct` **borné** | **−10,60 %** | `change_1mo_base_date: 2026-09-08` |
| `change_1mo_pct` **injecté**, sur la séance | **+27,02 à +28,48 %** | `2026-09-09` |
| `change_1mo_pct` **vrai** du 2026-10-09 | **+27,08 %** | `2026-09-09` |

**39,087 points d'écart**, et c'est l'injectée qui est la plus proche du
chiffre final.

### La cause, mesurée sur la série réelle

La base du mois est ancrée sur `last_date`, donc décaler `last_date` décale la
base. Les deux clôtures de base de TTAN :

```
2026-09-08 : 81,58
2026-09-09 : 57,12     ->  -29,983 %
```

TTAN a décroché de **−29,983 % en une séance**, et c'est ce décrochage qui
entre ou sort de la fenêtre de 30 jours selon la borne.

### Ce que ça change à l'arbitrage : rien, et pourquoi

Le chiffre borné n'est pas « moins juste » : il est **exact pour sa propre
base**, et cette base est **SERVIE** dans `change_1mo_base_date`. Les deux
nombres répondent à deux questions datées, chacune lisible à côté de sa date.
Ce que la bordure déplace, c'est la **question**, pas la justesse de la réponse.

Mais la nuance est réelle : **sur ce champ-là, la bordure éloigne le chiffre
servi de la clôture du jour**, et c'est le seul des douze où elle ait ce sens.
La contrepartie est que le chiffre servi cesse de bouger sept fois par séance.

---

## 8. Ce que la bordure NE mesure PAS, et il faut le lire

La bordure referme l'exposition **DANS** la séance — **390 minutes** par séance
pour une place US.

Elle ne referme **pas** la bougie partielle d'HIER conservée par le cache. La
clé mesurée est :

```
Cache.build_key("yfinance", "history_1y_1d_raw", "RS") = 'yfinance:HISTORY_1Y_1D_RAW:RS'
```

**Ni date de séance, ni horloge.** Une série tirée pendant la séance de la
veille porte la barre partielle de la veille et vit `ohlcv_daily`, soit
**86 400 s = 24 h** — et cette barre, datée d'hier, est **en deçà** de la
borne. Soit **1 440 minutes** d'exposition résiduelle.

Et pour comparaison, le TTL que `app/config.py` impose à tout prix servi :
`CACHE_TTL["quote"] = 60` s. Le rapport est de **1 440 pour 1**.

**Les deux correctifs sont nécessaires, et ni l'un ni l'autre ne suffit.** Le
second est un lot distinct.

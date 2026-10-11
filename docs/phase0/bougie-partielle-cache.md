# La bougie partielle et la clé de cache — mesures de Phase 0

**Mesuré le 2026-10-11**, depuis le worktree `fix/history-cache-key-session`
sur `main` = `d83c28f`. yfinance 0.2.x, pandas 3, Python 3.13.

Sonde, rejouable, **mode positionnel** :

    python -m scripts.measure_history_cache_session namespaces --out <f>
    python -m scripts.measure_history_cache_session horloge    --out <f> --series <f>
    python -m scripts.measure_history_cache_session reseau     --out <f>
    python -m scripts.measure_history_cache_session empreinte  --out <f> --series <f>
    python -m scripts.measure_history_cache_session exposition --out <f>
    python -m scripts.measure_history_cache_session all        --out <f> --series <f>

Fichier : `scripts/measure_history_cache_session.py`. Décision :
`docs/bougie-partielle-cache.md`. Tests :
`tests/test_history_cache_session.py`.

`--series` pointe sur un JSON de séries réelles (quotidiennes `1y` +
horaires `5d`, les onze symboles servis). **S'il existe, la sonde n'émet
AUCUN appel réseau** ; s'il est absent, elle le constitue et l'écrit, pour que
toute relecture ultérieure soit hors réseau.

---

## 0. Le défaut, VÉRIFIÉ et non re-mesuré

La clé de cache de la série quotidienne valait, lue dans le code à
`app/services/yfinance_service.py` (`Cache.build_key("yfinance", namespace,
symbol)`, namespace construit juste avant l'appel) :

    yfinance:HISTORY_1Y_1D_RAW:RS

**Ni date de séance, ni horloge.** `CACHE_TTL["ohlcv_daily"] = 86400`
(`app/config.py`). Un défaut de cache à 09:31 ET gèle donc le prix d'**une
minute de séance** et le sert **1 440 minutes** : toute la séance du jour et
la quasi totalité de la suivante. Les **390 minutes** d'exposition d'une
séance US en deviennent **1 440**.

C'est ce mécanisme, et lui seul, qui explique le cas du 10/10 :
`/portfolio/risk` a servi **37,73 €** pour la clôture AIXA.DE du 2026-10-09
que la source donne à **36,41 €** (**−3,50 %**), alors que `risk.parse_closes`
**borne déjà**. La bordure n'y pouvait rien : au 10/10 son `cutoff` valait
10-09, donc elle a **gardé** la bougie du 10-09 — qui était la bougie
partielle capturée pendant la séance XETRA du 10-09 et conservée par le cache.
**Une bordure au parse ne protège pas d'une bougie partielle d'HIER.**

Le périmètre mesuré, LU en production le 11/10/2026 et non choisi :

| source | symboles |
|---|---|
| `GET /portfolio/watchlist` (`count: 6`, `total: 6`) | `6525.T`, `RS`, `MPWR`, `KEX`, `ARDX`, `TTAN` |
| `GET /portfolio/summary` (6 positions ouvertes, cotations résolues) | `RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN` |
| `config_portfolio.PORTFOLIO_BENCHMARK` | `ISDW.L` |

Soit **11 symboles distincts** et **quatre fuseaux** : `America/New_York`
(8 lignes), `Europe/Berlin`, `Europe/London`, `Asia/Tokyo`.

---

## 1. Le périmètre exact des namespaces — LUS, aucun déduit

`get_history` est le **seul** point du dépôt qui écrive un namespace de série
historique. Deux formes :

    ajusté : history_{v2}_{period}_{interval}
    brut   : history_{period}_{interval}_raw

La version de forme (`_ADJUSTED_HISTORY_CACHE_VERSION = "v2"`) ne vit que dans
la branche ajustée, et c'est voulu : le contenu brut n'a jamais changé.

**12 sites d'appel, 8 modules, 14 combinaisons** `(period, interval,
auto_adjust)` distinctes. Les périodes sont **importées** des modules qui les
portent, jamais recopiées :

| site | période | intervalle | `auto_adjust` | parse |
|---|---|---|---|---|
| `routes/ticker.py:384` `/ohlcv` | `max` (requête, LIBRE) | `1d`, `1wk`, `1mo` | oui | aucun |
| `routes/ticker.py:430` `/ohlcv`, repli | `max` (requête, LIBRE) | `1d` | oui | aucun |
| `portfolio_service.py:666` `/history` | `period_covering` ∈ `1mo 3mo 6mo 1y 2y 5y 10y max` | `1d` | non | `portfolio_history.parse_closes` |
| `portfolio_service.py:822` `/benchmark` | celle de `/history` | `1d` | oui | `portfolio_history.parse_closes` |
| `portfolio_service.py:1027` `/performance` | celle de `/history` | `1d` | oui | `portfolio_history.parse_closes` |
| `portfolio_stress.py:875` | `max` | `1d` | non | `risk.parse_closes` |
| `quality.py:112` | `max` | `1d` | non | `quality._closes` |
| `relative_value.py:122` | `max` | `1d` | non | `quality._closes` |
| `risk.py:1223` `/risk`, `/volatility`, cônes | `5y` ou `max` | `1d` | oui | `risk.parse_closes` |
| `risk.py:1563` `/risk-metrics` | `10y` | `1d` | non | `risk.parse_closes` |
| `watchlist.py:502` | `1y` | `1d` | non | `watchlist.parse_closes` |
| `watchlist_chart.py:310` | `1y` | `1d` | non | `watchlist.parse_closes` |

**Les quatre fonctions de parse, et laquelle borne — mesuré par INTROSPECTION
de signature, jamais affirmé :**

| fonction | borne `until` / `cutoff` |
|---|---|
| `risk.parse_closes` | **OUI** |
| `portfolio_history.parse_closes` | NON |
| `watchlist.parse_closes` | NON |
| `quality._closes` | NON |

Donc **3 sites sur 12 bornent au parse** (les trois qui passent par
`risk.parse_closes`), **9 ne bornent pas**.

**Un seul TTL en valeur couvre tous les namespaces historiques** :
`ohlcv_daily = 86400` et `ohlcv_periodic = 86400`. Deux clés, une valeur. Il
n'y a donc aucun cas particulier dans l'arithmétique de la §3.

Clé exacte, avant et après, sur la série de la watchlist :

    AVANT : yfinance:HISTORY_1Y_1D_RAW:RS
    APRÈS : yfinance:HISTORY_1Y_1D_RAW_SESSION_2026-10-10:RS

---

## 2. Quel fuseau la clé peut connaître, et ce que coûte le défaut

`get_history(symbol, period, interval, auto_adjust)` ne reçoit **aucun**
fuseau. Celui de la place vit dans `exchangeTimezoneName`, servi par
`get_info` — donc un **appel réseau**, caché 7 jours sous `profile`. L'exiger
pour bâtir la clé coûterait **un appel avant même de regarder le cache**,
exactement le raccourci que `valuation.current_session` refuse déjà en prose
(`app/services/valuation.py:228-238`).

La clé prend donc le fuseau par défaut, `_DEFAULT_TIMEZONE =
"America/New_York"`, seuil **16:00**.

### La rotation de clé, en heure LOCALE de chaque place

Calculée par **balayage à la minute** de la fonction réelle, jamais recopiée
de la table : si `_MARKET_CLOSE_LOCAL` change, la mesure change. Jour de
référence : jeudi 2026-10-08.

Les bornes de séance sont celles **réellement observées** dans les barres
horaires des 5 séances du 05 au 09/10/2026 (débuts de barre ; la dernière est
tronquée par yfinance à la clôture, donc on ne lui ajoute aucune durée).

| symbole | fuseau | rotation locale | séance observée | la séance tient dans UNE fenêtre de clé | marge avant l'ouverture | marge après la dernière barre | rotation EN séance |
|---|---|---|---|---|---|---|---|
| `6525.T` | Asia/Tokyo | **05:00 JST** | 09:00 → 15:00 (7 barres) | OUI | 4,00 h | 14,00 h | non |
| `AIXA.DE` | Europe/Berlin | **22:00 CEST** | 09:00 → 17:00 (9 barres) | OUI | 11,00 h | 5,00 h | non |
| `ISDW.L` | Europe/London | **21:00 BST** | 08:00 → 16:00 (9 barres) | OUI | 11,00 h | 5,00 h | non |
| `RS`, `MPWR`, `KEX`, `ARDX`, `TTAN`, `RIO`, `EOG`, `TMDX` | America/New_York | **16:00 EDT** | 09:30 → 15:30 (7 barres) | OUI | 17,50 h | 0,50 h | non |

**Places mesurées : 11 sur 11. Séances qui tiennent dans une fenêtre de clé :
11 sur 11. Rotations tombant dans une barre observée : 0 sur 11.**

C'est la mesure qui autorise le défaut New York : le fuseau est faux pour
trois des onze lignes, mais l'instant qu'il choisit n'est mid-séance pour
aucune d'elles, et chaque séance locale tient entièrement dans une fenêtre.

### Les deux asymétries de la table, NOMMÉES et non élargies

- `_MARKET_CLOSE_LOCAL` contient **deux** entrées : `America/New_York → 16:00`
  et `Europe/Berlin → 18:00`. Elle n'est **pas** élargie par ce lot.
- **New York est à 16:00 PILE, 0 seconde de marge.** Le commentaire du dépôt
  (`app/services/risk.py:272-276`) mesure lui-même que « le dernier print
  régulier servi par yfinance vaut **16:00:03** sur EOG » — soit **3 secondes
  APRÈS** le seuil. Berlin a **1 800 secondes** de marge sur une clôture à
  17:30. L'asymétrie est de 3 s contre 1 800 s.
- Un fuseau **valide mais non tabulé** retombe sur `now_local.date() - 1 j` ;
  un fuseau **invalide** retombe sur New York, donc sur le seuil 16:00.
  Mesuré, à 2026-10-08 23:00 ET :

      last_closed_session_date(…, 'Asia/Tokyo')    = 2026-10-08
      last_closed_session_date(…, 'Europe/Paris')  = 2026-10-08
      last_closed_session_date(…, 'Pas/Un/Fuseau') = 2026-10-08   (+ WARNING)

  **Le nom cassé est traité MOINS prudemment que le nom correct inconnu.**
  Constaté, pas corrigé : ce n'est pas le lot de ce chantier.

---

## 3. LE COÛT RÉSEAU — la mesure qui pouvait tuer la PR

Fenêtre simulée : **14/09/2026 → 11/10/2026**, soit **28 jours civils**,
4 semaines pleines lundi → dimanche. Un fetch a lieu quand la clé lue n'a pas
d'entrée vivante ; le TTL est compté depuis l'écriture, comme Redis le fait.
**Aucun aléatoire** : les cinq profils de lecture sont des grilles d'instants
injectées.

| profil | lectures | AVANT | APRÈS | surcoût | /jour/symbole | pic d'entrées | week-end |
|---|---|---|---|---|---|---|---|
| `horaire_24_7` (chaque heure, 7 j/7) | 672 | 28 | 29 | **+1** | +0,036 | 1 → 2 | 8 → 8 |
| `horaire_eveille` (06:00–22:00 ET, 7 j/7) | 476 | 28 | 29 | **+1** | +0,036 | 1 → 2 | 8 → 8 |
| `ouverture_ouvres` (09:31 ET, jours ouvrés) | 20 | 20 | 20 | **0** | 0,000 | 1 → 1 | 0 → 0 |
| `matin_et_soir` (09:31 et 20:00 ET, chaque jour) | 56 | 28 | 29 | **+1** | +0,036 | 1 → 2 | 8 → 8 |
| `apres_cloture` (16:05 ET, chaque jour) | 28 | 28 | 28 | **0** | 0,000 | 1 → 1 | 8 → 8 |

**Surcoût maximal : +1 fetch par symbole sur 28 jours.** Sur trois profils
sur cinq, et zéro sur les deux autres.

### Pourquoi, et c'est la raison qui tient

`last_closed_session_date` est une fonction d'**horloge** : ni calendrier de
bourse, ni jour férié, ni week-end. Elle rend `now.date()` dès que l'horloge
de New York passe 16:00, et `now.date() - 1 j` avant. Elle change donc de
valeur **exactement une fois par jour civil**.

Mesuré par balayage heure par heure sur la fenêtre : **29 valeurs distinctes
pour 28 jours civils** — le +1 est la valeur de la veille du premier jour, et
c'est exactement d'où vient le +1 fetch.

Le TTL de 86 400 s faisait **déjà** tourner l'entrée une fois par 24 h. La
séance tourne à la **même cadence**, mais à un instant **aligné sur la
clôture** au lieu d'un instant dépendant du premier défaut de cache. **Le
nombre de fetchs ne monte pas ; c'est son MOMENT qui change.**

### Le week-end — et l'intuition est FAUSSE

La clé **tourne** le samedi et le dimanche, alors qu'aucune séance ne s'y
clôt. Mesuré sur samedi 2026-10-10 :

    last_closed_session_date(samedi 15:00 ET) = 2026-10-09
    last_closed_session_date(samedi 17:00 ET) = 2026-10-10   <- un SAMEDI

La clé mesurée en §1 le porte d'ailleurs en clair :
`…_SESSION_2026-10-10:RS`, posée un dimanche. Deux rotations pour zéro séance
close. **Surcoût de week-end : nul**, parce que le TTL les faisait déjà :
8 → 8 fetchs sur les quatre week-ends, sur les trois profils qui lisent le
week-end.

### Le périmètre complet

Au profil le plus coûteux (`horaire_24_7`), 11 symboles × 2 namespaces
(une forme ajustée, une brute) :

    AVANT : 616 fetchs sur 28 jours, soit 22,0/jour
    APRÈS : 638 fetchs sur 28 jours, soit 22,8/jour
    SURCOÛT TOTAL : +22 fetchs sur 28 jours, soit +0,8/jour

yfinance n'a pas de budget de débit câblé dans le dépôt (pas de
`YFINANCE_LIMITER`), et +0,8 appel par jour sur l'ensemble du périmètre servi
ne demande pas qu'on en ouvre un. **La mesure ne tue pas la PR.**

---

## 4. L'empreinte en cache, et le TTL

Redis garde l'ancienne entrée jusqu'à expiration de son TTL. Une clé qui
tourne par séance peut donc faire **cohabiter deux entrées** pour un même
symbole et un même namespace.

**Pic d'entrées simultanées : 1 → 2, jamais plus** — parce que la séance ne
prend qu'une valeur nouvelle par jour civil et que le TTL vaut exactement
24 h. C'est le `pic d'entrées` de la table §3, mesuré par la simulation.

Tailles réelles des séries servies (période `1y`, celle de la watchlist,
sérialisation JSON compacte UTF-8) :

| symbole | lignes | octets | Kio |
|---|---|---|---|
| `ISDW.L` | 253 | 59 797 | 58,4 |
| `EOG` | 251 | 55 431 | 54,1 |
| `AIXA.DE` | 254 | 55 245 | 54,0 |
| `KEX` | 251 | 54 933 | 53,6 |
| `RIO` | 251 | 54 927 | 53,6 |
| `ARDX` | 251 | 54 091 | 52,8 |
| `TMDX` | 251 | 54 037 | 52,8 |
| `RS` | 251 | 53 921 | 52,7 |
| `MPWR` | 251 | 53 660 | 52,4 |
| `TTAN` | 251 | 53 588 | 52,3 |
| `6525.T` | 243 | 42 008 | 41,0 |

Somme : **591 638 octets (577,8 Kio)**. Pire ligne : 59 797 octets (58,4 Kio).

    AVANT : 591 638 octets (577,8 Kio)
    APRÈS : 1 183 276 octets (1 155,5 Kio) au PIC

### LE TTL NE DOIT PAS BAISSER, et c'est un raisonnement de MÉCANISME

Le TTL de 86 400 s n'est **pas** redondant avec la clé : il est ce qui fait
**vivre** l'entrée écrite à l'heure calme (après la clôture) jusqu'à la
rotation suivante. Un TTL plus court la laisserait expirer **en séance** ; la
relecture rechargerait alors la série **sous la même clé** et y figerait la
bougie partielle du jour. **Un TTL court réintroduirait le défaut que la clé
referme.** Les deux leviers sont complémentaires, pas interchangeables.

Mesuré, profil `ouverture_ouvres`, cinq TTL candidats : 20 fetchs et un pic de
1 entrée **pour tous** — la grille de lecture étant journalière, le compteur
de fetchs ne distingue pas les TTL. C'est donc le mécanisme ci-dessus, et pas
un compteur, qui tranche. `CACHE_TTL` n'est touché par aucune ligne de ce lot.

---

## 5. L'EXPOSITION — ce que la clé referme réellement

Une lecture reçoit la série telle qu'elle a été **capturée** au moment du
fetch. Trois grandeurs, et seule la troisième est l'invariant du lot :

- **(a)** lectures servant une bougie partielle — inévitable, et honnête tant
  qu'on est encore dans la séance de cette bougie ;
- **(b)** lectures servant une bougie partielle **après la clôture de sa
  propre séance** — un chiffre présenté comme une clôture et qui n'en est pas
  une ;
- **(c)** lectures servant une bougie partielle alors qu'une séance
  **strictement postérieure** a déjà ouvert — la **contamination
  inter-séance**, c'est-à-dire exactement le cas du 10/10.

Horaires de séance, chacun avec sa provenance (table `SEANCES` de la sonde) :

| fuseau | ouverture | clôture | provenance |
|---|---|---|---|
| America/New_York | 09:30 | 16:00 | ouverture observée sur 8 lignes × 5 séances ; clôture = le dernier print régulier **déjà mesuré par le dépôt** (16:00:03 sur EOG) |
| Europe/Berlin | 09:00 | 17:30 | ouverture observée sur AIXA.DE ; clôture mesurée par le dépôt (17:37:31, XETRA 17:30 + enchère) |
| Asia/Tokyo | 09:00 | 15:00 | **observées** sur 6525.T (7 barres × 5 séances) — clôture = borne INFÉRIEURE, sensibilité testée à +60 min |
| Europe/London | 08:00 | 16:00 | **observées** sur ISDW.L (9 barres) — même borne inférieure, même sensibilité |

Jours ouvrés lundi-vendredi ; **jours fériés non modélisés** — un férié non
modélisé ajoute une séance qui n'existe pas, donc il **surestime** l'exposition
et ne peut pas flatter le correctif.

### Le résultat, 65 couples (profil, symbole, sensibilité)

| grandeur | AVANT | APRÈS |
|---|---|---|
| **(b)** partielle servie après sa clôture | **1 760 lectures**, retard max **1 260 min** | **78 lectures**, retard max **780 min** |
| **(c) CONTAMINATION INTER-SÉANCE** | **128 lectures** | **0 lecture** |

**C'est l'invariant : (c) passe à zéro.** Une bougie partielle ne traverse
plus jamais vers une séance postérieure.

### Par symbole, parce que le cumul global cacherait le reste

| symbole | fuseau | (b) | (c) |
|---|---|---|---|
| `6525.T` | Asia/Tokyo | 860 → 65 | 128 → 0 |
| `AIXA.DE` | Europe/Berlin | 240 → 4 | 0 → 0 |
| `ISDW.L` | Europe/London | 500 → 9 | 0 → 0 |
| `ARDX`, `EOG`, `KEX`, `MPWR`, `RIO`, `RS`, `TMDX`, `TTAN` | America/New_York | 20 → 0 chacun | 0 → 0 |

**Tous améliorent en cumulé, sur (b) comme sur (c).**

### Et le cumul ne suffit pas : LES DEUX RÉGRESSIONS

Un cumul par symbole peut compenser une dégradation sur un profil par une
amélioration sur un autre. Détail couple par couple, **2 régressions sur
65 couples**, toutes deux sur `6525.T` :

    matin_et_soir:6525.T:0    (b)  0 -> 19
    matin_et_soir:6525.T:60   (b)  0 -> 19

**Couples en régression sur (c) : 0.**

**C'est le prix du fuseau par défaut, et il est nommé.** Sur une place
asiatique la rotation à 16:00 ET tombe à 05:00 locale : la première lecture
qui suit la rotation peut donc tomber à l'**ouverture** de Tokyo
(09:00 JST = 20:00 ET) et y capturer une bougie d'une minute de séance,
servie jusqu'à la rotation suivante. Avec la clé constante, cette même lecture
de 09:31 ET tombait après la clôture de Tokyo et capturait une bougie close.

Ce que le correctif garantit malgré ça : **(c) = 0 partout**. Ce qu'il ne
garantit pas sur une place non alignée sur New York : que la bougie du jour
soit close quand on la sert le soir. Le seul remède serait le fuseau du
symbole dans la clé, qui coûte un appel réseau avant le cache — non fait,
et dit.

---

## 6. Les clés existantes, et celles qu'il a fallu rouvrir

Deux tests verrouillaient le motif que ce lot généralise. **Les deux passent
sans modification** :

- `tests/test_risk.py::test_cache_key_rotates_on_a_new_session_and_on_a_new_position`
- `tests/test_volatility_cones.py::test_the_cone_key_rotates_on_the_symbol_and_on_the_session`

**Trois tests épinglaient en revanche la clé de la série, caractère par
caractère, et ont dû être rouverts** — ils n'étaient pas dans la liste des
deux, et c'est le grep qui les a trouvés :

| test | ce qu'il épinglait | ce qu'il épingle maintenant |
|---|---|---|
| `test_ohlcv_intervals.py::test_the_cache_namespace_separates_the_intervals` | la chaîne `history_v2_2y_{iv}` | l'intervalle reste discriminant, et la séance est la **même** sur les trois |
| `test_pence_total_return.py::test_the_raw_series_is_never_rebuilt` | la chaîne `history_2y_1d_raw` | le **préfixe** brut, sans version de forme |
| `test_pence_total_return.py::test_the_adjusted_namespace_is_bumped_and_the_raw_one_is_not` | les deux chaînes | les deux formes restent distinctes, version dans la seule ajustée |

Dans les trois cas la clé attendue est désormais **construite par
`history_namespace`** au lieu d'être recopiée : épingler la date reviendrait à
épingler une horloge, ce que `tests/test_portfolio_dca.py:490` enseigne de ne
pas faire.

**Compteurs globaux d'outils MCP — aucun ne bouge.** Grep qui les trouve tous,
et il ne filtre rien :

    grep -rn "len(noms) ==\|len(tools) ==\|len(names) ==\|len(set(names))" tests/

État : `mcp_tools_ticker` **38**, `mcp_tools_data` **41**, global **80**. Ce
lot n'ajoute aucun outil.

---

## 7. Le coût d'import, mesuré

`yfinance_service` importe désormais `last_closed_session_date` depuis
`app.services.risk`. Vérifié :

- **aucun cycle**, dans les deux sens : `import app.services.yfinance_service`
  ne charge pas `app.services.risk` avant ce lot, et
  `import app.services.risk` ne charge pas `app.services.yfinance_service` ;
- **`app.services.risk` était DÉJÀ sur le chemin de boot** avant ce lot
  (`portfolio_service` et `valuation` l'importent tous deux), donc l'import
  n'ajoute aucun module au démarrage ;
- `import app.main` : **2 245 / 2 359 / 2 394 ms** avant, **2 293 / 2 293 /
  2 610 ms** après. Les plages se recouvrent — **aucun écart mesurable**.

---

## 8. Suite de tests

| | collectés | sélectionnés | passés | échoués | ignorés |
|---|---|---|---|---|---|
| référence `main@d83c28f` | 3 600 | 3 583 | — | — | — |
| après ce lot | **3 615** | **3 598** | — | — | — |
| après ce lot, hors `test_governance.py` (52 tests) | — | 3 546 | **3 365** | **0** | 181 |

Les comptes se recoupent sans reste : 3 598 − 52 = 3 546 = 3 365 + 181.
`tests/test_governance.py` n'est pas lancé — son bruit local est connu (ni
Redis, ni clés) et son **nombre est ordre-dépendant** ; ce lot ne le touche
pas et ne l'impute pas.

Familles voisines, lancées **ensemble** :

    tests/test_source_resilience.py tests/test_risk.py
    tests/test_volatility_cones.py tests/test_ticker_volatility.py
    tests/test_ohlcv_intervals.py tests/test_portfolio_stress.py
    tests/test_portfolio_history.py tests/test_relative_valuation.py
    tests/test_quality_scores.py tests/test_pence_total_return.py
    tests/test_history_cache_session.py

**429 passés, 0 échec** sur `main@d83c28f` (sans
`test_pence_total_return.py` ni le fichier neuf). **499 passés, 0 échec**
après le lot, les onze fichiers ensemble.

### La preuve par MUTATION

Mutation appliquée : `return f"{base}_session_{session.isoformat()}"` devient
`return base`, c'est-à-dire la séance **retirée** de la clé.

    4 failed, 11 passed

et le test central nomme la bonne chose :

    AssertionError: la bougie PARTIELLE du 2026-10-09 (37,73) est encore
    servie après la clôture de cette séance : la clé de cache ne porte pas
    la séance
    assert 37.73 == 36.41 ± 3.6e-05

Les quatre qui rougissent :
`test_the_history_namespace_carries_the_session`,
`test_the_history_key_rotates_on_a_new_closed_session`,
`test_a_partial_candle_is_never_served_during_the_NEXT_session`,
`test_the_two_entries_cohabit_rather_than_overwrite_each_other`.
Mutation retirée : **15 passés**.

---

## 9. Trouvé en chemin, NON CORRIGÉ

**`partial_candles(rows, "1d", window_start=…)` LÈVE** :

    ValueError: intervalle sans seau : 1d

Mesuré. La branche `1day` de `app/routes/ticker.py:405` ne porte d'ailleurs
aucun bloc `partial_candles` — seule la branche `1wk`/`1mo` en porte un
(`ticker.py:392-402`), et sur ces deux intervalles la fonction répond
normalement (`bucket` = « semaine ISO, ouverte le lundi » / « mois civil »).
La description MCP promet pourtant que le bloc nomme la bougie partielle.

`/ticker/ohlcv` ne borne pas **à dessein** : il NOMME la bougie au lieu de
l'exclure. **Ce lot ne touche ni `routes/ticker.py` ni `ohlcv_intervals.py`.**
C'est un lot à part.

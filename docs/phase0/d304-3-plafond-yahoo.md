# D304-3 — Phase 0 : où passent les 35 minutes d'un appel Yahoo

Mesuré le **2026-12-31** sur le pilote, **hors réseau** : les « serveurs Yahoo »
sont des sockets de la boucle locale (muet, goutte à goutte, lent). Rejouable :

    .venv/Scripts/python -m scripts.measure_d304_3_plafond_yahoo --out docs/phase0/d304-3-plafond-yahoo.json

Le symptôme (D304, production, 2026-12-28) : `markets/indices résolu par
yfinance en 2080629ms`, soit **34 min 41 s**.

## Ce que la file supposait, et ce qui est faux

La ligne D304-3 disait : « `_safe_call` est le point de passage unique », et
« un appel HTTP sans plafond tient un fil 35 minutes ». **Les deux sont faux.**

1. **`/markets/indices` ne passe pas par `_safe_call`.** L'inventaire par
   l'arbre syntaxique trouve **deux** portes vers un fil dans
   `yfinance_service.py` : `_safe_call` (3 appelants) et
   `get_yahoo_quote_enriched`, qui appelle `asyncio.to_thread` lui-même — c'est
   celle des pages Marchés (indices, change, matières premières) et de
   `/macro-context`. Sur tout `app/` : **48** appels à `to_thread` /
   `run_in_executor`, **0** sous un `wait_for` dans la même expression (les
   plafonds d'`edgar.py` enveloppent une coroutine, pas l'appel de fil).
   Trois autres modules importent `yfinance` (`fx.py`, `yahoo_discovery.py`,
   `yahoo_global_screener.py`).
2. **Aucune requête HTTP ne dure 35 minutes.** `curl_cffi` borne la durée
   **totale** (m2) : serveur muet, rendu en **2,02 s** pour 2 s demandées ;
   serveur qui envoie un octet toutes les 0,3 s, rendu en **2,02 s** aussi
   (`Timeout`). La session a 30 s par défaut, et yfinance passe 30 s (jeton,
   cookie) ou 10 s (historique) à chaque requête.

## La cause mesurée : yfinance met tous les appels en FILE quand Yahoo se tait

m3 rejoue la vraie `_sync_fetch_market_history` (celle des indices), avec la
session du dépôt, chaque requête redirigée vers un serveur local muet et son
délai ramené à **1 s**. yfinance voulait joindre `fc.yahoo.com` : c'est la
lecture du cookie, faite sous `YfData._cookie_lock`, **un verrou global du
processus**, avant toute requête de données.

| | requêtes | fins (s) |
|---|---:|---|
| un appel seul | 2 | 2,09 |
| six appels en même temps | 12 | 7,15 · 8,17 · 9,16 · 10,19 · 11,20 · 12,21 |

Douze requêtes d'une seconde, **douze secondes** : strictement l'une après
l'autre. Tant que le cookie n'est pas obtenu, chaque appel refait la lecture,
sous le verrou, et la suivante attend.

**Remis à l'échelle** : 2 requêtes × 30 s par appel. La page Marchés demande
13 indices + 10 paires + 9 matières premières = **32 symboles**, soit
64 × 30 s = **1 920 s (32 min)** pour le dernier servi. Mesuré en production :
**2 080 s**. L'écart (160 s) tient dans les autres appels Yahoo du même
moment. Ce n'est pas une preuve — les journaux de la minute la donneraient —
mais c'est le seul mécanisme mesuré qui atteint cet ordre de grandeur.

Aggravant, lu dans le code et non mesuré : la session du dépôt prend son jeton
de débit (`acquire_sync`, jusqu'à **60 s**, m5) **à l'intérieur** de la
requête, donc sous ce même verrou.

## Pourquoi un `wait_for` seul ne répare rien (m1)

Quatre fils, quatre fonctions de 3 s, `wait_for` à 0,5 s : la réponse revient
à **0,51 s**, mais **4 fonctions sur 4** tournent encore, et un appel
instantané soumis juste après attend **2,49 s** une place. `wait_for` rend la
RÉPONSE, pas le fil. Sous le verrou de yfinance c'est pire : les appels
abandonnés restent dans la file et paieront chacun leurs 60 s le moment venu.

## Ce qui rend le fil (m4, prototype dans le script, pas dans `app/`)

Un drapeau d'abandon (`threading.Event` porté par une `ContextVar`, que
`to_thread` recopie dans le fil) lu par la session **avant chaque requête** ;
le côté `async` le lève quand son plafond expire. Huit requêtes de 0,5 s,
plafond 1,2 s :

| | réponse rendue | fil libéré |
|---|---:|---:|
| sans drapeau | 1,20 s | **4,07 s** |
| avec drapeau | 1,21 s | **1,54 s** |

Le fil sort à la fin de la requête en cours au lieu de la fin de l'appel. Sous
le verrou de yfinance, c'est ce qui vide la file : un appel abandonné qui
obtient le verrou lève avant d'émettre, en un instant, au lieu de 30 s.

## Le limiteur (m5)

Aux réglages de `YAHOO_LIMITER` (2/s, rafale 8, plafond 60 s), horloge figée :
200 demandeurs, **128 accordés, 72 refusés** ; le 12e attend 2 s, le dernier
accordé 60 s.

## Ce qui reste à faire (D304-3b), et ce que cette mesure fixe

1. Un plafond sur **les deux portes** (`_safe_call` et
   `get_yahoo_quote_enriched`), qui lève le drapeau à l'expiration et rend
   `SourceUnavailableError` avec la raison « la source n'a pas répondu dans
   le délai » — jamais un vide.
2. Le drapeau lu par `_SessionMesuree` **avant** `acquire_sync` et avant la
   requête.
3. La valeur du plafond n'est pas tranchée ici. Données : le limiteur accorde
   déjà jusqu'à 60 s d'attente ; `/macro-context` à froid prend **20,84 s**
   légitimement (D296). Un plafond sous ~25 s couperait cette réponse-là.
4. Test d'acceptation : m3 rejoué avec le correctif, six appels plafonnés à
   ~2 s — le dernier doit sortir vers le plafond, pas vers 12 s.

Hors de ce lot : `fx.py`, `yahoo_discovery.py` et `yahoo_global_screener.py`
partagent le même singleton yfinance, donc le même verrou, avec leurs propres
sessions — sans drapeau, ils peuvent encore tenir la file. `get_historical_stress`
n'est pas atteinte par cette mesure.

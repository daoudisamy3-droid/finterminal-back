# D304-3b — le plafond qui rend vraiment le fil d'un appel Yahoo

Suite de D304-3 (`docs/phase0/d304-3-plafond-yahoo.md`). Mesuré le
**2026-12-31** sur le pilote, **hors réseau**. Rejouable :

    .venv/Scripts/python -m scripts.measure_d304_3_plafond_yahoo --correctif --out docs/phase0/d304-3b-correctif.json

## Ce qui change dans `app/`

1. **Une porte unique vers un fil, plafonnée** : `YFinanceService._in_thread`.
   `_safe_call` ET `get_yahoo_quote_enriched` (la porte des pages Marchés, que
   D304-3 a trouvée hors de `_safe_call`) y passent. Les deux étaient les
   **seuls** `to_thread` du service (inventaire D304-3).
2. **Un drapeau d'abandon par appel** : un `threading.Event` porté par la
   `ContextVar` `_ABANDON`, que la tâche puis `to_thread` recopient dans le fil.
   À l'expiration du plafond, il se lève et la réponse sort en
   `SourceUnavailableError` (« la source n'a pas répondu dans le délai (90 s) »),
   donc en 503 nommé — jamais un vide. La cotation enrichie garde son contrat
   (`None` sur tout échec) : ses deux appelants rendent `None` pour toute
   exception, le lever n'aurait rien changé de servi.
3. **`_SessionMesuree` lit le drapeau avant le jeton de débit et avant la
   requête** (les trois verbes). Le jeton peut coûter 60 s (m5) et se prend sous
   le verrou de yfinance : un appel abandonné qui obtient le verrou en ressort
   sans jeton ni requête.
4. `asyncio.wait` et non `wait_for` : un `TimeoutError` levé **par la source**
   dans le fil reste classé comme avant (test dédié).

## La valeur du plafond : 90 s

Tranchée par les bornes mesurées, pas par une distribution de production (les
journaux Railway ne sont pas lisibles d'ici) :

| borne | valeur | d'où |
|---|---:|---|
| attente maximale d'un jeton accordé | 60 s | m5 de D304-3, `DEFAULT_MAX_WAIT_SECONDS` |
| délai d'une requête yfinance (borne la durée TOTALE) | 30 s | m2 de D304-3 |
| `/macro-context` à froid, légitime | 20,84 s | D296 |

**90 s = 60 + 30** : aucun appel que le limiteur accepte et qu'une source qui
répond termine n'est coupé. Au-delà, ce n'est plus une source lente, c'est une
file derrière le verrou de yfinance. Remis à l'échelle de m3 (Yahoo muet,
30 s par requête, 32 symboles de la page Marchés) : le dernier servi sort vers
**90 s au lieu de 1 920 s**, et chaque fil est rendu au plus une requête plus
tard (≤ 120 s).

## Test d'acceptation (m6) : m3 rejoué À TRAVERS le correctif

Mêmes conditions que m3 : la vraie `_sync_fetch_market_history`, la session du
dépôt, chaque requête vers un serveur local muet, délai 1 s par requête, six
appels en même temps. Plafond ramené à **2 s** (l'échelle de 90 s pour 30 s).
Critère posé par la ligne D304-3b : la dernière réponse sort vers le plafond,
pas vers 12 s.

| | dernière réponse | dernier fil libéré |
|---|---:|---:|
| m3, sans correctif (rejoué ce jour) | 12,21 s | 12,21 s |
| **m6, avec correctif** | **2,01 à 2,02 s** | **2,14 à 2,20 s** |

Six réponses sur six en `SourceUnavailableError` entre 2,01 et 2,02 s, six fils
sur six libérés au plus tard à 2,20 s, aucun encore en cours. Trois passages ;
le JSON commité est le dernier. Le critère passe.

## Ce que ce lot ne répare pas — et une découverte qui l'élargit (D308)

D304-3 laissait hors lot `fx.py`, `yahoo_discovery.py` et
`yahoo_global_screener.py`, « qui partagent le même verrou avec leurs propres
sessions ». **C'est pire, mesuré hors réseau** (`YfData` est un singleton dont
chaque `yf.Ticker(..., session=X)` REMPLACE la session) :

| après | session qu'yfinance utilise |
|---|---|
| un `Ticker` du service | `_SessionMesuree` |
| puis un `Ticker` de `fx.py` | `Session` (ordinaire) |
| un `Ticker` du service créé AVANT celui de `fx.py` | `Session` (ordinaire) |

Donc dès que le change, la découverte ou le screener mondial ont touché
yfinance, **les requêtes du service principal partent par une session sans
budget de débit (D252) ni drapeau (ce lot)**. Le plafond rend toujours la
RÉPONSE à 90 s ; le fil, lui, n'est rendu que si la session en place est une
`_SessionMesuree`. Inscrit en **D308** : faire passer les trois modules par
une `_SessionMesuree` sur `YAHOO_LIMITER`.

`get_historical_stress` reste non mesurée (D304).

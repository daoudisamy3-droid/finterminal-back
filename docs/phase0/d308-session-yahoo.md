# D308 — une seule session mesurée pour yfinance, quel que soit le module

Mesuré le 2026-12-31, hors réseau, par
`.venv/Scripts/python -m scripts.measure_d304_3_plafond_yahoo --d308 --out docs/phase0/d308-session-yahoo.json`.

## Le défaut (trouvé par D304-3b, m7)

`yfinance.data.YfData` est un singleton (`SingletonMeta`), et toute porte de
yfinance qui reçoit `session=X` (`Ticker`, `Sector`, `Industry`, `Search`,
`Lookup`, `screen`) appelle `YfData(session=X)`, qui REMPLACE la session du
processus. `fx.py`, `yahoo_discovery.py` et `yahoo_global_screener.py`
passaient une `curl_requests.Session` ordinaire : dès que l'un d'eux parlait,
toutes les requêtes yfinance suivantes — y compris celles d'un `Ticker` du
service créé AVANT — partaient hors du budget Yahoo de D252 (2/s, rafale 8) et
sans le drapeau d'abandon de D304-3b.

## Le correctif

`yfinance_service.session_yahoo(empreinte)` rend une `_SessionMesuree` sur
`YAHOO_LIMITER`. Les trois modules la prennent, chacun avec son empreinte
navigateur d'avant (`chrome124` pour le change, `chrome` pour la découverte et
le screener). La session du singleton change toujours de main, mais chacune
compte sur le même budget et lit le même drapeau (porté par une `ContextVar`,
donc par l'appel et non par la session).

## Mesure

| | session vue par yfinance après | budget commun | empreinte | `Ticker` du service créé avant voit |
|---|---|---|---|---|
| m7, sonde d'avant (témoin, `Session` ordinaire) | `Session` | — | — | `Session` |
| m8, vrai `fx.py` (`yf.Ticker`) | `_SessionMesuree` | oui | `chrome124` | `_SessionMesuree` |
| m8, vrai `yahoo_discovery.py` (`yf.Sector`) | `_SessionMesuree` | oui | `chrome` | `_SessionMesuree` |
| m8, vrai `yahoo_global_screener.py` (`YfData(session=…)`, la porte de `yf.screen`) | `_SessionMesuree` | oui | `chrome` | `_SessionMesuree` |

Critère fixé par la ligne D308 (« la session vue doit rester `_SessionMesuree`
quel que soit l'ordre ») : **passe sur les trois modules**. Le témoin m7 voit
toujours `Session` : il fabrique lui-même la session ordinaire, il prouve que la
mesure sait voir le défaut.

## Ce que ça ne fait pas

- Le budget est désormais aussi consommé par le change, la découverte et le
  screener mondial : à forte charge, leurs appels attendent leur jeton comme
  ceux du service (jusqu'au `max_wait` du limiteur). C'est le but de D252, mais
  c'est un coût nouveau pour ces trois modules.
- `yahoo_splits.py` parle à Yahoo par sa propre `Session` SANS passer par
  yfinance : il ne remplace pas le singleton, mais il reste hors du budget. Non
  traité ici.
- La session du singleton change toujours de main (cookies et jeton `crumb`
  compris) : comportement de yfinance, antérieur à D308, non mesuré ici.

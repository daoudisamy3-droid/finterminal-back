# Phase 0 — résilience des sources : ce qui a été mesuré, le 2026-09-18

Mesures du chantier `feat/source-resilience`. Décision : `docs/source-resilience.md`.

Trois familles de mesures, dans l'ordre où elles ont été prises :

1. **ce que FMP sert réellement** — sondage de production, à cache froid ;
2. **la forme de `/time_series` chez TwelveData** — pour écrire un normalizer
   sur ce qui est servi et non sur ce que la documentation annonce ;
3. **le coût réel d'un `yf.download` groupé** — la mesure qui a ABANDONNÉ le
   chantier 3.

---

## 0. Méthode, et sa limite

La clé FMP n'existe pas en local (`.env` du dépôt : `DATABASE_URL` et
`SEC_EDGAR_USER_AGENT`, rien d'autre). Les sondages passent donc par l'API de
**production**, en lecture seule, en présentant `X-FinTerminal-Key` — aucun
`POST`, aucune écriture, aucune clé affichée.

**La limite est nommée avant les chiffres, parce qu'elle décide de ce qu'ils
valent.** Vu de l'extérieur, `source: "fmp"` ne distingue pas « FMP vient de
répondre » de « Redis a servi une entrée écrite sous le namespace `fmp:` ». Un
sondage sur AAPL ou EOG — les titres que l'application consulte tous les jours
— ne mesure donc rien de fiable.

**D'où le panel froid : sept mega caps que cette application ne consulte
jamais** — PG, ADBE, JNJ, XOM, CVX, WMT, LLY. Aucune n'est dans le
portefeuille, aucune dans la watchlist, aucune dans un test. Leur cache est
froid par construction, donc la source annoncée est bien celle qui a répondu.

---

## 1. FMP : 2 réponses sur 56 appels, et la source n'est pas en panne

Panel froid, huit familles, 2026-09-18.

| famille | FMP a servi | la source qui a répondu |
|---|---|---|
| `profile` | **0 / 7** | yfinance |
| `quote` | **0 / 7** | yfinance |
| `ratios` | **0 / 7** | yfinance |
| `fundamentals` | **0 / 7** | yfinance |
| `ohlcv` (1day) | **0 / 7** | yfinance |
| `dividends-splits` | **0 / 7** | yfinance |
| `price-target` | **0 / 7** | yfinance |
| `earnings-surprises` | **0 / 7** | yfinance |
| `analyst-estimates` | **2 / 7** | FMP sur **ADBE** et **XOM**, yfinance sur les 5 autres |

**Les deux succès sont ce qui rend la mesure lisible.** Sans eux, 0/56 se
lirait « clé révoquée » ou « quota épuisé », et rien de ce qui suit ne tiendrait.
Avec eux : la clé est valide, le budget n'est pas épuisé, et FMP n'ouvre qu'une
**liste fixe de couples (endpoint, symbole)** — exactement le constat de
`AUDIT_DATA.md` §1.0, quatre jours plus tard et sur un autre panel.

**54 appels du budget de 250/jour consommés pour zéro ligne servie, en un seul
balayage de sept titres.** Et reconsommés à chaque requête : `FMPService._get`
n'écrivait dans le cache qu'après tous ses garde-fous, donc ni un 402, ni un
404, ni un corps vide ne laissaient de trace.

### 1.1 Le panel chaud, et pourquoi il ne prouve rien tout seul

Huit titres que l'application consulte (AAPL, MSFT, EOG, RIO, TMDX, VOXR, NVDA,
KO) :

| famille | `source: fmp` |
|---|---|
| `profile` | 4 / 8 (AAPL, MSFT, RIO, TMDX) |
| `analyst-estimates` | 4 / 8 (AAPL, MSFT, NVDA, KO) |
| `dividends-splits` | 1 / 8 (AAPL) |
| `price-target` | 1 / 8 (AAPL) |
| `earnings-surprises` | 1 / 8 (AAPL) |
| `quote`, `ratios`, `fundamentals` | **0 / 8** |
| `ohlcv` | 1 / 5 (AAPL) |

Chacun de ces `fmp` peut être une entrée Redis écrite il y a des jours
(`profile` vit 7 jours, `dividends` 7 jours, `earnings_dates` 24 h). Le panel
chaud sert donc à **borner par le haut**, pas à décider : même en supposant que
tous ces `fmp` soient des réponses vivantes, `quote`, `ratios` et `fundamentals`
sont à zéro des deux côtés.

### 1.2 Le recoupement indépendant : `health?deep`

`GET /api/v1/health?deep=true` pingue exactement `fmp.get_quote("AAPL")` :

```
fmp        {"ok": false, "latency_ms": 355.5}
yfinance   {"ok": true,  "latency_ms": 5.2}
finnhub    {"ok": true,  "latency_ms": 183.0}
fred       {"ok": true,  "latency_ms": 365.7}
twelvedata {"ok": true,  "latency_ms": 242.9}
ecb        {"ok": true,  "latency_ms": 1690.9}
```

Le seul `ok: false` des six. Et 355 ms : FMP répond vite — il refuse, il ne
tombe pas.

### 1.3 Quand FMP répond à `/ohlcv`, il répond MAL

`GET /ticker/{s}/ohlcv?period=1y`, tailles de réponse mesurées :

| titre | source | octets |
|---|---|---|
| AAPL | **fmp** | **206 092** |
| EOG | yfinance | 48 023 |
| PG | yfinance | 48 070 |
| XOM | yfinance | 48 365 |
| RIO | yfinance | 47 454 |

**4,3× le payload pour la même question.** La voie FMP ignore `period`
(`AUDIT_DATA.md` §4.2, trou resté ouvert) et rend l'historique entier. Ce n'est
pas une source équivalente qu'on préférerait par habitude : c'est une source
plus lourde pour une réponse qui contient la précédente.

### 1.4 `twelvedata.get_news` : le crédit brûlé, servi en production

```
GET /api/v1/ticker/AIXA.DE/news
{"source":"twelvedata","data":[],"symbol":"AIXA.DE","family":"news"}

GET /api/v1/ticker/RIO.L/news
{"source":"twelvedata","data":[],"symbol":"RIO.L","family":"news"}
```

Deux défauts dans une seule ligne. Le crédit du budget de 800/jour est brûlé
sur `/quote` (pas un endpoint news — `/quote`), et **un nom de source est posé
sur une liste vide**, ce que `tests/test_source_never_lies.py` interdit partout
ailleurs.

---

## 2. TwelveData `/time_series` : la forme, mesurée

`https://api.twelvedata.com/time_series?symbol=AAPL&interval=1day&outputsize=3&apikey=demo`,
2026-09-18 :

```json
{"meta": {"symbol": "AAPL", "interval": "1day", "currency": "USD",
          "exchange_timezone": "America/New_York", "exchange": "NASDAQ",
          "mic_code": "XNGS", "type": "Common Stock"},
 "values": [{"datetime": "2026-09-17", "open": "334.76999", "high": "338.34000",
             "low": "330.17999", "close": "337", "volume": "36632800"},
            {"datetime": "2026-09-16", "open": "332.53000", ...},
            {"datetime": "2026-09-15", "open": "330.14001", ...}],
 "status": "ok"}
```

Trois traits qu'aucune documentation ne remplace :

1. **les valeurs sont des chaînes** — et `"close": "337"` montre que les zéros
   de queue ne sont pas garantis ;
2. **l'ordre est DESCENDANT** — `parse_closes` et `close_at_or_before` du dépôt
   supposent tous l'ordre croissant, et `closes[-1]` y désigne la séance la plus
   récente. Une série servie à l'envers ferait de toutes les variations leur
   opposé, **sans qu'aucune garde ne le voie** ;
3. **ni `Dividends` ni `Stock Splits`**, et aucun paramètre d'ajustement sur le
   plan gratuit : c'est une série ajustée des SPLITS, pas des dividendes.

**Ce qui n'a PAS été mesuré, et qui est dit comme tel** : la couverture hors US.
`AIXA` + `exchange=XETR` rend `401` avec la clé `demo` (« The 'demo' API key is
only used for initial familiarity »). TwelveData n'emploie pas les suffixes
Yahoo ; le repli est câblé, sa couverture internationale reste à mesurer avec
une vraie clé.

---

## 3. Le `yf.download` groupé : aucun gain — le chantier abandonné

### 3.1 La première mesure, et pourquoi elle était fausse

Premier essai, même processus, per-ticker d'abord puis groupé, 4 titres, 1 an :

```
per-ticker  0,71 s
groupé      0,17 s     -> 4,2x
```

**Artefact.** Le groupé passait en second, avec le cache de fuseaux de yfinance
et la session TLS déjà chauds.

### 3.2 La mesure propre : processus neufs, ordre alterné

25 titres, `period="1y"`, `interval="1d"`, `auto_adjust=False`, cache vide,
un processus par mesure :

| | essai 1 | essai 2 | essai 3 |
|---|---|---|---|
| per-ticker (code actuel, 8 en vol) | **1,012 s** | **0,988 s** | **1,084 s** |
| `yf.download` groupé | 1,023 s | 1,112 s | 1,133 s |

Et sur 10 titres, même protocole : 0,621 / 0,576 s en per-ticker contre
0,558 / 0,657 s en groupé.

**Aucun gain. Le groupé est même marginalement plus lent.**

### 3.3 La cause, lue dans la source de la lib

`yfinance.multi.download` n'émet **pas** une requête groupée. Il appelle
`_download_one` **par ticker**, dans un pool de
`min(len(tickers), cpu_count() * 2)` threads. Il n'existe pas d'endpoint Yahoo
multi-titres derrière : il y a N allers-retours des deux côtés, et
`load_series` en parallélisait déjà 8 en vol.

### 3.4 Ce que le groupé aurait coûté

Les deux chemins ne rendent pas le même enregistrement. Mesuré sur AAPL, EOG,
AIXA.DE et RIO.L, un an de séances :

```
per-ticker  'Date': '2025-09-18T00:00:00-04:00'   'Adj Close': 237.00450134277344
groupé      'Date': '2025-09-18T00:00:00'         'Adj Close': 237.0045166015625
```

`yf.download` rend un index **sans fuseau** (il aligne des places différentes
sur un index commun) et convertit la trame large en float32. Deux contenus
différents ⇒ deux clés de cache, doctrine Cache. Il aurait donc fallu un second
namespace, **plus** un repli per-ticker pour les symboles qu'un lot laisse
vides. Deux chemins et deux caches pour 0 %.

### 3.5 Le fait qui reste utile, et qui a coûté le plus cher à établir

Les **enregistrements** diffèrent, les **lignes de watchlist servies sont
identiques** — vérifié sur les quatre symboles, y compris deux places
européennes :

```
AAPL     per n=251  batch n=251  LIGNES ÉGALES : True
EOG      per n=251  batch n=251  LIGNES ÉGALES : True
AIXA.DE  per n=252  batch n=252  LIGNES ÉGALES : True
RIO.L    per n=252  batch n=252  LIGNES ÉGALES : True
```

Parce que la watchlist ne lit que `Date` (au jour près) et `Close`, et que
`yf.download` garde **minuit LOCAL**, pas minuit UTC — vérifié sur XETRA
(+02:00) et Londres (+01:00) : aucun décalage d'un jour. `ignore_tz=False`, lui,
convertit en UTC et déplace bel et bien la date (`2026-09-13 22:00 UTC` pour une
séance du 14 à Francfort).

C'est le temps qui a tranché, pas la justesse. Fixtures conservées
(`tests/fixtures/source_resilience/`) et test conservé : le jour où un vrai
endpoint groupé existera, la question de la forme est déjà réglée.

### 3.6 Et le « ~4,5 s à froid pour 10 lignes » ?

Il appartient à **`watchlist_metrics`** (25 titres, `.info` + GARCH,
`AUDIT_DATA.md` §1.2), pas à `/watchlist`. La Phase 0 de `watchlist` mesurait
déjà **0,44 s pour 25 titres**. Il n'y avait pas de temps à récupérer ici — et
côté `watchlist_metrics`, `.info` n'a pas d'API groupée dans yfinance et le
GARCH est du CPU.

---

## 4. Budget TwelveData : le dimensionnement du limiteur

Plan gratuit : 800 crédits/jour, **8 requêtes/minute**. Raisonnement identique à
`FRED_LIMITER` — pire cas GCRA sur 60 s = `rafale + débit × 60` :

| rafale | débit | pire cas / 60 s | verdict |
|---|---|---|---|
| 8 | 8/60 | 16 | dépasse le plafond |
| 4 | **4/60** | **8** | le plafond à la requête près |
| 1 | 8/60 | 9 | dépasse, et sacrifie la rafale |

Retenu : `TWELVEDATA_RATE_LIMIT_PER_SEC = 4/60`, `TWELVEDATA_RATE_BURST = 4`.

**Le limiteur borne la minute, jamais le jour.** Les 800 crédits sont tenus par
autre chose : TwelveData est **dernier** dans chacune de ses chaînes, et son
OHLCV quotidien est caché 24 h. Un snapshot d'indices coûte 13 crédits, un
`/time_series` en coûte 1.

---

## 5. Le TTL du cache négatif : ce que chaque durée achète

| espèce | ce que FMP a dit | TTL | appels/jour par couple |
|---|---|---|---|
| `refused` | 400/402/403/405/410, `Error Message` | **6 h** | 4 |
| `not_found` | 404 | **6 h** | 4 |
| `empty` | 200 avec un corps vide | **1 h** | 24 |
| *panne* | réseau, 429, 5xx, corps non-JSON | **jamais** | — |

Avant : **un appel par requête**, sur chaque famille, pour chaque symbole.
Le balayage du §1 (56 appels) en devient 56 le premier quart d'heure, puis 0.

**6 h et pas 7 jours** pour le refus : sur la fréquence de CHANGEMENT, un plan
ne bouge qu'au changement d'abonnement, donc 7 jours seraient défendables. Sur
le RISQUE, non : un cache négatif trop long transforme une restriction levée —
ou une panne de plan passagère — en source morte dont plus rien ne dit qu'elle
pourrait revenir. 6 h laisse une souscription élargie devenir visible le jour
même, et c'est le TTL des familles « événement daté » du dépôt
(`analyst_actions`, `cftc_cot`, `eia_*`).

**1 h pour le vide, le plus court des trois, délibérément** : un corps vide sur
un symbole valide est une absence de DONNÉE, qui peut se remplir le jour même
(un split annoncé, un dividende déclaré). C'est l'ambiguïté que
`AUDIT_DATA.md` §4.2 nomme — « pas de split » indiscernable d'« appel échoué » —
et qu'on ne résout pas ici ; on refuse juste de la figer six heures.

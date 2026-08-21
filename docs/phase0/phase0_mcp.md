# Phase 0 — Serveur MCP FinTerminal

Étude de faisabilité, **lecture seule, aucun code écrit, aucune installation**.
Mesures du **2026-08-20**, contre la production Railway
(`https://finterminal-back-production.up.railway.app`) et contre le dépôt à
`43c74ce`.

Objectif produit : permettre à Claude, en session d'analyse, d'interroger les
endpoints FinTerminal en direct au lieu que Daoudi copie-colle des chiffres.
Outil personnel, mono-utilisateur, transport pur — le MCP ne calcule ni
n'interprète rien.

---

## 0. Résumé

Sept faits mesurés commandent le périmètre v1 :

| # | Fait | Statut |
|---|---|---|
| 1 | L'inventaire annoncé est faux : **47 opérations, 43 GET, 4 mutations** — pas 44/39/5 | ✅ mesuré (OpenAPI de prod + décorateurs) |
| 2 | L'OpenAPI ne décrit **aucune sortie** : 44 opérations sur 47 rendent `{"type":"object"}` vide, et **une seule** déclare un code d'erreur | ✅ mesuré |
| 3 | **Trois familles ticker changent de forme selon la source qui répond** — `profile`, `ohlcv`, `earnings-surprises`. L'invariant « format FMP quelle que soit la source » n'est pas tenu en prod | ✅ mesuré |
| 4 | **`/ohlcv` rend 1,77 Mo** sur EOG (~500 k tokens estimés), et son paramètre `period` est **ignoré sur le chemin FMP** | ✅ mesuré |
| 5 | **11 familles ticker sur 24 rendent HTTP 200 sur un ticker inexistant**, dont une qui annonce `source: "fmp"` avec des données nulles | ✅ mesuré |
| 6 | **L'API de prod n'a aucune authentification**, CORS `*`, et `GET /portfolio/transactions` sert le portefeuille personnel à quiconque connaît l'URL | ✅ mesuré |
| 7 | Un **second service Railway casserait la conformité SEC** : `SEC_LIMITER` est process-wide, deux processus = deux budgets indépendants | ✅ établi par lecture du code + `CLAUDE.md` |

**Recommandation en une ligne** : 39 outils (un par route), montés **dans le
process web existant** via `httpx.ASGITransport` pour traverser la pile de
handlers d'erreur inchangée, protégés par un **en-tête partagé** et non par
OAuth, avec un **plafond d'octets qui refuse au lieu de tronquer**.

---

## 1. Ce qui n'a PAS pu être mesuré, et pourquoi

Trois mesures manquent. Elles sont nommées ici pour qu'aucune affirmation du
rapport ne s'appuie dessus.

| Non mesuré | Raison | Conséquence |
|---|---|---|
| Coût d'import de `fastmcp` / `mcp` au boot | Contrainte « aucune installation » ; aucun venv du projet sur le poste — `fastapi`, `yfinance`, `pandas`, `arch`, `edgar` sont tous absents localement | §8 raisonne sur la **structure** des imports, pas sur un chrono |
| Empreinte mémoire du process Railway | Pas de CLI Railway sur le poste | §8 ne chiffre pas la RAM |
| Comptage exact de tokens | Pas de tokenizer hors ligne, pas de clé API pour `count_tokens` | §5 mesure les **octets** (exact) et estime les tokens à 3,5 car./token, **étiqueté comme estimation** |

Une sonde a par ailleurs été **refusée** par le harnais : un `POST
/api/v1/portfolio/transactions` avec un corps vide, destiné à prouver par un 422
qu'aucune porte d'authentification ne précède la validation. L'absence
d'authentification est donc établie autrement — par lecture du code (§6), et par
le fait mesuré que le `GET` correspondant répond 200 sans en-tête.

**Réserve sur les temps de réponse** : la matrice de §2 est une passe unique
contre une prod dont l'état de cache est inconnu. Les temps sont donc un mélange
de froid et de chaud. Ils bornent l'ordre de grandeur, ils ne caractérisent pas
la latence d'un endpoint.

---

## 2. Inventaire réel — 47 opérations, pas 44

### 2.1 Le compte

```
curl -s -o openapi.json https://finterminal-back-production.up.railway.app/openapi.json
  -> HTTP 200, 53 305 octets
```

```
python -c "import json; d=json.load(open('openapi.json'))
           print(sum(len(o) for o in d['paths'].values()))"
  -> 47
```

Recoupé contre le code, qui donne le même nombre par une autre porte :

```
grep -rc "@router\.\(get\|post\|put\|delete\|patch\)" app/ --include=*.py   -> 45
grep -n  "@app\.get"                                   app/main.py          ->  2
                                                                             ----
                                                                               47
```

| Méthode | Nombre |
|---|---|
| GET | **43** |
| POST | 2 (`/portfolio/transactions`, `/portfolio/import`) |
| PUT | 1 (`/portfolio/transactions/{tx_id}`) |
| DELETE | 1 (`/portfolio/transactions/{tx_id}`) |

**Le cadrage annonçait 44 routes, 39 GET, 5 mutations. Les trois nombres sont
faux.** Il y a 43 GET et **4** mutations, pas 5. L'écart sur le total vient
probablement des routes non versionnées (`/`, `/health`) et de
`/api/v1/health`, faciles à oublier dans un recensement à la main.

Répartition des 43 GET par routeur :

| Routeur | GET | Préfixe |
|---|---|---|
| ticker | **24** | `/api/v1/ticker` |
| portfolio | 6 | `/api/v1/portfolio` |
| macro | 4 | `/api/v1/macro` |
| markets | 4 | `/api/v1/markets` |
| screener | 2 | `/api/v1/screener` |
| health | 1 | `/api/v1/health` |
| (app) | 2 | `/`, `/health` |

### 2.2 Matrice de mesure — 24 familles ticker × 5 symboles

Protocole : `curl` sur chaque couple, corps écrit **dans un fichier** et code
HTTP lu par `-w` séparément — jamais de troncature entre la mesure et sa lecture
(cf. `CLAUDE.md`, « une vérification ne doit jamais tronquer sa propre entrée »).

```
for ep in profile quote ohlcv ... peers; do
  for t in AAPL EOG RIO AIXA.DE ZZZZ; do
    curl -s --max-time 90 -o "bodies/${ep}__${t}.json" \
         -w "%{http_code}\t%{time_total}\t%{size_download}" \
         "$API/api/v1/ticker/$t/$ep"
  done
done
```

Résultat (120 appels, plus 5 pour `filings/search?q=risk`, qui exige `q`) :

| famille | AAPL | EOG | RIO | AIXA.DE | ZZZZ | source(s) observées |
|---|---|---|---|---|---|---|
| profile | 200 | 200 | 200 | 200 | 404 | fmp / **yfinance** |
| quote | 200 | 200 | 200 | 200 | **200** | yfinance / none |
| ohlcv | 200 | 200 | 200 | 200 | 404 | fmp / **yfinance** |
| fundamentals | 200 | 200 | 200 | 200 | **200** | yfinance |
| fundamentals/long | 200 | 200 | **404** | 404 | 404 | edgar |
| ratios | 200 | 200 | 200 | 200 | 404 | yfinance |
| analyst-estimates | 200 | **503** | **503** | 404 | **503** | fmp |
| recommendations | 200 | 200 | 200 | 200 | **200** | yfinance / none |
| earnings-surprises | 200 | 200 | 200 | 200 | **200** | fmp / **yfinance** |
| insiders | 200 | 200 | 200 | 404 | 404 | edgar |
| holders | 200 | 200 | 200 | 404 | **200** | sec_bulk / yfinance |
| ownership-filings | 200 | 200 | 200 | 404 | 404 | edgar |
| governance | 200 | 200 | 200 | 404 | 404 | edgar |
| short-interest | 200 | 200 | 200 | 404 | **200** | finra |
| volatility | 200 | 200 | 200 | 200 | 404 | yfinance |
| dividends-splits | 200 | 200 | 200 | 200 | **200** | fmp / yfinance |
| analyst-grades | 200 | 200 | 200 | 200 | **200** | fmp |
| price-target | 200 | 200 | 200 | 200 | 404 | fmp / yfinance |
| earnings-calendar | 200 | 200 | 200 | 200 | **200** | finnhub / none |
| news | 200 | 200 | 200 | 200 | **200** | finnhub / twelvedata |
| filings | 200 | 200 | 200 | 404 | 404 | edgar |
| filings/search | 200 | 200 | 200 | 404 | 404 | edgar |
| all | 200 | 200 | 200 | 200 | **200** | (pas de champ `source`) |
| peers | 200 | 200 | 200 | 200 | 404 | financedatabase |

Totaux par symbole :

```
AAPL      24 x 200                          656 105 octets
EOG       23 x 200, 1 x 503              2 141 140 octets
RIO       22 x 200, 1 x 404, 1 x 503     2 088 632 octets
AIXA.DE   15 x 200, 9 x 404              1 479 326 octets
ZZZZ      11 x 200, 12 x 404, 1 x 503        1 946 octets
```

### 2.3 Endpoints hors ticker

```
path                                    http  time_s   bytes
/                                       200   0.08       138
/health                                 200   0.06        20
/api/v1/health                          200   0.10       410
/api/v1/health?deep=true                200   6.10       666
/api/v1/portfolio/transactions          200   0.10     5 211
/api/v1/portfolio/transactions/1        200   0.10       351
/api/v1/portfolio/transactions/999999   404   0.11        43
/api/v1/portfolio/summary               200   1.52     4 351
/api/v1/portfolio/fx/eurusd             200   0.07        75
/api/v1/portfolio/risk                  200   0.10     4 984
/api/v1/portfolio/macro-context         200   0.60     1 419
/api/v1/macro/us/dashboard              200   0.65    61 968
/api/v1/macro/us/series/cpi             200   0.48    11 818
/api/v1/macro/us/series/ZZZZ            400   0.06       234
/api/v1/macro/eu/dashboard              200   1.02    25 422
/api/v1/macro/eu/series/cpi             400   0.07       130
/api/v1/markets/indices                 200   0.52    10 974
/api/v1/markets/forex                   200   0.41     9 810
/api/v1/markets/commodities             200   0.37     7 488
/api/v1/markets/ipo-calendar            200   0.47       208
/api/v1/screener                        200   0.15    23 917
/api/v1/screener?limit=5                200   0.13     2 656
/api/v1/screener/options                200   0.51     5 454
```

Deux observations utiles au MCP :

- **`/macro/*/series/{key}` est sensible à la casse** et rend un **400** — pas
  un 404 — avec la liste exhaustive des clés valides dans `detail` :
  `['CORE_CPI','CPI','DXY','FED_FUNDS_RATE','GDP','HIGH_YIELD_SPREAD','M2','PCE','RETAIL_SALES','SPREAD_10Y_2Y','TREASURY_10Y','TREASURY_2Y','TREASURY_30Y','UNEMPLOYMENT']`
  côté US, `['ECB_MAIN_RATE','ESTR','EURIBOR_3M','GDP_EUR','HICP','UNEMPLOYMENT_EUR']`
  côté EU. Ces deux listes sont des **enums de schéma d'outil**, gratuits :
  elles évitent à l'agent un aller-retour pour découvrir la casse.
- **`/api/v1/health?deep=true` sonde réellement les sources.** Au moment de la
  mesure : `fmp {"ok": false}` et `fred {"ok": false, "latency_ms": 5001}`.
  C'est le seul endpoint qui dise à un agent *pourquoi* une famille dégrade.

### 2.4 Cinq enveloppes, pas une

L'enveloppe `{source, data, symbol, family}` couvre **22 des 24 familles
ticker** et rien d'autre. Mesuré :

| forme | endpoints |
|---|---|
| `{source, data, symbol, family}` | 22 familles ticker (+ `cached` sur holders) |
| `{symbol, errors, profile, quote, ratios, news, recommendations}` | `/all` |
| `{error, detail, symbol}` (404 étiqueté) | `/peers` et les gates de couverture |
| `{source, data, cached}` | `/macro/*/dashboard`, `/markets/*` |
| `{source, series_id, series, data}` | `/macro/*/series/{key}` |
| objet métier nu (aucune enveloppe) | `/portfolio/*`, `/screener`, `/screener/options` |

**Conséquence pour le MCP** : il n'existe pas d'enveloppe unique à promettre à
l'agent. Un outil paramétré par famille devrait ou bien mentir sur sa sortie, ou
bien décrire six formes dans une seule description — argument repris en §5.

---

## 3. Ce que l'OpenAPI donne, et ce qu'il ne donne pas

Le cadrage suppose que « les schémas d'outils peuvent dériver de l'OpenAPI au
lieu d'être réécrits ». **Vrai pour les entrées, faux pour les sorties et pour
les erreurs.** Mesuré sur l'OpenAPI de prod :

| | résultat |
|---|---|
| Opérations avec un vrai schéma de réponse 200 | **3 / 47** — `/peers` (`PeersResponse`), `/screener` (`ScreenerResponse`), `/screener/options` (`ScreenerOptions`) |
| Opérations rendant `{"type": "object"}` nu | **44 / 47** |
| Opérations déclarant un code d'erreur autre que 422 | **1 / 47** — `/peers` déclare 404 |

Autrement dit : **aucun des 404 `out_of_coverage`, aucun des 503, aucun des 400
macro mesurés en §2 n'est déclaré dans l'OpenAPI.** Les contrats d'erreur
réellement servis en prod sont invisibles dans le document dont on voudrait
dériver les outils.

Ce que l'OpenAPI **donne** utilement, en revanche :

```
python -c "... génère 43 outils {name, description, inputSchema} depuis les GET"

outils dérivés            : 43
taille du bloc tools/list : 17 566 octets
moyenne par outil         :    408 octets
descriptions vides        :      0
descriptions < 60 car.    :     11
```

Les `description` viennent des docstrings FastAPI, déjà rédigées et en français.
Onze sont trop courtes pour guider un agent : `« Cotation temps réel… »` suffit,
`« Historique de prix OHLCV. »` ne dit pas qu'il peut rendre 1,7 Mo.

**Conclusion opérationnelle** : dériver les **entrées** de l'OpenAPI, écrire les
**descriptions** et les **contrats d'erreur** à la main. Et ne pas générer les
outils au démarrage à partir du document : une route ajoutée deviendrait un
outil sans que personne l'ait décidé, ce qui est exactement le mécanisme par
lequel les 4 mutations rentreraient un jour dans le périmètre.

---

## 4. Les familles dont la FORME dépend de la source — mesuré

`CLAUDE.md` pose l'invariant : « le format de `data` est celui de FMP quelle que
soit la source qui répond ». **Trois familles ne le respectent pas en
production.** Comparaison des clés servies, à travers deux symboles routés vers
deux sources différentes :

### 4.1 `/profile` — 36 clés FMP contre 170 clés yfinance brutes

```
AAPL     source=fmp        36 clés  : address, averageVolume, beta, ceo, cik, companyName, ...
AIXA.DE  source=yfinance  170 clés  : 52WeekChange, SandP52WeekChange, address1, allTimeHigh,
                                      ask, askSize, auditRisk, averageAnalystRating, ...
```

Cause, lisible dans `app/routes/ticker.py` : `yf_func=lambda s: yfsvc.get_info(s)`
— aucun normalizer. Le `.info` yfinance part tel quel.

### 4.2 `/ohlcv` — noms de colonnes ET profondeur différents

```
AAPL  source=fmp       n=1254   {"symbol","date","open","high","low","close","volume",
                                 "change","changePercent","vwap"}
EOG   source=yfinance  n=9286   {"Date","Open","High","Low","Close","Volume",
                                 "Dividends","Stock Splits"}
```

Minuscules contre capitales, `date` contre `Date`, 5 ans contre 37 ans (la série
EOG remonte au 1989-10-04).

### 4.3 `/earnings-surprises` — deux vocabulaires sans intersection

```
AAPL  source=fmp       {"date","epsActual","epsEstimated","lastUpdated",
                        "revenueActual","revenueEstimated","symbol"}
EOG   source=yfinance  {"EPS Estimate","Earnings Date","Reported EPS","Surprise(%)"}
```

Aucune clé commune. Un agent qui lit `epsActual` ne trouvera rien sur EOG.

### 4.4 Cas bénin, mentionné pour ne pas être re-signalé

`/price-target` : le chemin yfinance ajoute `numberOfAnalystOpinions` aux cinq
clés FMP. C'est un **sur-ensemble**, pas une divergence — la PR #37 a fait ce
travail. Ne pas le compter comme un défaut.

### 4.5 `/all` n'est pas la concaténation des endpoints dédiés

Mesuré sur AAPL :

| sous-bloc de `/all` | ce que `/all` sert | ce que l'endpoint dédié sert |
|---|---|---|
| `quote` | `source=yfinance`, **`.info` brut, 170 clés, 9 155 octets** | forme FMP normalisée, **433 octets** |
| `news` | `source=yfinance`, 10 items | `source=finnhub`, 20 items |
| `profile`, `ratios`, `recommendations` | idem endpoints dédiés | — |

Le champ s'appelle `quote`, porte `family: "quote"`, et ne contient pas ce que
`/quote` contient. **C'est un piège à agent** : deux outils censés dire la même
chose rendent deux formes et deux chiffres.

### 4.6 Corollaire : la source est une donnée, pas un détail

Sur les 22 familles à enveloppe, `source` a pris **9 valeurs distinctes** au
cours de la mesure : `fmp`, `yfinance`, `edgar`, `sec_bulk`, `finra`, `finnhub`,
`twelvedata`, `financedatabase`, `none`. Le MCP doit relayer ce champ **tel
quel** : c'est la seule information qui permette à l'agent de savoir quelle forme
il tient.

### 4.7 Observation collatérale — FMP a encore reculé depuis `phase0_fmp_eog_rio.md`

Ce document, daté du **même jour**, mesure `quote` servi par FMP sur AAPL, MSFT,
XOM, KO, CVX. Trois passes ce soir :

```
AAPL:yfinance MSFT:yfinance XOM:yfinance EOG:yfinance
AAPL:yfinance MSFT:yfinance XOM:yfinance EOG:yfinance
AAPL:yfinance MSFT:yfinance XOM:yfinance EOG:yfinance
```

et `/api/v1/health?deep=true` rend `fmp {"ok": false}`. **FMP ne sert plus
`quote` pour personne**, y compris les symboles de sa liste. `/profile`,
`/analyst-estimates`, `/dividends-splits` et `/analyst-grades` continuent, eux, à
sortir en `source: "fmp"`.

Hors périmètre MCP, mais à relever : cela déplace le §7 de
`phase0_fmp_eog_rio.md`, et cela signifie que **la forme servie par `/ohlcv`,
`/profile` et `/earnings-surprises` a changé aujourd'hui même** sans qu'aucun
déploiement n'ait eu lieu. C'est l'argument le plus fort de §4 : la forme dépend
d'un tiers, donc elle bouge sans commit.

---

## 5. Granularité des outils — un par route

### 5.1 Le coût des définitions est négligeable ; le coût des réponses ne l'est pas

Deux quantités, souvent confondues :

| | mesuré |
|---|---|
| Coût **fixe** : 43 définitions d'outils dérivées de l'OpenAPI | **17 566 octets** ≈ 5 000 tokens *(estimation, 3,5 car./token)* |
| Coût **variable** : une seule réponse `/ohlcv` sur EOG | **1 766 445 octets** ≈ 505 000 tokens *(estimation)* |

Le rapport est de **1 à 100**. Consolider 43 outils en 6 économiserait au mieux
~4 000 tokens de contexte fixe, soit **moins de 1 %** d'un seul appel `/ohlcv`
non borné. **La granularité n'est pas le levier ; la taille des réponses l'est.**

### 5.2 Classement des réponses par taille (200 uniquement, pire cas des 5 symboles)

```
famille                 pire cas    ticker    ~tokens    pire temps
ohlcv                  1 766 445    EOG       504 698      1.71 s
filings                  164 361    AAPL       46 960      0.16 s
filings/search?q=risk     67 437    RIO        19 267      0.69 s
all                       41 847    RIO        11 956      1.16 s
fundamentals              34 522    RIO         9 863      0.49 s
fundamentals/long         34 237    AAPL        9 782      0.22 s
earnings-surprises        26 372    AAPL        7 534      1.19 s
short-interest            21 873    AAPL        6 249      1.12 s
dividends-splits          19 814    AAPL        5 661      0.46 s
ownership-filings         17 095    AAPL        4 884      5.86 s
news                      11 040    AAPL        3 154      0.80 s
profile                    6 718    AIXA.DE     1 919      0.09 s
governance                 6 375    AAPL        1 821      0.16 s
analyst-estimates          5 352    AAPL        1 529      0.07 s
peers                      4 680    AAPL        1 337      0.14 s
holders                    4 210    AAPL        1 202      0.53 s
insiders                   2 969    AAPL          848     10.63 s
volatility                   930    RIO           265      0.14 s
earnings-calendar            582    AAPL          166      0.33 s
ratios                       492    AAPL          140      0.22 s
quote                        453    AIXA.DE       129      0.75 s
recommendations              368    AAPL          105      0.76 s
price-target                 202    AIXA.DE        57      0.19 s
analyst-grades               160    AAPL           45      0.20 s
```

> Les octets sont **mesurés**. Les tokens sont une **estimation** à 3,5
> caractères par token, faute de tokenizer hors ligne (§1). L'estimation ne
> porte aucune conclusion : même au ratio le plus optimiste imaginable
> (5 car./token), `/ohlcv` sur EOG pèse **plus de 350 000 tokens** — au-delà de
> tout contexte utile. La conclusion tient quel que soit le ratio.

**Trois familles concentrent le risque** : `ohlcv`, `filings` et
`filings/search` font à elles seules **89 %** des octets d'un balayage complet
(1 998 243 sur 2 238 534). Les
vingt et une autres tiennent ensemble sous 250 Ko.

Session type — dix familles utiles sur AAPL (sans `ohlcv` ni `filings`) :
**85 548 octets ≈ 24 000 tokens estimés**. Parfaitement tenable.

### 5.3 `period` est ignoré sur le chemin FMP — mesuré

```
ohlcv EOG  period=1mo   ->     4 369 octets
ohlcv EOG  period=6mo   ->    23 912 octets
ohlcv EOG  period=1y    ->    48 112 octets
ohlcv EOG  period=5y    ->   240 028 octets
ohlcv EOG  period=max   -> 1 766 445 octets

ohlcv AAPL period=1y    ->   206 099 octets
ohlcv AAPL period=max   ->   206 099 octets      <- identique
```

EOG sort en `yfinance`, où `period` est transmis. AAPL sort en `fmp`, où il ne
l'est pas : `fmp_func=lambda s: fmp.get_historical_prices(s)` ne reçoit pas
`period` (`app/routes/ticker.py`). **Le même appel avec les mêmes arguments rend
4 Ko ou 1,7 Mo selon la source, et le paramètre censé le borner est
silencieusement ignoré sur l'un des deux chemins.**

C'est un défaut du back, pas du MCP. Le MCP ne doit pas le masquer.

### 5.4 `/filings` n'a aucune borne

Lecture du code : `get_filings` appelle `edgar.get_submissions(s)` sans
paramètre. Mesuré, le payload est l'index `submissions` brut de la SEC —
`filings.recent` en colonnes parallèles de **1 000 lignes**, 16 colonnes, plus
24 champs d'entité. 164 Ko sur AAPL. Aucun `limit`, aucun `form`, aucune fenêtre
de date n'existe côté API.

### 5.5 Recommandation : un outil par route, plus un plafond qui refuse

**Un outil par route.** Trois raisons, dans l'ordre de force :

1. **Un outil paramétré ne peut pas décrire honnêtement sa sortie.** §2.4
   recense six enveloppes, §4 trois familles à forme variable. Une seule
   `description` couvrant tout serait soit fausse, soit plus longue que les 43
   descriptions réunies.
2. **Les paramètres ne sont pas partagés.** `period` et `timeframe` (ohlcv),
   `window_days` (insiders), `years` (short-interest), `limit` (news), `q`
   (filings/search), plus les 21 paramètres du screener. Un schéma-union rendrait
   tous ces champs optionnels partout — l'agent perdrait l'information « `q` est
   obligatoire ici », que le schéma par route donne gratuitement.
3. **L'économie visée est de 1 % du coût réel** (§5.1).

**Plus un plafond d'octets qui REFUSE au lieu de tronquer.** `CLAUDE.md` : « ce
qui tronque ne doit jamais se trouver entre la mesure et sa lecture ». Tronquer
une série OHLCV rendrait un extrait qui ressemble à une série complète —
exactement le faux vert que la doctrine proscrit. Le comportement correct :
au-delà d'un seuil (**proposition : 200 Ko**, qui laisse passer 21 familles sur
24 sans jamais mordre), l'outil rend une **erreur nommant la taille réelle et le
paramètre qui la réduit** :

```json
{"error": "payload_too_large", "bytes": 1766445, "limit": 204800,
 "path": "/api/v1/ticker/EOG/ohlcv?period=max",
 "hint": "period=1y rend 48112 octets"}
```

Ce n'est ni un calcul ni une interprétation : c'est un refus de transport, au
même titre qu'un `413`. Le transport reste pur.

---

## 6. Authentification — l'API est publique aujourd'hui, et c'est le vrai sujet

### 6.1 Mesure

```
curl -s -D - -o body.json \
  https://finterminal-back-production.up.railway.app/api/v1/portfolio/transactions

HTTP/1.1 200 OK
Content-Type: application/json
Content-Length: 5211
x-railway-edge: cdg1

[{"id":1,"date":"2026-03-03","transaction_type":"BUY","ticker":"CRWD",
  "company":"CrowdStrike","isin":"US22788C1053","quantity":0.06466465,
  "unit_price":386.61,"currency":"USD", ...
```

Aucun en-tête d'authentification envoyé. 200, corps complet, portefeuille
personnel nominatif.

Lecture du code, qui confirme et généralise :

```
grep -rn "API_KEY|Authorization|Bearer|HTTPBearer|Depends(.*auth" \
     app/main.py app/config.py app/routes/*.py   -> aucune correspondance
```

et dans `app/main.py` :

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

`allow_methods=["*"]` : `POST`, `PUT` et `DELETE` sur `/transactions` sont
ouverts au même titre que les `GET`.

### 6.2 Ce que cela change pour le MCP

**Le MCP n'introduit aucun risque nouveau.** Tout ce qu'un outil MCP lira est
déjà lisible par n'importe qui avec `curl`. La question « faut-il OAuth 2.1 sur
le MCP » est donc **secondaire par rapport à** « faut-il fermer l'API ».

Poser une porte OAuth devant le MCP en laissant
`/api/v1/portfolio/transactions` ouvert reviendrait à verrouiller la porte de
service d'une maison dont la porte d'entrée est grande ouverte. Ce serait de la
sécurité de façade, et le pire défaut d'une sécurité de façade est qu'elle se
croit acquise.

### 6.3 Les trois options, et leurs risques réels

| | mécanisme | coût sur Railway | risque résiduel |
|---|---|---|---|
| **A — en-tête partagé** | `Authorization: Bearer <secret>` ou `X-API-Key`, comparé en `secrets.compare_digest` à une variable d'env Railway | ~20 lignes, une variable d'env, zéro dépendance | Le secret vit en clair dans `~/.claude.json` du poste. Pas de révocation par client, pas d'expiration |
| **B — OAuth 2.1 (spec MCP)** | Metadata `/.well-known/oauth-*`, enregistrement dynamique de client, PKCE, jetons, refresh | Un serveur d'autorisation, ou un fournisseur externe. Stockage des clients et des jetons → une table de plus dans une base qui n'a **pas de migration Alembic** (`CLAUDE.md`) | Aucun, mais le coût est disproportionné pour un utilisateur unique |
| **C — rien** | statu quo | zéro | Un outil MCP sans porte, sur une API sans porte |

**Claude Code accepte nativement l'option A.** Mesuré sur le poste :

```
$ claude mcp add --help

  # Add HTTP server with headers:
  claude mcp add --transport http corridor https://app.corridor.dev/api/mcp \
        --header "Authorization: Bearer ..."

  -H, --header <header...>     Set WebSocket headers
  --client-id <clientId>       OAuth client ID for HTTP/SSE servers
  --client-secret              Prompt for OAuth client secret
```

L'en-tête statique est une option de première classe du client, pas un
contournement. **OAuth n'est requis que pour un connecteur claude.ai** — le web
n'a pas de fichier de configuration où déposer un en-tête. Si l'usage reste le
CLI, l'option B n'achète rien.

### 6.4 Recommandation

**Option A pour le MCP, et un chantier séparé pour l'API.**

Le MCP se protège par un en-tête partagé : proportionné à un outil
mono-utilisateur, et consommable tel quel par le client. **Mais la mesure de
§6.1 est le vrai résultat de cette section** : les quatre mutations et le
portefeuille sont ouverts sur l'internet public aujourd'hui. Ce n'est pas un
sujet MCP, ça n'a pas à retarder le MCP, et ça ne doit pas être découvert plus
tard dans le sillage d'un chantier qui l'aurait masqué. Ça mérite sa propre
décision (§12).

---

## 7. Erreurs — exposer le code et l'étiquette bruts

### 7.1 Les quatre contrats mesurés

```
famille / cas                   code  corps
------------------------------  ----  ---------------------------------------------------
profile ZZZZ                     404  {"detail":"Ticker ZZZZ introuvable"}
peers ZZZZ                       404  {"error":"data_unavailable","detail":"Symbole ZZZZ
                                       absent de l'univers FinanceDatabase (source
                                       financedatabase)","symbol":"ZZZZ"}
filings AIXA.DE                  404  {"error":"out_of_coverage","detail":"Filings SEC —
                                       couverture SEC limitée aux émetteurs US. AIXA.DE
                                       n'est pas un ticker US.","symbol":"AIXA.DE"}
fundamentals/long RIO            404  {"error":"out_of_coverage","detail":"Fondamentaux
                                       longs limités à la taxonomie us-gaap ; cet émetteur
                                       dépose en ifrs-full.","symbol":"RIO"}
short-interest AIXA.DE           404  {"error":"out_of_coverage","detail":"Short interest
                                       FINRA — tickers US sans séparateur uniquement..."}
analyst-estimates AIXA.DE        404  {"error":"data_unavailable","detail":"Aucune
                                       estimation d'analystes pour AIXA.DE (source fmp)..."}
analyst-estimates EOG/RIO/ZZZZ   503  {"detail":"Données temporairement indisponibles pour
                                       ce ticker (toutes les sources ont échoué)"}
filings/search sans q            422  {"detail":[{"type":"missing","loc":["query","q"],
                                       "msg":"Field required","input":null}]}
macro/us/series/ZZZZ             400  {"detail":"Série inconnue : ZZZZ. Clés valides : [...]"}
transactions/999999              404  {"detail":"Transaction 999999 introuvable"}
```

**Quatre contrats, pas trois** : le 400 macro — avec sa liste de clés valides —
s'ajoute aux trois causes de 404 documentées dans `CLAUDE.md`.

Le 404 `out_of_coverage` mérite d'être relevé : les cinq occurrences mesurées
portent **cinq `detail` différents**, et trois d'entre eux ne parlent pas de la
même chose — la couverture SEC pour `filings`, la taxonomie `ifrs-full` pour
`fundamentals/long`, la regex maison pour `short-interest`. L'étiquette est
partagée, la raison ne l'est pas (c'est explicitement voulu, cf. `CLAUDE.md`).
**Un MCP qui ne relaierait que `error` perdrait la moitié de l'information.**

### 7.2 Règle proposée

Le résultat d'outil porte **toujours** l'objet brut, jamais une phrase :

```jsonc
// succès
{"http_status": 200, "body": { ... corps servi tel quel ... }}

// échec — le corps du back passe INTACT
{"http_status": 404, "error": "out_of_coverage",
 "detail": "Fondamentaux longs limités à la taxonomie us-gaap ; cet émetteur dépose en ifrs-full.",
 "symbol": "RIO"}

{"http_status": 503,
 "detail": "Données temporairement indisponibles pour ce ticker (toutes les sources ont échoué)"}
```

Trois interdits, qui sont la raison d'être de cette section :

1. **Ne jamais traduire en prose.** « Pas de données pour RIO » confond un 404
   permanent (`out_of_coverage` : la SEC ne couvrira jamais RIO en us-gaap) et un
   503 transitoire. L'agent qui lit le premier doit arrêter de chercher ; celui
   qui lit le second peut réessayer. C'est exactement la distinction que le back
   a payée en trois PRs pour construire.
2. **Ne jamais réduire un échec HTTP à un `isError` MCP nu.** L'étiquette
   machine doit survivre au transport.
3. **Ne jamais inventer `error` quand il est absent.** Le 404 « ticker
   introuvable » n'a **pas** de champ `error` — c'est une information, pas un
   oubli à combler.

### 7.3 Le vrai piège : 11 familles rendent 200 sur un ticker inexistant

C'est le résultat le plus important de §7, et il ne concerne aucun code
d'erreur. Mesuré sur `ZZZZ` — 200 sur **11 des 24 familles** :

```
quote               {"source":"none","data":[],"symbol":"ZZZZ","family":"quote"}
recommendations     {"source":"none","data":[],...}
earnings-calendar   {"source":"none","data":[],...}
news                {"source":"twelvedata","data":[],...}
earnings-surprises  {"source":"yfinance","data":[],...}
fundamentals        {"source":"yfinance","data":{"income":{},"balance_sheet":{},"cashflow":{}},...}
analyst-grades      {"source":"fmp","data":[],...}
dividends-splits    {"source":"fmp","data":{"dividends":null,"splits":null},...}
short-interest      {"source":"finra","data":{"latest":null,"series":[],"coverage":{"points":0,...}}}
holders             {"source":"yfinance","data":{... tout à null ...}}
all                 {"symbol":"ZZZZ","errors":[{"family":"profile",
                     "reason":"TickerNotFoundError: "},...]}
```

C'est le contrat assumé de `try_sources_chain` (`CLAUDE.md` : « dégradation en
200, jamais de 500 »). Il est correct pour un front, qui affiche un bloc vide.
**Il est dangereux pour un agent** : `{"source":"fmp","data":{"dividends":null,
"splits":null}}` se lit « FMP a répondu que ce titre ne verse pas de dividende »
alors que le titre n'existe pas.

Deux remarques honnêtes :

- `source: "none"` est explicite et suffit — 3 familles sur 11.
- `source: "fmp"` sur `dividends-splits` et `analyst-grades` pour `ZZZZ` est une
  **attribution fausse** : FMP est en `ok:false` au même moment (§4.7). Défaut du
  back, à traiter hors MCP.

**Ce que le MCP peut faire sans rien interpréter** : rien de plus que relayer.
Toute règle du type « si `data` est vide, dire que le ticker n'existe pas »
serait une inférence — et elle serait fausse pour un titre réel sans dividende.
Le levier honnête est la **description de l'outil** : y écrire que la famille
rend 200 avec `data` vide quand aucune source ne répond, et que la vérification
d'existence d'un symbole passe par `/profile` ou `/peers`, les deux seuls à
rendre un 404 franc sur `ZZZZ`. Une phrase de schéma, zéro logique.

---

## 8. Coût d'exécution — monté dans le process web, pas un second service

### 8.1 L'argument décisif n'est pas la mémoire, c'est le budget SEC

`CLAUDE.md` est explicite : `SEC_LIMITER` est **l'unique instance de
`RateLimiter` du process**, calée à `SEC_RATE_LIMIT_PER_SEC = 6`, et le
commentaire de `app/config.py` explique le choix de 6 plutôt que 10 :

> « Le limiteur est process-wide, pas cluster-wide. Passer à deux workers
> uvicorn doublerait le débit réel. »

Un **second service Railway** est exactement deux workers : deux processus, deux
`SEC_LIMITER`, **12 req/s** contre les 10 de la politique SEC, dont la sanction
est un ban par IP à déblocage manuel. Le même raisonnement vaut pour
`FINRA_LIMITER`.

Il faudrait donc, pour un second service, abaisser les deux constantes à 3, ou
externaliser le limiteur dans Redis. Le premier ralentit le front pour financer
le MCP ; le second est un chantier à lui seul. **Aucun des deux ne se justifie
pour un outil personnel.**

Trois coûts s'ajoutent, secondaires mais réels : un second service duplique la
connexion Postgres, la connexion Redis et les clients httpx des 8 sources ; il
double le coût Railway ; il double la surface de configuration — deux jeux d'env
à garder synchronisés.

### 8.2 État des imports paresseux — toujours vrai, vérifié

```
grep -rn "import arch"        app/  ->  app/services/risk.py:476  (dans fit_garch)
grep -rn "from edgar import"  app/  ->  app/services/edgar.py:568, 717, 908  (dans les fn)
grep -rn "scipy"              app/  ->  aucun import ; arrive via arch, donc paresseux aussi
```

`arch`, `scipy`, `statsmodels`, `patsy` et `edgartools` ne sont **pas** chargés
au boot. Confirmé.

En revanche, chargés au boot par des imports de niveau module :

```
app/services/yfinance_service.py:14   import yfinance as yf
app/services/fx.py:25                 import yfinance as yf
app/services/risk.py:42               import numpy as np
app/services/portfolio_import.py:15   import pandas as pd   (via app/routes/portfolio.py:31)
```

`yfinance` tire `pandas` et `numpy` de toute façon. Le boot porte donc déjà
pandas + numpy + yfinance. **Ajouter `fastmcp` ajoute `mcp` ; `pydantic`,
`starlette` et `uvicorn` sont déjà là** — le delta réel est le paquet `mcp` et
ses transitifs, non mesuré (§1) mais sans commune mesure avec pandas.

`requirements.txt` déclare `edgartools==5.49.0` **sans extra** : l'extra `ai`,
qui contraindrait `mcp<2.0.0`, n'est pas installé et ne contraint rien. Le point
du cadrage est confirmé — ne pas s'en servir, et ne pas l'ajouter.

### 8.3 Comment le MCP doit appeler les routes

Trois montages possibles. Le choix a une conséquence directe sur §7.

| | mécanisme | traverse les handlers d'erreur ? | coût |
|---|---|---|---|
| **1** | Appeler la fonction de route Python directement | **Non** — `OutOfCoverageError` est un handler *applicatif* (`app/main.py:128`). Elle remonterait en exception nue ; il faudrait réécrire la traduction 404 | 0 ms, mais duplication garantie de la logique d'erreur |
| **2** | HTTP loopback vers `127.0.0.1:$PORT` | Oui | Un aller-retour TCP local, et une dépendance à `$PORT` |
| **3** | `httpx.ASGITransport(app=app)` | **Oui**, pile complète : middleware CORS, handlers d'exception, validation Pydantic | Aucun socket, aucun réseau |

**Option 3.** Vérifié sur le poste : `httpx 0.28.1`, `ASGITransport` présent —
c'est la version déjà épinglée (`httpx>=0.28.1,<0.29`), donc **zéro dépendance
nouvelle** pour ce point.

L'outil MCP construit une URL, la passe à l'application par son propre transport
ASGI, et rend `(status, body)` **sans jamais reconstruire un contrat d'erreur**.
C'est la seule des trois options qui garantisse mécaniquement que l'agent voit
exactement ce que le front voit.

### 8.4 Latence — ce qui tient et ce qui frotte

Pires temps mesurés : `insiders` EOG **10,63 s**, `ownership-filings` RIO
**5,86 s**, `health?deep=true` **6,10 s**. `OWNERSHIP_HARD_TIMEOUT_SECONDS` et
`GOVERNANCE_HARD_TIMEOUT_SECONDS` sont à 18 s.

Ces appels sont bornés par de l'I/O asynchrone et par `asyncio.to_thread` — ils
n'immobilisent pas la boucle d'événements, seulement un slot du pool de threads
(40 par défaut). **Avec un utilisateur unique et un front qui ne fait pas
d'appels concurrents massifs, la contention n'est pas un sujet.** À surveiller
seulement si un agent lance dix outils EDGAR en parallèle : c'est le
`SEC_LIMITER` qui sérialisera, pas le pool.

---

## 9. Ce qui doit être EXCLU de la v1

| # | Exclu | Raison |
|---|---|---|
| 1 | **`POST /portfolio/transactions`** | Arrêté. `transactions` est la seule table non reconstructible, sans migration ni sauvegarde automatique (`CLAUDE.md`) |
| 2 | **`PUT /portfolio/transactions/{tx_id}`** | idem |
| 3 | **`DELETE /portfolio/transactions/{tx_id}`** | idem |
| 4 | **`POST /portfolio/import`** | idem — et un import touche potentiellement plus d'une ligne |
| 5 | **`GET /`** | Duplique `/api/v1/health` en moins riche. Zéro valeur analytique |
| 6 | **`GET /health`** | Sonde Railway (`{"status":"healthy"}`, 20 octets). Zéro valeur analytique |
| 7 | **`GET /ticker/{symbol}/all`** | **Mesuré §4.5** : son bloc `quote` sert le `.info` yfinance brut — 170 clés, 9 155 octets — là où `/quote` sert 433 octets normalisés, et son `news` vient d'une autre source que `/news`. Deux outils qui prétendent la même chose et rendent autre chose est le pire cas pour un agent. À réintroduire le jour où `/all` appellera les mêmes chemins que les endpoints dédiés |
| 8 | **`GET /portfolio/transactions/{tx_id}`** | Redondant : `/portfolio/transactions` sert les 15 transactions en 5 211 octets. Un outil de plus pour zéro information de plus |

**Ce qui n'est PAS exclu, et pourquoi** — deux candidats qu'il serait tentant de
retirer :

- **`/ohlcv`, `/filings`, `/filings/search`** restent, malgré §5.2. Les exclure
  priverait l'agent de la série de prix et de l'index des dépôts, qui sont au
  cœur de l'usage. Ils entrent **avec le plafond de §5.5** — un refus explicite
  vaut mieux qu'une absence silencieuse.
- **`/api/v1/health`** reste. C'est le seul endroit où un agent apprend que
  `fmp` est `ok:false`, donc pourquoi `/quote` sort en yfinance. Sans lui,
  l'agent ne peut pas distinguer « FMP en panne » de « FMP ne couvre pas ce
  titre » — exactement la confusion que §7 cherche à éviter.

**Périmètre v1 : 43 GET − 4 exclusions parmi les GET = 39 outils.**

(Les quatre mutations des lignes 1 à 4 ne sont pas des GET : elles ne faisaient
partie d'aucun total à retrancher.)

---

## 10. Périmètre v1 recommandé

**39 outils, un par route**, tous en lecture :

| groupe | outils | notes |
|---|---|---|
| ticker | 23 | les 24 familles moins `/all` |
| portfolio | 5 | `transactions` (liste), `summary`, `fx/eurusd`, `risk`, `macro-context` |
| macro | 4 | les deux dashboards et les deux séries, avec **enum des clés** dans le schéma (§2.3) |
| markets | 4 | indices, forex, commodities, ipo-calendar |
| screener | 2 | `screener` (21 paramètres, dérivés de l'OpenAPI) et `options` |
| health | 1 | `/api/v1/health`, avec `deep` |

Cinq règles qui accompagnent le périmètre :

1. **Transport pur.** L'outil construit une URL, appelle l'app par
   `httpx.ASGITransport`, rend `{http_status, body}`. Aucune reformulation,
   aucun calcul, aucun résumé.
2. **Erreurs relayées brutes** — code HTTP et corps intact, y compris les cinq
   `detail` distincts d'`out_of_coverage` (§7.2).
3. **Plafond d'octets qui refuse** — 200 Ko proposé, message nommant la taille
   réelle et le paramètre qui la réduit (§5.5). Jamais de troncature.
4. **Descriptions écrites à la main**, entrées dérivées de l'OpenAPI (§3). Les
   descriptions des familles qui rendent 200 avec `data` vide doivent le dire
   (§7.3).
5. **Aucune génération automatique d'outils depuis l'OpenAPI au démarrage** :
   une route ajoutée ne doit pas devenir un outil sans décision.

---

## 11. Découpage en PRs atomiques

Chaque PR est vérifiable par `curl` contre la prod avant merge. L'ordre est
choisi pour que la PR 1 prouve la plomberie sur un seul outil, avant d'en
ajouter 38.

| PR | Contenu | Vérification prod |
|---|---|---|
| **1 — socle** | `fastmcp` dans `requirements.txt`, montage sur l'app existante (Streamable HTTP, stateless), transport `ASGITransport`, garde d'en-tête partagé, **un seul outil** : `health`. Montage documenté dans `README.md` | Sans en-tête → 401 ; avec en-tête → `tools/list` rend 1 outil ; `tools/call health` rend le même corps que `GET /api/v1/health` |
| **2 — plafond** | Le garde-fou d'octets et son contrat `payload_too_large`, testé sur un payload synthétique. Aucun outil ajouté | Test unitaire ; aucun effet observable en prod |
| **3 — ticker, familles bornées** | Les 20 familles ticker dont le pire cas mesuré est < 50 Ko | `tools/call` sur AAPL, RIO, AIXA.DE, ZZZZ pour 3 familles ; les 404 `out_of_coverage` d'AIXA.DE doivent sortir **intacts** |
| **4 — ticker, familles lourdes** | `ohlcv`, `filings`, `filings/search`, sous le plafond de la PR 2 | `ohlcv EOG period=max` → `payload_too_large` nommant 1 766 445 ; `period=1y` → 200 |
| **5 — portfolio, macro, markets, screener** | Les 15 outils restants, avec les enums de clés macro | `macro_us_series` avec `cpi` en minuscules → 400 relayé, liste des clés valides comprise |
| **6 — documentation** | Section « Serveur MCP » dans `CLAUDE.md` et `README.md` : périmètre, exclusions, doctrine d'erreur, plafond | — |

Deux PRs **hors périmètre MCP**, issues des mesures de ce rapport, à ouvrir
séparément pour ne pas les enterrer :

| PR | Contenu |
|---|---|
| **X — `ohlcv`** | `period` transmis au chemin FMP (`fmp.get_historical_prices`), ou 400 explicite s'il n'est pas supportable. Aujourd'hui il est **silencieusement ignoré** (§5.3) |
| **Y — normalizers manquants** | `/profile` et `/earnings-surprises` sortent le brut yfinance (§4.1, §4.3), en violation de l'invariant de `CLAUDE.md`. `/all` sert un `quote` non normalisé (§4.5) |

---

## 12. Décisions qui reviennent à Daoudi

1. **L'API publique.** Le portefeuille personnel et les quatre mutations sont
   ouverts sur l'internet aujourd'hui (§6.1), avec CORS `*` et
   `allow_methods=["*"]`. Trois options : (a) en-tête partagé sur toute l'API,
   avec le front qui l'envoie ; (b) en-tête sur les seules mutations ; (c) statu
   quo assumé. **Cette décision est indépendante du MCP et ne doit pas
   l'attendre.**

2. **Le seuil du plafond.** 200 Ko laisse passer 21 familles sur 24 sans jamais
   mordre et bloque `ohlcv max`, `filings` et `filings/search`. Plus bas (50 Ko)
   ferait mordre 5 familles de plus ; plus haut (500 Ko) laisserait passer
   `filings` à 164 Ko, soit ~47 000 tokens en un appel.

3. **`/filings` sans borne.** L'endpoint sert l'index `submissions` brut, 1 000
   dépôts, sans aucun paramètre (§5.4). Avec le plafond, il devient inatteignable
   par le MCP. Faut-il lui ajouter `form` et `limit` côté back — chantier back,
   pas MCP — ou laisser l'agent passer par `filings/search` ?

4. **`/all` exclu.** Confirmer, ou demander sa correction (PR Y) pour le
   réintroduire.

5. **PRs X et Y.** Les ouvrir maintenant, ou les enregistrer comme dette ? Elles
   ne bloquent pas le MCP : elles changent la **forme** de ce qu'il transporte,
   pas sa capacité à le transporter.

6. **claude.ai ou CLI seulement.** Si l'usage doit un jour passer par un
   connecteur claude.ai, OAuth 2.1 devient obligatoire et l'option B de §6.3
   revient sur la table. Si le CLI suffit, l'en-tête partagé est définitif.

---

## Post-scriptum — arbitrages rendus le 2026-08-21

Les mesures ci-dessus sont datées du 2026-08-20 et ne sont pas réécrites : une
mesure se date. Ce qui suit ne les corrige pas, il enregistre ce qui a été
décidé APRÈS, pour qu'un lecteur ne reparte pas d'une question déjà tranchée.

| §12 | Arbitrage |
|---|---|
| 1. L'API publique | **Fait.** En-tête partagé `X-FinTerminal-Key` sur toute l'API, 401 en cas d'absence — PRs #43 et #44. `/health` et `/api/v1/health` exemptés, ce dernier portant deux booléens qui rendent la fermeture vérifiable de l'extérieur. **Le MCP n'en est PAS exempté** : même clé, même contrôle |
| 2. Seuil du plafond | **200 Ko** |
| 3. `/filings` sans borne | Pas de `form`/`limit` en v1 — `filings/search` suffit |
| 4. `/all` | Exclusion **confirmée** |
| 5. PRs X et Y | Dette assumée, après le MCP. La PR 6 doit **nommer** dans la doc les familles dont la forme dépend de la source : un agent doit le savoir |
| 6. claude.ai ou CLI | **CLI seulement.** En-tête définitif, pas d'OAuth |

Une mesure du §6 mérite d'être corrigée, parce qu'elle était trop indulgente :
le rapport dit que `allow_origins=["*"]` + `allow_credentials=True` est « refusé
par les navigateurs ». Vérifié depuis, c'est faux — le préflight de production
renvoyait `access-control-allow-origin: https://evil.example.com`. Starlette
renvoie l'origine **demandée** dès lors qu'il les accepte toutes. Le trou était
donc plus large que décrit ; il est fermé depuis la PR #43.

---

## Post-scriptum 2 — ce que la construction a corrigé (2026-08-21)

Le périmètre v1 est livré : 39 outils, six PRs. Trois **mesures du rapport se
sont révélées fausses** pendant la construction. Elles sont corrigées ici, pas
réécrites plus haut : une mesure se date, et se corriger là où on l'a écrite
effacerait la trace de l'erreur.

| §  | Ce que le rapport dit | Ce qui est vrai |
|---|---|---|
| 5.2, 12.2 | 200 Ko « bloque `ohlcv max`, `filings` et `filings/search` » | **Faux.** `filings/search` passe toujours (55-67 Ko) et `filings` passe sur la plupart des déposants. Le plafond borne une RÉPONSE, pas un endpoint : mesuré, `/filings` va de 6 049 octets (XOM) à **4 568 807** (JPM). Ce que 200 Ko arrête vraiment : `ohlcv` en `period=max` ou `5y`, et `/filings` chez les gros déposants |
| 2.3 | `/macro/*/series/{key}` est « sensible à la casse » | **Faux.** La route fait `series_key.upper()` : `/macro/us/series/{CPI, cpi, Cpi}` rendent tous 200. Les deux 400 qui avaient fondé l'inférence avaient une autre cause — `CPI` n'est pas une clé EU, `ZZZZ` n'est une clé nulle part. Inférence tirée de deux points qui s'expliquaient autrement |
| 2.3 | `/screener` a « 21 paramètres » | **22.** Comptés dans l'OpenAPI |

Deux **faits de terrain** apparus après coup, qui ne contredisent pas le
rapport mais le déplacent :

- **FMP a continué de reculer.** Le 20/08, `ohlcv` sortait en `fmp` sur AAPL ;
  le 21/08, en `yfinance` pour tout le monde. Conséquence : le piège du §5.3 —
  `period` ignoré sur le chemin FMP, 206 099 octets pour `1y` comme pour
  `max` — est **dormant, pas corrigé**. Il remordra le jour où FMP reviendra.
- **`FastMCP` était inutilisable.** Sous les épingles du dépôt, tout
  `fastmcp >= 2.3` exige `pydantic >= 2.11.7`, épinglé à 2.9.2 ; seul
  `fastmcp==2.2.0` passait, pour 18 paquets. Le SDK officiel `mcp==1.12.4`
  rend le même service — `mcp.server.fastmcp.FastMCP` EST FastMCP — pour 11
  paquets et zéro épingle déplacée.

### Dette nommée, à ne pas redécouvrir

1. **`/filings` sans `form` ni `limit`** est une impasse chez les gros
   déposants. `ticker_filings_search` couvre le besoin (55-65 Ko même sur JPM),
   mais le paramètre manquera un jour.
2. **`period` ignoré sur le chemin FMP** de `/ohlcv` — dormant, latent.
3. **Quatre familles changent de forme selon la source** : `profile` (36 clés
   FMP contre 170 clés yfinance brutes), `ohlcv` (`date` contre `Date`, 5 ans
   contre 37), `earnings-surprises` (aucune clé commune entre les deux
   vocabulaires), `dividends-splits` (liste de dicts contre dict horodaté).
   Les descriptions d'outils le disent ; l'invariant du dépôt, lui, reste violé.
4. **Le schéma des séries macro est plus strict que la route** — divergence
   d'entrée assumée, la seule du MCP.

### Un motif, pas deux anecdotes : le défaut qui fait tomber un AUTRE fichier

Il s'est produit **deux fois** dans la même soirée, et les deux fois le
diagnostic accusait l'innocent :

| Chantier | Cause | Effet |
|---|---|---|
| B3, clé partagée | un `TestClient` ouvrait une connexion asyncpg sur SA boucle ; elle survivait dans le pool du moteur **global**, attachée à une boucle morte | **38 tests** de `test_universe_endpoints` tombaient au SETUP, `RuntimeError: Event loop is closed` |
| MCP PR 1 | serveur MCP construit à l'import ; son gestionnaire de session refuse d'être relancé | **66 tests** d'autres fichiers tombaient au SETUP — l'application n'était démarrable qu'une fois par processus |

Dans les deux cas : **zéro erreur dans le fichier fautif**, et une cause
partagée par un état de processus. La leçon vaut au-delà du MCP —
**quand des tests tombent en masse dans un fichier qu'on n'a pas touché,
chercher l'état global que le fichier qu'on VIENT d'écrire a laissé derrière
lui**, pas la régression dans celui qui échoue. Les deux corrections ont été
les mêmes : neutraliser la ressource globale dans le fichier fautif, et faire
porter l'état par le cycle de vie plutôt que par le module.

---

## Annexe — reproduire les mesures

```bash
API=https://finterminal-back-production.up.railway.app

# inventaire
curl -s -o openapi.json "$API/openapi.json"
python -c "import json;d=json.load(open('openapi.json'));
           print(sum(len(o) for o in d['paths'].values()))"

# matrice ticker (corps en fichier, code HTTP lu séparément)
for ep in profile quote ohlcv fundamentals fundamentals/long ratios \
          analyst-estimates recommendations earnings-surprises insiders \
          holders ownership-filings governance short-interest volatility \
          dividends-splits analyst-grades price-target earnings-calendar \
          news filings all peers; do
  for t in AAPL EOG RIO AIXA.DE ZZZZ; do
    curl -s --max-time 90 -o "bodies/$(echo $ep|tr / _)__$(echo $t|tr . _).json" \
         -w "$ep\t$t\t%{http_code}\t%{time_total}\t%{size_download}\n" \
         "$API/api/v1/ticker/$t/$ep"
  done
done

# période ignorée sur le chemin FMP
for p in 1mo 6mo 1y 5y max; do
  curl -s -o /dev/null -w "EOG  $p  %{size_download}\n" \
       "$API/api/v1/ticker/EOG/ohlcv?period=$p"
done
for p in 1y max; do
  curl -s -o /dev/null -w "AAPL $p  %{size_download}\n" \
       "$API/api/v1/ticker/AAPL/ohlcv?period=$p"
done

# absence d'authentification
curl -s -D - -o /dev/null "$API/api/v1/portfolio/transactions" | head -2

# état des sources
curl -s "$API/api/v1/health?deep=true"
```

Les corps complets des 130 réponses mesurées ne sont pas versionnés : ils
contiennent des cotations horodatées qui se périment. Les commandes ci-dessus
les régénèrent.

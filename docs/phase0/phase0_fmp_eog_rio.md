# Phase 0 — Pourquoi FMP échoue sur EOG et RIO

Étude de faisabilité, **lecture seule**, aucun code écrit. Mesures du
**2026-08-20**, contre la production Railway et contre `financialmodelingprep.com`.

Le fait à expliquer : depuis la PR #33, FMP échoue sur EOG et RIO (quote,
price-target, analyst-estimates) alors qu'il répond sur AAPL, sans être en
panne. Trois PRs (#33, #36, #38) ont contourné le symptôme. On cherche la cause.

---

## 0. Résumé

**Le cadrage était trop étroit.** Ce n'est pas « FMP échoue sur EOG et RIO ».
C'est **FMP ne répond que pour une petite liste fixe de symboles**, et EOG et
RIO n'en font pas partie — comme 31 des 65 titres notoires testés, et comme
**la totalité des 37 titres d'un échantillon non choisi**.

Établi par mesure, sans ambiguïté :

| Fait | Statut |
|---|---|
| Le comportement est **déterministe** par symbole | ✅ mesuré (3 passes + passe en ordre inversé) |
| Ce n'est **ni** un rate limit, **ni** une saturation de bande passante | ✅ écarté par la passe en ordre inversé |
| Ce n'est **ni** le secteur, **ni** la place, **ni** l'ADR, **ni** la capitalisation | ✅ écarté par contre-exemples |
| La clé est valide et le plan couvre ces symboles sur **`/stable/profile`** | ✅ mesuré — profil FMP servi pour 100 % des tickers testés |
| L'exception levée est **`SourceUnavailableError`**, pas `DataIncompleteError` | ✅ mesuré indirectement (sonde décrite en §5) |
| Le mécanisme exact côté FMP (403 ? 200 + `Error Message` ?) | ❌ **non déterminé** — exige la clé de prod ou les logs Railway |

**Ce qui ne dépend PAS du mécanisme restant** : la condition est **permanente
et propre au symbole**. Elle ne se résoudra pas en retentant. Le 503 actuel est
donc faux quelle que soit l'hypothèse retenue, et doit devenir un **404
`data_unavailable`**. C'est le correctif proposé en §7.

---

## 1. Ce qui n'a pas pu être mesuré, et pourquoi

Les étapes 1, 2 et 6 du cadrage — curl direct de l'API FMP avec la clé de
prod, et lecture des logs Railway — **n'ont pas pu être exécutées** :

```
.env local          -> DATABASE_URL seul, aucune clé FMP
env du shell        -> aucune variable FMP
railway (CLI)       -> absent de la machine
gh secret list      -> vide
```

FMP ne propose pas de clé `demo` :

```
curl "https://financialmodelingprep.com/stable/quote?symbol=EOG"                 -> HTTP 401
curl "https://financialmodelingprep.com/stable/quote?symbol=AAPL&apikey=demo"    -> HTTP 401
curl "https://financialmodelingprep.com/stable/quote?symbol=EOG&apikey=demo"     -> HTTP 401

{"Error Message": "Invalid API KEY. Feel free to create a Free API Key or visit
 https://site.financialmodelingprep.com/faqs?search=why-is-my-api-key-invalid ..."}
```

`/api/v1/health?deep=true` n'aide pas non plus : il ping FMP sur `AAPL` **en
dur**, et n'expose que `{ok, latency_ms}` — ni le ticker choisi, ni la raison.

Tout ce qui suit est donc mesuré **à travers notre propre API**, où le champ
`source` de l'enveloppe dit laquelle des sources a effectivement répondu. C'est
une observation indirecte mais fidèle : `source: "fmp"` signifie que FMP a
répondu, `source: "yfinance"` que FMP a échoué et que la chaîne est descendue.

---

## 2. Le comportement est déterministe, et suit le symbole

**Trois passes successives sur 16 tickers** — résultat identique aux trois, sur
les 16 :

```
TICKER  run1      run2      run3
AAPL    fmp       fmp       fmp
EOG     yfinance  yfinance  yfinance
XOM     fmp       fmp       fmp
COP     yfinance  yfinance  yfinance
RIO     yfinance  yfinance  yfinance
SONY    fmp       fmp       fmp
CAT     yfinance  yfinance  yfinance
...                                    (aucune variation)
```

Objection à lever : le TTL `quote` est de 60 s, et **seuls les succès sont mis
en cache** (`_get` ne met en cache qu'après avoir rendu la donnée). Trois passes
rapprochées pouvaient donc n'être que trois lectures du même cache.

**Passe de contrôle, ordre inversé, après 70 s d'attente :**

```
UL     yfinance      <- interrogé EN PREMIER, échoue quand même
TM     yfinance
SLB    yfinance
KO     fmp
VOXR   yfinance
NEE    yfinance
CAT    yfinance
SONY   fmp
BHP    yfinance
RIO    yfinance
COP    yfinance
CVX    fmp
XOM    fmp
EOG    yfinance
MSFT   fmp
AAPL   fmp           <- interrogé EN DERNIER, réussit quand même
```

**L'échec suit le symbole, pas la position dans la séquence.** Un rate limit
par minute ou une saturation de bande passante produiraient l'inverse : les
premiers appels passeraient, les suivants tomberaient. **Hypothèses « rate
limit » et « quota de bande passante » écartées.**

---

## 3. Le motif n'est pas celui qu'on cherchait

65 titres notoires testés : **34 servis par FMP, 31 non**.

```
FMP RÉPOND (34)
  AAPL MSFT GOOGL AMZN NVDA META TSLA JPM BAC GS XOM CVX SONY ROKU ETSY
  GE BA KO PEP WMT DIS INTC AMD V UNH JNJ CSCO NFLX ADBE COST PFE T VZ NKE

FMP NE RÉPOND PAS (31)
  EOG COP SLB OXY PSX MPC CAT NEE VOXR
  RIO BHP SHEL BP AZN NVS TM UL
  MA HD PG MRK ORCL CRM MCD IBM LLY AVGO QCOM TXN PYPL SBUX
```

Chaque hypothèse « métier » a son contre-exemple dans les données :

| Hypothèse | Contre-exemple mesuré |
|---|---|
| Secteur énergie exclu | EOG, COP, SLB, OXY, PSX, MPC échouent — mais **XOM et CVX répondent** |
| ADR / émetteur étranger exclu | RIO, BHP, SHEL, BP, AZN, NVS, TM, UL échouent — mais **SONY répond** (ADR japonais, NYSE) |
| Petites capitalisations exclues | **ROKU et ETSY répondent**, alors que **MA, HD, PG, MRK, ORCL, LLY, AVGO échouent** — toutes des méga-capitalisations |
| Place de cotation | NYSE et NASDAQ sont présents **des deux côtés** |
| Indice de référence | **CAT est dans le Dow Jones** et échoue ; COP, NEE, ALL, ALGN sont dans le S&P 500 et échouent |

**Le profil FMP ne sépare pas les deux groupes non plus.** Comparaison des
champs de `/stable/profile` (qui, lui, répond pour tous) :

```
TIC   FMP  exchange  country  currency  isEtf  isFund  isActivelyTrading  isAdr
AAPL  OK   NASDAQ    US       USD       False  False   True               False
XOM   OK   NYSE      US       USD       False  False   True               False
SONY  OK   NYSE      JP       USD       False  False   True               True
EOG   KO   NYSE      US       USD       False  False   True               False
COP   KO   NYSE      US       USD       False  False   True               False
CAT   KO   NYSE      US       USD       False  False   True               False
RIO   KO   NYSE      GB       USD       False  False   True               True
VOXR  KO   NASDAQ    US       USD       False  False   True               False
NEE   KO   NYSE      US       USD       False  False   True               False
```

XOM et EOG sont indiscernables sur tous ces champs. L'un passe, l'autre non.

---

## 4. Le fait qui reformule le problème : l'échantillon non choisi

Les 65 titres ci-dessus ont été **choisis par moi**, donc biaisés vers les
grandes valeurs connues. Contrôle sur un échantillon que je n'ai pas choisi —
deux tranches consécutives de l'univers du screener :

**Tranche 1 (offset 300) — 25 symboles, `AL*` :**

```
ALF ALFUU ALFUW ALG ALGM ALGN ALGS ALGT ALHC ALIS ALISR ALISU ALIT ALK
ALKT ALL ALL-PB ALL-PH ALL-PI ALLO ALLR ALLY ALL^B ALL^H ALL^I

  -> fmp = 0 / 25
```

**Tranche 2 (offset 1500) — 12 symboles, `CM*` :**

```
CMCSA CMCT CMCTP CMD CME CMG CMI CMO-PE CMP CMPI CMPOW CMRA

  -> fmp = 0 / 12
```

**0 sur 37.** Et pas seulement des obscurités : **ALL** (Allstate, S&P 500),
**ALGN** (Align Technology, S&P 500), **ALK** (Alaska Air), **ALLY** (Ally
Financial), **CMCSA** (Comcast, méga-capitalisation), **CME**, **CMG**
(Chipotle), **CMI** (Cummins) — toutes des valeurs américaines majeures.

> **C'est le résultat central de cette Phase 0.** Le problème n'est pas « FMP
> échoue sur EOG et RIO ». C'est **FMP ne répond que pour une petite liste
> fixe**, dont EOG et RIO sont absents comme l'immense majorité de l'univers.
> Le cadrage initial décrivait deux symptômes visibles parce que ce sont deux
> lignes du portefeuille — pas parce qu'ils sont particuliers.

L'ensemble qui passe (34 identifiés, sans doute quelques dizaines au total)
ressemble à une **liste d'exemples** : les noms qu'on met dans une
documentation. La présence de ROKU et ETSY à côté de l'absence de MA, HD, PG,
IBM et MCD est incompatible avec tout classement par taille, secteur ou indice,
mais parfaitement compatible avec une liste figée à la main.

---

## 5. Quelle exception est levée, et par quelle porte

`app/services/fmp.py::_get` traduit ainsi (lecture du code, lignes 42-99) :

| Condition FMP | Exception levée | HTTP final |
|---|---|---|
| `api_key is None` | `SourceUnavailableError("clé absente")` | 503 |
| erreur réseau `httpx.RequestError` | `SourceUnavailableError` | 503 |
| **HTTP 429** | `RateLimitError` | 503 |
| **HTTP 401 / 403** | `SourceUnavailableError("clé invalide")` | 503 |
| **HTTP 404** | `TickerNotFoundError` | 404 |
| **HTTP ≥ 500** | `SourceUnavailableError("HTTP {code}")` | 503 |
| corps non JSON | `SourceUnavailableError("réponse non JSON")` | 503 |
| **`{"Error Message": ...}`** | `SourceUnavailableError(message)` | 503 |
| **liste vide `[]`** | `DataIncompleteError` | 404 |

**Comment savoir laquelle se déclenche sans lire les logs.** Depuis la PR #38,
`/analyst-estimates` est FMP-seul et **son code HTTP encode directement la
classe d'exception** :

- `DataIncompleteError` ou `TickerNotFoundError` → **404 `data_unavailable`**
- `SourceUnavailableError` ou `RateLimitError` → **503**

C'est une sonde involontaire, créée par le correctif de #38. Résultat sur 22
tickers :

```
TICKER  quote      analyst-estimates
AAPL    fmp        200
MSFT    fmp        200
XOM     fmp        200
...
EOG     yfinance   503
COP     yfinance   503
CAT     yfinance   503
RIO     yfinance   503
VOXR    yfinance   503
...                             (corrélation parfaite, 22/22)
```

**Conclusion : `SourceUnavailableError` (ou `RateLimitError`), pas
`DataIncompleteError`.** FMP ne rend donc **pas** une liste vide. Il rend soit
un statut d'erreur, soit un corps `Error Message`.

**Le rate limit étant écarté au §2**, et `RateLimitError` ne pouvant venir que
d'un HTTP 429 — qui serait positionnel, pas per-symbole — il reste
`SourceUnavailableError`.

### L'asymétrie qui restreint encore les candidats

```
TICKER  quote     profile   ratios    fundamentals  news
AAPL    fmp       fmp       yfinance  yfinance      finnhub
EOG     yfinance  fmp       yfinance  yfinance      finnhub
RIO     yfinance  fmp       yfinance  yfinance      finnhub
VOXR    yfinance  fmp       yfinance  yfinance      finnhub
```

`/stable/profile` **répond pour EOG, RIO, COP, CAT, VOXR** — les mêmes symboles
qui échouent sur `/stable/quote`. Donc, avec la même clé et le même compte :

- la clé n'est **pas** invalide → un 401/403 portant sur *l'authentification*
  est exclu ;
- FMP **connaît** ces symboles ;
- la restriction est **par couple (endpoint, symbole)**, pas par symbole seul.

À noter au passage, hors périmètre mais mesuré : **`/ratios` et
`/fundamentals` sortent en yfinance pour TOUS les tickers, AAPL compris.** Ces
deux endpoints FMP ne répondent plus du tout. C'est un second symptôme, sans
doute de la même cause, qu'aucune PR n'a relevé jusqu'ici.

---

## 6. Documentation FMP — ce qu'elle dit, et ce qu'elle ne dit pas

`site.financialmodelingprep.com` **refuse les requêtes automatisées** (HTTP 403
sur `/developer/docs/stable/quote` et sur `/developer/docs/changelog`). Ce qui
suit vient de la recherche web, pas de la page d'origine — à traiter comme une
piste, pas comme une mesure.

Le **changelog 2026** de FMP porte une entrée qui colle exactement au
symptôme :

> « The API access system was refactored to better align endpoints and
> parameters with your plan — fixing past inconsistencies and **clarifying
> previously unenforced limitations**. »

« Previously unenforced limitations », c'est-à-dire : *des restrictions qui
existaient dans les conditions du plan mais n'étaient pas appliquées, et qui le
sont désormais*. Cela expliquerait pourquoi le dépôt a fonctionné pendant des
mois avec ces mêmes appels, et pourquoi la bascule a été observée à l'époque de
la PR #33 sans changement de notre côté.

En revanche, **aucune source consultée ne documente la liste des symboles
couverts par plan**, et une source secondaire affirme même l'inverse (« no
symbols limit on the free plan »). Nos mesures — 0/37 sur un échantillon non
choisi — la contredisent frontalement. La documentation publique ne permet pas
de trancher.

---

## 7. Hypothèses restantes, et ce qui les départage

Une seule question reste ouverte : **quelle réponse HTTP exacte FMP renvoie**
pour un symbole hors liste. Deux candidats, tous deux compatibles avec
l'intégralité des mesures :

| # | Hypothèse | Mécanisme dans `_get` | Ce qui la confirmerait |
|---|---|---|---|
| **A** | FMP rend **HTTP 200** avec `{"Error Message": "..."}` nommant le plan | branche `"Error Message"` → `SourceUnavailableError(message)` | Le log prod porte `FMP a retourné une erreur (endpoint=/stable/quote) : <message>` |
| **B** | FMP rend **HTTP 403** (plan/couverture) | branche `401/403` → `SourceUnavailableError("clé invalide")` | Le log prod porte `Source fmp indisponible : clé invalide` |

Les deux produisent le même 503, d'où l'impossibilité de les départager depuis
l'extérieur.

**Une seule commande tranche.** À exécuter par Daoudi, avec la clé de prod :

```bash
curl -s -D - "https://financialmodelingprep.com/stable/quote?symbol=EOG&apikey=$FMP_API_KEY"
curl -s -D - "https://financialmodelingprep.com/stable/quote?symbol=AAPL&apikey=$FMP_API_KEY"
```

`-D -` écrit les en-têtes **avant** le corps : le statut ne peut pas être coupé
par une troncature de sortie. Le contraste entre les deux réponses donne la
réponse en une lecture.

À défaut, les logs Railway du service back portent déjà l'information : filtrer
sur `Source fmp indisponible` ou sur `FMP a retourné une erreur`.

**Hypothèse C, écartée mais mentionnée pour mémoire** : « FMP a retiré ces
symboles de sa couverture ». Incompatible avec `/stable/profile`, qui les sert
tous.

---

## 8. Correctif minimal proposé

### 8.1 Le 503 doit devenir un 404 `data_unavailable` — et cela ne dépend pas de l'hypothèse restante

La doctrine du dépôt est explicite (`_require_us_coverage`) :

> « 404 plutôt que 503 : […] la ressource n'existe pas et n'existera pas. Un
> 503 annonce une panne passagère et invite au retry — React Query en fait
> trois côté front, pour une réponse qui ne changera jamais. »

C'est exactement le cas ici : la condition est **permanente** (mesurée stable
sur quatre passes, dont une en ordre inversé) et **propre au symbole**. Aucun
retry ne la résoudra. Que FMP réponde 403 ou 200 + `Error Message`, la
sémantique métier est la même : **ce titre n'est pas couvert par notre plan**.

Trois causes de 404 existent déjà, avec trois étiquettes machine distinctes
(`out_of_coverage`, `data_unavailable`, `detail` nu). Celle-ci se range sous
**`data_unavailable`**, comme `/peers` et comme `/analyst-estimates` le fait
déjà pour le chemin non-US.

### 8.2 Diff estimé

| Fichier | Nature | Lignes |
|---|---|---|
| `app/services/fmp.py` | Nouvelle exception `PlanCoverageError` (ou réutilisation de `DataIncompleteError`), levée sur le motif de refus de plan — 403 et/ou `Error Message` reconnaissable. **Le motif exact ne peut être écrit qu'après la mesure du §7.** | ~15 |
| `app/exceptions.py` | Déclaration de l'exception si nouvelle | ~6 |
| `app/routes/ticker.py` | `/analyst-estimates` : ajouter la nouvelle exception à la branche 404 | ~2 |
| `app/routing.py` | `try_sources` : traiter la nouvelle exception comme un échec de source qui **n'empêche pas** le fallback (comportement actuel conservé) | ~4 |
| `tests/` | Cas : refus de plan → 404 `data_unavailable` ; panne réelle (5xx, réseau) → **toujours 503** | ~50 |

**≈ 75 lignes, dont deux tiers de tests.**

**Le garde-fou à ne pas perdre.** Le piège de ce correctif est d'élargir la
branche 404 à tous les `SourceUnavailableError` de FMP — ce qui ferait annoncer
« ce titre n'existe pas » pendant une vraie panne FMP. C'est précisément la
confusion que la PR #38 avait pris soin d'éviter. **Le motif doit être étroit**,
adossé au message ou au statut mesuré, exactement comme
`_get` distingue déjà « Legacy Endpoint » du reste.

### 8.3 Conséquence côté front

Oui, **le front pourra retirer son interception 503** dans
`fetchTickerAnalystEstimates` (`src/lib/api.js`), ajoutée en PR front #36
précisément parce que ce 503 était le régime réel sur EOG et RIO. Restera la
seule interception 404 `data_unavailable`, qui est le contrat annoncé.

À faire **après** le correctif back et **pas avant** : tant que la prod rend
503, retirer l'interception ferait réapparaître un bandeau d'incident et trois
retries sur les deux lignes principales du portefeuille.

Le champ `degraded` du front, qui distingue « FMP n'a pas répondu » de « FMP ne
couvre pas ce titre », deviendra sans objet — les deux cas fusionnent en un
seul, et le message pourra redevenir unique.

### 8.4 Ce que ce correctif ne règle pas

- **`/ratios` et `/fundamentals` ne passent plus jamais par FMP**, AAPL compris
  (§5). Même cause probable, symptôme distinct, non couvert par ce correctif.
- **La couverture FMP est marginale** : 0/37 sur un échantillon non choisi. Le
  vrai sujet n'est pas le code HTTP, c'est de savoir si FMP mérite encore sa
  place en tête des chaînes de routing. Poser la question est un chantier à
  part — mais la réponse commence par le tableau du §4.

---

## 9. Ce qui reste à faire, dans l'ordre

1. **Une mesure** (§7) : deux `curl` avec la clé de prod, ou un filtre dans les
   logs Railway. C'est la seule chose qui manque pour écrire le motif exact.
2. **Le correctif back** (§8.2), ~75 lignes.
3. **Le nettoyage front** (§8.3), après déploiement du back.
4. **Décision de fond** (§8.4) : la place de FMP dans `_US_ROUTING` et
   `ROUTING_POLICY`, au vu d'une couverture mesurée à 0/37 hors valeurs
   vedettes.

---

## Annexe — inventaire des mesures

| # | Mesure | Volume |
|---|---|---|
| 1 | Source servie par `/quote`, titres notoires | 65 symboles |
| 2 | Idem, trois passes de contrôle | 16 symboles × 3 |
| 3 | Idem, passe en ordre inversé après 70 s | 16 symboles |
| 4 | Idem, échantillon non choisi (screener, offsets 300 et 1500) | 37 symboles |
| 5 | Corrélation `/quote` ↔ code HTTP de `/analyst-estimates` | 22 symboles |
| 6 | Source servie par famille (quote/profile/ratios/fundamentals/news) | 7 symboles × 5 |
| 7 | Champs discriminants du profil FMP | 10 symboles × 11 champs |
| 8 | FMP en direct, sans clé et avec `demo` | 3 requêtes |

**Total : 102 symboles distincts interrogés**, aucune donnée inventée.

Sources documentaires consultées :
[Changelog FMP](https://site.financialmodelingprep.com/developer/docs/changelog) ·
[Plans tarifaires FMP](https://site.financialmodelingprep.com/pricing-plans) ·
[FAQ FMP](https://site.financialmodelingprep.com/faqs) ·
[FMP API Review 2026 — Find My Moat](https://www.findmymoat.com/tools/financial-modeling-prep-fmp)

# D296 — d'où viennent les 5,3 requêtes d'une quote enrichie

D292 a mesuré le total : **48 requêtes HTTP pour les 9 symboles** de
`/macro-context`, donc `(48 − 8) / 2 = 20 s` sous le budget Yahoo
(`YAHOO_RATE_LIMIT_PER_SEC = 2.0`, rafale 8), pour une passerelle qui abandonne
vers 24 s. La file demandait, avant tout cron de réchauffage, de **compter les
requêtes de la piste (a)** — lire moins par symbole. Ce document est ce compte.

Rejouable : `python -m scripts.measure_d296_requetes_par_symbole` relit les deux
gels (`d296-requetes-par-symbole.json`, `d296-champs-lus.json`) ; `--fetch` et
`--champs` les reprennent sur le réseau, par le vrai limiteur (le budget n'est
pas desserré pour mesurer). Mesuré le 2026-12-29 vers 02:03 UTC depuis le
poste, yfinance 0.2.66, un mardi, marchés ouverts.

## Le critère, posé avant d'écrire une ligne de correctif

La piste (a) **suffit** si, à cache froid, la route seule tombe sous **12 s
théoriques** — la moitié de la passerelle, parce que le limiteur est PARTAGÉ :
la page Marchés qui charge en même temps (13 indices, 9 matières, 10 devises)
puise dans le même seau. Au-dessus, le cron de réchauffage (go de Daoudi du
2026-12-27) reste nécessaire. Et une requête ne s'enlève que si le **payload
servi reste identique** : le cache par symbole de D292 est partagé avec les
snapshots de la page Marchés.

## Le compte, requête par requête

Chaque requête est attribuée à la ligne de `yfinance_service.py` qui l'émet.

| étape | ligne | indice | contrat à terme |
|---|---|---:|---:|
| historique `1y` / `1d` du symbole | `:1909` | 1 | 1 |
| `history_metadata` → **re-télécharge** `5d` / `1h` | `:1918` | 1 | 1 |
| `.info` → `quoteSummary` (5 modules) | `:2027` | — | 1 |
| `.info` → `v7/finance/quote` | `:2027` | — | 1 |
| `.info` → `fundamentals-timeseries` (premier passage seulement) | `:2027` | — | 1 |
| historique `1y` du contrat coté | `:2033` | — | 1 |
| `history_metadata` du contrat → `5d` / `1h` | `:2034` | — | 1 |
| **par symbole** | | **2** | **7** (6 ensuite) |

Plus **un** `getcrumb` par session. Total : **49 requêtes au premier passage,
42 au second** sur la même session (3 indices × 2 + 6 contrats × 7, ou × 6), pour
**20,8 s et 21,0 s** mesurées. Le second passage part d'un seau vide, donc
`42 / 2 = 21,0 s` ; le premier profite de la rafale, `(49 − 8) / 2 = 20,5 s`.
**Le modèle du limiteur tombe à la seconde, comme à D292.** Le « 5,3 par
symbole » était une moyenne de deux populations : un indice coûte 2, un
contrat à terme 7.

### Le commentaire D59 est faux sur ce chemin

`_sync_fetch_market_history` porte : « la cotation officielle vient des
métadonnées, que `fast_info.currency` téléchargeait déjà (requête `5d`/`1h`) —
la lire ici ne coûte aucune requête de plus ». Mesuré : **elle en coûte une**,
par symbole et par contrat, **15 sur 49**. yfinance 0.2.66
(`scrapers/history.py:537`) re-télécharge `5d`/`1h` dès que `tradingPeriods`
manque aux métadonnées, et un historique quotidien ne les porte jamais.

## Ce que chaque requête apporte au payload

`d296-champs-lus.json` compare, champ par champ, ce que les étapes LISENT.

**1. La `5d`/`1h` du symbole n'est PAS superflue.** Sur les 9 symboles, la
seule différence avec les métadonnées de la `1y` est **`previousClose`, absent
de la `1y` 9 fois sur 9** (`regularMarketPrice`, l'heure, le fuseau, le type et
la devise y sont). Or la veille fait la variation servie. L'enlever, c'est
recalculer la veille autrement — changer le payload. **Gardée.**

**2. `.info` télécharge ~100 champs pour en lire deux, et ils viennent d'UNE
requête.** `underlyingExchangeSymbol` et `expireIsoDate` sont dans la réponse
`v7/finance/quote` **6 fois sur 6**, et dans `quoteSummary` **0 fois sur 6**.
La `quoteSummary` et la série `fundamentals-timeseries` (qu'yfinance tire pour
un `trailingPegRatio` qu'un contrat à terme n'a pas) ne portent rien que le
payload lise. **Retirables à payload identique : 1 à 2 requêtes par contrat,
6 à 12 par chargement.**

**3. La `5d`/`1h` du contrat ne sert qu'au contrôle D148** (« le contrat
nommé est-il celui qui est coté ? », veille OU cours à 0,02 %). Les
métadonnées de la `1y` du contrat portent le cours ; au relevé, le contrôle
par le seul cours passe **6 fois sur 6** (écarts 0 à 0,1 $ sur l'or, sous la
tolérance). **Mais c'est une mesure d'un mardi, marchés ouverts** : le bras
« veille » existe peut-être pour les heures où cours du continu et cours du
contrat ne sont pas relevés à la même minute. Retirable — **6 requêtes** — seulement
après la même mesure un samedi et un dimanche soir, avant la réouverture.

## Ce que la piste (a) peut rendre

| scénario | requêtes à froid | attente théorique |
|---|---:|---:|
| aujourd'hui | 49 | 20,5 s |
| (a-1) `v7` seul au lieu de `.info` | 37 | **14,5 s** |
| (a-1) + (a-2) cours de la `1y` pour le contrat | 31 | **11,5 s** |

**Verdict au critère :** (a-1) seule ne suffit pas (14,5 s > 12 s) ; (a-1) et
(a-2) ensemble passent juste (11,5 s), **sur la route seule**. Un chargement
simultané de la page Marchés à froid reste au-dessus quoi qu'il arrive : le
seau est commun. **Le cron de réchauffage n'est donc ni écarté ni nécessaire
aujourd'hui** : il se décide après (a-1) et (a-2), en relisant en production la
durée d'un premier appel à froid.

## Ce que ce lot ne fait pas

- **Aucune ligne dans `app/`** (à la Phase 0 ; (a-1) livrée plus bas). Le correctif (a-1) touche `_listed_contract`,
  dont les refus sont nommés et servis (`futures_contract_refusal`, D149) : lire
  `v7` par une méthode privée d'yfinance (`_quote._fetch_additional_info`)
  avale les `HTTPError` en `None` (`scrapers/quote.py:598-602`), donc une panne
  sortirait en `contract_not_named` — un refus qui accuse la source d'un champ
  manquant au lieu de dire qu'elle n'a pas répondu. Le nom du refus doit rester
  juste : c'est un lot à part, avec ses tests.
- **Pas de lecture groupée** (une `v7` pour les six contrats) : elle couperait le
  cache par symbole de D292, partagé avec la page Marchés.
- **Le budget ne se desserre pas.**

## D296-a1, relevé avant et après le correctif (2026-12-29, 03:03 et 03:06 UTC)

`_listed_contract` lit la `v7` du seul symbole par `ticker._data.get_raw_json`
(le jeton d'yfinance, la session du service, donc son limiteur), au lieu de
`.info`. Deux gels sur le réseau, à trois minutes d'écart, même poste :

    python -m scripts.measure_d296_requetes_par_symbole --gel d296-requetes-avant-a1.json
    python -m scripts.measure_d296_requetes_par_symbole --gel d296-requetes-apres-a1.json

| | passage 1 (froid) | passage 2 | par contrat |
|---|---:|---:|---:|
| avant | 49 | 42 | 7, puis 6 |
| après | **37** | **36** | **5**, puis 5 |

**37 : la prévision de la Phase 0, à la requête près.** Attente théorique à
froid `(37 − 8) / 2 = 14,5 s`, encore au-dessus du critère de 12 s : D296-a2
reste nécessaire. Le contrat servi (`closes_basis`, `futures_contract` avec son
échéance, `futures_contract_refusal`) est **identique sur les 18 lignes** (six
contrats, deux passages).

**Le défaut qu'aucun test n'a vu.** Le premier relevé après correctif est sorti
à 19 requêtes, et les six contrats en `contract_read_error:AttributeError` : le
code lisait `ticker.symbol`, qu'un `yf.Ticker` n'a pas (son symbole est
`.ticker`). Les 41 tests étaient verts, parce que le faux objet portait
`.symbol`. Le faux n'a plus que `.ticker`, et son `.symbol` lève.

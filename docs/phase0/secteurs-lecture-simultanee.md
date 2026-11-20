# D22-0 — les onze secteurs Yahoo, lus en même temps ou l'un après l'autre

Dette D22 (`docs/chantiers.md`) : `front#115` a mesuré le 2026-11-20 que les
onze secteurs Yahoo, lus **simultanément** comme le fait
`/markets/sector-performance`, rendent une partie de refus (0, 5 et 5 sur 11
sur le poste, 7 sur 11 en production), alors que lus un par un les onze
répondent. La règle de `#401` (un poids n'est servi que si les onze secteurs
répondent) retire alors les onze poids. Ce document fixe la mesure **avant**
la lecture (§0 à §3, commités seuls), puis en rend le résultat (§4).

## 0. Ce que le code fait aujourd'hui, relu avant de mesurer

- la route lit d'abord les onze séries d'ETF (`_etf_series`, par
  `YFinanceService`, en `asyncio.gather`), **puis** les onze secteurs
  (`YahooDiscoveryService.get_sector`, en `asyncio.gather`, chacun dans un fil
  par `asyncio.to_thread`) ;
- `get_sector` ne lève jamais : une panne rend `None`, journalisée, **non
  mise en cache** ; un secteur lu est mis en cache 24 h
  (`CACHE_TTL["yahoo_sectors"]` = 86 400 s). Les onze expirent donc ensemble,
  et la première lecture du jour repaie les onze ;
- yfinance 0.2.66 tient **un seul** état de connexion pour tout le processus
  (`YfData`, singleton : une session, un cookie, un « crumb »). Chaque
  `yf.Sector(key, session=…)` y **remplace** la session par celle du service
  appelant ; `YFinanceService` et `YahooDiscoveryService` ont chacun la leur.
  Hypothèse, **non vérifiée et que cette mesure ne tranche pas** : onze fils
  qui demandent un crumb en même temps, sur une session qui vient de changer,
  se gênent. La mesure ne choisit pas une cause, elle choisit une lecture ;
- `/markets/sectors` (`get_all_sectors`) lit déjà les onze **l'un après
  l'autre**.

## 1. Ce qui est mesuré

Une **manche** rejoue la route telle quelle, sans cache (`Cache()` non
connecté, donc chaque lecture va chez Yahoo) : les onze séries par
`app.routes.discovery._etf_series`, en `gather`, puis les onze secteurs par
`YahooDiscoveryService._fetch_sector_sync` (le code de production moins le
cache), selon l'un de quatre **modes** :

| mode | lecture des onze secteurs |
|---|---|
| `simultane` | onze fils en même temps — la route d'aujourd'hui |
| `borne3` | au plus trois en même temps (`asyncio.Semaphore(3)`) |
| `borne2` | au plus deux en même temps |
| `sequentiel` | l'un après l'autre |

Les deux services sont construits **une fois** pour toute la séance, comme dans
le processus de production. Cinq manches par mode, soit vingt manches ; l'ordre
des modes tourne d'un cran à chaque cycle (le mode `k` du cycle `c` est
`MODES[(k + c) % 4]`), pour qu'aucun mode ne soit toujours le premier ou le
dernier ; trois secondes de pause entre deux manches.

Relevé par manche : pour chaque secteur, `ok` (dictionnaire rendu), `none`
(yfinance rend un aperçu vide) ou `exception` (classe et 200 premiers
caractères du message) ; le nombre de messages du journal `yfinance` qui
contiennent `401` pendant l'étape des secteurs ; le nombre de séries servies ;
la durée de l'étape des séries et celle de l'étape des secteurs, en secondes.

## 2. Critères, fixés avant la lecture

- **C1 — le défaut se reproduit** : en `simultane`, au moins une manche sur cinq
  a au moins un secteur refusé (`none` ou `exception`). Sinon : verdict
  `non_reproduit`, aucune lecture n'est choisie sur cette séance, D22 reste
  ouverte avec la sonde à rejouer.
- **C2 — la simultanéité est en cause** : `sequentiel` rend onze secteurs sur
  onze dans cinq manches sur cinq. Sinon : la lecture un par un ne suffit pas,
  aucune borne n'est choisie, et la cause se cherche ailleurs.
- **C3 — la lecture choisie** : parmi `borne3`, `borne2`, `sequentiel`, dans
  cet ordre, la **première** qui rend onze sur onze dans cinq manches sur cinq
  **et** dont la manche entière (séries + secteurs) dure au plus **15 s en
  médiane** et **moins de 20 s au pire**. 20 s est le délai du client du front
  (`depot-front/src/lib/api.js`, `timeout: 20000`) sur la route entière ; 15 s
  laisse un quart de marge. Le délai interne du MCP (30 s,
  `app/mcp_server.py`) est plus large et ne borne donc rien de plus.
- **Ce qui ne bouge pas, quel que soit le verdict** : la règle de `#401` (un
  poids seulement si les onze répondent et que la bijection `top_etfs` tient),
  les performances (elles ne dépendent pas des poids), le cache de 24 h.

## 2 bis. Amendement du 2026-11-20, après la première lecture et avant la seconde

La première lecture (§4.1) n'a vu de refus que dans **la toute première
manche du processus** — un `simultane`, tombé premier par la rotation. L'état
que §1 ne faisait pas varier est donc l'état **à froid** : un processus neuf,
sans cookie ni crumb, celui que la production retrouve après chaque
redéploiement. `borne3`, `borne2` et `sequentiel` n'y ont jamais été exposés :
choisir `borne3` sur cette seule lecture serait choisir sans preuve. Cet
amendement est commité avant la seconde lecture.

- **Manche à froid** : la même manche que §1 (séries puis secteurs), mais
  chacune dans **un processus Python neuf**, qui construit ses services, joue
  une manche et sort. Cinq manches à froid par mode, ordre tournant comme en
  §1, trois secondes entre deux processus.
- **C1 bis** : en `simultane`, au moins une manche à froid sur cinq a un
  secteur refusé. Sinon `non_reproduit` à froid non plus.
- **C2 bis** : `sequentiel` rend onze sur onze dans cinq manches à froid sur
  cinq.
- **C3 bis — remplace C3 pour le choix** : parmi `borne3`, `borne2`,
  `sequentiel`, dans cet ordre, la première qui tient onze sur onze dans **cinq
  manches à froid sur cinq ET cinq manches à chaud sur cinq** (§4.1), avec les
  mêmes bornes de durée (médiane ≤ 15 s, pire < 20 s), mesurées sur les
  manches à froid (elles portent le coût de l'import et de la poignée de main).

## 3. Rejouer

```
.venv/Scripts/python -m scripts.measure_secteurs_simultanes --fetch
.venv/Scripts/python -m scripts.measure_secteurs_simultanes --fetch-cold
.venv/Scripts/python -m scripts.measure_secteurs_simultanes
```

`--fetch-cold` (ajouté par §2 bis) joue chaque manche dans un processus neuf et
écrit `docs/phase0/secteurs-lecture-simultanee-froid-gel.json`.

`--fetch` lit Yahoo (poste seulement : le cloud est refusé au `CONNECT`) et
écrit le gel `docs/phase0/secteurs-lecture-simultanee-gel.json` ; sans
`--fetch`, la sonde relit le gel, applique C1 à C3 et écrit
`docs/phase0/secteurs-lecture-simultanee.json`. Gel absent : sortie 3, rien
d'écrit.

## 4. Résultat

### 4.1 Première lecture — un seul processus (à chaud)

Lue sur le poste le 2026-11-20 de 00:44 à 00:46 UTC, yfinance 0.2.66, vingt manches.

| mode | secteurs lus par manche | médiane (s) | pire (s) | messages « 401 » |
|---|---|---|---|---|
| `simultane` | 9, 11, 11, 11, 11 | 1,71 | 2,85 | 2 |
| `borne3` | 11 ×5 | 2,09 | 2,54 | 0 |
| `borne2` | 11 ×5 | 2,16 | 2,21 | 0 |
| `sequentiel` | 11 ×5 | 3,29 | 3,42 | 0 |

Les deux refus (`healthcare`, `industrials`, aperçu vide) et les deux 401 sont
**tous dans la manche 0**, la première du processus. C1 et C2 passent ; C3
désignerait `borne3`, mais aucun mode autre que `simultane` n'a joué à froid :
d'où l'amendement §2 bis.

### 4.2 Seconde lecture — chaque manche dans un processus neuf (à froid)

Lue sur le poste le 2026-11-20 de 00:47 à 00:52 UTC, vingt processus, aucun en
échec. Médiane et pire sur la manche entière (séries + secteurs), import compris.

| mode | secteurs lus par manche | médiane (s) | pire (s) | messages « 401 » | secteurs refusés |
|---|---|---|---|---|---|
| `simultane` | 1, 6, 9, 11, 6 | 2,59 | 3,49 | 22 | 22, sur 10 clés différentes |
| `borne3` | 10, 9, 11, 9, 9 | 2,72 | 4,72 | 7 | 7 : `basic-materials`, `communication-services`, `consumer-cyclical` |
| `borne2` | 10, 11, 11, 10, 10 | 3,61 | 3,72 | 3 | 3 : `basic-materials`, `communication-services` |
| `sequentiel` | 11 ×5 | **4,27** | **4,68** | 0 | 0 |

- Chaque refus est un aperçu **vide** (`none`), jamais une exception, et le
  nombre de messages « 401 » égale le nombre de refus, mode par mode (22, 7,
  3, 0) : ce sont bien les 401 de `front#115`.
- En `borne3` et `borne2`, les refus tombent **sur les premières clés** de
  `SECTOR_KEYS`, c'est-à-dire sur le premier lot parti en même temps : le défaut
  touche les lectures simultanées d'un processus qui n'a pas encore son crumb,
  et les suivantes passent. Cohérent avec l'hypothèse du §0, **sans la
  prouver** : rien ici n'isole le crumb du cookie ni de la session.
- À froid, `simultane` ne rend onze secteurs qu'une fois sur cinq : en
  production, c'est la première lecture après chaque redéploiement, et un
  redéploiement suit chaque fusion sur `main`.

### 4.3 Verdicts

| critère | verdict |
|---|---|
| C1 / C1 bis — le défaut se reproduit | **passe** / **passe** (2 refus à chaud, 22 à froid) |
| C2 / C2 bis — la lecture un par un tient | **passe** / **passe** (11 sur 11, 10 manches sur 10) |
| C3 — choix à chaud seul (remplacé) | `borne3` |
| **C3 bis — choix** | **`sequentiel`** : `borne3` (4 manches à froid sur 5 incomplètes) et `borne2` (3 sur 5) tombent ; `sequentiel` tient 5 sur 5 à froid et à chaud, médiane 4,27 s, pire 4,68 s, sous 15 s et 20 s |

## 5. Ce que D22-1 fera, et ce qu'elle ne fera pas

- `/markets/sector-performance` lit les onze secteurs **l'un après l'autre**,
  comme `/markets/sectors` le fait déjà ; les onze séries d'ETF restent lues en
  même temps (aucun refus mesuré sur elles : 11 séries servies dans les 40
  manches).
- **Prix** : la première lecture du jour (cache vide) coûte environ **1,7 s** de
  plus à froid (médiane 4,27 s contre 2,59 s) ; les 23 h 59 suivantes, les onze
  secteurs sortent du cache et rien ne change.
- **Ne bouge pas** : la règle de `#401` (un poids seulement si les onze
  répondent et que la bijection tient), les performances, le cache de 24 h.
- **Piste non mesurée, non retenue** : lire un premier secteur seul, puis les
  dix autres ensemble. Les refus de `borne2` et `borne3` tombant sur le premier
  lot la rendent plausible, mais elle gagnerait au plus 1,7 s une fois par jour,
  et elle n'a pas été mesurée.


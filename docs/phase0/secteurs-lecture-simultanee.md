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

## 3. Rejouer

```
.venv/Scripts/python -m scripts.measure_secteurs_simultanes --fetch
.venv/Scripts/python -m scripts.measure_secteurs_simultanes
```

`--fetch` lit Yahoo (poste seulement : le cloud est refusé au `CONNECT`) et
écrit le gel `docs/phase0/secteurs-lecture-simultanee-gel.json` ; sans
`--fetch`, la sonde relit le gel, applique C1 à C3 et écrit
`docs/phase0/secteurs-lecture-simultanee.json`. Gel absent : sortie 3, rien
d'écrit.

## 4. Résultat

À remplir après la lecture.

# D310-0 — compter les échecs des sources : ce que la mesure tranche

Mesuré le 2026-12-31 vers 16:40 UTC, hors réseau, par
`scripts/measure_d310_echecs_sources.py` (sortie `d310-echecs-sources.json`)
et un gel du MCP `health(deep=true)` (`d310-health-deep.json`). Rien de
production, rien dans `app/`.

## Ce que `/health` dit aujourd'hui d'un échec de source

**Rien.** Il nomme 7 sources (`fmp`, `yfinance`, `finnhub`, `fred`,
`twelvedata`, `ecb`, `eia`) et dit si leur clé est posée. Aucun compteur
d'appels ni d'échecs (M4). Le dépôt a **24 modules** qui construisent un client
`httpx` sortant (M1), et 11 fichiers touchent `curl_cffi`, yfinance,
edgartools (SEC) ou `urllib` (B3) : **18 des 24 modules httpx ne sont
nommés nulle part** dans `/health`, dont la SEC, l'OFR, la BRI, l'Eurostat.

La sonde `deep=true` interroge **AAPL en dur**, et **deux de ses sept « ok »
viennent d'un cache** (M5) : `yfinance` en **2,5 ms** (`get_info`, cache
`profile` de 7 jours, `yfinance_service.py:802`) et `eia` en **1 ms**
(`get_seasonal_history` relit Redis avant tout appel, `eia.py:273`). Un Yahoo
en panne depuis six jours y sort donc `ok: true`.

## Où compter

Les deux routeurs (`try_sources`, `try_sources_chain`) ne sont appelés qu'en
**9 endroits, dans 4 des 31 fichiers de routes** (M3) : le full-text SEC qui
a rendu 44 HTTP 500 sur 987 appels n'y passe pas. Compter dans les routeurs
ne verrait qu'une famille. **Le point de passage commun est le client
`httpx` de chaque module** : chacun est construit en **un seul endroit** (C1
passe, 24 sur 24), donc une instrumentation = une ligne par module.

Clé du compteur : **le module** (24 httpx, plus 11 fichiers hors httpx dont
`config.py` et `main.py` ; 35 au plus, borne 64, C2 passe),
pas l'hôte : les adresses vivent souvent dans `config.py` ou en f-string, la
lecture des littéraux n'en trouve que 13 (FMP et la SEC manquent).

**Piège mesuré (C5 échoue)** : avec httpx 0.28.1, `AsyncClient(transport=…)`
**abandonne le proxy d'environnement** (`HTTPS_PROXY`), que le client par
défaut honore. Le compteur doit donc envelopper le transport que httpx a
CHOISI (après construction, `_transport` et `_mounts`), jamais en fournir un.
Sinon le poste de Daoudi, ou toute session derrière un proxy, perd ses
sources sans erreur lisible.

## Un compteur en mémoire tient-il ?

**Oui pour un seul processus** (C3 : le `Procfile` lance uvicorn sans
`--workers`), donc un dictionnaire borné par module est cohérent.

**Non pour le surveillant** (C4 échoue). Chaque commit sur `main` redéploie et
remet la mémoire à zéro. Sur 14 jours (363 commits sur `main`), le temps entre
le dernier déploiement et le passage du `cron-watchdog` à 06:00 UTC fait en
médiane **0,79 heure** ; **10 jours sur 14 sous 12 heures**. Les fusions ont
lieu la nuit : à 06:00, un compteur en mémoire ne couvrirait souvent que les
dernières minutes, et un seuil y lirait « sain » faute d'appels.

## Décision

D310 se découpe :

- **D310-1** — le compteur en mémoire, servi dans `/health` sous un bloc
  `source_calls` : par module, `calls`, `failures` (exception de transport ou
  HTTP ≥ 500 ; 429 compté à part), `last_failure_at`, et **`since`**
  (démarrage du processus) pour qu'aucun taux ne se lise sans sa fenêtre. Une
  source jamais appelée depuis `since` sort `null`, pas `0`. Pose sur le
  transport choisi par httpx (C5). Hors httpx (yfinance, edgartools) : nommés
  `not_counted`, pas tus.
- **D310-2** — la persistance horaire (une ligne par heure et par module, table
  neuve donc `create_all` suffit), le seuil d'âge dans `freshness` et la
  lecture par le `cron-watchdog` : **les trois ou rien** (règle 3). Sans elle,
  C4 interdit d'alerter sur ce compteur.
- **D310-3** — la sonde profonde : dire `cached: true` quand la réponse sort
  d'un cache, ou appeler sans cache. Les deux « ok » trompeurs de M5 en
  relèvent.

Ce que la mesure ne dit pas : le taux d'échec réel par source. Il ne
s'obtiendra qu'avec D310-1 en production.

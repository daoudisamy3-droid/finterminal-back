# D304 — `/summary` et `/history` tiennent leur connexion pendant le réseau

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la décision.

**Les critères ne sont pas neufs.** Ce sont les quatre de D291
(`docs/phase0/d291-connexion-pendant-reseau.md`), appliqués à deux routes de plus.
Rien n'a été reposé pour l'occasion — et c'est le but d'avoir écrit des critères
une fois : la deuxième rencontre du même défaut ne se rediscute pas.

## Le point de départ, mesuré en PRODUCTION le 2026-12-28

Vers 15h10 (Paris), les **25 connexions** de la réserve étaient « idle in
transaction » depuis **37 à 38 minutes**, toutes sur le même `SELECT
transactions…` lu dans `pg_stat_activity`, et le journal portait
`QueuePool limit of size 5 overflow 20 reached, connection timed out, timeout 10.00`.

Conséquence : **toute route qui lit la base répondait `store_unreachable` au bout
de 10,07 s** — Eurostat, BRI et OFR mesurées — donc les écrans restaient en
« Chargement ». Le même journal montre
`markets/indices résolu par yfinance en 2080629ms`, soit un appel Yahoo de
**35 minutes, sans plafond**. Un redémarrage du service à 15h30 a tout libéré
(0,13 s sur Eurostat, 0,99 s sur la BRI, 0,21 s sur l'OFR).

Un redémarrage n'est pas un correctif : **ça revient au prochain Yahoo lent.**

## La mesure, hors réseau

`python -m scripts.measure_d291_connexion_pendant_reseau --out <fichier>`, étendu
par ce lot de cinq à **huit** routes. La session-sonde prend une connexion à sa
première requête et la rend à `close()` ; les doublures de réseau notent, à
chaque appel, si la sonde tient une connexion à ce moment-là. Les doublures sont
celles des tests, jamais réécrites ici.

Les deux relevés complets sont à côté de ce fichier :
`d304-connexion-summary-history-avant.json` et `…-apres.json`.

## C1 — combien d'appels réseau partent avec une connexion tenue ?

| route | avant | après | lectures |
|---|---:|---:|---|
| **`get_summary`** | **23 / 23** | **0 / 23** | 2 → 2 |
| **`get_history`** | **15 / 15** | **0 / 15** | 1 → **2** |
| `get_close_check` | 0 / 4 | 0 / 4 | 1 → 1 |
| `get_benchmark` | 0 / 41 | 0 / 41 | 2 → 2 |
| `get_performance` | 0 / 70 | 0 / 70 | 2 → 2 |
| `get_sizing` | 0 / 8 | 0 / 8 | 2 → 2 |
| `get_relative_valuation` | 0 / 11 | 0 / 11 | 3 → 3 |
| `sector_fundamentals` | 0 / 18 | 0 / 18 | 2 → 2 |

**Deux routes sur les quatre candidates que D304 nommait, et pas les quatre.**
`get_close_check` était déjà à zéro — la liste de candidates était une
hypothèse, et la mesure en a écarté une. `get_historical_stress` **n'a pas été
mesurée** : le banc exige une doublure de `PortfolioStressService` qui n'existe
pas dans les tests, et le script interdit d'en écrire une neuve ici (deux jeux
de doublures divergeraient). C'est un trou NOMMÉ, pas un zéro supposé.

Les appels qui partaient tenus sur `/summary` :
`fx.get_eurusd_snapshot`, `yfinance.get_dividends`, `yfinance.get_quote_snapshot`,
`yfinance.get_split_events`, `yfinance.get_splits`.

### Le trou nommé, comblé le 2027-01-01 (D304-4)

La doublure qui manquait existe depuis D90-2 : `_StressYf`, `_StressEcb` et
`_RecordingCache` de `tests/test_risk_session_check.py`, reprises telles quelles
par le banc (aucune doublure neuve). `get_historical_stress` entre dans `ROUTES`,
donc dans le test paramétré de `tests/test_d291_connexion_pendant_reseau.py`.

| route | avant | après | lectures |
|---|---:|---:|---|
| **`get_historical_stress`** | **20 / 20** | **0 / 20** | 1 → 1 |

Les appels qui partaient tenus : `yfinance.get_splits` (plan de splits de
`load_positions`), puis `yfinance.get_history`, `yfinance.get_info` et
`ecb.get_eurusd_reference_rates` (service de stress). Remède : `release_session(db)`
juste après l'unique lecture de `transactions`. Empreinte du payload identique
avant et après sur les **neuf** routes. Test paramétré rouge sans le correctif
(1 échec sur 9), vert avec. Relevés :
`d304-4-stress-connexion-avant.json` et `…-apres.json`. Les doublures ne servent
que EOG et AIXA.DE : RIO et TMDX sortent du banc en refus nommé
(`historique indisponible`), ce qui ne change rien au compte des appels tenus.

## C2 — la correction change-t-elle ce qui est SERVI ?

**Non, sur les huit routes, au bit près.** Le banc calcule l'empreinte SHA-256 du
payload canonicalisé (hors `computed_at`, seul champ qui bouge entre deux
passages du même code) : **8 empreintes identiques sur 8**.

C'est ce témoin-là qui autorise la correction, pas la relecture du diff.

## C3 — une doublure de test doit-elle être réécrite ?

**Aucune.** `tests/test_portfolio*.py` au complet : **514 passed**. Les batteries
qui touchent `/summary` et `/history` nommément (benchmark, performance, mirr,
risk, watchlist, socle MCP, plan de divisions, scorecard, accès propriétaire,
outils MCP data) : **767 passed, 0 réécrit**.

Le critère C4 de D290 — « si un seul test doit être réécrit pour accommoder le
correctif, c'est le correctif qu'on revoit » — n'a pas eu à mordre, parce que
`get_portfolio_summary` et `get_portfolio_history` **acceptaient déjà**
`PortfolioReads` dans leur signature. Le mécanisme était bâti ; il n'était pas
branché sur ces deux routes.

## C4 — une lecture faite APRÈS un appel réseau peut-elle être remontée ?

Oui, et c'est le seul point de structure du lot. `get_portfolio_summary` lit
`transactions` (ligne 1735), appelle Yahoo, puis **relit** `universe` par
`load_sector_map` 676 lignes plus bas — la carte des secteurs a besoin des
positions ouvertes, qui ont besoin des splits, qui viennent de Yahoo. Elle ne
peut donc pas être remontée *dans le service*.

`read_portfolio(db)` la fait AVANT, depuis la route, et `PortfolioReads` la sert
ensuite à la place de la base. C'est exactement ce que D291 avait bâti pour
`/benchmark` et `/performance`.

**Le coût est réel et il est mesuré** : `/history` n'a pas besoin de la carte des
secteurs et paie quand même sa requête — `lectures` passe de **1 à 2**. Une
requête `IN (…)` sur une colonne indexée, choisie plutôt que de fabriquer un
`PortfolioReads(transactions, {})` : le relevé promet le secteur de CHAQUE
ticker, et un `{}` ferait compter « cherché, pas trouvé » au prochain appelant
qui lirait `sectors`. Un relevé à moitié rempli est un piège pour qui vient
après ; une requête indexée de plus ne l'est pas.

## Ce que ce lot ne fait PAS, et pourquoi

**Le plafond de durée sur l'appel Yahoo de 35 minutes n'est pas posé.** C'est le
point (3) de D304 et il reste ouvert, délibérément.

`YFinanceService._safe_call` est bien le point de passage unique — tout passe par
`asyncio.to_thread(func, …)`. Mais `asyncio.wait_for` **annule l'attente, pas le
thread** : le thread continue de tourner dans l'exécuteur. C'est exactement le
piège déjà documenté pour edgartools dans `/ownership-filings`
(« edgartools n'est pas bornable de l'extérieur »).

L'exécuteur par défaut est borné à `min(32, cpu+4)`, soit **12 threads sur ce
poste**. Douze appels de 35 minutes y resteraient coincés et yfinance
s'arrêterait entièrement. Est-ce pire qu'aujourd'hui ? Non — aujourd'hui c'est la
réserve de connexions qui meurt, et elle emporte **toutes** les routes qui lisent
la base. Un plafond déplacerait donc la panne d'une panne générale vers une panne
des seuls chemins Yahoo. C'est probablement un progrès, mais **« probablement »
n'est pas une mesure**, et poser un plafond qui fuit des threads sans avoir
mesuré la fuite serait exactement le défaut que ce fichier existe pour éviter.

À mesurer avant de trancher : combien de threads l'exécuteur tient réellement en
production, et si un exécuteur dédié à yfinance (borné, séparé du reste) est
tenable. Tant que ce n'est pas mesuré, D304 reste OUVERTE sur ce point.

**Aucune table n'est modifiée. Aucune donnée de production n'a été touchée pour
prendre cette mesure** : le banc tourne hors réseau, sur les doublures des tests,
et l'état de production a été lu dans le journal et `pg_stat_activity`.

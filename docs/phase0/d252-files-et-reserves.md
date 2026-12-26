# D252 (reste) — la réserve de connexions, et ce qu'on tient pendant qu'on attend

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

## Ce qui reste de D252

L'audit sécurité du 2026-12-19 a relevé onze constats sous cette dette. F12,
F19, F93, F94, F159, F37 et F64 sont livrés. **Il en reste quatre, et ils se
composent** — c'est ce qui les rend plus graves que leur somme :

| constat | ce que l'audit affirme |
|---|---|
| **F24, F53** | une connexion Postgres est tenue pendant les appels SEC, Yahoo, BCE et Monte-Carlo |
| **pool** | `pool_size` et `pool_timeout` ne sont pas réglés |
| **F25** | `/dca/projection` n'a aucun cache |
| **F36** | Yahoo n'a aucun limiteur de débit |

Une connexion tenue pendant un appel réseau n'est un défaut que si la réserve
est petite ; une réserve non réglée n'est un défaut que si quelque chose la
tient longtemps. **Les deux premiers constats ne se mesurent donc PAS
séparément**, et c'est le premier critère.

## Les critères, décidés AVANT la première lecture

### C1 — la saturation : À COMBIEN DE REQUÊTES ?

**Critère : lire les paramètres de réserve RÉELLEMENT en vigueur, puis calculer
le nombre de requêtes simultanées qui l'épuisent, en prenant pour durée de
tenue celle d'un appel réseau servi.** Si ce nombre dépasse cent, les deux
constats sont réfutés — une réserve qu'une charge réaliste n'atteint pas n'est
pas un défaut de sécurité.

Le poste est mono-utilisateur, mais la réserve est partagée par **les crons
Railway, le serveur MCP et le front**, qui ne s'attendent pas les uns les
autres.

### C2 — l'étendue : COMBIEN DE ROUTES TIENNENT LA SESSION ?

**Critère : compter les routes qui reçoivent une session par `Depends(get_db)`
ET qui attendent un appel réseau avant de la rendre.** Le comptage se fait sur
le code, route par route, pas sur une impression.

En deçà de trois routes, le correctif est local et se fait ici. Au-delà de dix,
c'est un chantier de structure : on corrige la ou les routes mesurées comme les
plus lentes et on inscrit le reste, plutôt que de réécrire vingt routes dans un
lot de sécurité.

### C3 — le coût de `/dca/projection` (F25) : CACHER QUOI ?

**Critère : mesurer le temps de calcul pur de la projection, sans réseau et
sans base.** Sous cent millisecondes, « on ne cache pas ce qui ne coûte rien à
reconstruire » s'applique et F25 est réfuté. Au-dessus d'une seconde, il tient.

Et une question que l'audit ne pose pas : **la projection est-elle
déterministe ?** Un Monte-Carlo tiré au hasard ne se cache pas sans changer ce
qui est servi — deux appels identiques rendraient le même chiffre là où ils en
rendaient deux. Si le tirage n'est pas reproductible, cacher la projection
serait un changement de contrat, pas une optimisation.

### C4 — Yahoo sans limiteur (F36) : QUE PEUT-ON BORNER ?

La difficulté est connue et structurelle : `yfinance` émet ses propres requêtes
par `curl_cffi`, donc un budget posé sur nos appels ne borne pas le trafic
réel.

**Critère : compter, sur un appel servi, le rapport entre NOS appels à
`yfinance` et les requêtes HTTP réellement émises.** À un pour un, un limiteur
posé sur nos appels suffit et F36 se corrige ici. Au-delà, il ne suffit pas, et
le lot doit le dire plutôt que poser un limiteur qui rassure sans borner.

## La contrainte qui ne se négocie pas

**Aucun de ces correctifs ne doit changer ce qui est SERVI.** Régler une
réserve, fermer une session plus tôt, cacher un calcul déterministe et borner
un débit sont des changements de plomberie. Dès que l'un d'eux changerait une
valeur rendue — un Monte-Carlo figé, une réponse refusée faute de connexion —
il sort du périmètre de ce lot et s'inscrit comme chantier à part.

## Ce que la mesure a trouvé — les quatre critères

### C1 — la saturation : FRANCHI, et rien n'était réglé

`create_async_engine(url, pool_pre_ping=True, future=True)` — **aucun paramètre
de réserve**. SQLAlchemy appliquait donc ses défauts, lus sur un engine
construit pour l'occasion :

| paramètre | valeur EN VIGUEUR | posée maintenant |
|---|---:|---:|
| `pool_size` | 5 | **5** (inchangé) |
| `max_overflow` | 10 | **20** |
| `pool_timeout` | 30 s | **10 s** |
| **simultanées au maximum** | **15** | **25** |

Quinze connexions, et la seizième attend **trente secondes** avant d'échouer —
*plus longtemps que le timeout de vingt secondes du front*. Le critère disait
« au-delà de cent, c'est réfuté » : 15 < 100.

Un défaut par défaut ne se lit nulle part dans le dépôt. C'est la raison pour
laquelle les trois valeurs sont désormais **écrites et justifiées**, même celle
qui ne bouge pas.

Les deux valeurs changées ne sont pas tirées au sort :

- **`pool_timeout` à 10 s** — le front abandonne à 20 s. Attendre trente
  secondes une connexion pour une réponse que personne n'écoutera occupe un
  worker pour rien, et le fait exactement quand la réserve est déjà sous
  tension. Dix secondes laissent l'attente ET l'appel réseau qui suit tenir
  dans le même budget.
- **`max_overflow` à 20** — le levier le moins cher : une connexion de
  débordement n'est ouverte que sous charge et refermée ensuite, là où
  `pool_size` dimensionne celles qu'on GARDE ouvertes, que Postgres compte dans
  `max_connections` qu'on s'en serve ou non.

### C2 — l'étendue : TREIZE routes, donc un chantier de structure

Sur les **42 routes** qui reçoivent une session par `Depends(get_db)`, **13**
nomment ensuite un service réseau :

| fichier | route | services |
|---|---|---|
| `portfolio.py` | `macro_context` | yfinance, portfolio |
| `portfolio.py` | `get_risk`, `get_sizing` | portfolio, risk |
| `portfolio.py` | `get_benchmark`, `get_performance` | portfolio, ecb |
| `portfolio.py` | `get_dividends_by_country`, `get_capital_gains` | ecb |
| `watchlist.py` | `list_watchlist`, `watchlist_chart`, `watchlist_metrics`, `watchlist_filings` | yfinance, edgar, risk |
| `discovery.py` | `sector_fundamentals` | edgar |
| `ticker.py` | `get_relative_valuation` | edgar |

Le critère décidé d'avance disait : au-delà de dix, **on corrige la plus lente
mesurée et on inscrit le reste**. C'est ce qui est fait — `/dca/projection` ici,
**les douze autres en D290**.

`Depends(get_db)` tient la connexion **jusqu'à la réponse**, et c'est la cause :
aucune de ces routes ne touche la base après sa première lecture.

### C3 — `/dca/projection` : 913 ms, et DÉTERMINISTE

| mesure | valeur |
|---|---:|
| temps de calcul pur, médiane sur cinq tirages | **913 ms** |
| minimum / maximum | 883 / 1 009 ms |
| chemins simulés | 100 000 |
| horizon | 120 mois (le maximum servi) |

« Entre les deux » au sens du critère — ni sous cent millisecondes, ni au-dessus
de la seconde.

**Et la question que l'audit ne posait pas a rendu le droit de cacher** : deux
appels de mêmes entrées rendent le **même payload au bit près**, une graine
différente en rend un autre, et la graine est **servie**. Un Monte-Carlo tiré au
hasard ne se cache pas sans changer ce qui est rendu ; celui-ci le peut.

Le défaut est en outre plus large que « pas de cache » : la route tient sa
connexion Postgres pendant l'appel réseau **et** pendant les 913 ms de calcul en
thread. C'est la composition des deux constats, sur la route la plus lente des
treize. La connexion est maintenant rendue **avant** l'un et l'autre.

### C4 — Yahoo : UN appel, jusqu'à QUATRE requêtes

| notre appel | requêtes HTTP réellement émises |
|---|---:|
| `get_quote_snapshot` | **4** |
| `get_history` | 2 (la même adresse deux fois) |
| `get_financials` | 1 |

Deux hôtes (`query1` et `query2`) et un échange de jeton
(`/v1/test/getcrumb`) que `yfinance` déclenche seul.

Le critère disait : à un pour un, un limiteur sur nos appels suffit ; au-delà,
il ne suffit pas. **Il ne suffit pas.** Un budget posé sur nos méthodes aurait
compté un là où le trafic vaut quatre — il aurait rassuré sans borner.

**Le budget est donc posé sur la SESSION.** Après correctif, vérifié :
le budget est consommé **4, 2 et 1 fois** — exactement les requêtes mesurées,
sans double comptage.

## La décision

| constat | correctif |
|---|---|
| réserve | `pool_size`, `max_overflow` et `pool_timeout` écrits et justifiés ; saturation 15 → 25 |
| F24, F53 | la connexion est rendue avant le réseau et le calcul sur `/dca/projection` ; **les douze autres routes en D290** |
| F25 | cache content-adressé, TTL de 900 s, version de forme `v1` |
| F36 | `YAHOO_LIMITER` (2 req/s, rafale 8) posé sur la session `curl_cffi` |

## Quatre faux pas, et chacun a appris quelque chose

**1. `'limiter' in src.lower()` était un FAUX VERT.** Mon propre contrôle de C4
a d'abord répondu « il y a déjà un limiteur Yahoo » — la sous-chaîne matchait
`RateLimitError`. Une recherche de sous-chaîne sur un identifiant n'est pas une
mesure. F36 tenait bel et bien.

**2. La première mesure du trafic a compté ZÉRO requête** sur trois appels qui
ont pourtant répondu, parce qu'elle n'instrumentait que `session.request` quand
`yfinance` passe par `get`. Un faux zéro, et la raison de couvrir les trois
verbes dans le correctif.

**3. `yfinance` VÉRIFIE LE TYPE de la session.** Un proxy délégant par
`__getattr__` a été refusé en clair : *« Yahoo API requires curl_cffi session
not `<class '_SessionMesuree'>` »*. Un `isinstance` chez le consommateur
interdit le duck typing, et aucune lecture du code appelant ne l'annonçait —
c'est l'essai qui l'a dit. Refait en **sous-classe**.

**4. `Depends` est aussi la couture de test.** Remplacer `Depends(get_db)` par
une portée explicite a cassé **trois tests d'un coup** : ils substituent la
session par `dependency_overrides`, et retirer la dépendance retire le point de
substitution. Une route cassée par sa propre doublure. `close()` rend la
connexion **sans toucher à la signature**.

*(Et deux corollaires du même essai : la doublure substitue `lambda: None`,
donc la fermeture doit tolérer une session absente ; et l'application de test
n'a pas de cache, donc l'accès au cache passe par `getattr` — la dégradation
gracieuse du dépôt, rencontrée comme une contrainte réelle et non comme une
règle de style.)*

## Défis — quinze, et DEUX tombés à zéro

| défi | tests qui tombent |
|---|---:|
| 1. la réserve reprend ses défauts (5+10, 30 s) | 3 |
| 2. l'attente dépasse le timeout du front | 2 |
| 3. l'engine n'en passe que deux sur trois | 1 |
| 4. la connexion est rendue APRÈS le calcul | 2 |
| 5. `Depends(get_db)` est retiré de la route | 4 |
| **6. la clé de cache abandonne l'empreinte du contenu** | **0 → 2** |
| 7. la version de forme du payload disparaît | 9 |
| 8. le TTL de la projection passe à sept jours | 1 |
| 9. le commentaire du TTL tait le coût mesuré | 1 |
| 10. le budget Yahoo quitte la session pour nos méthodes | 1 |
| 11. la session cesse d'être une sous-classe `curl_cffi` | 1 |
| **12. `request` devient une coroutine** | **0 → 1** |
| 13. le limiteur Yahoo n'est plus injectable | 1 |
| 14. le réglage ne dit plus ce qu'il NE fait pas | 1 |
| 15. le cache absent fait planter la route | 4 |

**Le sixième est le plus instructif, et il a changé le code.** Remplacer
l'empreinte du contenu par la seule date `as_of` ne faisait tomber aucun test
tant que la clé se construisait **en ligne dans la route** : un test ne pouvait
que grepper la présence de `sha256`, jamais vérifier ce qu'on lui donne.

> **Une clé de cache est de la logique, donc elle s'extrait et se teste comme
> telle.** `_dca_projection_cache_key` existe parce qu'un défi l'a exigé, et
> six variations d'entrée prouvent maintenant qu'elle change — dont la seule qui
> comptait vraiment : *un rendement différent aux mêmes dates*, exactement ce
> qu'une clé datée aurait raté.

Le douzième survivait parce que le test cherchait `await ` dans la source : une
coroutine qui n'attend rien n'en contient pas. Fermé par `iscoroutinefunction`.

## Vérifications

| contrôle | résultat |
|---|---|
| `tests/test_d252_files_et_reserves.py` | **38 passés** |
| quinze défis, après révision | 3,2,1,2,4,**2**,9,1,1,1,1,**1**,1,1,4 — **tous tombent** |
| périmètre portefeuille / yfinance / risque / watchlist / cache / MCP | **1 946 passés, 45 ignorés, 0 échec** |
| budget Yahoo consommé | **4, 2, 1** — égal aux requêtes mesurées |
| fins de ligne | **0 LF nu** partout |

## Ce qui reste ouvert

- **D290** — les **douze autres routes** qui tiennent leur connexion pendant un
  appel réseau. Le réglage de réserve déplace la saturation de 15 à 25 ; il ne
  raccourcit aucune tenue.
- **D287** — la cardinalité de cache, dont la clé de projection relève aussi
  (taux et versement sont des flottants libres). **Attend un go.**

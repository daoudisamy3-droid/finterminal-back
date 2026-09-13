# Phase 0 — `pytest` émet du DDL en production

**Date des mesures** : 2026-09-13, 15:40 → 16:15 UTC+2.
**Base de code** : `main` à `84902e7`.
**Périmètre** : lecture et mesure seules. Aucune ligne de code de production,
aucune PR de code. **Aucune écriture et aucun DDL en production** — les sondes
base sont des `SELECT` sur `information_schema`, `pg_catalog` et
`pg_stat_activity`. Le DDL réellement mesuré a été émis sur un **Postgres 16
jetable, local, port 5433**, sur une base dédiée `ddlprobe` créée et détruite
pour l'occasion.

**Objet** : instruire l'incident du 2026-09-13 consigné dans
`docs/watchlist.md` §2.3 — lancer `pytest` sur un poste dont `DATABASE_URL`
désigne la production y émet du DDL, et une table y a réellement été créée.

---

## 0. Résumé exécutif

| Question | Réponse mesurée |
|---|---|
| Combien de modules démarrent le lifespan applicatif ? | **Cinq modules, six points d'appel.** Le chiffre « six modules » de `docs/watchlist.md` §2.3 comptait les points d'appel — il est corrigé ici |
| Combien en ont réellement besoin ? | **Les cinq.** Ils ont besoin d'`app.state` (services, cache, serveur MCP), pas de la base. **Aucun test du dépôt ne dépend d'`init_db`** |
| Le DDL en production est-il hypothétique ? | **Non. Il est émis à CHAQUE démarrage, et donc à chaque `pytest` branché sur la prod.** Mesuré : `oauth_authorization_codes` est vide en prod, donc `_migrate_empty` émet `DROP TABLE` puis `CREATE TABLE` + 2 index, systématiquement |
| Une perte de données est-elle possible par ce chemin ? | **Non.** `_migrate_empty` ne supprime qu'une table **vide** — mesuré ligne à ligne. Le risque est la **dérive de schéma** et la **création de tables d'une branche en cours**, pas la perte |
| Y a-t-il pire que le lifespan ? | **Oui, et ce n'était pas dans le brief.** **Trois modules** (`test_oauth_consent`, `test_oauth_provider`, `test_oauth_wiring`) font `CREATE SCHEMA` puis `DROP SCHEMA … CASCADE` **directement sur `DATABASE_URL`, sans aucun garde-fou** |
| Y en a-t-il une trace ? | **Oui, en production, maintenant** : le schéma `universe_test` et ses 2 tables sont encore dans la base `railway` — résidu d'un run interrompu |
| Neutraliser `init_db` sous pytest coûte-t-il des tests ? | **Zéro.** Mesuré : aucun test n'échoue si `init_db` ne fait rien |
| Et neutraliser `DATABASE_URL` ? | **59 erreurs**, toutes dans les trois modules non gardés, toutes sur leur propre `RuntimeError` |
| La parade complète ? | **Pointer `DATABASE_URL` sur une base jetable.** Mesuré : **1480 passés, 3 ignorés, 0 erreur** — couverture identique à celle de la prod, avec une seule variable |
| Une protection côté production ? | **Impossible telle quelle.** Un rôle sans droit DDL ferait **échouer le démarrage de l'application dès le prochain boot**, parce que `_migrate_empty` tente un `DROP TABLE` à chaque fois |

---

## 1. LES MODULES QUI DÉMARRENT LE LIFESPAN

`with TestClient(app)` démarre le lifespan ; `TestClient(app)` sans
gestionnaire de contexte ne le démarre pas. Seuls comptent les modules qui
montent **l'application réelle**.

### 1.1 Le recensement

| # | fichier:ligne | application montée | lifespan réel ? |
|---|---|---|---|
| 1 | `tests/test_edgar.py:321` | `main_module.app` | **oui** |
| 2 | `tests/test_holders.py:214` | `main_module.app` | **oui** |
| 3 | `tests/test_holders.py:277` | `main_module.app` | **oui** |
| 4 | `tests/test_mcp_socle.py:90` | `from app.main import app` | **oui** |
| 5 | `tests/test_ownership_fetch.py:292` | `main_module.app` | **oui** |
| 6 | `tests/test_universe_endpoints.py:226` | `main_module.app` | **oui** |

**Cinq modules, six points d'appel** (`test_holders` en a deux).

Et les faux positifs, qui montent une `FastAPI()` nue et n'ont donc aucun
effet de bord : `tests/test_mcp_socle.py:209`,
`tests/test_oauth_consent.py:121` et `:516`,
`tests/test_oauth_discovery_door.py:79`, `:234`, `:284`, `:354`, `:375`,
`tests/test_oauth_wiring.py:128` et `:507`.

> **Correction à porter.** `docs/watchlist.md` §2.3 écrit « le lifespan, que
> six modules démarrent ». C'est **cinq modules et six points d'appel**. Le
> présent document est la mesure ; la correction du document de décision est
> proposée au §7.

### 1.2 En ont-ils besoin ?

**Tous les cinq, oui — mais pour `app.state`, jamais pour la base.**

| module | ce que le lifespan lui apporte | besoin réel |
|---|---|---|
| `test_edgar` | `app.state.fmp` / `edgar` / `yfinance` via `Depends(get_services)` | **oui.** Il exerce cinq routes `/ticker/…` réelles |
| `test_holders` | `app.state.cache` et les services ; il **remplace** ensuite `app.state.yfinance` | **oui**, mais il veut explicitement **aucune base** (cf. ci-dessous) |
| `test_mcp_socle` | `mcp_running()` — un serveur MCP neuf par cycle de vie | **oui, incontournable.** Le module existe pour vérifier que l'app peut démarrer deux fois |
| `test_ownership_fetch` | les services d'`app.state` | **oui** |
| `test_universe_endpoints` | les services, et il **surcharge** `get_db` vers son propre moteur | **oui** pour les services ; **non** pour la base, qu'il détourne déjà |

**La mesure qui tranche** : `tests/test_holders.py:200-215` monkeypatche
`db_module.AsyncSessionLocal = None` avec le commentaire *« TestClient avec
yfinance mocké et AUCUNE base »*. L'intention d'isolation est écrite noir sur
blanc, et elle est **défaite par le lifespan** : `init_db` ne lit pas
`AsyncSessionLocal`, il lit `engine` (`app/db/database.py:102`). Le module
croit ne toucher aucune base ; il en touche une, et c'est la production.

**Aucun des cinq n'a besoin d'`init_db`.** C'est vérifié au §4.3 : neutraliser
`init_db` ne fait tomber aucun test.

---

## 2. LE CHEMIN EXACT, LIGNE À LIGNE

### 2.1 De la variable au moteur

| étape | fichier:ligne | ce qui se passe |
|---|---|---|
| 1 | `app/config.py:15` | `load_dotenv()`. **N'écrase PAS** une variable déjà présente dans l'environnement (`override=False` par défaut) — c'est ce qui rend la parade du §4.2 possible |
| 2 | `tests/conftest.py:13` | `from app import config`, importé avant tout module de test. Le commentaire dit déjà pourquoi : « `app.db.database` lit `DATABASE_URL` au moment de l'import » |
| 3 | `app/db/database.py:43` | `DATABASE_URL = os.getenv("DATABASE_URL", "")` — **lu une seule fois, à l'import** |
| 4 | `app/db/database.py:44` | `_NORMALIZED_URL` : `postgresql://` → `postgresql+asyncpg://` |
| 5 | `app/db/database.py:49-53` | `if _NORMALIZED_URL:` → `engine = create_async_engine(...)` et `AsyncSessionLocal = ...`. Sinon les deux restent `None` |

### 2.2 Du moteur au DDL

| étape | fichier:ligne | ce qui se passe |
|---|---|---|
| 6 | `app/main.py:53` | `async def lifespan(app)` — déclenché par `with TestClient(app)` |
| 7 | `app/main.py:83` | **`await init_db()`** |
| 8 | `app/db/database.py:102-104` | `if engine is None: return`. **Le global est relu à l'appel** — c'est le point d'entrée de la parade du §4.3 |
| 9 | `app/db/database.py:105` | `from app.db import models` — enregistre **11 tables** sur `Base.metadata` (mesuré : `analyst_estimates_capture`, `analyst_estimates_snapshot`, `financial_metrics`, `halal_status`, `oauth_authorization_codes`, `oauth_tokens`, `portfolio_settings`, `thirteenf_breadth`, `transactions`, `universe`, `watchlist`) |
| 10 | `app/db/database.py:119` | `async with engine.begin() as conn:` — **une seule transaction pour le drop ET le create** |
| 11 | `app/db/database.py:120` | `await conn.run_sync(_migrate_empty)` |
| 12 | `app/db/database.py:121` | `await conn.run_sync(Base.metadata.create_all)` — `checkfirst=True` par défaut : crée les tables **manquantes**, n'altère **jamais** une table existante |

### 2.3 La condition exacte de suppression

`_migrate_empty`, `app/db/database.py:107-117`. Une table est supprimée **si et
seulement si les trois conditions sont réunies** :

1. son nom est dans `_RECREATED_WHEN_EMPTY` (ligne 87) — soit exactement
   `transactions`, `oauth_authorization_codes`, `oauth_tokens` ;
2. `inspector.has_table(name)` est vrai (ligne 112) — la table existe déjà ;
3. `SELECT COUNT(*) FROM {name}` vaut **0** (lignes 114-115).

Alors, ligne 117 : `Base.metadata.tables[name].drop(sync_conn)`, puis
`create_all` la recrée **avec le schéma du code qui tourne**.

**Une table non vide n'est jamais supprimée.** Il n'existe donc, par ce chemin,
**aucun scénario de perte de données** : ce qui disparaît est toujours vide.
C'est une nuance importante par rapport au brief — l'aggravant est réel mais
son coût n'est pas la perte, c'est la **dérive de schéma** décrite au §3.2.

### 2.4 Ce que ça donne aujourd'hui, mesuré

État de la production le 2026-09-13 (`SELECT COUNT(*)`, lecture seule) :

```
transactions                 46 lignes   -> préservée
oauth_authorization_codes     0 lignes   -> SUPPRIMÉE PUIS RECRÉÉE
oauth_tokens                  4 lignes   -> préservée
```

DDL réellement émis, mesuré sur le Postgres jetable avec un état de **même
forme** (`transactions` peuplée, `oauth_tokens` peuplée,
`oauth_authorization_codes` vide), moteur en `echo=True` :

```
SELECT COUNT(*) FROM transactions
SELECT COUNT(*) FROM oauth_authorization_codes
SELECT COUNT(*) FROM oauth_tokens
DROP TABLE oauth_authorization_codes
CREATE TABLE oauth_authorization_codes (…)
CREATE INDEX ix_oauth_authorization_codes_client_id ON oauth_authorization_codes (client_id)
CREATE INDEX ix_oauth_authorization_codes_expires_at ON oauth_authorization_codes (expires_at)
```

**Ce n'est donc pas un accident ponctuel.** Un `DROP TABLE` suivi d'un
`CREATE TABLE` part sur la production **à chaque démarrage Railway** et **à
chaque `pytest` lancé depuis un poste branché sur la prod**. L'incident du
2026-09-13 n'a fait qu'ajouter une table à ce flux permanent.

---

## 3. CE QUE LE BRIEF NE DISAIT PAS

### 3.1 Trois modules font du DDL de schéma sur la prod, sans garde-fou

`tests/db_guard.py` n'est utilisé que par **deux** modules
(`test_universe_endpoints`, `test_watchlist_endpoints`). Trois autres
construisent leur moteur directement depuis `DATABASE_URL` :

| module | ligne | schéma | garde |
|---|---|---|---|
| `tests/test_oauth_consent.py` | `:42`, `:67-72` | `oauth_consent_test` | **aucun** |
| `tests/test_oauth_provider.py` | `:33`, `:57-62` | `oauth_test` | **aucun** |
| `tests/test_oauth_wiring.py` | `:50`, `:71-76` | `oauth_wiring_test` | **aucun** |

Leur seule garde est `if app_engine is None: raise RuntimeError("DATABASE_URL
absente…")`. Autrement dit : **ils refusent l'absence de base, et acceptent la
production sans broncher.** Le message va jusqu'à affirmer « *la prod n'est pas
touchée* » — c'est vrai du contenu de `public`, et faux de la base.

Chacun exécute `CREATE SCHEMA IF NOT EXISTS "<schéma>"` au setup et
`DROP SCHEMA IF EXISTS "<schéma>" CASCADE` au teardown. C'est du DDL
**explicitement destructeur**, là où `create_all` n'est qu'additif.

### 3.2 Et il en reste une trace en production, maintenant

Sonde `pg_namespace` sur la base `railway`, en lecture seule :

```
public            owner=pg_database_owner    11 tables
universe_test     owner=postgres              2 tables   <-- SCHÉMA DE TEST
```

`universe_test` est le schéma de `tests/test_universe_endpoints.py`. Il devrait
être détruit au teardown ; il est là, avec ses deux tables (`universe` et
`financial_metrics`). C'est le résidu d'un run interrompu — antérieur au
garde-fou, qui n'existait pas encore. **La classe de dommage n'est pas
théorique : elle a laissé une marque.**

### 3.3 Ce qui n'est PAS un risque, mesuré

- **La saturation de connexions.** `max_connections = 500`, 10 connexions en
  cours. Un run de tests n'en approche pas.
- **L'écriture de données par les tests.** Les cinq modules à lifespan
  n'émettent que des `GET`. Les cinq modules à schéma écrivent dans **leur**
  schéma, jamais dans `public` — tous passent par `schema_translate_map`.
- **La perte de lignes.** Voir §2.3 : seule une table vide est supprimée.

### 3.4 Ce qui EST le risque

1. **Une table d'une branche en cours atterrit en production et y reste.**
   C'est exactement ce qui s'est passé le 2026-09-13 avec `watchlist`.
   `create_all` est additif et ne nettoie jamais : une table créée par erreur
   survit à tous les déploiements suivants.
2. **Une table vide reprend le schéma d'une branche.** Si
   `oauth_authorization_codes` — vide en permanence — est supprimée puis
   recréée par un poste dont la branche a modifié ses colonnes, la production
   reçoit le schéma de cette branche. Rien ne le signale, et le défaut
   n'apparaîtra qu'à la première écriture OAuth.
3. **`transactions` est dans la liste.** Elle est peuplée aujourd'hui, donc
   protégée. Le jour où elle serait vide — base neuve, purge, environnement de
   recette — un `pytest` depuis une branche qui a changé son schéma la
   recréerait à la forme de cette branche. La table est la **seule non
   reconstructible** du dépôt, et le dépôt n'a pas d'Alembic.

---

## 4. LES PARADES, CHIFFRÉES

Les trois mesures qui les départagent, toutes faites sur la suite complète :

| configuration | résultat |
|---|---|
| `DATABASE_URL` → production *(ce qui se passe aujourd'hui)* | 1480 passés, 3 ignorés, **et du DDL en prod** |
| `DATABASE_URL=""` *(neutralisée)* | **1348 passés, 76 ignorés, 59 ERREURS** |
| `DATABASE_URL` → Postgres jetable local | **1480 passés, 3 ignorés, 0 erreur** |

Les 59 erreurs sont **exactement** les trois modules non gardés —
`test_oauth_consent` 22, `test_oauth_provider` 18, `test_oauth_wiring` 19 — et
toutes portent leur propre `RuntimeError: DATABASE_URL absente`. **Aucune
n'appartient aux cinq modules à lifespan.**

### (a) Un garde-fou qui refuse de démarrer un lifespan de test sur une URL de prod

**Forme.** Dans `app/db/database.py:init_db`, avant le `create_all` : si le
processus tourne sous pytest (`"pytest" in sys.modules`, mesuré `False` hors
pytest) **et** que l'hôte ressemble à la production, lever.

**Coût.** ~15 lignes de **code de production**, plus un test. Zéro test cassé.

**Angle mort.** Trois, et le troisième est rédhibitoire :

1. **La détection repose sur une liste d'hôtes de production**, donc une liste
   NOIRE. `tests/db_guard.py` dit exactement pourquoi c'est le mauvais sens :
   « énumérer les suffixes des hébergeurs connus laisserait passer le
   prochain ».
2. **Du code de production porterait une connaissance de pytest.** Le dépôt n'a
   aucun précédent de ce genre.
3. **Elle ne couvre PAS les trois modules du §3.1**, qui ne passent pas par
   `init_db`.

**Protège un futur module distrait ?** Seulement s'il passe par le lifespan.
Pas s'il construit son propre moteur — c'est-à-dire pas dans le cas le plus
dangereux.

### (b) Une `conftest` qui force `DATABASE_URL` sur une base jetable

**Forme.** Dans `tests/conftest.py`, **avant** la ligne 13
(`from app import config`) :

- si `TEST_DATABASE_URL` est posée, écrire `os.environ["DATABASE_URL"]` avec sa
  valeur ;
- sinon, si `DATABASE_URL` désigne un hôte **non local**, **refuser de
  collecter** la suite avec un message qui dit comment obtenir une base
  jetable.

`load_dotenv()` n'écrase pas une variable déjà présente (`override=False`), et
`conftest.py` du rootdir est importé avant tout module de test : l'ordre est
garanti par pytest, pas par une convention.

**Coût.** ~20 lignes, **dans les tests uniquement**, zéro code de production.
**Zéro test perdu** : mesuré, `DATABASE_URL` sur une base jetable rend
**1480 passés / 3 ignorés**, soit exactement le résultat obtenu contre la
production. Coût humain : chaque développeur doit disposer d'un Postgres
jetable. Mesuré sur ce poste, sans Docker : télécharger les binaires
Windows (338 Mo), `initdb`, `pg_ctl start` — **moins de dix minutes**, une fois.

**Angle mort.** Elle ne protège que `pytest`. Un `python -c "import app.main"`
ou un `uvicorn` local restent branchés sur ce que dit `.env` — ce qui est le
comportement voulu pour `uvicorn`.

**Protège un futur module distrait ?** **OUI, et c'est la seule.** Le garde-fou
agit sur la variable d'environnement, donc en amont de tout : un module écrit
demain qui ferait `create_async_engine(app_engine.url)` sans y penser tomberait
sur la base jetable, sans rien avoir à savoir.

### (c) Rendre `init_db` inoffensif en contexte de test

**Forme.** Une fixture `autouse`, portée session, dans `tests/conftest.py` :
remplacer `app.main.init_db` par une coroutine vide. Le nom est lié à l'import
(`app/main.py` fait `from app.db.database import close_db, init_db`), donc
c'est bien `app.main.init_db` qu'il faut patcher, pas `app.db.database.init_db`.

**Coût.** ~6 lignes, dans les tests. **Zéro test perdu** — c'est la mesure
décisive : aucun test du dépôt ne dépend d'`init_db`, et les 59 erreurs du
`DATABASE_URL=""` viennent toutes d'ailleurs.

**Angle mort.** Elle ne couvre **que** `init_db`. Les trois modules du §3.1
continuent d'émettre `CREATE SCHEMA` et `DROP SCHEMA … CASCADE` sur la
production. C'est la parade la moins chère et la plus étroite.

**Protège un futur module distrait ?** Oui s'il monte l'app réelle ; non s'il
construit son propre moteur.

### Récapitulatif

| | coût en lignes | code de prod ? | tests perdus | couvre le lifespan | couvre les 3 modules non gardés | couvre un futur module distrait |
|---|---:|---|---:|---|---|---|
| **(a)** garde dans `init_db` | ~15 | **oui** | 0 | oui | **non** | partiellement |
| **(b)** `conftest` force l'URL | ~20 | non | **0** | oui | **oui** | **oui** |
| **(c)** `init_db` neutralisé | ~6 | non | **0** | oui | **non** | partiellement |

**Recommandation : (b), et (c) en complément.** (b) ferme les deux trous d'un
seul geste et en amont de tout. (c) coûte six lignes et rend le lifespan
inoffensif même si quelqu'un contourne (b) un jour — deux verrous
indépendants pour le chemin qui a réellement causé l'incident. (a) est à
écarter : elle met du code de production au service d'un problème de poste de
développement, sur une liste noire que le dépôt réprouve par ailleurs.

---

## 5. UNE PROTECTION CÔTÉ PRODUCTION ?

### 5.1 L'état mesuré

```
current_user        : postgres
superutilisateur    : True
createdb            : True
CREATE sur public   : True
rôles sur l'instance: postgres  (le seul)
propriétaire des 11 tables : postgres
PostgreSQL 18.6
```

L'application se connecte donc en **superutilisateur**, et c'est le seul rôle
de l'instance. Rien ne limite ce qu'elle peut faire.

### 5.2 Un rôle sans droit DDL est possible… et casserait le démarrage

Techniquement, oui : `postgres` peut créer un rôle `finterminal_app` sans
`CREATE` sur `public`, et Railway accepte un `DATABASE_URL` personnalisé sur le
service.

**Mais c'est mesuré que ça ne démarre pas.** `_migrate_empty` tente
`DROP TABLE oauth_authorization_codes` **à chaque boot**, parce que cette table
est vide (§2.4). Sans droit DDL, ce `DROP` lève ; `init_db` ne rattrape rien
(`app/db/database.py:119-121`), donc le lifespan lève, donc **l'application ne
démarre pas du tout**. Ce n'est pas une dégradation, c'est une panne totale, et
elle surviendrait au premier déploiement suivant.

Ce que ça casserait par ailleurs, même si `_migrate_empty` était retiré :

| conséquence | portée |
|---|---|
| Toute nouvelle table doit être créée **à la main** avant le déploiement | Chaque PR qui ajoute un modèle — la `watchlist` de la PR #88 en est un cas récent |
| Un oubli fait **échouer le boot**, pas dégrader | `create_all` lèverait sur la table manquante |
| Les scripts `refresh_*` doivent garder leurs droits d'écriture | `TRUNCATE`/`INSERT` restent nécessaires : c'est `CREATE`/`DROP` qu'on retire, pas le DML |

### 5.3 Ce qui serait utile côté production, à moindre casse

Trois pistes **non chiffrées ici** parce qu'elles déborderaient une Phase 0 sur
les tests, et qui méritent leur propre instruction :

1. **Retirer `oauth_authorization_codes` de `_RECREATED_WHEN_EMPTY`.** Elle est
   vide en permanence — des codes qui expirent en 5 minutes — donc elle est
   supprimée et recréée à chaque boot **pour rien**. C'est le seul membre de la
   liste qui déclenche du DDL en régime nominal, et l'ôter rendrait
   l'application compatible avec un rôle sans droit DDL.
2. **Une base de recette distincte**, qui rendrait la question du poste de
   développement sans objet.
3. **Nettoyer le schéma `universe_test`** resté en production (§3.2). C'est un
   `DROP SCHEMA` — destructeur, à décider par le product owner, pas ici.

---

## 6. RISQUE RÉSIDUEL DE CHAQUE OPTION

| option | ce qui reste possible après | probabilité | coût si ça arrive |
|---|---|---|---|
| **Rien faire** | tout ce qui est décrit au §3.4, plus le `DROP`/`CREATE` permanent du §2.4 | **certaine** — c'est l'état actuel, et il a déjà produit une table et un schéma résiduels | dérive de schéma silencieuse sur une table vide ; table parasite permanente |
| **(a) seule** | les trois modules du §3.1 continuent leur `DROP SCHEMA … CASCADE` sur la prod ; un nouvel hébergeur absent de la liste noire passe | moyenne | destruction d'un schéma homonyme ; résidus comme `universe_test` |
| **(b) seule** | un développeur qui lance `uvicorn` ou un script ad hoc sur la prod ; un module qui poserait lui-même `os.environ["DATABASE_URL"]` | **faible** — il faut une action délibérée hors pytest | identique à l'état actuel, mais sur un geste conscient |
| **(c) seule** | les trois modules du §3.1, intégralement | moyenne | identique à (a), sans le faux sentiment de couverture |
| **(b) + (c)** | seulement le hors-pytest délibéré | **très faible** | — |
| **(d) rôle sans DDL, tel quel** | **l'application ne démarre plus** | **certaine, au prochain boot** | panne totale de production |
| **(d) après retrait d'`oauth_authorization_codes` de la liste** | un déploiement qui ajoute une table échoue au boot faute de `CREATE` manuel | moyenne, à chaque PR de schéma | boot en échec, rattrapable par un `CREATE TABLE` manuel |

**Le résiduel le plus bas pour le coût le plus faible est (b) + (c) : ~26
lignes, dans les tests seuls, zéro test perdu, zéro code de production
touché.**

---

## 7. CE QUE CETTE PHASE 0 PROPOSE ENSUITE

Rien n'est écrit ici : c'est une Phase 0. Le chantier se découpe ainsi, et
chaque morceau est livrable seul.

| PR | contenu | coût | utile seule ? |
|---|---|---|---|
| **1** | (b) + (c) dans `tests/conftest.py`, plus un test qui vérifie que le garde-fou refuse bien une URL de production | ~26 lignes + tests | **oui** — elle ferme les deux trous |
| **2** | Faire passer `test_oauth_consent`, `test_oauth_provider` et `test_oauth_wiring` par `tests/db_guard.py`, comme les deux autres | ~30 lignes, 3 fichiers | oui, mais redondante avec la PR 1 une fois celle-ci en place — à faire quand même : deux verrous valent mieux qu'un |
| **3** | Retirer `oauth_authorization_codes` de `_RECREATED_WHEN_EMPTY` (§5.3) | ~5 lignes de **code de production** + sa justification | oui — elle supprime le seul DDL de régime nominal |
| **4** | Corriger `docs/watchlist.md` §2.3 : « six modules » → « cinq modules, six points d'appel », et y renvoyer vers ce document | 2 lignes | oui |

**La PR 3 est la seule qui touche du code de production**, et elle est aussi la
condition d'un éventuel rôle sans droit DDL. Les trois autres vivent
entièrement dans `tests/` et `docs/`.

---

## 8. Vérifications d'intégrité de cette Phase 0

- **Aucune écriture ni aucun DDL en production.** Les sondes sont des `SELECT`
  sur `information_schema`, `pg_catalog`, `pg_namespace`, `pg_stat_activity` et
  des `COUNT(*)`. Le schéma `universe_test` a été **constaté**, pas créé ni
  supprimé.
- **Le DDL mesuré au §2.4 a été émis sur un Postgres 16 jetable, local**, base
  `ddlprobe`, créée et détruite pour la mesure. L'état de la production n'a été
  que **reproduit en forme**, jamais copié.
- **Les trois runs de suite du §4 ont tous tourné avec `DATABASE_URL`
  détournée** — vide ou pointant la base jetable. Aucun n'a atteint la
  production.
- **Rien n'a tronqué une mesure entre sa production et sa lecture.** Le premier
  relevé du run `DATABASE_URL=""` passait par un `| tail -6` qui a masqué la
  répartition des 59 erreurs — exactement le piège que `CLAUDE.md` décrit. Le
  run a été **refait en écrivant la sortie complète dans un fichier**, puis
  interrogé ; c'est ce second relevé qui est cité.
- **Le chiffre « six modules » du brief et de `docs/watchlist.md` a été
  recompté et corrigé** plutôt que repris.

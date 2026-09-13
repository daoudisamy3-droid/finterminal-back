# La suite de tests ne peut plus écrire en production

**Chantier** : PR 1 du plan de `docs/phase0/lifespan-ddl-guard.md` §7.
**Mesures qui la justifient** : ce même document. Celui-ci porte la décision.

---

## 1. Le problème, tel qu'il a été mesuré

`app/db/database.py` lit `DATABASE_URL` **à l'import** et en construit un
engine. Deux chemins s'en servaient pour émettre du DDL en production depuis un
simple `pytest` :

| trou | mécanisme | portée |
|---|---|---|
| **1 — le lifespan** | `with TestClient(app)` démarre le lifespan, donc `init_db()`, donc `create_all` sur l'engine de `DATABASE_URL` — **jamais** `TEST_DATABASE_URL`, qui ne pilote que les moteurs des modules de test | **5 modules**, 6 points d'appel |
| **2 — les schémas de test** | `create_async_engine(app_engine.url)` puis `CREATE SCHEMA` et `DROP SCHEMA … CASCADE` | **3 modules** sur 5 n'avaient aucun garde-fou |

**Constaté, pas supposé** : deux tables (`watchlist`, puis la recréation
d'`oauth_authorization_codes`) et un schéma entier (`universe_test`, 2 tables,
21 index) ont été créés dans la base de production depuis `pytest`.

## 2. La parade : deux verrous indépendants, dans `tests/` seulement

**Zéro ligne de code de production n'a été modifiée.** La parade (a) du
rapport — un garde-fou à l'intérieur d'`init_db` — a été écartée : elle
mettrait une connaissance de pytest dans le code de production, sur une liste
noire que `tests/db_guard.py` réprouve lui-même, et ne couvrirait pas le trou 2.

### Verrou 1 — `DATABASE_URL` est réécrite avant tout import applicatif

Dans `tests/conftest.py`, au-dessus de la ligne `from app import config` :

| situation | ce que la variable devient |
|---|---|
| `TEST_DATABASE_URL` posée, hôte local | cette valeur |
| `TEST_DATABASE_URL` posée, **hôte distant** | **`RuntimeError`** — une variable remplie à la main est une intention, et l'erreur la plus fréquente y est un copier-coller de l'URL Railway |
| `DATABASE_URL` déjà sur un hôte local | inchangée — le poste a déjà son Postgres jetable |
| **tout le reste** (le poste branché sur la prod) | **la chaîne vide** |

Le dernier cas est le cœur de la parade, et il est **plus fort qu'un refus de
DDL** : sans URL, `app/db/database.py` laisse `engine` à `None`, donc rien ne
peut même **ouvrir une connexion** vers la production. On ne protège pas ce
qu'on ne touche pas.

C'est aussi la seule protection qui couvre **un module que personne n'a encore
écrit** : elle agit sur la variable d'environnement, donc en amont de tout
appelant.

### Verrou 2 — `init_db` est neutralisé pour toute la session

Une fixture `autouse` de portée session remplace `app.main.init_db` par une
coroutine vide. C'est bien `app.main.init_db` qu'il faut viser : `app/main.py`
fait `from app.db.database import init_db`, donc le nom est lié à l'import et
remplacer celui de `app.db.database` ne changerait rien au lifespan.

Mesuré : **aucun test du dépôt ne dépend d'`init_db`**. Le verrou 1 rend déjà
celui-ci inutile — c'est le principe d'un second verrou.

### Les trois modules OAuth passent par `tests/db_guard.py`

`test_oauth_consent`, `test_oauth_provider` et `test_oauth_wiring` appelaient
`create_async_engine(app_engine.url)` avec pour seule garde
`if app_engine is None: raise`. Autrement dit : **ils refusaient l'absence de
base et acceptaient la production sans broncher.**

Ils appellent désormais `make_engine(SCHEMA)`, comme
`test_universe_endpoints` et `test_watchlist_endpoints`. Cinq modules sur cinq.

**Pourquoi `db_guard` et pas seulement la conftest** : les deux les couvrent,
et pour des raisons différentes. La conftest les protège en neutralisant la
variable ; `db_guard` les protège même si quelqu'un leur repasse une URL
distante à la main, et il **skippe proprement** au lieu de lever quand aucune
base jetable n'est disponible. Le skip est le comportement voulu — un `raise`
annoncerait une régression là où il manque seulement un Postgres. C'est aussi
ce qui fait passer les 59 erreurs mesurées sans base en 59 skips.

## 3. Le point d'accroche est-il assez amont ? La preuve

pytest importe le `conftest.py` d'un répertoire **avant** les modules de test
qu'il contient. Mais un raisonnement ne suffit pas : la conftest **enregistre**,
au moment où elle s'exécute, si `app.db.database` était déjà dans `sys.modules`.

```python
_APP_DB_WAS_ALREADY_IMPORTED: bool = "app.db.database" in sys.modules
```

`tests/test_db_guard_env.py::test_the_conftest_runs_before_any_engine_is_built`
vérifie que ce drapeau vaut `False`. S'il valait `True`, un engine aurait déjà
été construit depuis la vraie `DATABASE_URL` et la réécriture arriverait trop
tard. Le jour où un plugin ou un `conftest.py` de rang supérieur importerait
l'application plus tôt, **ce test tomberait** — et le garde-fou cesserait
d'être silencieusement faux.

Un second mécanisme conditionne tout : `app/config.py` appelle `load_dotenv()`,
et le `.env` du dépôt porte la vraie `DATABASE_URL`. La parade tient parce que
`load_dotenv` **n'écrase pas** une variable déjà présente. Si `override=True` y
était ajouté un jour, la parade sauterait sans bruit — d'où
`test_the_dotenv_file_cannot_win_over_the_guard`, qui exerce la bibliothèque au
lieu de faire confiance à son défaut documenté.

## 4. Comment le DDL est capté — un déclencheur Postgres, pas un inventaire

`tests/test_db_guard_env.py` fabrique une base **jetable et locale** qui joue le
rôle de la production, y pose un *event trigger* sur `ddl_command_start` et
`sql_drop` qui journalise **chaque commande DDL réellement exécutée**, puis
lance un vrai `pytest` avec `DATABASE_URL` pointant dessus — sur deux tests
RÉELS de la suite, un par trou.

C'est le pendant de `tests/test_no_nominal_ddl.py`, qui capte le SQL côté
client : ici la capture est **côté serveur**, donc elle attrape aussi ce qu'un
autre processus aurait émis. Un instantané de catalogue aurait détecté l'EFFET
d'un DDL ; le déclencheur en capte la COMMANDE, y compris celle qui n'aurait
rien changé.

Un **contrôle négatif** appelle `init_db()` directement dans un sous-processus
qui n'importe pas la conftest, et vérifie que le journal se remplit — sans lui,
un déclencheur mal posé ou un sous-processus mort au démarrage rendraient un
journal vide et le test passerait au vert en ne vérifiant rien.

### Ce que le retrait de la parade fait tomber, mesuré

Les deux verrous sont redondants **par construction**, donc aucun test de bout
en bout ne peut tomber sur le retrait d'un seul : l'autre rattrape. Le contrôle
négatif a donc été fait verrou par verrou, le 2026-09-13 :

| parade retirée | tests en échec |
|---|---|
| verrou 1 seul | **1** — `test_the_dotenv_file_cannot_win_over_the_guard` |
| verrou 2 seul | **1** — `test_init_db_is_neutralised_for_the_whole_session` |
| **les deux** | **4**, dont les deux tests de bout en bout |

Chaque verrou a son détecteur propre, et la propriété de bout en bout a le
sien. Aucun retrait ne passe inaperçu.

## 5. Ce que la parade protège — et ce qu'elle ne protège PAS

### Protégé

- **`pytest`, quel que soit le module**, y compris ceux à écrire.
- **Le lifespan**, par les deux verrous.
- **Les cinq modules à schéma**, par `db_guard` ET par la neutralisation de la
  variable.
- **Un `TEST_DATABASE_URL` rempli par erreur avec l'URL Railway** : refusé, avec
  un message qui nomme l'hôte et jamais l'URL — qui porte un mot de passe.

### NON protégé, et il faut le savoir

- **`uvicorn`**, et c'est voulu : lancer l'application en local contre la
  production est un geste délibéré, pas un effet de bord.
- **Un script ad hoc** — `python -c "import app.main"`, `python -m scripts.…` —
  qui n'importe pas la conftest. Les scripts `refresh_*` écrivent en production
  à dessein.
- **Un module de test qui reposerait lui-même `os.environ["DATABASE_URL"]`**
  après la conftest. Rien ne l'en empêche ; la revue de PR reste le seul
  garde-fou sur ce point.
- **Le DML.** La parade porte sur l'accessibilité de la base, donc elle empêche
  aussi les écritures de données — mais elle n'a pas été conçue pour ça et ne
  le revendique pas.

## 6. Lancer la suite localement

**Sans rien installer**, sur un poste dont `DATABASE_URL` désigne la
production :

```bash
python -m pytest
```

La suite tourne, la production est **injoignable**, et les modules qui ont
besoin d'un Postgres se skippent en le disant. L'en-tête du run l'annonce :

```
db de test : AUCUNE — aucune base jetable : DATABASE_URL neutralisée pour la
durée de la suite (elle désignait switchyard.proxy.rlwy.net)
```

**Avec la couverture complète**, il faut un Postgres jetable :

```bash
docker run --rm -d -p 5433:5432 -e POSTGRES_PASSWORD=test --name ft-test postgres:16
export TEST_DATABASE_URL="postgresql://postgres:test@localhost:5433/postgres"
python -m pytest
```

Sans Docker — cas mesuré sur un poste Windows, moins de dix minutes une fois :
télécharger les binaires Postgres, `initdb -D <dir> -U postgres --pwfile=…`,
puis `pg_ctl -D <dir> -o "-p 5433" start`, et poser la même variable.

L'en-tête dit alors :

```
db de test : localhost — TEST_DATABASE_URL (hôte local)
```

## 7. Ce que cette PR ne fait pas

- **Elle ne corrige aucun code de production** — contrainte du chantier, et
  aucune ligne ne s'est révélée indispensable.
- **Elle ne rend pas `DATABASE_URL` inoffensive hors pytest.** Voir §5.
- **Elle ne supprime pas le besoin de `tests/db_guard.py`.** Les deux
  mécanismes se recouvrent partiellement et se rattrapent l'un l'autre ; c'est
  le point.

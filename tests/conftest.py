"""Fixtures partagées, et LE GARDE-FOU QUI EMPÊCHE LA SUITE D'ÉCRIRE EN PROD.

Lire `docs/test-db-guard.md` pour ce qui est protégé, ce qui ne l'est pas, et
comment lancer la suite localement. Les mesures qui l'ont motivé :
`docs/phase0/lifespan-ddl-guard.md`.

## Le problème, en trois lignes

`app/db/database.py` lit `DATABASE_URL` **à l'import** et en construit un
engine. Le lifespan de l'application appelle `init_db()`, donc `create_all`,
**sur cet engine** — jamais sur `TEST_DATABASE_URL`, qui ne pilote que les
moteurs des modules de test. Cinq modules démarrent ce lifespan via
`with TestClient(app)`. Trois autres construisent leur propre moteur depuis la
même variable et y font `CREATE SCHEMA` puis `DROP SCHEMA … CASCADE`.

Constaté, pas supposé : deux tables et un schéma entier ont été créés dans la
base de production depuis `pytest`.

## La parade, en deux verrous indépendants

1. **`DATABASE_URL` est réécrite ici, avant tout import applicatif.** Ce qui est
   inatteignable ne peut pas recevoir de DDL — c'est la protection la plus
   large, parce qu'elle agit sur la variable et non sur un appelant. Elle couvre
   donc aussi le module que personne n'a encore écrit.
2. **`init_db` est neutralisé** pour toute la session (`_no_init_db` plus bas).
   Le premier verrou rend déjà le second inutile ; c'est le principe. Si un jour
   quelqu'un contourne la réécriture, le lifespan reste muet.

## POURQUOI CE POINT D'ACCROCHE EST ASSEZ AMONT

pytest importe le `conftest.py` d'un répertoire **avant** les modules de test
qu'il contient. Ce fichier est donc exécuté avant `tests/test_*.py`, et la
réécriture ci-dessous a lieu avant la ligne `from app import config`, qui est le
premier import applicatif de la suite.

Ça ne se démontre pas par un raisonnement : `_APP_DB_WAS_ALREADY_IMPORTED`
enregistre si `app.db.database` était **déjà** dans `sys.modules` au moment où
ce fichier s'exécute. `tests/test_db_guard_env.py` vérifie que ce drapeau vaut
`False` — autrement dit que personne n'a construit d'engine avant nous. Le jour
où un plugin ou un `conftest.py` de rang supérieur importerait l'application
plus tôt, ce test tomberait, et le garde-fou cesserait d'être silencieusement
faux.
"""

from __future__ import annotations

import os
import sys
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx
import pytest

# --- LE DRAPEAU DE PREUVE ---------------------------------------------------
#
# Relevé AVANT toute réécriture et avant tout import applicatif. S'il valait
# `True`, un engine aurait déjà été construit depuis la vraie `DATABASE_URL` et
# la réécriture arriverait trop tard. Vérifié par un test.
_APP_DB_WAS_ALREADY_IMPORTED: bool = "app.db.database" in sys.modules

# Hôtes considérés comme locaux, donc jetables. **Liste blanche, pas liste
# noire** — même raisonnement que `tests/db_guard.py` : énumérer les suffixes
# des hébergeurs connus laisserait passer le prochain.
_LOCAL_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"}
)

TEST_DB_ENV = "TEST_DATABASE_URL"
APP_DB_ENV = "DATABASE_URL"


def _host_of(url: str) -> str:
    """L'hôte d'une URL, en minuscules. Jamais l'URL : elle porte un mot de passe."""
    return (urlsplit(url).hostname or "").lower()


def _resolve_test_database_url() -> tuple[str, str]:
    """`(url à poser, raison)`. Une chaîne VIDE signifie « aucune base ».

    Ordre de résolution, délibéré :

    1. `TEST_DATABASE_URL` si elle est posée — une variable remplie à la main
       est une intention. Elle est quand même refusée sur un hôte non local :
       l'erreur la plus fréquente y est un copier-coller de l'URL Railway, et
       ce cas a déjà coûté deux tables en production.
    2. `DATABASE_URL` **si son hôte est local** — le poste a déjà un Postgres
       jetable, inutile d'en exiger un second.
    3. sinon, **la chaîne vide**. C'est le cas du poste branché sur la
       production, et c'est là que tout se joue : `app/db/database.py` laisse
       alors `engine` à `None`, donc `init_db` sort en no-op et **aucune
       connexion n'est ouverte vers la production**. Les modules qui ont besoin
       d'une base se SKIPPENT par `tests/db_guard.py`.

    Le point 3 est plus fort qu'un simple refus de DDL : il rend la production
    **injoignable** depuis la suite. On ne protège pas ce qu'on ne touche pas.
    """
    configured = os.environ.get(TEST_DB_ENV, "").strip()
    if configured:
        host = _host_of(configured)
        if host not in _LOCAL_HOSTS:
            raise RuntimeError(
                f"{TEST_DB_ENV} désigne {host or 'un hôte inconnu'}, hors machine "
                "locale. Cette variable doit pointer un Postgres JETABLE : la "
                "suite y crée et y détruit des schémas. Voir docs/test-db-guard.md."
            )
        return configured, f"{TEST_DB_ENV} (hôte local)"

    current = os.environ.get(APP_DB_ENV, "").strip()
    if current and _host_of(current) in _LOCAL_HOSTS:
        return current, f"{APP_DB_ENV} pointait déjà un hôte local"

    return "", (
        f"aucune base jetable : {APP_DB_ENV} neutralisée pour la durée de la "
        f"suite (elle désignait {_host_of(current) or 'un hôte non local'})"
    )


# --- LA RÉÉCRITURE, AVANT TOUT IMPORT APPLICATIF ----------------------------
#
# Elle DOIT rester au-dessus du `from app import config` ci-dessous. `load_dotenv`
# n'écrase pas une variable déjà présente dans l'environnement (`override=False`
# par défaut), donc poser la valeur ici gagne aussi contre le `.env`.
TEST_DATABASE_URL, TEST_DATABASE_REASON = _resolve_test_database_url()
os.environ[APP_DB_ENV] = TEST_DATABASE_URL

# Charge .env avant tout import applicatif : `app.db.database` lit DATABASE_URL
# au moment de l'import. Sans ça, l'ordre d'import des modules de test décide
# si l'engine est configuré, et les tests passent ou échouent selon l'ordre des
# arguments passés à pytest.
from app import config  # noqa: E402,F401


def pytest_report_header(config: Any) -> list[str]:
    """Dire, en tête de run, sur quelle base la suite tourne.

    Un garde-fou silencieux finit par être oublié, puis contourné. Celui-ci
    annonce son effet à chaque lancement — et l'hôte seul, jamais l'URL.
    """
    target = _host_of(TEST_DATABASE_URL) or "AUCUNE"
    return [f"db de test : {target} — {TEST_DATABASE_REASON}"]


@pytest.fixture(autouse=True, scope="session")
def _no_init_db() -> Any:
    """SECOND VERROU : `init_db` ne fait rien de toute la session.

    `app/main.py` fait `from app.db.database import close_db, init_db`, donc le
    nom est LIÉ à l'import : c'est `app.main.init_db` qu'il faut remplacer, pas
    `app.db.database.init_db`, que le lifespan ne regarde plus.

    Mesuré (`docs/phase0/lifespan-ddl-guard.md` §4) : **aucun test du dépôt ne
    dépend d'`init_db`**. Le neutraliser ne coûte rien, et il reste efficace le
    jour où quelqu'un contournerait la réécriture de `DATABASE_URL`.

    `monkeypatch` n'est pas utilisable ici : il est de portée fonction. D'où le
    remplacement manuel, avec restauration en sortie de session.
    """
    import app.main as main_module

    async def _noop() -> None:
        return None

    original = main_module.init_db
    main_module.init_db = _noop
    try:
        yield
    finally:
        main_module.init_db = original


class FakeCache:
    """Cache no-op : get renvoie toujours None, set ignore."""

    enabled = False

    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None

    async def delete(self, key: str) -> None:
        return None

    @staticmethod
    def build_key(namespace: str, *parts: Any) -> str:
        chunks = [namespace]
        for p in parts:
            chunks.append(p.upper() if isinstance(p, str) else str(p))
        return ":".join(chunks)


def mock_transport(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def attach_mock(client_obj: Any, handler: Callable[[httpx.Request], httpx.Response]) -> None:
    """Remplace le client httpx interne par un client à transport mocké."""
    client_obj.client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=15.0
    )


@pytest.fixture(autouse=True)
def _vider_le_cache_de_freshness():
    """D249 : le bloc `freshness` de `/api/v1/health` est borné à une minute.

    Trente-six appels de la route vivent dans vingt-deux fichiers de test, et
    chacun pose son propre faux moteur. Sans cette purge, deux tests qui
    s'enchaînent en moins d'une minute partageraient le payload bâti sur le
    moteur du PREMIER — un faux vert, et de la pire espèce : il rendrait vert
    un test qui ne mesure plus rien.

    Avant ET après : un test qui remplit le cache ne doit pas le laisser au
    suivant, même s'il échoue.
    """
    from app.routes import health as _health

    _health.vider_cache_freshness()
    yield
    _health.vider_cache_freshness()

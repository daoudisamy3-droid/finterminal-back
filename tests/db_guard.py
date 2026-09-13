"""Le garde-fou des tests qui exécutent du DDL — UNE seule définition.

Certains modules de test créent puis DÉTRUISENT un schéma Postgres pour y
exercer le vrai SQL sur des fixtures réelles. Le DDL part sur la base que
`DATABASE_URL` désigne, et sur un poste branché sur la production c'est la base
`railway` — celle qui porte `transactions`, la seule table non reconstructible
du dépôt. Un `DROP SCHEMA` mal ciblé n'a pas de `rollback`.

Ce module a été extrait de `test_universe_endpoints.py` quand un second module
(`test_watchlist_endpoints.py`) a eu besoin du même garde-fou. **Il n'en existe
volontairement qu'une copie** : deux gardes identiques dérivent, et le jour où
l'un est durci l'autre laisse passer. Les trois tests qui vérifient ce garde-fou
vivent dans `test_universe_endpoints.py` et continuent de l'exercer par import.

Chaque module appelant apporte SON nom de schéma. C'est la seule chose qui
change d'un module à l'autre, et la partager ferait que deux modules lancés
ensemble se détruiraient mutuellement leurs tables.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.db.database import engine as app_engine

# La variable à poser pour faire tourner ces modules. Nommée dans chaque
# message de refus — un garde-fou qui ne dit pas comment le satisfaire finit
# contourné en le supprimant.
TEST_DB_ENV = "TEST_DATABASE_URL"

# Hôtes acceptés en repli sur `DATABASE_URL`. **Liste blanche, pas liste
# noire** : énumérer les suffixes des hébergeurs connus (`rlwy.net`,
# `railway.app`, `neon.tech`, `supabase.co`...) laisserait passer le prochain.
# Ce qui est sûr, c'est une base qui tourne sur la machine du test.
_LOCAL_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"}
)

# Hôtes explicitement nommés production. Redondant avec la liste blanche dans
# le cas du repli ; il sert quand quelqu'un pose `TEST_DATABASE_URL` lui-même,
# où seule une interdiction nommée peut arrêter un copier-coller de l'URL
# Railway.
_PRODUCTION_HOST_MARKERS = ("rlwy.net", "railway.app", "railway.internal")


def _host_of(url: object) -> str:
    """Hôte d'une URL de base, en minuscules. Jamais l'URL elle-même.

    Les messages de refus ne portent QUE l'hôte : une URL Postgres complète
    contient le mot de passe, et un garde-fou qui fait fuiter un secret dans
    une sortie de test est un défaut de plus, pas de moins.
    """
    return (urlsplit(str(url)).hostname or "").lower()


def refuse_if_production(url: object, *, source: str, schema: str = "") -> None:
    """Lève si `url` désigne un hôte de production. Ne rend rien.

    Appelée AVANT toute connexion : les modules appelants exécutent
    `CREATE SCHEMA` puis `DROP SCHEMA ... CASCADE`, et un DDL destructeur ne se
    vérifie pas après coup.
    """
    host = _host_of(url)
    if any(marker in host for marker in _PRODUCTION_HOST_MARKERS):
        target = f" {schema}" if schema else ""
        raise RuntimeError(
            f"{source} désigne un hôte de PRODUCTION ({host}). Ce module "
            f"exécute CREATE SCHEMA puis DROP SCHEMA{target} CASCADE : il lui "
            f"faut une base jetable. Poser {TEST_DB_ENV} sur un Postgres local."
        )


def make_engine(schema: str):
    """Moteur de test sur `schema`, sur une base qui n'est PAS la production.

    Ordre de résolution, délibéré :

    1. `TEST_DATABASE_URL` si elle est posée — une variable remplie à la main
       est une intention. Elle est quand même refusée sur un hôte Railway :
       l'intention la plus fréquente y est un copier-coller.
    2. `DATABASE_URL` **uniquement si son hôte est local**. Tout autre hôte
       skippe le module ; c'est le cas nominal sur un poste branché sur la
       prod, et le run par défaut cesse d'y écrire.

    `NullPool` parce que setup, requêtes et teardown tournent dans des boucles
    asyncio distinctes.
    """
    configured = os.getenv(TEST_DB_ENV, "").strip()
    if configured:
        refuse_if_production(configured, source=TEST_DB_ENV, schema=schema)
        return create_async_engine(
            configured.replace("postgresql://", "postgresql+asyncpg://", 1),
            poolclass=NullPool,
        ).execution_options(schema_translate_map={None: schema})

    if app_engine is None:
        pytest.skip(
            f"Aucune base de test : poser {TEST_DB_ENV} (Postgres jetable) ou "
            "DATABASE_URL sur un Postgres local.",
            allow_module_level=True,
        )

    host = _host_of(app_engine.url)
    if host not in _LOCAL_HOSTS:
        # SKIP et non FAIL : rien n'est cassé, c'est la base sûre qui manque.
        # Un `fail` annoncerait une régression inexistante ; un run silencieux
        # annoncerait un vert qui n'a rien exercé.
        pytest.skip(
            f"DATABASE_URL pointe {host or 'un hôte inconnu'}, hors machine "
            f"locale. Ce module exécute CREATE SCHEMA puis DROP SCHEMA "
            f"{schema} CASCADE et refuse de le faire ailleurs que sur une base "
            f"jetable — poser {TEST_DB_ENV}.",
            allow_module_level=True,
        )

    refuse_if_production(app_engine.url, source="DATABASE_URL", schema=schema)
    return create_async_engine(app_engine.url, poolclass=NullPool).execution_options(
        schema_translate_map={None: schema}
    )

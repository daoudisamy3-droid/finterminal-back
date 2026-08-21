"""Connexion PostgreSQL async (SQLAlchemy 2.0).

Railway fournit DATABASE_URL au format `postgresql://...`. SQLAlchemy async
nécessite `postgresql+asyncpg://...` : la conversion est automatique.

Dégradation gracieuse : si DATABASE_URL est absente, l'engine reste None,
l'app démarre quand même (les endpoints portfolio renverront alors une erreur
explicite, mais les 16 endpoints ticker ne sont pas impactés).
"""

from __future__ import annotations

import logging
import os
from typing import Any, AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base déclarative SQLAlchemy pour les modèles portfolio."""


def _normalize_db_url(raw: str) -> str:
    """Force le driver asyncpg sur l'URL PostgreSQL fournie par Railway."""
    if raw.startswith("postgresql+asyncpg://"):
        return raw
    if raw.startswith("postgresql://"):
        return raw.replace("postgresql://", "postgresql+asyncpg://", 1)
    if raw.startswith("postgres://"):
        return raw.replace("postgres://", "postgresql+asyncpg://", 1)
    return raw


DATABASE_URL: str = os.getenv("DATABASE_URL", "")
_NORMALIZED_URL: str = _normalize_db_url(DATABASE_URL) if DATABASE_URL else ""

engine: AsyncEngine | None = None
AsyncSessionLocal: async_sessionmaker[AsyncSession] | None = None

if _NORMALIZED_URL:
    engine = create_async_engine(_NORMALIZED_URL, pool_pre_ping=True, future=True)
    AsyncSessionLocal = async_sessionmaker(
        engine, expire_on_commit=False, class_=AsyncSession
    )
else:
    logger.warning("Portfolio désactivé : DATABASE_URL absente")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dépendance FastAPI : fournit une session DB par requête."""
    if AsyncSessionLocal is None:
        raise RuntimeError("Base de données non configurée : DATABASE_URL absente")
    async with AsyncSessionLocal() as session:
        yield session


# Tables recréées au boot quand elles sont VIDES, pour absorber une évolution
# de schéma. Une table qui contient des données n'est jamais supprimée : elle
# se migre à la main.
#
# Pourquoi c'est nécessaire : `create_all` crée les tables MANQUANTES et ne
# touche jamais à celles qui existent. Ajouter une colonne à une table déjà
# créée ne l'atteint donc pas, et le défaut ne se voit qu'à la première
# écriture, en production, sous la forme d'une colonne inconnue. C'est le
# risque exact que porte toute PR qui ajoute une colonne ici.
#
# Les trois tables listées ont en commun d'être **sans valeur à conserver**
# quand elles sont vides, et ce sont les seules :
#
# - `transactions` — la seule table non reconstructible du dépôt, d'où la
#   garde sur le comptage ; vide, il n'y a rien à perdre ;
# - `oauth_authorization_codes` — des demandes qui expirent en 5 minutes ;
# - `oauth_tokens` — au pire, une reconnexion depuis claude.ai.
#
# `universe`, `thirteenf_breadth` et `financial_metrics` en sont absentes à
# dessein : leurs `refresh_*` les régénèrent, et une recréation au boot
# masquerait une ingestion oubliée derrière une table vide mais neuve.
_RECREATED_WHEN_EMPTY: tuple[str, ...] = (
    "transactions",
    "oauth_authorization_codes",
    "oauth_tokens",
)


async def init_db() -> None:
    """Crée les tables au démarrage (no-op si DB non configurée).

    Les tables de `_RECREATED_WHEN_EMPTY` qui existent mais sont vides sont
    recréées pour absorber les évolutions de schéma (ex: created_at
    timezone-aware, `state` sur les codes d'autorisation). Une table contenant
    des données n'est jamais supprimée.
    """
    if engine is None:
        logger.warning("init_db ignoré : DATABASE_URL absente")
        return
    from app.db import models  # noqa: F401  (enregistre les tables sur Base.metadata)

    def _migrate_empty(sync_conn: Any) -> None:
        from sqlalchemy import inspect, text

        inspector = inspect(sync_conn)
        for name in _RECREATED_WHEN_EMPTY:
            if not inspector.has_table(name):
                continue
            count = sync_conn.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar()
            if count == 0:
                logger.info("Table %s vide : recréation pour MAJ schéma", name)
                Base.metadata.tables[name].drop(sync_conn)

    async with engine.begin() as conn:
        await conn.run_sync(_migrate_empty)
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Base de données initialisée (tables créées)")


async def close_db() -> None:
    """Ferme l'engine async."""
    if engine is not None:
        await engine.dispose()

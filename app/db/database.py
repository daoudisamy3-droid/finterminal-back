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


async def init_db() -> None:
    """Crée les tables au démarrage (no-op si DB non configurée).

    Si la table `transactions` existe déjà mais est vide, elle est recréée
    pour absorber les évolutions de schéma (ex: created_at timezone-aware).
    Une table contenant des données n'est jamais supprimée.
    """
    if engine is None:
        logger.warning("init_db ignoré : DATABASE_URL absente")
        return
    from app.db import models  # noqa: F401  (enregistre les tables sur Base.metadata)

    def _migrate_empty(sync_conn: Any) -> None:
        from sqlalchemy import inspect, text

        inspector = inspect(sync_conn)
        if inspector.has_table("transactions"):
            count = sync_conn.execute(
                text("SELECT COUNT(*) FROM transactions")
            ).scalar()
            if count == 0:
                logger.info("Table transactions vide : recréation pour MAJ schéma")
                models.Transaction.__table__.drop(sync_conn)

    async with engine.begin() as conn:
        await conn.run_sync(_migrate_empty)
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Base de données initialisée (tables créées)")


async def close_db() -> None:
    """Ferme l'engine async."""
    if engine is not None:
        await engine.dispose()

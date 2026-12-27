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

from app.config import DB_MAX_OVERFLOW, DB_POOL_SIZE, DB_POOL_TIMEOUT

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
    engine = create_async_engine(
        _NORMALIZED_URL,
        pool_pre_ping=True,
        future=True,
        # D252 : réglés explicitement, et les valeurs portent leur mesure dans
        # `app/config.py`. Sans eux, SQLAlchemy appliquait 5 + 10 connexions et
        # une attente de 30 s — plus longue que le timeout du front.
        pool_size=DB_POOL_SIZE,
        max_overflow=DB_MAX_OVERFLOW,
        pool_timeout=DB_POOL_TIMEOUT,
    )
    AsyncSessionLocal = async_sessionmaker(
        engine, expire_on_commit=False, class_=AsyncSession
    )
else:
    logger.warning("Portfolio désactivé : DATABASE_URL absente")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dépendance FastAPI : fournit une session DB par requête.

    **Elle tient la connexion jusqu'à la RÉPONSE**, appels réseau compris.
    Mesuré le 2026-12-26 (D252) : treize routes la reçoivent et attendent
    ensuite un appel réseau, sur une réserve de vingt-cinq connexions. Une
    route qui lit la base PUIS travaille longtemps doit employer
    `open_session` et rendre la connexion avant de travailler.
    """
    if AsyncSessionLocal is None:
        raise RuntimeError("Base de données non configurée : DATABASE_URL absente")
    async with AsyncSessionLocal() as session:
        yield session


async def release_session(db: Any) -> None:
    """Rend la connexion à la réserve AVANT un appel réseau. Une seule fois écrit.

    D290. Mesuré en production le 2026-12-26 : une route tient sa connexion
    jusqu'à la réponse, donc sa durée de bout en bout **est** la tenue —
    **10,5 s** sur `/portfolio/risk`, **18,0 s** sur `/watchlist/metrics`,
    sur une réserve de vingt-cinq connexions. Rendre la connexion dès la
    dernière lecture la ramène à quelques millisecondes.

    **Une aide et non douze lignes recopiées**, pour deux raisons mesurées :

    1. la garde `is not None` n'est pas décorative — les tests de plusieurs de
       ces routes substituent `lambda: None` par `dependency_overrides`, et une
       fermeture naïve ferait planter la route par sa propre doublure (vu sur
       `/dca/projection`, trois tests tombés d'un coup) ;
    2. `Depends(get_db)` doit RESTER dans chaque signature, parce que c'est par
       lui que ces doublures entrent. Le retirer retire le point de
       substitution.

    Idempotent : le `async with` de `get_db` refermera une session déjà fermée.
    Et elle ne commite rien — **à n'employer que sur un chemin de LECTURE**.

    **Elle tolère une doublure SANS `close`, et ce n'est pas de la
    complaisance.** Le critère posé d'avance (`docs/phase0/d290-connexions-tenues.md`,
    C4) disait : « si un seul test doit être réécrit pour accommoder le
    correctif, c'est le correctif qu'on revoit ». Huit tests de
    `macro-context` substituent un objet qui n'expose que `execute` — leur
    doublure dit exactement ce que la route utilise, et c'est une bonne
    doublure. Exiger `close` d'elle reviendrait à faire porter par les tests
    le coût d'un détail d'infrastructure qui ne les concerne pas.
    """
    fermer = getattr(db, "close", None)
    if callable(fermer):
        await fermer()


def open_session() -> Any:
    """Session DB à portée EXPLICITE, à refermer avant tout appel réseau.

    D252 (F24, F53). `Depends(get_db)` tient la connexion jusqu'à la réponse :
    une route qui lit la base en 50 ms puis attend un appel réseau et un calcul
    de 913 ms immobilise une connexion pendant tout ce temps, sur une réserve
    qui en compte vingt-cinq. `open_session` rend la main dès la sortie du
    bloc `async with`.

    Même erreur levée que `get_db` quand la base n'est pas configurée : une
    route qui bascule de l'une à l'autre ne doit pas changer de comportement
    sur ce point.
    """
    if AsyncSessionLocal is None:
        raise RuntimeError("Base de données non configurée : DATABASE_URL absente")
    return AsyncSessionLocal()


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
# --- LES DEUX CONDITIONS, ET LA SECONDE EST CELLE QU'ON OUBLIE --------------
#
# Une table mérite d'être ici si, et seulement si :
#
# 1. **elle n'a rien à perdre quand elle est vide** — c'est la condition
#    évidente, et elle a toujours été écrite ;
# 2. **être vide n'est PAS son état de régime.** C'est celle qui manquait, et
#    son oubli coûte un `DROP TABLE` suivi d'un `CREATE TABLE` à CHAQUE
#    démarrage, pour rien.
#
# La seconde découle du rôle de ce mécanisme : il absorbe une évolution de
# schéma, donc il doit se déclencher **exceptionnellement**. Une table dont
# l'état normal est « vide » le déclenche à tous les coups, et transforme un
# rattrapage ponctuel en DDL permanent.
#
# --- POURQUOI `oauth_authorization_codes` N'Y EST PLUS ----------------------
#
# Elle satisfaisait la condition 1 — des demandes qui expirent en 5 minutes,
# rien à conserver — et violait la condition 2 de la façon la plus complète
# possible : **son état de régime EST le vide**. Un code vit cinq minutes, et
# `_purge_expired` (`app/services/oauth_provider.py:396`) efface les périmés à
# chaque émission. La table est donc vide en permanence, sauf pendant les
# quelques secondes d'un flux de connexion.
#
# Conséquence mesurée le 2026-09-13 (`docs/phase0/lifespan-ddl-guard.md` §2.4) :
# elle était vide en production, donc CHAQUE démarrage émettait
#
#     DROP TABLE oauth_authorization_codes
#     CREATE TABLE oauth_authorization_codes (…)
#     CREATE INDEX ix_oauth_authorization_codes_client_id …
#     CREATE INDEX ix_oauth_authorization_codes_expires_at …
#
# C'était le SEUL DDL de régime nominal du dépôt — celui qui interdisait, à lui
# seul, de faire tourner l'application sous un rôle Postgres sans droit DDL.
#
# **Ne pas l'y remettre par réflexe.** « Elle est vide, donc on ne perd rien »
# est vrai et ne suffit pas : c'est précisément parce qu'elle est TOUJOURS vide
# qu'elle n'a rien à faire ici. Le jour où son schéma change, la migration est
# un `DROP TABLE` manuel — une ligne, sur une table sans contenu.
# `tests/test_no_nominal_ddl.py` échoue si elle revient.
#
# --- LES DEUX QUI RESTENT ---------------------------------------------------
#
# - `transactions` — la seule table non reconstructible du dépôt, d'où la garde
#   sur le comptage. Son état de régime est PEUPLÉ (46 lignes mesurées le
#   2026-09-13) ; elle n'est vide que sur une base neuve, et il n'y a alors rien
#   à perdre ;
# - `oauth_tokens` — au pire, une reconnexion depuis claude.ai. Peuplée tant
#   qu'un client est connecté (4 lignes mesurées le 2026-09-13). Elle satisfait
#   donc la condition 2 *aujourd'hui*, et la violerait pendant toute période
#   sans client connecté : cas frontière, laissé tel quel à dessein et signalé
#   dans `docs/no-nominal-ddl.md` plutôt que tranché au passage.
#
# `universe`, `thirteenf_breadth` et `financial_metrics` en sont absentes à
# dessein : leurs `refresh_*` les régénèrent, et une recréation au boot
# masquerait une ingestion oubliée derrière une table vide mais neuve.
#
# `watchlist` et `halal_status` en sont absentes par la condition 2 : une
# watchlist vide est l'état du premier jour, et `halal_status` attend une saisie
# manuelle qui n'a pas encore eu lieu.
_RECREATED_WHEN_EMPTY: tuple[str, ...] = (
    "transactions",
    "oauth_tokens",
)


async def init_db() -> None:
    """Crée les tables au démarrage (no-op si DB non configurée).

    Les tables de `_RECREATED_WHEN_EMPTY` qui existent mais sont vides sont
    recréées pour absorber les évolutions de schéma (ex: `created_at`
    timezone-aware). Une table contenant des données n'est jamais supprimée.

    **Sur un schéma déjà conforme, cette fonction n'émet AUCUN DDL** — ni
    destructeur, ni même un `CREATE`. C'est la propriété que verrouille
    `tests/test_no_nominal_ddl.py`, et elle n'était pas vraie avant le retrait
    d'`oauth_authorization_codes` de la liste.

    L'exemple `state` sur les codes d'autorisation a quitté cette docstring avec
    la table qu'il citait : il désignait un membre de la liste qui n'en fait
    plus partie.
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

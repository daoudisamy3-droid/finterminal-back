"""Les trois routes de lecture de la liste d'exclusion éthique.

    GET /api/v1/exclusions/check?symbols=RIO,EOG   le verdict par titre
    GET /api/v1/exclusions/sources                 l'état de chaque source
    GET /api/v1/exclusions                         les entrées, fenêtrées

**AUCUNE ROUTE D'ÉCRITURE, et c'est la même garantie que le lot 1.** Les listes
sont rechargées par `python -m scripts.refresh_exclusions`, et un rapprochement
approché n'entre en base que validé à la main. Une route d'écriture derrière la
clé partagée — qui part dans le bundle du front — laisserait modifier, depuis
les devtools, la liste qui interdit de proposer un titre.

Les trois routes rendent **200** en toute circonstance : base injoignable →
`source: "none"` avec `unavailable_reason`, jamais un 500. C'est la règle de
dégradation gracieuse du dépôt, et elle compte doublement ici : un agent qui
reçoit une erreur sur « ce titre est-il exclu ? » doit lire un refus explicite,
jamais un silence qu'il pourrait prendre pour un feu vert.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import and_, func, or_, select

from app.db import database as db_module
from app.db.models import ExclusionEntry, ExclusionMatch, ExclusionSourceState
from app.services.exclusion_sources import SOURCE_KEYS
from app.services.exclusions import (
    FAMILY,
    build_check_payload,
    build_entries_payload,
    build_sources_payload,
)

router = APIRouter(prefix="/api/v1/exclusions", tags=["exclusions"])
logger = logging.getLogger(__name__)

MAX_SYMBOLS = 50
DEFAULT_LIMIT = 100
MAX_LIMIT = 500


def _unavailable(reason: str = "store_unreachable") -> dict[str, Any]:
    """Même forme d'indisponibilité que le journal du lot 1."""
    return {"source": "none", "data": {"unavailable_reason": reason}, "family": FAMILY}


async def _latest_snapshots(session: Any) -> dict[str, date]:
    """Le dernier instantané ÉCRIT par source.

    Lu depuis les entrées et non depuis l'état : c'est la liste réellement
    servie qui compte, pas la dernière tentative. Une source dont la dernière
    exécution a échoué garde ainsi sa liste précédente — et `/sources` dit que
    sa dernière issue est un échec.
    """
    rows = await session.execute(
        select(ExclusionEntry.source, func.max(ExclusionEntry.snapshot_date)).group_by(
            ExclusionEntry.source
        )
    )
    return {row[0]: row[1] for row in rows.all()}


def _current_clause(snapshots: dict[str, date]) -> Any:
    """Les couples (source, SON dernier instantané), jamais les dates mises en commun.

    D52 : `/sources` filtrait sur l'ensemble des dates, et comptait en plus un
    ancien relevé d'une source daté du relevé courant d'une autre (`un_sc` 548
    pour 274, `uk_fcdo` 3 350 pour 1 684, mesuré le 2026-11-27).
    """
    return or_(
        *(
            and_(ExclusionEntry.source == src, ExclusionEntry.snapshot_date == day)
            for src, day in snapshots.items()
        )
    )


@router.get("/check")
async def check_exclusions(
    symbols: str = Query(..., description="symboles séparés par une virgule, 1 à 50"),
) -> dict[str, Any]:
    """« Ces titres sont-ils sur une liste d'exclusion publiée ? »

    `excluded: false` n'est jamais servi seul : `coverage` dit sur combien de
    sources le « non » s'appuie. Un agent qui ne lirait que le booléen
    prendrait un trou d'ingestion pour un feu vert.
    """
    demandes = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if not demandes:
        return {"source": "none", "data": {"unavailable_reason": "no_symbol"}, "family": FAMILY}
    demandes = demandes[:MAX_SYMBOLS]

    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable()

    try:
        async with factory() as session:
            snapshots = await _latest_snapshots(session)
            matches = await session.execute(
                select(
                    ExclusionMatch.symbol,
                    ExclusionMatch.source,
                    ExclusionMatch.name_clean,
                    ExclusionMatch.company_name,
                    ExclusionMatch.method,
                    ExclusionMatch.score,
                    ExclusionMatch.validated_at,
                    ExclusionMatch.notes,
                ).where(ExclusionMatch.symbol.in_(demandes))
            )
            lignes = matches.all()

            # Les entrées de l'instantané courant, pour les seuls couples
            # (source, nom) réellement rapprochés : la preuve servie doit être
            # la ligne de liste la plus récente, jamais une archive.
            besoins = {(row[1], row[2]) for row in lignes}
            entrees: dict[tuple[str, str], dict[str, Any]] = {}
            if besoins:
                sources_utiles = {s for s, _ in besoins}
                rows = await session.execute(
                    select(ExclusionEntry).where(
                        ExclusionEntry.source.in_(sources_utiles),
                        ExclusionEntry.name_clean.in_({n for _, n in besoins}),
                    )
                )
                for entry in rows.scalars().all():
                    if snapshots.get(entry.source) != entry.snapshot_date:
                        continue
                    entrees[(entry.source, entry.name_clean)] = entry.to_dict()

            memberships: dict[str, list[dict[str, Any]]] = {s: [] for s in demandes}
            for symbol, source, name_clean, company, method, score, validated, notes in lignes:
                entry = entrees.get((source, name_clean))
                if entry is None:
                    # Rapproché, mais la source n'a plus cette société dans son
                    # instantané courant : ce n'est plus une exclusion. On ne la
                    # sert pas — c'est le cas d'une société réintégrée.
                    continue
                memberships[symbol].append(
                    {
                        "source": source,
                        "company_name": entry["company_name"],
                        "matched_as": company,
                        "match_method": method,
                        "match_score": score,
                        "match_validated_at": validated.isoformat() if validated else None,
                        "match_notes": notes,
                        "reason": entry["reason"],
                        "list_date": entry["list_date"],
                        "snapshot_date": entry["snapshot_date"],
                        "evidence_url": entry["evidence_url"],
                        "isin": entry["isin"],
                    }
                )

            checked = await session.execute(
                select(ExclusionSourceState.source, ExclusionSourceState.last_checked_on)
            )
            payload = build_check_payload(
                demandes,
                memberships,
                as_of=datetime.now(timezone.utc).date(),
                sources_ready=sorted(snapshots),
                checked_on={row[0]: row[1] for row in checked.all()},
            )
            return {"source": "database", "data": payload, "family": FAMILY}
    except Exception as exc:  # noqa: BLE001
        logger.warning("exclusions/check indisponible : %s", exc)
        return _unavailable()


@router.get("/sources")
async def exclusion_sources_state() -> dict[str, Any]:
    """L'état de chaque source : sa date de liste, son instantané, son issue.

    C'est la route qui dit ce que vaut un « non » servi par `/check`, et elle
    sert aussi les sources ÉCARTÉES avec leur motif mesuré : une absence
    expliquée vaut mieux qu'une absence muette.
    """
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable()
    try:
        async with factory() as session:
            states = await session.execute(select(ExclusionSourceState))
            etats = [s.to_dict() for s in states.scalars().all()]
            snapshots = await _latest_snapshots(session)
            counts_rows = await session.execute(
                select(ExclusionEntry.source, func.count())
                .where(
                    _current_clause(snapshots)
                    if snapshots
                    else ExclusionEntry.source.is_(None)
                )
                .group_by(ExclusionEntry.source)
            )
            counts = {row[0]: row[1] for row in counts_rows.all()}
            payload = build_sources_payload(
                etats, counts=counts, today=datetime.now(timezone.utc).date()
            )
            return {"source": "database", "data": payload, "family": FAMILY}
    except Exception as exc:  # noqa: BLE001
        logger.warning("exclusions/sources indisponible : %s", exc)
        return _unavailable()


@router.get("")
async def list_exclusions(
    source: str | None = Query(None, description=f"une des sources : {', '.join(SOURCE_KEYS)}"),
    q: str | None = Query(None, description="filtre sur le nom publié"),
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
) -> dict[str, Any]:
    """Les entrées de l'instantané courant, fenêtrées, avec ce que la fenêtre cache."""
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable()
    try:
        async with factory() as session:
            snapshots = await _latest_snapshots(session)
            if not snapshots:
                return {
                    "source": "none",
                    "data": {"unavailable_reason": "no_rows"},
                    "family": FAMILY,
                }
            demandees = {
                src: day for src, day in snapshots.items() if not source or src == source
            }
            if not demandees:
                return {
                    "source": "none",
                    "data": {"unavailable_reason": "unknown_source"},
                    "family": FAMILY,
                }
            query = select(ExclusionEntry).where(_current_clause(demandees))
            if q:
                query = query.where(ExclusionEntry.company_name.ilike(f"%{q}%"))
            total = await session.execute(
                select(func.count()).select_from(query.subquery())
            )
            rows = await session.execute(query.order_by(ExclusionEntry.company_name).limit(limit))
            payload = build_entries_payload(
                [entry.to_dict() for entry in rows.scalars().all()],
                limit=limit,
                rows_available=total.scalar() or 0,
            )
            return {"source": "database", "data": payload, "family": FAMILY}
    except Exception as exc:  # noqa: BLE001
        logger.warning("exclusions indisponible : %s", exc)
        return _unavailable()

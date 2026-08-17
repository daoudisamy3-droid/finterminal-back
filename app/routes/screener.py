"""Endpoints REST /api/v1/screener.

Servis 100 % depuis Postgres (table `universe`) : zéro appel réseau externe au
runtime. Couche de DÉCOUVERTE uniquement — aucune de ces valeurs ne doit
alimenter un calcul financier ou un signal.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.db.database import get_db
from app.db.models import Universe
from app.models.universe import (
    ALL_SENTINEL,
    DEFAULT_COUNTRY,
    LIST_COLUMNS,
    MARKET_CAP_ORDER,
    SCREENER_DEFAULT_LIMIT,
    SCREENER_MAX_LIMIT,
    SYMBOL_ORDER,
    UNIVERSE_SOURCE,
    WHITELIST_MIC_US,
    ScreenerOptions,
    ScreenerResponse,
    read_snapshot,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/screener", tags=["screener"])


def _is_all(value: str | None) -> bool:
    """True si le paramètre neutralise explicitement son filtre."""
    return value is not None and value.strip().lower() == ALL_SENTINEL


def build_filters(
    *,
    sector: str | None,
    industry: str | None,
    country: str | None,
    exchange: str | None,
    mic: str | None,
    market_cap: str | None,
    include_delisted: bool,
) -> list[ColumnElement[bool]]:
    """Traduit les paramètres de requête en clauses WHERE.

    Deux défauts implicites, tous deux neutralisables par un paramètre explicite :
    `country=United States` et la whitelist de MIC US (`mic=all` ou `mic=OTCM`
    pour élargir). Les lignes délistées sont exclues sauf `include_delisted=true`.
    """
    filters: list[ColumnElement[bool]] = []

    if not include_delisted:
        filters.append(Universe.delisted.is_(False))

    if country and not _is_all(country):
        filters.append(Universe.country == country)

    if mic is None:
        filters.append(Universe.mic.in_(sorted(WHITELIST_MIC_US)))
    elif not _is_all(mic):
        filters.append(Universe.mic == mic.strip().upper())

    if sector:
        filters.append(Universe.sector == sector)
    if industry:
        filters.append(Universe.industry == industry)
    if exchange:
        filters.append(Universe.exchange == exchange.strip().upper())
    if market_cap:
        filters.append(Universe.market_cap == market_cap)

    return filters


@router.get("", response_model=ScreenerResponse)
async def screen(
    sector: str | None = Query(None, description="Secteur GICS approximé"),
    industry: str | None = Query(None, description="Industrie GICS approximée"),
    country: str | None = Query(
        DEFAULT_COUNTRY, description=f"Pays du siège ; `{ALL_SENTINEL}` pour tous"
    ),
    exchange: str | None = Query(None, description="Code place (NYQ, NMS, FRA…)"),
    mic: str | None = Query(
        None,
        description=(
            "MIC de la place. Absent = places US "
            f"({', '.join(sorted(WHITELIST_MIC_US))}) ; `OTCM` pour l'OTC ; "
            f"`{ALL_SENTINEL}` pour toutes."
        ),
    ),
    market_cap: str | None = Query(
        None, description="Catégorie de capitalisation (« Large Cap »…), pas un montant"
    ),
    include_delisted: bool = Query(False, description="Inclure les sociétés délistées"),
    limit: int = Query(SCREENER_DEFAULT_LIMIT, ge=1, le=SCREENER_MAX_LIMIT),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
) -> ScreenerResponse:
    """Screening de l'univers d'actions.

    Tri déterministe imposé (`ORDER BY symbol COLLATE "C" ASC`) : sans tri
    stable, la pagination renverrait des doublons ou des trous entre deux pages.
    """
    filters = build_filters(
        sector=sector,
        industry=industry,
        country=country,
        exchange=exchange,
        mic=mic,
        market_cap=market_cap,
        include_delisted=include_delisted,
    )

    total = (
        await session.execute(
            select(func.count()).select_from(Universe).where(*filters)
        )
    ).scalar_one()

    rows = (
        (
            await session.execute(
                select(*LIST_COLUMNS)
                .where(*filters)
                .order_by(SYMBOL_ORDER)
                .limit(limit)
                .offset(offset)
            )
        )
        .mappings()
        .all()
    )

    snapshot_date, snapshot_source = await read_snapshot(session)
    return ScreenerResponse(
        items=[dict(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
        source=UNIVERSE_SOURCE,
        snapshot_date=snapshot_date,
        snapshot_date_source=snapshot_source,
    )


@router.get("/options", response_model=ScreenerOptions)
async def options(
    include_delisted: bool = Query(False, description="Inclure les sociétés délistées"),
    session: AsyncSession = Depends(get_db),
) -> ScreenerOptions:
    """Valeurs distinctes de chaque filtre, pour alimenter les dropdowns du front.

    Volontairement calculées sur l'univers entier, pas sur le défaut US : le
    front doit pouvoir proposer d'élargir au-delà du périmètre par défaut.
    """
    scope = [] if include_delisted else [Universe.delisted.is_(False)]

    async def distinct(column: Any) -> list[str]:
        rows = (
            await session.execute(
                select(column).where(column.is_not(None), *scope).distinct()
            )
        ).scalars()
        return sorted(rows)

    market_caps = await distinct(Universe.market_cap)
    # Ordre métier (Mega -> Nano) plutôt qu'alphabétique : « Large » avant
    # « Micro » n'a aucun sens dans un dropdown de capitalisation.
    ordered_caps = [c for c in MARKET_CAP_ORDER if c in market_caps]
    ordered_caps += [c for c in market_caps if c not in MARKET_CAP_ORDER]

    snapshot_date, snapshot_source = await read_snapshot(session)
    return ScreenerOptions(
        sector=await distinct(Universe.sector),
        industry=await distinct(Universe.industry),
        country=await distinct(Universe.country),
        market_cap=ordered_caps,
        exchange=await distinct(Universe.exchange),
        mic=await distinct(Universe.mic),
        source=UNIVERSE_SOURCE,
        snapshot_date=snapshot_date,
        snapshot_date_source=snapshot_source,
    )

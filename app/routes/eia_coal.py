"""EIA, réserves de charbon des États — lecture des tables `eia_coal_*` (R149-5b, lot P25).

- `GET /api/v1/macro/states/coal/{entity}` : une entité de l'EIA (ISO3, ou
  `WORL` pour le monde), tout l'historique servi (2008 → dernière année) ;
- `GET /api/v1/macro/states/coal` : la dernière valeur de chaque entité,
  triée de la plus grande réserve à la plus petite.

La route LIT les tables écrites par la seconde étape du job `worldbank_wdi`
(`scripts/refresh_eia_coal.py`) ; elle n'appelle jamais l'EIA.

**Chaque série dit depuis quand sa valeur n'a pas bougé** (`unchanged_since`,
`repeated_years`) : l'EIA reconduit la même réserve des années durant
(médiane 2014 sur les 40 premières économies, 2008 pour le Canada et le
Brésil, mesuré le 2027-01-01). Une réserve « 2025 » n'est donc jamais
présentée comme une mesure de 2025. `0` est une valeur publiée ; une année
sans valeur numérique à la source n'est pas servie. Table vide → `no_rows`,
base injoignable → `store_unreachable`, les deux en 200.

Aucun verdict : des réserves, leurs dates, et l'âge de leur dernier changement.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path, Query
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import EiaCoalSeries, EiaCoalValue
from app.services import eia_coal

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro/states", tags=["macro"])

RULE = (
    "Réserves de charbon récupérables en millions de tonnes courtes (EIA, "
    "International Energy Data, série INTL.7-6). `unchanged_since` : première "
    "année de la dernière suite de valeurs identiques ; `repeated_years` : "
    "dernière année moins `unchanged_since`. L'EIA reconduit la même valeur "
    "d'une année sur l'autre : au 2027-01-01, les 40 premières économies ont "
    "toutes la même réserve au moins trois ans de suite. `0` est une valeur "
    "publiée (aucune réserve) ; les années marquées `--`, `NA` ou `ie` par "
    "l'EIA ne sont pas servies. Ni pétrole ni gaz : le fichier libre de l'EIA "
    "ne porte que le charbon."
)


def today_utc() -> date:
    """Jour de référence de la route. Une fonction, pour être figée en test."""
    return datetime.now(UTC).date()


def _freshness(checked: date | None, today: date) -> dict[str, Any]:
    limit = FRESHNESS_MAX_AGE_DAYS["eia_coal"]
    age = (today - checked).days if checked else None
    return {
        "checked_on": checked.isoformat() if checked else None,
        "checked_age_days": age,
        "stale_after_days": limit,
        "stale": age is None or age > limit,
    }


def _series(s: EiaCoalSeries) -> dict[str, Any]:
    repeated = (s.last_year - s.unchanged_since) if (s.last_year and s.unchanged_since) else None
    return {
        "entity": s.entity,
        "name": s.name,
        "is_country": s.is_country,
        "first_year": s.first_year,
        "last_year": s.last_year,
        "unchanged_since": s.unchanged_since,
        "repeated_years": repeated,
        "source_updated": s.source_updated.isoformat() if s.source_updated else None,
    }


def _head(series: list[EiaCoalSeries]) -> dict[str, Any]:
    return {
        "served_from": "database",
        "attribution": eia_coal.ATTRIBUTION,
        "unit": eia_coal.UNIT,
        "frequency": "annual",
        "rule": RULE,
        **_freshness(max(s.checked_on for s in series), today_utc()),
    }


def _unavailable(reason: str) -> dict[str, Any]:
    return {"source": "none", "data": None, "unavailable_reason": reason}


@router.get("/coal/{entity}")
async def state_coal_entity(
    entity: Annotated[str, Path(pattern=r"^[A-Za-z0-9]{3,4}$",
                                description="Code de l'EIA : ISO à trois lettres, ou WORL (monde).")],
) -> dict[str, Any]:
    """Réserves de charbon d'une entité de l'EIA, tout l'historique servi."""
    code = entity.upper()
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            head = list((await session.execute(select(EiaCoalSeries))).scalars())
            rows = (await session.execute(
                select(EiaCoalValue.year, EiaCoalValue.value)
                .where(EiaCoalValue.entity == code).order_by(EiaCoalValue.year)
            )).all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/states/coal/%s indisponible : %s", code, type(exc).__name__)
        return _unavailable("store_unreachable")
    if not head:
        return _unavailable("no_rows")
    series = next((s for s in head if s.entity == code), None)
    if series is None:
        raise HTTPException(404, f"{code} : aucune série de réserves de charbon à l'EIA.")
    return {
        "source": eia_coal.SOURCE,
        "data": {
            **_series(series),
            **_head(head),
            "points": [{"year": y, "value": v} for y, v in rows],
        },
    }


@router.get("/coal")
async def state_coal_compare(
    countries_only: Annotated[bool, Query(description="Sans le monde ni les entités historiques (WORL, DEUW…).")] = True,
) -> dict[str, Any]:
    """Dernière réserve de charbon de chaque entité, de la plus grande à la plus petite."""
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            series = list((await session.execute(select(EiaCoalSeries))).scalars())
            values = {
                (e, y): v for e, y, v in (await session.execute(
                    select(EiaCoalValue.entity, EiaCoalValue.year, EiaCoalValue.value)
                )).all()
            }
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/states/coal indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    if not series:
        return _unavailable("no_rows")
    rows = []
    for s in series:
        if countries_only and not s.is_country:
            continue
        entry = _series(s)
        entry["value"] = values.get((s.entity, s.last_year)) if s.last_year else None
        if entry["value"] is None:
            entry["absent_reason"] = "no_numeric_value_at_source"
        rows.append(entry)
    rows.sort(key=lambda r: (r["value"] is None, -(r["value"] or 0), r["entity"]))
    return {
        "source": eia_coal.SOURCE,
        "data": {
            **_head(series),
            "entities_with_value": sum(1 for r in rows if r["value"] is not None),
            "entities": rows,
        },
    }

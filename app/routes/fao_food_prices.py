"""FAO, l'indice des prix alimentaires — lecture des tables `fao_food_price*` (R152, lot P22).

- `GET /api/v1/macro/commodities/fao-food-prices?series=food,cereals&since=AAAA-MM&as_of=AAAA-MM-JJ` :
  l'indice général et ses cinq groupes, mois par mois depuis 1990, avec leur âge.

La route LIT les tables écrites par la troisième étape du job `bis`
(`scripts/refresh_fao_food_prices.py`) ; elle n'appelle jamais la FAO.

**Les millésimes sont gardés** : la FAO révise ses mois récents, chaque valeur
changée est une ligne datée du jour où elle est arrivée. Sans `as_of`, le
dernier millésime de chaque mois ; avec `as_of`, la série telle que connue ce
jour-là (rien de ce qui est arrivé après). `revised_months` compte les mois qui
ont changé au moins une fois depuis le premier chargement.

Aucun verdict de cherté, aucune alerte : un indice et son mois.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import FaoFoodPrice, FaoFoodPriceSeries
from app.services import fao_food_prices as fao

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro/commodities", tags=["macro"])

_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


def today_utc() -> date:
    """Jour de référence de la route. Une fonction, pour être figée en test."""
    return datetime.now(UTC).date()


def _freshness(checked: date | None, today: date) -> dict[str, Any]:
    limit = FRESHNESS_MAX_AGE_DAYS["fao_food_prices"]
    age = (today - checked).days if checked else None
    return {
        "checked_on": checked.isoformat() if checked else None,
        "checked_age_days": age,
        "stale_after_days": limit,
        "stale": age is None or age > limit,
    }


def _months_between(month: str, today: date) -> int:
    year, m = int(month[:4]), int(month[5:7])
    return (today.year - year) * 12 + today.month - m


def _unavailable(reason: str) -> dict[str, Any]:
    return {"source": "none", "data": None, "unavailable_reason": reason}


def _keys(series: str | None) -> list[str]:
    if series is None:
        return list(fao.SERIES)
    asked = [s.strip() for s in series.split(",") if s.strip()]
    unknown = [s for s in asked if s not in fao.SERIES]
    if unknown or not asked:
        raise HTTPException(422, f"séries inconnues : {unknown} ; connues : {list(fao.SERIES)}")
    return [k for k in fao.SERIES if k in asked]


@router.get("/fao-food-prices")
async def fao_food_prices(
    series: Annotated[str | None, Query(
        description="Séries séparées par des virgules, parmi " + ", ".join(fao.SERIES) + ". Défaut : toutes.")] = None,
    since: Annotated[str | None, Query(pattern=_MONTH, description="Premier mois des `points` (AAAA-MM).")] = None,
    as_of: Annotated[date | None, Query(
        description="La série telle que connue ce jour-là (AAAA-MM-JJ). Défaut : le dernier millésime.")] = None,
) -> dict[str, Any]:
    """L'indice FAO des prix alimentaires et ses cinq groupes : mois, valeur, âge, millésimes."""
    keys = _keys(series)
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            heads = {h.series: h for h in (await session.execute(
                select(FaoFoodPriceSeries).where(FaoFoodPriceSeries.series.in_(keys))
            )).scalars().all()}
            query = select(FaoFoodPrice).where(FaoFoodPrice.series.in_(keys))
            if as_of is not None:
                query = query.where(FaoFoodPrice.captured_on <= as_of)
            stored = (await session.execute(query)).scalars().all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/commodities/fao-food-prices indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    if not heads:
        return _unavailable("no_rows")
    if not stored:
        return _unavailable("no_rows_as_of")

    # Le dernier millésime de chaque mois (à `as_of` s'il est donné).
    latest: dict[tuple[str, str], FaoFoodPrice] = {}
    vintages: dict[tuple[str, str], int] = {}
    for row in stored:
        k = (row.series, row.month)
        vintages[k] = vintages.get(k, 0) + 1
        if k not in latest or row.captured_on > latest[k].captured_on:
            latest[k] = row
    today = today_utc()
    checked = min((h.checked_on for h in heads.values()), default=None)
    out: dict[str, Any] = {}
    for key in keys:
        months = sorted((m, r.value) for (s, m), r in latest.items() if s == key)
        if not months:
            continue
        last_month, last_value = months[-1]
        out[key] = {
            "name": fao.SERIES[key][1],
            "column": fao.SERIES[key][0],
            "first_month": months[0][0],
            "last_month": last_month,
            "observations": len(months),
            "revised_months": sum(1 for (s, _), n in vintages.items() if s == key and n > 1),
            "latest": {"month": last_month, "value": last_value,
                       "months_since": _months_between(last_month, as_of or today)},
            "points": [[m, v] for m, v in months if since is None or m >= since],
        }
    head = next(iter(heads.values()))
    return {
        "source": fao.SOURCE,
        "data": {
            "served_from": "database",
            "attribution": fao.ATTRIBUTION,
            "source_url": head.url,
            "page_url": fao.PAGE_URL,
            "definition": fao.DEFINITION,
            "base": fao.BASE,
            "unit": "indice (2014-2016 = 100), prix nominaux",
            "frequency": "monthly",
            "as_of": as_of.isoformat() if as_of else None,
            **_freshness(checked, today),
            "points_format": ["month", "value"],
            "series": out,
        },
    }

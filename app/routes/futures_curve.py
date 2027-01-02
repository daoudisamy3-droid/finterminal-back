"""La courbe des échéances d'une matière — lecture de `futures_curve_closes` (R171, lot P22).

- `GET /api/v1/markets/commodities/{symbol}/curve?date=2027-01-04` : la
  clôture de chaque contrat daté à la dernière séance gardée au plus tard à
  `date` (défaut : la dernière), du plus proche au plus lointain.

La route LIT la table écrite par la seconde étape du job `valuation_multiples`
(`scripts/refresh_futures_curve.py`) ; elle n'appelle jamais Yahoo. Yahoo ne
garde pas les contrats échus (R160) : une séance antérieure à `kept_since`
n'existe nulle part, et la réponse le dit au lieu de la deviner.

Aucune échéance interpolée, aucun verdict de déport ou de report.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import FuturesCurveClose
from app.services import futures_curve as fc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/markets", tags=["markets"])

FAMILY = "futures_curve"
RULE = (
    "Clôture de chaque contrat à terme DATÉ coté chez Yahoo, gardée chaque soir "
    "de semaine par FinTerminal depuis `kept_since` : Yahoo efface les contrats "
    "échus, donc une séance plus ancienne ne se relit nulle part. Une ligne par "
    "échéance qui a une clôture ce jour-là ; une échéance sans clôture est absente, "
    "jamais interpolée ni reprise de la veille. Unité : celle de cotation du "
    "contrat, la même que `markets_commodity_detail`. Sondés : du mois passé à "
    "24 mois, sur les codes de mois qui cotaient au relevé du 2027-01-02 (R160) ; "
    "une échéance listée plus tard dans un autre mois n'est pas vue. Aucune "
    "lecture de déport ou de report : des prix et leurs échéances."
)


def today_utc() -> date:
    """Jour de référence de la route. Une fonction, pour être figée en test."""
    return datetime.now(UTC).date()


def normalise(symbol: str) -> str | None:
    s = symbol.strip().upper()
    if not s.endswith("=F"):
        s += "=F"
    return s if s in fc.COMMODITIES else None


def _freshness(captured: date | None, today: date) -> dict[str, Any]:
    limit = FRESHNESS_MAX_AGE_DAYS[FAMILY]
    age = (today - captured).days if captured else None
    return {
        "captured_on": captured.isoformat() if captured else None,
        "captured_age_days": age,
        "stale_after_days": limit,
        "stale": age is None or age > limit,
    }


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    return {"source": "none", "data": None, "unavailable_reason": reason, **extra}


@router.get("/commodities/{symbol}/curve")
async def futures_curve(
    symbol: str,
    on: Annotated[date | None, Query(
        alias="date", description="Séance au plus tard (ISO). Défaut : la dernière gardée.")] = None,
) -> dict[str, Any]:
    """La clôture de chaque échéance d'une matière à une séance gardée, sans interpolation."""
    key = normalise(symbol)
    if key is None:
        raise HTTPException(404, f"matière inconnue : {symbol} ; connues : {list(fc.COMMODITIES)}")
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    table = FuturesCurveClose
    try:
        async with factory() as session:
            first, count, captured = (await session.execute(
                select(func.min(table.session_date), func.count(func.distinct(table.session_date)),
                       func.max(table.captured_on)).where(table.commodity == key)
            )).one()
            served = None
            if first is not None:
                latest = select(func.max(table.session_date)).where(table.commodity == key)
                if on is not None:
                    latest = latest.where(table.session_date <= on)
                served = (await session.execute(latest)).scalar()
            points = [] if served is None else (await session.execute(
                select(table).where(table.commodity == key, table.session_date == served)
                .order_by(table.delivery_month)
            )).scalars().all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("markets/commodities/%s/curve indisponible : %s", key, type(exc).__name__)
        return _unavailable("store_unreachable")
    if first is None:
        return _unavailable("no_rows")
    if served is None:
        return _unavailable("before_first_capture", kept_since=first.isoformat())
    c = fc.COMMODITIES[key]
    return {
        "source": fc.SOURCE,
        "data": {
            "served_from": "database",
            "commodity": key,
            "label": c.label,
            "exchange": c.exchange,
            "requested_date": on.isoformat() if on else None,
            "session_date": served.isoformat(),
            "kept_since": first.isoformat(),
            "sessions_kept": count,
            **_freshness(captured, today_utc()),
            "rule": RULE,
            "measured_in": fc.MEASURED_IN,
            "count": len(points),
            "points": [
                {"contract": p.contract, "delivery_month": p.delivery_month, "close": p.close}
                for p in points
            ],
        },
    }

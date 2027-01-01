"""NOAA, l'indice El Niño — lecture des tables `climat_oni*` (R151, lot P22).

- `GET /api/v1/macro/climate/oni?index=roni|oni&since=AAAA` : un indice, ses
  saisons, ses épisodes et son âge.

La route LIT les tables écrites par la seconde étape du job `bis`
(`scripts/refresh_climat_oni.py`) ; elle n'appelle jamais la NOAA.

**Deux indices, jamais mêlés** : `roni` par défaut, l'indice officiel de la
NOAA depuis le 2026-02-01 (PIS 26-05) ; `oni`, l'indice historique, publié
pour la continuité. **Le côté du seuil se lit sur la valeur arrondie au
dixième**, comme le tableau de la NOAA (922 cellules sur 922 reproduites le
2027-01-01, 42 écarts sur la valeur brute). **L'âge est servi** : la dernière
saison, le dernier mois qu'elle couvre et son écart en mois au jour de la
réponse. Une saison non publiée est absente, jamais interpolée.

Aucune lecture causale : ni « El Niño donc blé plus cher », ni prévision. Une
phase est une ligne de la règle publiée, citée avec sa page.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import ClimatOni, ClimatOniSeries
from app.services import climat_oni

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro/climate", tags=["macro"])

RULE = (
    "Une saison est « chaude » quand sa valeur, arrondie au dixième (la demie "
    "vers le haut), atteint +0,5 °C, « froide » quand elle atteint −0,5 °C. Un "
    "épisode El Niño (La Niña) est une suite d'au moins cinq saisons "
    "consécutives et chevauchantes du même côté du seuil (NWS Public "
    "Information Statement 26-05, 2026-01-13 ; tableau ONI v6 du CPC). "
    "L'arrondi est celui du tableau de la NOAA : la règle en reproduit les 922 "
    "cellules colorées au 2027-01-01. `ongoing` : l'épisode atteint la dernière "
    "saison publiée, rien n'est dit de sa suite."
)
CITATIONS = [
    {"label": "NWS Public Information Statement 26-05 (RONI officiel au 2026-02-01, seuil, règle des cinq saisons)",
     "url": climat_oni.PIS_URL},
    {"label": "CPC, tableau ONI v6 (seuil ±0,5, cinq saisons, périodes de base centrées)",
     "url": climat_oni.TABLE_URL},
]


def today_utc() -> date:
    """Jour de référence de la route. Une fonction, pour être figée en test."""
    return datetime.now(UTC).date()


def _freshness(checked: date | None, today: date) -> dict[str, Any]:
    limit = FRESHNESS_MAX_AGE_DAYS["climat_oni"]
    age = (today - checked).days if checked else None
    return {
        "checked_on": checked.isoformat() if checked else None,
        "checked_age_days": age,
        "stale_after_days": limit,
        "stale": age is None or age > limit,
    }


def _latest(last: climat_oni.Season, today: date) -> dict[str, Any]:
    year, month = climat_oni.last_month(last)
    return {
        "year": last.year,
        "season": last.season,
        "value": last.anomaly,
        "side": climat_oni.side(last.anomaly),
        "last_month_covered": f"{year:04d}-{month:02d}",
        "months_since_last_month": (today.year - year) * 12 + today.month - month,
    }


def _unavailable(reason: str) -> dict[str, Any]:
    return {"source": "none", "data": None, "unavailable_reason": reason}


@router.get("/oni")
async def climate_oni(
    index: Annotated[Literal["roni", "oni"], Query(
        description="`roni` (officiel depuis le 2026-02-01) ou `oni` (historique).")] = climat_oni.DEFAULT_INDEX,
    since: Annotated[int | None, Query(ge=1950, le=2100,
                                       description="Première année des `points` servis.")] = None,
) -> dict[str, Any]:
    """Un indice El Niño de la NOAA : saisons, épisodes de la règle publiée, âge."""
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            head = (await session.execute(
                select(ClimatOniSeries).where(ClimatOniSeries.index_name == index)
            )).scalar_one_or_none()
            stored = (await session.execute(
                select(ClimatOni).where(ClimatOni.index_name == index)
            )).scalars().all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/climate/oni indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    if head is None or not stored:
        return _unavailable("no_rows")
    rows = sorted(
        (climat_oni.Season(r.year, r.season, r.anomaly, r.total) for r in stored),
        key=lambda r: r.ordinal,
    )
    meta = climat_oni.INDICES[index]
    today = today_utc()
    # Les épisodes et la suite en cours se calculent sur TOUT l'historique :
    # `since` ne raccourcit que les points, jamais un épisode commencé avant.
    shown = [r for r in rows if since is None or r.year >= since]
    with_total = index == "oni"
    return {
        "source": climat_oni.SOURCE,
        "data": {
            "index": index,
            "name": meta.name,
            "official": meta.official,
            "definition": meta.definition,
            "other_index": next(k for k in climat_oni.INDICES if k != index),
            "served_from": "database",
            "attribution": climat_oni.ATTRIBUTION,
            "source_url": meta.url,
            "unit": "°C (anomalie)",
            "frequency": "three_month_running_mean",
            "threshold": climat_oni.THRESHOLD,
            "episode_min_seasons": climat_oni.EPISODE_MIN_SEASONS,
            "rule": RULE,
            "citations": CITATIONS,
            **_freshness(head.checked_on, today),
            "latest": _latest(rows[-1], today),
            "current_run": climat_oni.current_run(rows),
            "episodes": climat_oni.episodes(rows),
            "points_format": ["year", "season", "anomaly", "total"] if with_total else ["year", "season", "anomaly"],
            "points": [
                [r.year, r.season, r.anomaly, r.total] if with_total else [r.year, r.season, r.anomaly]
                for r in shown
            ],
        },
    }

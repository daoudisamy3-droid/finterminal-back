"""`/api/v1/macro/bis/*` — LECTURE seule du jeu BRI (R129, lots P24 et P25).

Sert ce que le job quotidien `bis` (`scripts/refresh_bis.py`) a écrit depuis
les fichiers complets de la BRI. **La route ne lit jamais la BRI** : l'API
SDMX répondait 503 à la mesure, et le fichier se relit une fois par jour.

- `/policy-rates` : taux directeurs. Sans `area`, la dernière valeur de chaque
  zone ; avec `area`, l'historique des CHANGEMENTS (la valeur vaut d'un point
  au suivant, et jusqu'à `last_value_date`, pas au-delà).
- `/credit` : crédit au secteur privé non financier en % du PIB (tous
  prêteurs, banques), ratio / tendance HP / écart crédit-PIB, et crédit aux
  administrations publiques en % du PIB, en valeur nominale ET de marché
  (R149-4a : deux grandeurs, jamais l'une à la place de l'autre). Sans
  `area`, le dernier trimestre de chaque zone ; avec `area`, l'historique.

**États-Unis et zone euro : la BRI n'est PAS la référence** du dépôt — FRED et
la BCE le sont (`reference_elsewhere`). Mesuré le 2026-12-28 : le fichier BRI
avait 6 jours de retard et n'avait pas la hausse BCE du 23/12.

Aucune valeur inventée : une zone sans ligne → `area_not_in_dataset` ; table
vide → `no_rows` ; base injoignable → `store_unreachable`, toujours en 200.
Un jeu périmé est servi avec `stale: true`, au seuil de `/health`.
Pas de cache Redis : lecture de notre base, quelques dizaines de Ko.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import BisObservation, BisSeries
from app.services import bis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro/bis", tags=["macro"])

#: Tailles mesurées le 2026-12-28 sur le jeu complet chargé : l'historique
#: ENTIER du plus long taux directeur (Australie, depuis 1976) pèse 69 406
#: octets ; `/credit` sans zone 51 158 ; `/credit?area=US` 32 592. Tout passe
#: sous le plafond MCP de 204 800 octets : l'historique entier est servi par
#: défaut, `since` ne fait que raccourcir. Les administrations (R149-4a)
#: ajoutent au plus 11 344 octets à une zone (US, depuis 1947) et environ
#: 15 Ko sans zone, estimés le 2027-01-01 : ~44 Ko et ~67 Ko.

CREDIT_MEASURES = (
    "credit_private_all_lenders",
    "credit_private_banks",
    "credit_to_gdp_ratio",
    "credit_to_gdp_trend_hp",
    "credit_to_gdp_gap",
    "credit_government_nominal",
    "credit_government_market",
)


def today_utc() -> date:
    return datetime.now(UTC).date()


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    return {"source": "none", "data": None, "unavailable_reason": reason, **extra}


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value else None


def _freshness(series: list[BisSeries], today: date) -> dict[str, Any]:
    checked = max((s.checked_on for s in series), default=None)
    age = (today - checked).days if checked else None
    published = max(
        (s.file_last_modified for s in series if s.file_last_modified), default=None
    )
    return {
        "checked_on": _iso(checked),
        "checked_age_days": age,
        "stale": age is None or age > FRESHNESS_MAX_AGE_DAYS["bis"],
        "file_last_modified": _iso(published),
    }


def _area_block(s: BisSeries, today: date) -> dict[str, Any]:
    return {
        "area": s.ref_area,
        "area_name": s.ref_area_name,
        "is_aggregate": s.ref_area in bis.AGGREGATES,
        "reference_elsewhere": bis.REFERENCE_ELSEWHERE.get(s.ref_area),
        "area_note": bis.AREA_NOTES.get(s.ref_area),
        "last_value_date": _iso(s.last_value_date),
        "last_value_age_days": (
            (today - s.last_value_date).days if s.last_value_date else None
        ),
    }


async def _read(
    datasets: tuple[str, ...], area: str | None, since: date | None = None
) -> tuple[list[BisSeries], list[BisObservation]]:
    factory = db_module.AsyncSessionLocal
    if factory is None:
        raise RuntimeError("DATABASE_URL absente")
    async with factory() as session:
        q = select(BisSeries).where(BisSeries.dataset.in_(datasets))
        o = select(BisObservation).where(BisObservation.dataset.in_(datasets))
        if area is not None:
            q = q.where(BisSeries.ref_area == area)
            o = o.where(BisObservation.ref_area == area)
        series = list((await session.execute(q.order_by(BisSeries.ref_area))).scalars())
        rows = list((await session.execute(
            o.order_by(BisObservation.series_key, BisObservation.value_date)
        )).scalars())
    return series, rows


async def _known_areas(datasets: tuple[str, ...]) -> list[str]:
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return []
    async with factory() as session:
        return sorted({
            a for (a,) in (await session.execute(
                select(BisSeries.ref_area).where(BisSeries.dataset.in_(datasets)).distinct()
            )).all()
        })


def _series_meta(s: BisSeries) -> dict[str, Any]:
    return {
        "series_key": s.series_key,
        "measure": s.measure,
        "unit": s.unit,
        "frequency": s.frequency,
        "source": bis.SOURCE,
        "method_note": s.method_note,
        "compacted": s.compacted,
        "first_period": s.first_period,
        "last_period": s.last_period,
    }


def policy_latest(series: list[BisSeries], rows: list[BisObservation], today: date) -> list[dict]:
    """Une entrée par zone : la valeur en vigueur à `last_value_date`, et depuis quand."""
    by_key: dict[str, list[BisObservation]] = {}
    for r in rows:
        by_key.setdefault(r.series_key, []).append(r)
    out = []
    for s in series:
        changes = by_key.get(s.series_key, [])
        if not changes:
            continue
        last = changes[-1]
        previous = changes[-2] if len(changes) > 1 else None
        out.append({
            **_area_block(s, today),
            "value": last.value,
            "unit": s.unit,
            "frequency": s.frequency,
            "source": bis.SOURCE,
            "in_force_since": last.value_date.isoformat(),
            "previous_value": previous.value if previous else None,
            "published_at": _iso(last.published_at),
            "method_note": s.method_note,
        })
    return out


@router.get("/policy-rates")
async def bis_policy_rates(
    area: str | None = Query(
        None, min_length=2, max_length=3,
        description="Code de zone BRI (US, XM, BR, JP…). Absent : dernière valeur de chaque zone.",
    ),
    since: date | None = Query(
        None,
        description="Avec `area` : premier jour servi. Défaut : tout l'historique publié.",
    ),
) -> dict[str, Any]:
    """Taux directeurs des banques centrales selon la BRI. Source : BRI."""
    zone = area.upper() if area else None
    today = today_utc()
    try:
        series, rows = await _read((bis.DATASET_POLICY,), zone)
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/bis/policy-rates indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    if not series:
        if zone is None:
            return _unavailable("no_rows")
        return _unavailable(
            "area_not_in_dataset", area=zone,
            known_areas=await _known_areas((bis.DATASET_POLICY,)),
        )
    base = {"source": bis.SOURCE, "attribution": bis.ATTRIBUTION, **_freshness(series, today)}
    if zone is None:
        return {**base, "data": {"areas": policy_latest(series, rows, today)}}
    s = series[0]
    start = since or date.min
    # Le point en vigueur AU DÉBUT de la fenêtre est servi aussi : sans lui, une
    # fenêtre sans changement (XM entre deux décisions) paraîtrait vide.
    before = [r for r in rows if r.value_date < start]
    inside = [r for r in rows if r.value_date >= start]
    served = ([before[-1]] if before else []) + inside
    return {
        **base,
        "data": {
            **_area_block(s, today),
            **_series_meta(s),
            "since": since.isoformat() if since else None,
            "changes_total": len(rows),
            "changes_served": len(served),
            "points_format": ["date_in_force", "value"],
            "points": [[r.value_date.isoformat(), r.value] for r in served],
        },
    }


@router.get("/credit")
async def bis_credit(
    area: str | None = Query(
        None, min_length=2, max_length=3,
        description="Code de zone BRI (FR, US, XM, CN, 5R…). Absent : dernier trimestre de chaque zone.",
    ),
    since: date | None = Query(None, description="Avec `area` : premier trimestre servi (fin de trimestre)."),
) -> dict[str, Any]:
    """Crédit au secteur privé et aux administrations en % du PIB, et écart crédit/PIB. Source : BRI."""
    zone = area.upper() if area else None
    datasets = (bis.DATASET_CREDIT, bis.DATASET_GAP)
    today = today_utc()
    try:
        series, rows = await _read(datasets, zone)
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/bis/credit indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    if not series:
        if zone is None:
            return _unavailable("no_rows")
        return _unavailable("area_not_in_dataset", area=zone, known_areas=await _known_areas(datasets))
    base = {"source": bis.SOURCE, "attribution": bis.ATTRIBUTION, **_freshness(series, today)}
    by_key: dict[str, list[BisObservation]] = {}
    for r in rows:
        by_key.setdefault(r.series_key, []).append(r)

    by_area: dict[str, dict[str, Any]] = {}
    for s in series:
        entry = by_area.setdefault(s.ref_area, {
            "area": s.ref_area,
            "area_name": s.ref_area_name,
            "is_aggregate": s.ref_area in bis.AGGREGATES,
            "area_note": bis.AREA_NOTES.get(s.ref_area),
            "measures": {},
            "missing_measures": {},
        })
        points = by_key.get(s.series_key, [])
        if zone is None:
            if points:
                last = points[-1]
                entry["measures"][s.measure] = {
                    "value": last.value,
                    "period": last.period,
                    "value_date": last.value_date.isoformat(),
                    "unit": s.unit,
                    "frequency": s.frequency,
                    "source": bis.SOURCE,
                    "published_at": _iso(last.published_at),
                }
        else:
            kept = [p for p in points if since is None or p.value_date >= since]
            entry["measures"][s.measure] = {
                **_series_meta(s),
                "points_format": ["period", "value"],
                "points": [[p.period, p.value] for p in kept],
            }
    for entry in by_area.values():
        for m in CREDIT_MEASURES:
            if m not in entry["measures"]:
                entry["missing_measures"][m] = "not_published_by_bis_for_this_area"
    if zone is None:
        return {**base, "data": {"areas": list(by_area.values())}}
    return {**base, "data": by_area[zone]}

"""FMI, budget et dette des États — lecture des tables `imf_fiscal_*` (R149-1, lot P25).

- `GET /api/v1/macro/states/fiscal/{country}` : un pays du panel, ses huit
  grandeurs (six du WEO, deux du GDD), tout l'historique servi (29,7 Ko au
  plus, Canada, mesuré le 2027-01-01) ;
- `GET /api/v1/macro/states/fiscal?indicator=…&year=…` : une grandeur, les 40
  pays, une année.

La route LIT les tables écrites par le job hebdomadaire `imf_fiscal`
(`scripts/refresh_imf_fiscal.py`) ; elle n'appelle jamais le FMI.

**Chaque point dit s'il est une estimation du FMI** (`estimate`), déduit de la
frontière publiée (`latest_actual`) par `imf_fiscal.estimate_status` :
`null` avec sa raison quand la frontière ne tranche pas (exercice budgétaire à
cheval sur deux années, ou GDD, qui n'en publie aucune). Jamais `false` par
défaut. Une valeur absente sort `null` avec sa raison, jamais 0. Table vide →
`no_rows`, base injoignable → `store_unreachable`, les deux en 200.

Aucune note de pays, aucun verdict de soutenabilité : des valeurs et leurs dates.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import ImfFiscalSeries, ImfFiscalValue
from app.services import imf_fiscal as imf

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro/states", tags=["macro"])

IndicatorCode = Literal[
    "GGR_NGDP", "GGX_NGDP", "GGXCNL_NGDP", "GGXONLB_NGDP", "GGXWDG_NGDP", "GGXWDN_NGDP",
    "FL_S13_POGDP_PT", "FL_S1311MIXED_POGDP_PT",
]

ABSENT_NOT_PUBLISHED = "not_published_by_source"

ESTIMATE_RULE = (
    "`estimate` se déduit de `latest_actual`, publié par le FMI pour chaque "
    "couple (pays, grandeur) : au-delà, estimation ou prévision du FMI. Un "
    "exercice « FYa/b » tranche avant a (publié) et après b (estimation) ; a et "
    "b restent `null` (`fiscal_year_straddles`), le rattachement à l'année "
    "civile changeant d'un pays à l'autre. Le GDD ne publie aucune frontière "
    "(`not_marked_by_source`)."
)

YEAR_RULE = (
    "Année par défaut : la frontière la plus fréquente parmi les 40 pays pour "
    "cette grandeur (WEO), ou la dernière année la plus fréquente (GDD, sans "
    "frontière). Calculée à la lecture, jamais écrite en dur."
)


def today_utc() -> date:
    """Jour de référence de la route. Une fonction, pour être figée en test."""
    return datetime.now(UTC).date()


def _freshness(checked: date | None, today: date) -> dict[str, Any]:
    limit = FRESHNESS_MAX_AGE_DAYS["imf_fiscal"]
    age = (today - checked).days if checked else None
    return {
        "checked_on": checked.isoformat() if checked else None,
        "checked_age_days": age,
        "stale_after_days": limit,
        "stale": age is None or age > limit,
    }


def _point(year: int, value: float | None, latest_actual: str | None) -> dict[str, Any]:
    estimate, reason = imf.estimate_status(year, latest_actual)
    out: dict[str, Any] = {"year": year, "value": value, "estimate": estimate}
    if reason:
        out["estimate_reason"] = reason
    return out


def _series_meta(s: ImfFiscalSeries) -> dict[str, Any]:
    return {
        "indicator": s.indicator,
        "label": imf.INDICATORS[s.indicator][1],
        "dataset": s.dataset,
        "unit": imf.UNIT,
        "frequency": imf.FREQUENCY,
        "source": imf.SOURCE,
        "latest_actual": s.latest_actual,
        "reporting_year": s.reporting_year,
        "edition": s.edition.isoformat() if s.edition else None,
        "first_year": s.first_year,
        "last_year": s.last_year,
    }


def _unavailable(reason: str) -> dict[str, Any]:
    return {"source": "none", "data": None, "unavailable_reason": reason}


@router.get("/fiscal/{country}")
async def state_fiscal_country(
    country: Annotated[str, Path(pattern=r"^[A-Za-z]{3}$", description="Code ISO à trois lettres.")],
) -> dict[str, Any]:
    """Budget et dette d'un État du panel : huit grandeurs, tout l'historique."""
    code = country.upper()
    if code not in imf.PANEL:
        raise HTTPException(
            404,
            f"{code} n'est pas dans le panel des 40 premières économies (R149) : "
            + ", ".join(imf.PANEL),
        )
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            series = list((await session.execute(
                select(ImfFiscalSeries).where(ImfFiscalSeries.country == code)
            )).scalars())
            rows = (await session.execute(
                select(ImfFiscalValue.indicator, ImfFiscalValue.year, ImfFiscalValue.value)
                .where(ImfFiscalValue.country == code)
                .order_by(ImfFiscalValue.indicator, ImfFiscalValue.year)
            )).all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/states/fiscal/%s indisponible : %s", code, type(exc).__name__)
        return _unavailable("store_unreachable")
    if not series:
        return _unavailable("no_rows")

    values: dict[str, list[tuple[int, float]]] = {}
    for indicator, year, value in rows:
        values.setdefault(indicator, []).append((year, value))
    by_indicator = {s.indicator: s for s in series}
    out_series, missing = [], []
    for indicator in imf.INDICATORS:
        s = by_indicator.get(indicator)
        if s is None:
            missing.append({"indicator": indicator, "label": imf.INDICATORS[indicator][1],
                            "absent_reason": ABSENT_NOT_PUBLISHED})
            continue
        out_series.append({
            **_series_meta(s),
            "methodology_notes": s.methodology_notes,
            "basis_of_projections": s.basis_of_projections,
            "government_composition": s.government_composition,
            "debt_valuation": s.debt_valuation,
            "points": [_point(y, v, s.latest_actual) for y, v in values.get(indicator, [])],
        })
    checked = max(s.checked_on for s in series)
    return {
        "source": imf.SOURCE,
        "data": {
            "country": code,
            "served_from": "database",
            "attribution": imf.ATTRIBUTION,
            "estimate_rule": ESTIMATE_RULE,
            **_freshness(checked, today_utc()),
            "series": out_series,
            "missing_indicators": missing,
        },
    }


@router.get("/fiscal")
async def state_fiscal_compare(
    indicator: Annotated[IndicatorCode, Query(description="Code FMI de la grandeur.")],
    year: Annotated[int | None, Query(ge=1800, le=2100, description="Année ; défaut : voir `year_rule`.")] = None,
) -> dict[str, Any]:
    """Une grandeur pour les 40 pays du panel, une année."""
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            series = list((await session.execute(
                select(ImfFiscalSeries).where(ImfFiscalSeries.indicator == indicator)
            )).scalars())
            if not series:
                return _unavailable("no_rows")
            year_used = year if year is not None else _default_year(series)
            rows = (await session.execute(
                select(ImfFiscalValue.country, ImfFiscalValue.value).where(
                    ImfFiscalValue.indicator == indicator, ImfFiscalValue.year == year_used,
                )
            )).all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/states/fiscal %s indisponible : %s", indicator, type(exc).__name__)
        return _unavailable("store_unreachable")

    values = dict(rows)
    by_country = {s.country: s for s in series}
    countries = []
    for code in imf.PANEL:
        s = by_country.get(code)
        latest = s.latest_actual if s else None
        entry = {"country": code, "latest_actual": latest,
                 **_point(year_used, values.get(code), latest)}
        if code not in values:
            entry["absent_reason"] = ABSENT_NOT_PUBLISHED
            entry["estimate"] = None
            entry.pop("estimate_reason", None)
        countries.append(entry)
    return {
        "source": imf.SOURCE,
        "data": {
            "indicator": indicator,
            "label": imf.INDICATORS[indicator][1],
            "dataset": imf.INDICATORS[indicator][0],
            "unit": imf.UNIT,
            "year": year_used,
            "year_rule": None if year is not None else YEAR_RULE,
            "served_from": "database",
            "attribution": imf.ATTRIBUTION,
            "estimate_rule": ESTIMATE_RULE,
            **_freshness(max(s.checked_on for s in series), today_utc()),
            "countries_with_value": len(values),
            "countries": countries,
        },
    }


def _default_year(series: list[ImfFiscalSeries]) -> int:
    frontiers = [int(s.latest_actual) for s in series
                 if s.latest_actual and len(s.latest_actual) == 4 and s.latest_actual.isdigit()]
    if frontiers:
        return Counter(frontiers).most_common(1)[0][0]
    return Counter(s.last_year for s in series if s.last_year).most_common(1)[0][0]

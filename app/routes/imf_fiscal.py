"""FMI, budget et dette des États — lecture des tables `imf_fiscal_*` (R149-1, lot P25).

- `GET /api/v1/macro/states/fiscal/{country}` : un pays du panel, ses huit
  grandeurs (six du WEO, deux du GDD), tout l'historique servi (29,7 Ko au
  plus, Canada, mesuré le 2027-01-01) ;
- `GET /api/v1/macro/states/fiscal?indicator=…&year=…` : une grandeur, les 40
  pays, une année ;
- `GET /api/v1/macro/states/reserves/{country}` et `/reserves?year=…` (R149-2) :
  or en onces et en tonnes, sa valeur en DTS, réserves totales en DTS et en
  dollars, part de l'or, change et cours implicites du FMI, ruptures de série ;
- `GET /api/v1/macro/states/spending/{country}` et `/spending?year=…` (R149-3) :
  dépenses par fonction (COFOG), leur total, la somme des dix et l'écart,
  le marquage publié de chaque année.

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
from app.db.models import ImfFiscalBreak, ImfFiscalFlag, ImfFiscalSeries, ImfFiscalValue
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
                select(ImfFiscalSeries).where(
                    ImfFiscalSeries.country == code,
                    ImfFiscalSeries.dataset.in_(imf.FISCAL_DATASETS),
                )
            )).scalars())
            rows = (await session.execute(
                select(ImfFiscalValue.indicator, ImfFiscalValue.year, ImfFiscalValue.value)
                .where(
                    ImfFiscalValue.country == code,
                    ImfFiscalValue.dataset.in_(imf.FISCAL_DATASETS),
                )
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


# --- Réserves et or (R149-2, flux IL) -----------------------------------------

RESERVES_RULE = (
    "Or en onces fines (le FMI le sert en onces malgré SCALE=6) et en tonnes "
    "(× 31,1034768e-6) ; valeur de l'or en DTS seulement ; part de l'or = valeur "
    "de l'or / réserves totales, deux grandeurs en DTS de la même année ; "
    "`usd_per_xdr` = réserves en dollars / réserves en DTS, le change du FMI ; "
    "cours implicite = valeur / volume. Mesuré fin 2025 : 3 189,33 DTS, soit "
    "4 367,80 $ l'once, à +1,36 % de la moyenne de décembre de la Pink Sheet "
    "(docs/phase0/etats-reserves-or.md). Un dénominateur nul ou absent rend null."
)
#: IL ne publie aucune frontière d'estimation (mesuré le 2027-01-01).
RESERVES_ESTIMATE = "not_marked_by_source"
#: La série qui fixe l'année par défaut et la dernière année publiée.
_RESERVES_ANCHOR = "TRGMV_REVS.XDR"


def _reserves_point(year: int, values: dict[str, float], breaks: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {"year": year, **imf.reserves_year(values)}
    if breaks:
        out["series_break"] = sorted(breaks)
    return out


async def _reserves_rows(session: Any, column: str, value: Any) -> tuple[list[Any], list[Any]]:
    """Valeurs et ruptures IL filtrées sur une colonne (`country` ou `year`)."""
    values = (await session.execute(
        select(ImfFiscalValue.country, ImfFiscalValue.indicator, ImfFiscalValue.year, ImfFiscalValue.value)
        .where(ImfFiscalValue.dataset == imf.DATASET_IL, getattr(ImfFiscalValue, column) == value)
    )).all()
    breaks = (await session.execute(
        select(ImfFiscalBreak.country, ImfFiscalBreak.indicator, ImfFiscalBreak.year)
        .where(ImfFiscalBreak.dataset == imf.DATASET_IL, getattr(ImfFiscalBreak, column) == value)
    )).all()
    return values, breaks


def _reserves_head(series: list[ImfFiscalSeries]) -> dict[str, Any]:
    editions = [s.edition for s in series if s.edition]
    return {
        "served_from": "database",
        "attribution": imf.ATTRIBUTION_RESERVES,
        "estimate": None,
        "estimate_reason": RESERVES_ESTIMATE,
        "rule": RESERVES_RULE,
        "edition": max(editions).isoformat() if editions else None,
        **_freshness(max(s.checked_on for s in series), today_utc()),
    }


@router.get("/reserves/{country}")
async def state_reserves_country(
    country: Annotated[str, Path(pattern=r"^[A-Za-z]{3}$", description="Code ISO à trois lettres.")],
) -> dict[str, Any]:
    """Réserves et or d'un État du panel, tout l'historique servi (depuis 1950)."""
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
                select(ImfFiscalSeries).where(
                    ImfFiscalSeries.dataset == imf.DATASET_IL, ImfFiscalSeries.country == code)
            )).scalars())
            rows, breaks = await _reserves_rows(session, "country", code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/states/reserves/%s indisponible : %s", code, type(exc).__name__)
        return _unavailable("store_unreachable")
    if not series:
        return _unavailable("no_rows")
    by_year: dict[int, dict[str, float]] = {}
    for _, indicator, year, value in rows:
        by_year.setdefault(year, {})[indicator] = value
    breaks_by_year: dict[int, list[str]] = {}
    for _, indicator, year in breaks:
        breaks_by_year.setdefault(year, []).append(indicator)
    present = {s.indicator: s for s in series}
    indicators = []
    for key, (unit, label) in imf.RESERVE_INDICATORS.items():
        s = present.get(key)
        entry: dict[str, Any] = {"indicator": key, "unit": unit, "label": label,
                                 "first_year": s.first_year if s else None,
                                 "last_year": s.last_year if s else None}
        if s is None:
            entry["absent_reason"] = ABSENT_NOT_PUBLISHED
        indicators.append(entry)
    return {
        "source": imf.SOURCE,
        "data": {
            "country": code,
            **_reserves_head(series),
            "indicators": indicators,
            "points": [_reserves_point(y, by_year[y], breaks_by_year.get(y, []))
                       for y in sorted(by_year)],
        },
    }


@router.get("/reserves")
async def state_reserves_compare(
    year: Annotated[int | None, Query(ge=1950, le=2100, description="Année ; défaut : voir `year_rule`.")] = None,
) -> dict[str, Any]:
    """Réserves et or des 40 pays du panel, une année."""
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            series = list((await session.execute(
                select(ImfFiscalSeries).where(ImfFiscalSeries.dataset == imf.DATASET_IL)
            )).scalars())
            if not series:
                return _unavailable("no_rows")
            last_year = {s.country: s.last_year for s in series if s.indicator == _RESERVES_ANCHOR}
            year_used = year if year is not None else Counter(
                y for y in last_year.values() if y
            ).most_common(1)[0][0]
            rows, breaks = await _reserves_rows(session, "year", year_used)
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/states/reserves indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    by_country: dict[str, dict[str, float]] = {}
    for country, indicator, _, value in rows:
        by_country.setdefault(country, {})[indicator] = value
    breaks_by_country: dict[str, list[str]] = {}
    for country, indicator, _ in breaks:
        breaks_by_country.setdefault(country, []).append(indicator)
    countries = []
    for code in imf.PANEL:
        point = _reserves_point(year_used, by_country.get(code, {}), breaks_by_country.get(code, []))
        point.pop("year")
        entry: dict[str, Any] = {"country": code, **point}
        if code not in by_country:
            entry["absent_reason"] = ABSENT_NOT_PUBLISHED
            entry["last_year_published"] = last_year.get(code)
        countries.append(entry)
    return {
        "source": imf.SOURCE,
        "data": {
            "year": year_used,
            "year_rule": None if year is not None else (
                "Année par défaut : la dernière année la plus fréquente des réserves "
                "totales parmi les 40 pays. Calculée à la lecture, jamais écrite en dur."
            ),
            **_reserves_head(series),
            "countries_with_value": len(by_country),
            "countries": countries,
        },
    }


# --- Dépenses par fonction (R149-3, flux GFS COFOG) ---------------------------

SPENDING_RULE = (
    "Dix fonctions de la COFOG et leur total (`TOTOUT_T`), du MÊME flux du FMI, "
    "en % du PIB, administrations publiques. `sum_of_functions` n'existe que si "
    "les dix sont servies (jamais une somme partielle) ; `gap_sum_minus_total` "
    "est servi tel quel, jamais corrigé : 746 couples sur 760 sous 0,05 pt "
    "(docs/phase0/etats-cofog.md). Les dépenses du WEO (`macro_states_fiscal`, "
    "GGX_NGDP) sont un autre total : écart médian 0,36 pt, 8,98 pt pour "
    "l'Afrique du Sud en 2022 — jamais sur le même graphique."
)
FLAGS_RULE = (
    "`nature_of_data` et `recording_basis` sont les attributs NATURE_OF_DATA et "
    "BASES_OF_RECORDING_CASH_NON_CASH du FMI, servis TELS QUELS : le FMI décrit "
    "le premier comme « actual, budget, forecast, provisional, revised » mais ne "
    "publie aucune liste de codes, et « P » couvre toutes les années de certains "
    "pays. « AC » / « CA » : comptabilité d'exercice ou de caisse, selon la "
    "définition de l'attribut ; deux bases ne se comparent pas sans le dire."
)
#: COFOG ne publie aucune frontière d'estimation (mesuré le 2027-01-01).
SPENDING_ESTIMATE = "not_marked_by_source"


async def _spending_rows(session: Any, column: str, value: Any) -> tuple[list[Any], list[Any]]:
    """Valeurs et marquages COFOG filtrés sur une colonne (`country` ou `year`)."""
    values = (await session.execute(
        select(ImfFiscalValue.country, ImfFiscalValue.indicator, ImfFiscalValue.year, ImfFiscalValue.value)
        .where(ImfFiscalValue.dataset == imf.DATASET_COFOG, getattr(ImfFiscalValue, column) == value)
    )).all()
    flags = (await session.execute(
        select(ImfFiscalFlag.country, ImfFiscalFlag.indicator, ImfFiscalFlag.year,
               ImfFiscalFlag.nature_of_data, ImfFiscalFlag.recording_basis)
        .where(ImfFiscalFlag.dataset == imf.DATASET_COFOG, getattr(ImfFiscalFlag, column) == value)
    )).all()
    return values, flags


def _flag_summary(flags: list[tuple[str | None, str | None]]) -> dict[str, Any]:
    """Le marquage d'une année : une valeur si toutes ses séries s'accordent, sinon la liste."""
    natures = sorted({n for n, _ in flags if n is not None})
    bases = sorted({b for _, b in flags if b is not None})
    return {
        "nature_of_data": natures[0] if len(natures) == 1 else (natures or None),
        "recording_basis": bases[0] if len(bases) == 1 else (bases or None),
    }


def _spending_point(values: dict[str, float], flags: list[tuple[str | None, str | None]]) -> dict[str, Any]:
    return {**imf.spending_year(values), **_flag_summary(flags)}


def _spending_head(series: list[ImfFiscalSeries]) -> dict[str, Any]:
    editions = [s.edition for s in series if s.edition]
    return {
        "served_from": "database",
        "attribution": imf.ATTRIBUTION_SPENDING,
        "unit": imf.UNIT,
        "estimate": None,
        "estimate_reason": SPENDING_ESTIMATE,
        "rule": SPENDING_RULE,
        "flags_rule": FLAGS_RULE,
        "labels": imf.SPENDING_INDICATORS,
        "edition": max(editions).isoformat() if editions else None,
        **_freshness(max(s.checked_on for s in series), today_utc()),
    }


@router.get("/spending/{country}")
async def state_spending_country(
    country: Annotated[str, Path(pattern=r"^[A-Za-z]{3}$", description="Code ISO à trois lettres.")],
) -> dict[str, Any]:
    """Dépenses d'un État du panel par fonction (COFOG), tout l'historique servi."""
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
                select(ImfFiscalSeries).where(ImfFiscalSeries.dataset == imf.DATASET_COFOG)
            )).scalars())
            rows, flags = await _spending_rows(session, "country", code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/states/spending/%s indisponible : %s", code, type(exc).__name__)
        return _unavailable("store_unreachable")
    if not series:
        return _unavailable("no_rows")
    by_year: dict[int, dict[str, float]] = {}
    for _, indicator, year, value in rows:
        by_year.setdefault(year, {})[indicator] = value
    flags_by_year: dict[int, list[tuple[str | None, str | None]]] = {}
    for _, _, year, nature, basis in flags:
        flags_by_year.setdefault(year, []).append((nature, basis))
    own = {s.indicator: s for s in series if s.country == code}
    indicators = []
    for key, label in imf.SPENDING_INDICATORS.items():
        s = own.get(key)
        entry: dict[str, Any] = {"indicator": key, "label": label,
                                 "first_year": s.first_year if s else None,
                                 "last_year": s.last_year if s else None}
        if s is None:
            entry["absent_reason"] = ABSENT_NOT_PUBLISHED
        indicators.append(entry)
    return {
        "source": imf.SOURCE,
        "data": {
            "country": code,
            **_spending_head(series),
            "indicators": indicators,
            "points": [{"year": y, **_spending_point(by_year[y], flags_by_year.get(y, []))}
                       for y in sorted(by_year)],
        },
    }


@router.get("/spending")
async def state_spending_compare(
    year: Annotated[int | None, Query(ge=1950, le=2100, description="Année ; défaut : voir `year_rule`.")] = None,
) -> dict[str, Any]:
    """Dépenses par fonction des 40 pays du panel, une année."""
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            series = list((await session.execute(
                select(ImfFiscalSeries).where(ImfFiscalSeries.dataset == imf.DATASET_COFOG)
            )).scalars())
            if not series:
                return _unavailable("no_rows")
            last_year = {s.country: s.last_year for s in series if s.indicator == imf.SPENDING_TOTAL}
            counts = Counter(y for y in last_year.values() if y)
            # À égalité, la plus récente : l'ordre de lecture de la base ne décide pas.
            year_used = year if year is not None else max(counts, key=lambda y: (counts[y], y))
            rows, flags = await _spending_rows(session, "year", year_used)
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/states/spending indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    by_country: dict[str, dict[str, float]] = {}
    for country, indicator, _, value in rows:
        by_country.setdefault(country, {})[indicator] = value
    flags_by_country: dict[str, list[tuple[str | None, str | None]]] = {}
    for country, _, _, nature, basis in flags:
        flags_by_country.setdefault(country, []).append((nature, basis))
    countries = []
    for code in imf.PANEL:
        entry: dict[str, Any] = {
            "country": code,
            **_spending_point(by_country.get(code, {}), flags_by_country.get(code, [])),
        }
        if code not in by_country:
            entry["absent_reason"] = ABSENT_NOT_PUBLISHED
            entry["last_year_published"] = last_year.get(code)
        countries.append(entry)
    return {
        "source": imf.SOURCE,
        "data": {
            "year": year_used,
            "year_rule": None if year is not None else (
                "Année par défaut : la dernière année la plus fréquente du total "
                "(TOTOUT_T) parmi les 40 pays, la plus récente à égalité. Calculée "
                "à la lecture, jamais écrite en dur."
            ),
            **_spending_head(series),
            "countries_with_value": len(by_country),
            "countries": countries,
        },
    }

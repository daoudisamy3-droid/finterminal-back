"""Trésor américain, Fiscal Data — lecture de la table `treasury_fiscal_values` (P25/R127).

`GET /api/v1/macro/us/treasury/{dataset}`, `dataset` ∈ {`debt`, `interest`}.
La route LIT la table écrite par le job quotidien `treasury_fiscal`
(`scripts/refresh_treasury.py`) ; elle n'appelle jamais le Trésor.

Chaque série sort avec `source`, `unit`, `frequency`, et chaque point avec sa
date. Une valeur que la source publie `"null"` sort `null` avec sa raison
(`absent_reason`), jamais 0. Table vide -> `no_rows`, base injoignable ->
`store_unreachable`, les deux en 200.

**Le total mensuel des intérêts n'est PAS publié par le jeu.** Celui que sert
`computed_totals` est CALCULÉ PAR NOUS (somme brute des lignes du mois) et le
dit dans chaque bloc (`computed_by: "finterminal"`).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.config import TREASURY_FISCAL_BASE_URL
from app.db import database as db_module
from app.db.models import TreasuryFiscalValue
from app.services import treasury as tsy

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro/us/treasury", tags=["macro"])

DATASETS: dict[str, str] = {"debt": tsy.DATASET_DEBT, "interest": tsy.DATASET_INTEREST}

#: Fenêtres par défaut, choisies pour tenir loin sous le plafond MCP de 200 Ko :
#: un an de dette (~750 points, ~35 Ko), deux ans d'intérêts (~900 points).
DEFAULT_WINDOW_DAYS: dict[str, int] = {"debt": 365, "interest": 731}

#: Âge au-delà duquel une série est servie `stale: true`. La dette paraît
#: chaque jour ouvré (pont de 4 jours au plus) ; le mois d'intérêts paraît
#: ~4 semaines après sa fin, donc la dernière valeur a jusqu'à ~2 mois.
STALE_AFTER_DAYS: dict[str, int] = {"debt": 7, "interest": 62}

ABSENT_SOURCE_NULL = "published_null_by_source"

LICENSE = (
    "Fiscal Data : « free, without restriction, … for non-commercial or "
    "commercial purposes » (fiscaldata.treasury.gov/api-documentation)."
)

TOTAL_METHOD = (
    "Somme brute des montants du mois (`month_expense_amt`) de toutes les lignes "
    "publiées pour ce mois, comptes intragouvernementaux (GAS) compris. Le jeu "
    "ne publie AUCUN total : ce chiffre est calculé par FinTerminal."
)


def today_utc() -> date:
    """Jour de référence de la route. Une fonction, pour être figée en test."""
    return datetime.now(UTC).date()


def _num(value: Any) -> float:
    return float(Decimal(str(value)))


def _series_meta(row_unit: str, row_freq: str) -> dict[str, Any]:
    return {"unit": row_unit, "frequency": row_freq, "source": tsy.SOURCE}


def _debt_payload(rows: list[TreasuryFiscalValue]) -> list[dict[str, Any]]:
    """Trois séries ; une part absente un jour où le total existe sort `null`."""
    by_series: dict[str, dict[date, float]] = defaultdict(dict)
    for r in rows:
        by_series[r.series_id][r.value_date] = _num(r.value)
    dates = sorted(by_series.get("debt_total", {}))
    out = []
    for series_id, (field, label) in tsy.DEBT_SERIES.items():
        values = by_series.get(series_id, {})
        axis = dates if series_id != "debt_total" else sorted(values)
        points: list[dict[str, Any]] = []
        absent = 0
        for d in axis:
            if d in values:
                points.append({"date": d.isoformat(), "value": values[d]})
            else:
                absent += 1
                points.append(
                    {"date": d.isoformat(), "value": None, "absent_reason": ABSENT_SOURCE_NULL}
                )
        out.append(
            {
                "series_id": series_id,
                "label": label,
                "source_field": field,
                **_series_meta(tsy.UNIT_USD, tsy.FREQ_DAILY),
                "absent_points": absent,
                "points": points,
            }
        )
    return out


def _interest_payload(rows: list[TreasuryFiscalValue]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    by_series: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for r in rows:
        by_series[r.series_id].append((r.value_date, _num(r.value)))
    series = []
    for series_id in sorted(by_series):
        labels = series_id[len(tsy.INTEREST_PREFIX):].split("|")
        series.append(
            {
                "series_id": series_id,
                "category": labels[0],
                "group": labels[1] if len(labels) > 1 else None,
                "type": labels[2] if len(labels) > 2 else None,
                **_series_meta(tsy.UNIT_USD, tsy.FREQ_MONTHLY),
                "points": [{"date": d.isoformat(), "value": v} for d, v in sorted(by_series[series_id])],
            }
        )

    # Le total, CALCULÉ PAR NOUS, en Decimal pour rester au cent près.
    totals: dict[date, Decimal] = defaultdict(Decimal)
    by_cat: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    counts: dict[date, int] = defaultdict(int)
    for r in rows:
        amount = Decimal(str(r.value))
        totals[r.value_date] += amount
        by_cat[r.value_date][tsy.interest_category(r.series_id)] += amount
        counts[r.value_date] += 1
    computed = {
        "series_id": "interest_expense_total_computed",
        "computed_by": "finterminal",
        "published_by_source": False,
        "method": TOTAL_METHOD,
        **_series_meta(tsy.UNIT_USD, tsy.FREQ_MONTHLY),
        "points": [
            {
                "date": d.isoformat(),
                "value": float(totals[d]),
                "lines_summed": counts[d],
                "by_category": {k: float(v) for k, v in sorted(by_cat[d].items())},
            }
            for d in sorted(totals)
        ],
    }
    return series, computed


@router.get("/{dataset}")
async def treasury_fiscal(
    dataset: Literal["debt", "interest"],
    start: Annotated[
        date | None,
        Query(
            description=(
                "Première date servie (ISO). Défaut : 365 jours pour `debt`, 731 pour "
                "`interest`. Historique : dette depuis 1993-04-01, intérêts depuis 2010-05-31."
            ),
        ),
    ] = None,
) -> dict[str, Any]:
    """Dette fédérale quotidienne ou charge d'intérêts mensuelle, lues dans la table."""
    today = today_utc()
    if start is not None and start > today:
        raise HTTPException(422, f"start {start.isoformat()} est dans le futur.")
    start = start or today - timedelta(days=DEFAULT_WINDOW_DAYS[dataset])
    name = DATASETS[dataset]

    factory = db_module.AsyncSessionLocal
    if factory is None:
        return {"source": "none", "data": None, "unavailable_reason": "store_unreachable"}
    try:
        async with factory() as session:
            bounds = (
                await session.execute(
                    select(
                        func.min(TreasuryFiscalValue.value_date),
                        func.max(TreasuryFiscalValue.value_date),
                        func.max(TreasuryFiscalValue.captured_on),
                    ).where(TreasuryFiscalValue.dataset == name)
                )
            ).one()
            rows = list(
                (
                    await session.execute(
                        select(TreasuryFiscalValue)
                        .where(
                            TreasuryFiscalValue.dataset == name,
                            TreasuryFiscalValue.value_date >= start,
                        )
                        .order_by(TreasuryFiscalValue.series_id, TreasuryFiscalValue.value_date)
                    )
                ).scalars()
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/us/treasury/%s indisponible : %s", dataset, type(exc).__name__)
        return {"source": "none", "data": None, "unavailable_reason": "store_unreachable"}

    first, last, captured = bounds
    if last is None:
        return {"source": "none", "data": None, "unavailable_reason": "no_rows"}

    age = (today - last).days
    data: dict[str, Any] = {
        "dataset": name,
        "endpoint": f"{TREASURY_FISCAL_BASE_URL}{tsy.ENDPOINTS[name]}",
        "license": LICENSE,
        "served_from": "database",
        "first_value_date": first.isoformat(),
        "last_value_date": last.isoformat(),
        "last_value_age_days": age,
        "stale_after_days": STALE_AFTER_DAYS[dataset],
        "stale": age > STALE_AFTER_DAYS[dataset],
        "last_captured_on": captured.isoformat() if captured else None,
        "window_start": start.isoformat(),
        "points_served": len(rows),
    }
    if not rows:
        data["series"] = []
        data["unavailable_reason"] = "no_rows_in_window"
    elif dataset == "debt":
        data["series"] = _debt_payload(rows)
    else:
        data["series"], data["computed_totals"] = _interest_payload(rows)
    return {"source": tsy.SOURCE, "data": data}

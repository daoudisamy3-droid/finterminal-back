"""USGS, production et réserves des métaux par pays — lecture des tables `usgs_mcs_*` (R162, lot P22).

- `GET /api/v1/macro/commodities/usgs-minerals?commodity=cuivre,lithium` :
  pour chaque produit de la DERNIÈRE édition stockée, ses séries
  (statistique × détail × année), chaque pays de la plus grande valeur à la
  plus petite, puis les agrégats tels que publiés.

La route LIT les tables écrites par la troisième étape du job `worldbank_wdi`
(`scripts/refresh_usgs_minerals.py`) ; elle n'appelle jamais l'USGS.

**Un instantané, pas une série** (R156) : deux années de production, une de
réserves, l'année de l'édition portée par chaque réponse. Une case non
numérique sort `value: null` avec sa raison (`W` retenu par l'USGS, `NA`,
tiret, borne basse `>…`), jamais 0. Aucun verdict, aucune lecture causale.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import UsgsMcsEdition, UsgsMcsValue
from app.services import usgs_minerals as usgs

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro/commodities", tags=["macro"])

RULE = (
    "Lignes mondiales par pays des « Mineral Commodity Summaries » de l'USGS, "
    "dernière édition publiée : deux années de production (la plus récente "
    "ESTIMÉE, note « Estimated. ») et une année de réserves. Un instantané, pas "
    "une série. L'aluminium n'a que sa production et sa capacité de fonderie : "
    "ses réserves sont celles de la bauxite, servie sous son nom de minerai. "
    "Le cuivre porte deux productions (mine, raffinerie) et le minerai de fer "
    "deux (minerai utilisable, fer contenu) : jamais à additionner. L'unité est "
    "celle de chaque série. Une case non numérique sort `value: null` avec sa "
    "raison : `withheld_by_usgs` (W), `not_available` (NA), `none_reported` "
    "(tiret), `lower_bound_only` (« > x », borne dans `lower_bound`) ; jamais 0. "
    "`World total` et `Other countries` sont des agrégats de l'USGS, jamais "
    "comptés comme des pays."
)
ABSENT_REASONS = {
    usgs.WITHHELD: "W : retenu par l'USGS (secret des entreprises)",
    usgs.NOT_AVAILABLE: "NA : non disponible",
    usgs.NONE_REPORTED: "tiret : aucune valeur déclarée",
    usgs.LOWER_BOUND: "« > x » : seule une borne basse est publiée",
    usgs.BLANK: "case vide dans le fichier",
    usgs.TEXT: "texte non numérique dans le fichier",
}


def today_utc() -> date:
    """Jour de référence de la route. Une fonction, pour être figée en test."""
    return datetime.now(UTC).date()


def _freshness(checked: date | None, today: date) -> dict[str, Any]:
    limit = FRESHNESS_MAX_AGE_DAYS["usgs_minerals"]
    age = (today - checked).days if checked else None
    return {
        "checked_on": checked.isoformat() if checked else None,
        "checked_age_days": age,
        "stale_after_days": limit,
        "stale": age is None or age > limit,
    }


def _unavailable(reason: str) -> dict[str, Any]:
    return {"source": "none", "data": None, "unavailable_reason": reason}


def _commodities(commodity: str | None) -> list[str]:
    if commodity is None:
        return list(usgs.PANEL)
    asked = [c.strip() for c in commodity.split(",") if c.strip()]
    unknown = [c for c in asked if c not in usgs.PANEL]
    if unknown or not asked:
        raise HTTPException(422, f"produits inconnus : {unknown} ; connus : {list(usgs.PANEL)}")
    return [c for c in usgs.PANEL if c in asked]


def _cell(r: UsgsMcsValue) -> dict[str, Any]:
    out: dict[str, Any] = {"country": r.country, "value": r.value}
    if r.value is None:
        out["absent_reason"] = r.absent_reason
        out["raw"] = r.raw
        if r.lower_bound is not None:
            out["lower_bound"] = r.lower_bound
    if r.notes:
        out["notes"] = r.notes
    return out


#: Le total mondial n'est publié que sous un détail à part, « Mine production:
#: rounded » (ou « …, rounded » pour le minerai de fer) : 33 lignes sur 33 des
#: `World total` du panel, mesuré le 2027-01-02. Replié dans sa série de base,
#: marqué `rounded`, sinon chaque série aurait son monde dans une autre.
_ROUNDED_RE = re.compile(r"[:,]\s*rounded$", re.I)


def _base_detail(detail: str) -> tuple[str, bool]:
    base = _ROUNDED_RE.sub("", detail)
    return base, base != detail


def _series(rows: list[UsgsMcsValue]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, int], list[UsgsMcsValue]] = {}
    rounded: set[int] = set()
    for r in rows:
        detail, is_rounded = _base_detail(r.detail)
        if is_rounded:
            rounded.add(id(r))
        groups.setdefault((r.statistic, detail, r.year), []).append(r)
    out = []
    for (statistic, detail, year), cells in sorted(groups.items(), key=lambda g: (g[0][0], g[0][1], -g[0][2])):
        countries = [c for c in cells if not c.is_aggregate]
        countries.sort(key=lambda c: (c.value is None, -(c.value or 0), c.country))
        out.append({
            "statistic": statistic,
            "detail": detail,
            "unit": cells[0].unit,
            "year": year,
            "countries_with_value": sum(1 for c in countries if c.value is not None),
            "countries": [_cell(c) for c in countries],
            "aggregates": [
                {**_cell(c), **({"rounded": True} if id(c) in rounded else {})}
                for c in sorted((c for c in cells if c.is_aggregate), key=lambda c: c.country)
            ],
        })
    return out


@router.get("/usgs-minerals")
async def usgs_minerals(
    commodity: Annotated[str | None, Query(
        description="Produits séparés par des virgules, parmi " + ", ".join(usgs.PANEL) + ". Défaut : tous.")] = None,
) -> dict[str, Any]:
    """Production et réserves par pays de la dernière édition USGS, chaque case avec sa raison d'absence."""
    keys = _commodities(commodity)
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            latest = (await session.execute(select(func.max(UsgsMcsEdition.edition)))).scalar()
            head = await session.get(UsgsMcsEdition, latest) if latest is not None else None
            stored = [] if head is None else (await session.execute(
                select(UsgsMcsValue).where(UsgsMcsValue.edition == latest, UsgsMcsValue.commodity.in_(keys))
            )).scalars().all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/commodities/usgs-minerals indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    if head is None or not stored:
        return _unavailable("no_rows")
    by_key: dict[str, list[UsgsMcsValue]] = {}
    for r in stored:
        by_key.setdefault(r.commodity, []).append(r)
    return {
        "source": usgs.SOURCE,
        "data": {
            "served_from": "database",
            "attribution": usgs.ATTRIBUTION,
            "edition": head.edition,
            "published_on": head.published_on.isoformat() if head.published_on else None,
            "doi": head.doi,
            "rights": head.rights,
            "source_url": head.file_url,
            "file_name": head.file_name,
            "sha256": head.sha256,
            "loaded_on": head.loaded_on.isoformat(),
            **_freshness(head.checked_on, today_utc()),
            "snapshot": True,
            "rule": RULE,
            "absent_reasons": ABSENT_REASONS,
            "commodities": {
                k: {"usgs_name": usgs.PANEL[k], "series": _series(by_key[k])}
                for k in keys if k in by_key
            },
        },
    }

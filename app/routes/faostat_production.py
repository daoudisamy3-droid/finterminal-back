"""FAOSTAT, la production des quinze produits — lecture des tables `faostat_production*` (R154, R163, lot P22).

- `GET /api/v1/macro/commodities/faostat-production?crop=ble,cafe&since=2000` :
  pour chaque produit, les dix premiers pays de sa dernière année et le monde,
  année par année depuis 1961, chaque valeur avec son drapeau.

La route LIT les tables écrites par la quatrième étape du job `bis`
(`scripts/refresh_faostat_production.py`) ; elle n'appelle jamais la FAO.

Le classement est DATÉ (`ranking_year`, l'année la plus récente DU PRODUIT,
souvent provisoire : 244 valeurs imputées en 2025 sur le panel, R153 ; 2024
pour la fibre de coton et les huiles, R163) et porte le compte des drapeaux de
cette année-là. Aucun verdict, aucune lecture causale.

**`crop` est obligatoire, huit produits au plus** (R163,
`docs/phase0/r163-faostat-elargi.md`) : les quinze au format servi pèsent
250 220 octets, au-dessus du plafond MCP de 204 800 ; les huit plus lourds,
~148 Ko. Sans `crop` ou au-delà de huit : 422 nommé, jamais une réponse
tronquée en silence. La conséquence était fixée avant la mesure.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import FaostatProduction, FaostatProductionFile
from app.services import faostat_production as fs

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/macro/commodities", tags=["macro"])

#: Drapeaux comptés dans `estimated_or_imputed` : `E` (estimé) et `I` (imputé
#: par l'organisme receveur), d'après la légende de l'archive.
_NOT_OFFICIAL = ("E", "I")
PANEL_RULE = (
    "Quinze produits des badges de Matières premières : huit cultures brutes, puis "
    "le produit échangé pour l'orge, le coton (fibre égrenée), les huiles de soja et "
    "de colza (brutes) et les viandes bovine, porcine et de poulet ; élément "
    "Production en tonnes ; les dix premiers pays de chaque produit sur SA dernière "
    "année (2024 pour la fibre de coton et les huiles), plus le monde ; la Chine "
    "composite (code 351 = Chine continentale + Hong Kong + Macao + Taïwan) est "
    "écartée pour ne pas compter la Chine deux fois."
)
#: Huit produits par appel au plus : les huit plus lourds pèsent ~148 Ko servis,
#: les quinze 250 220 octets (R163), au-dessus du plafond MCP de 204 800.
MAX_CROPS = 8


def today_utc() -> date:
    """Jour de référence de la route. Une fonction, pour être figée en test."""
    return datetime.now(UTC).date()


def _freshness(checked: date | None, today: date) -> dict[str, Any]:
    limit = FRESHNESS_MAX_AGE_DAYS["faostat_production"]
    age = (today - checked).days if checked else None
    return {
        "checked_on": checked.isoformat() if checked else None,
        "checked_age_days": age,
        "stale_after_days": limit,
        "stale": age is None or age > limit,
    }


def _unavailable(reason: str) -> dict[str, Any]:
    return {"source": "none", "data": None, "unavailable_reason": reason}


def _crops(crop: str | None) -> list[str]:
    asked = [c.strip() for c in (crop or "").split(",") if c.strip()]
    if not asked:
        raise HTTPException(422, {
            "error": "crop_required",
            "message": f"`crop` est obligatoire, {MAX_CROPS} produits au plus : les quinze "
                       "pèsent 250 220 octets, au-dessus du plafond MCP de 204 800 (R163).",
            "known": list(fs.PANEL),
        })
    unknown = [c for c in asked if c not in fs.PANEL]
    if unknown:
        raise HTTPException(422, f"cultures inconnues : {unknown} ; connues : {list(fs.PANEL)}")
    keys = [c for c in fs.PANEL if c in asked]
    if len(keys) > MAX_CROPS:
        raise HTTPException(422, {
            "error": "too_many_crops",
            "message": f"{len(keys)} produits demandés, {MAX_CROPS} au plus par appel (R163).",
            "known": list(fs.PANEL),
        })
    return keys


def _crop_block(key: str, rows: list[FaostatProduction], since: int | None) -> dict[str, Any]:
    by_zone: dict[int, list[FaostatProduction]] = {}
    for r in sorted(rows, key=lambda r: (r.area_code, r.year)):
        by_zone.setdefault(r.area_code, []).append(r)
    last = max(r.year for r in rows)
    ranked = sorted(
        (z for code, z in by_zone.items() if code != fs.WORLD_CODE and z[-1].year == last),
        key=lambda z: -z[-1].tonnes,
    )
    world = by_zone.get(fs.WORLD_CODE)
    world_last = world[-1] if world and world[-1].year == last else None
    flags: dict[str, int] = {}
    for z in ranked:
        flags[z[-1].flag] = flags.get(z[-1].flag, 0) + 1
    order = [z[0].area_code for z in ranked] + ([fs.WORLD_CODE] if world else [])
    # Les pays sortis du classement n'ont pas de ligne : le panel est remplacé
    # en entier à chaque archive, donc chaque zone stockée a l'année `last`.
    return {
        "name": fs.PANEL[key][1],
        "ranking_year": last,
        "ranking": [
            {"rank": i, "area_code": z[-1].area_code, "area": z[-1].area,
             "tonnes": z[-1].tonnes, "flag": z[-1].flag}
            for i, z in enumerate(ranked, start=1)
        ],
        "world": ({"tonnes": world_last.tonnes, "flag": world_last.flag} if world_last else None),
        "ranking_flags": flags,
        "estimated_or_imputed": sum(n for f, n in flags.items() if f in _NOT_OFFICIAL),
        "zones": [
            {
                "area_code": code,
                "area": by_zone[code][0].area,
                "is_world": code == fs.WORLD_CODE,
                "first_year": by_zone[code][0].year,
                "last_year": by_zone[code][-1].year,
                "observations": len(by_zone[code]),
                "points": [[r.year, r.tonnes, r.flag] for r in by_zone[code] if since is None or r.year >= since],
            }
            for code in order
        ],
    }


@router.get("/faostat-production")
async def faostat_production(
    crop: Annotated[str | None, Query(
        description=f"Obligatoire, {MAX_CROPS} au plus : produits séparés par des virgules, parmi "
                    + ", ".join(fs.PANEL) + ".")] = None,
    since: Annotated[int | None, Query(ge=1961, le=2100, description="Première année des `points`.")] = None,
) -> dict[str, Any]:
    """Production FAOSTAT des quinze produits : dix premiers pays et monde, drapeau par valeur, âge."""
    keys = _crops(crop)
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return _unavailable("store_unreachable")
    try:
        async with factory() as session:
            head = await session.get(FaostatProductionFile, fs.DATASET)
            stored = (await session.execute(
                select(FaostatProduction).where(FaostatProduction.crop.in_(keys))
            )).scalars().all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("macro/commodities/faostat-production indisponible : %s", type(exc).__name__)
        return _unavailable("store_unreachable")
    if head is None or not stored:
        return _unavailable("no_rows")
    by_crop: dict[str, list[FaostatProduction]] = {}
    for r in stored:
        by_crop.setdefault(r.crop, []).append(r)
    return {
        "source": fs.SOURCE,
        "data": {
            "served_from": "database",
            "attribution": fs.ATTRIBUTION,
            "source_url": head.url,
            "dataset": fs.DATASET,
            "element": fs.ELEMENT,
            "unit": "tonnes",
            "frequency": "annual",
            "source_last_modified": head.last_modified,
            "loaded_on": head.loaded_on.isoformat(),
            "archive_rows": head.rows_read,
            "first_year": head.first_year,
            "last_year": head.last_year,
            **_freshness(head.checked_on, today_utc()),
            "panel_rule": PANEL_RULE,
            "flags": json.loads(head.flags),
            "points_format": ["year", "tonnes", "flag"],
            "crops": {k: _crop_block(k, by_crop[k], since) for k in keys if k in by_crop},
        },
    }

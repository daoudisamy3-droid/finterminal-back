"""Les communiqués 6-K, LUS dans le jeu de R45-1a — jamais à la SEC (R45-1b).

Sert le bloc `foreign_reports` de `/ticker/{symbol}/earnings-documents`, là où
un déposant étranger ne recevait jusqu'ici que `profile: "foreign"` et une
raison. Le job du mardi (`scripts/refresh_foreign_reports.py`) a lu l'index
des 6-K de chaque titre suivi et la page d'index de ceux qu'il ne connaissait
pas ; la route n'ouvre aucun document SEC (27 s au premier passage, R45-1a).

Trois états, comme `proxy_contests` :

- **des 6-K** : date, forme, lien vers la page d'index, document principal et
  pièces tels que publiés, nombre d'images ;
- **un zéro LU** : une ligne de contrôle et aucun 6-K → `total: 0` avec le
  jour de la vérification et le début de la fenêtre (EOG, émetteur américain) ;
- **une absence** : pas de ligne de contrôle → `null` et une raison. Ce n'est
  PAS un zéro : le titre n'a pas été lu.

**Aucun sujet** : la Phase 0 l'a cherché trois fois (R45-0 C2a 0 sur 324 dans
l'index ; R45-0b 13 justes sur 30, R45-0c 17 sur 30 dans le document) et l'a
refusé. `subject` vaut `null` avec `subject_not_extracted` sur chaque 6-K.
Aucun classement (ni « résultats », ni « gouvernance »).
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import ForeignReport, ForeignReportCheck

logger = logging.getLogger(__name__)

FAMILY = "foreign_reports"

SUBJECT_UNAVAILABLE_REASON = "subject_not_extracted"

ZERO_MEANING = (
    "total 0 = l'index des dépôts de la SEC a été relu pour ce titre à `checked_on` "
    "et aucun 6-K n'a été déposé depuis `window_start`. Ce n'est pas une absence de lecture."
)

SUBJECT_DETAIL = (
    "Le sujet d'un 6-K n'est pas extrait : l'index ne le nomme jamais et aucune "
    "règle de forme ne le retrouve dans le document (17 justes sur 30 au mieux, "
    "Phase 0 R45-0c). Le document principal et ses pièces sont liés tels que publiés."
)

#: Les 6-K servis par défaut, du plus récent au plus ancien. Mesuré sur le gel
#: R45-0 rejoué par le vrai job : un an de NVO (60 lus) pesait 38 Ko et de RIO
#: (25, quatorze pièces chacun) 32 Ko, au-dessus des 30 000 o de C4. C4 l'avait
#: prévu : un paramètre de nombre avec un défaut. 20 tiennent RIO sous la borne ;
#: `total` et `by_form` portent sur TOUS, `limit` va jusqu'à `MAX_LIMIT`.
DEFAULT_LIMIT = 20
MAX_LIMIT = 200

NOT_IN_DATASET_DETAIL = (
    "Le jeu ne couvre que la watchlist et les positions ouvertes, relues chaque "
    "mardi à 05:00 UTC : ce titre n'y est pas encore, ou ne dépose pas à la SEC. "
    "Aucun 6-K n'est affirmé ni écarté."
)


def today_utc() -> date:
    """Jour de référence des âges servis. UTC, comme `checked_on` écrit par le job."""
    return datetime.now(timezone.utc).date()


def _folder(cik: int, accession_no: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession_no.replace('-', '')}/"


def _report(cik: int, r: ForeignReport) -> dict[str, Any]:
    folder = _folder(cik, r.accession_no)
    return {
        "accession_no": r.accession_no,
        "form": r.form,
        "filing_date": r.filing_date.isoformat(),
        "index_url": f"{folder}{r.accession_no}-index.htm",
        "primary_document": r.primary_document,
        "primary_doc_description": r.primary_doc_description,
        # Tels que la page d'index les publie, dans son ordre ; l'adresse de
        # chacun (document principal compris) est `documents_base_url` + `document`.
        "documents": json.loads(r.documents),
        "documents_base_url": folder,
        "graphics": r.graphics,
        "subject": None,
        "subject_unavailable_reason": SUBJECT_UNAVAILABLE_REASON,
    }


def build_block(
    check: ForeignReportCheck,
    reports: list[ForeignReport],
    *,
    today: date,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Le bloc servi pour un titre qui a une ligne de contrôle."""
    ordered = sorted(reports, key=lambda r: (r.filing_date, r.accession_no), reverse=True)
    by_form: dict[str, int] = {}
    for r in ordered:
        by_form[r.form] = by_form.get(r.form, 0) + 1
    served = [_report(check.cik, r) for r in ordered[:limit]]
    threshold = FRESHNESS_MAX_AGE_DAYS[FAMILY]
    age = (today - check.checked_on).days
    block: dict[str, Any] = {
        "total": len(ordered),
        "by_form": dict(sorted(by_form.items())),
        "reports": served,
        "limit": limit,
        "truncated": len(ordered) > len(served),
        "window_start": check.window_start.isoformat(),
        "checked_on": check.checked_on.isoformat(),
        "checked_age_days": age,
        "read_on": check.read_on.isoformat(),
        "stale": age > threshold,
        "stale_after_days": threshold,
        "subject_detail": SUBJECT_DETAIL,
    }
    if not ordered:
        block["zero_meaning"] = ZERO_MEANING
    return block


async def read_block(
    symbol: str, *, limit: int = DEFAULT_LIMIT, today: date | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    """`(bloc, None)` ou `(None, raison)` : `not_in_dataset`, `store_unreachable`.

    Ne lève jamais : une base muette ne doit pas coûter les documents de
    résultats, et le bloc dit lui-même pourquoi il manque.
    """
    # Lu SUR LE MODULE à la requête : `AsyncSessionLocal` est figé à l'import.
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return None, "store_unreachable"
    try:
        async with factory() as session:
            check = (await session.execute(
                select(ForeignReportCheck).where(ForeignReportCheck.symbol == symbol)
            )).scalar_one_or_none()
            reports = list((await session.execute(
                select(ForeignReport).where(ForeignReport.symbol == symbol)
            )).scalars()) if check is not None else []
    except Exception as e:  # noqa: BLE001
        logger.warning("foreign_reports %s : lecture impossible : %s", symbol, type(e).__name__)
        return None, "store_unreachable"
    if check is None:
        return None, "not_in_dataset"
    return build_block(check, reports, today=today or today_utc(), limit=limit), None

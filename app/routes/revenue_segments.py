"""`GET /api/v1/ticker/{symbol}/revenue-segments` — LECTURE seule du jeu (R35-1b).

Sert ce que le job hebdomadaire `revenue_segments` a écrit dans la table du même
nom : le chiffre d'affaires d'un titre découpé par segment et par zone, tel que
publié dans son dernier dépôt annuel, rangé par `app/services/revenue_segments.py`.

**La route ne lit jamais la SEC pour le découpage** : le 20-F de NVO se lit en
41,2 s (R35-1a). Elle ne touche la SEC (table `company_tickers`, déjà cachée par
`EDGARService`) que pour nommer un titre ABSENT du jeu, comme
`/presented-statements`.

**Un exercice par appel, le dernier par défaut** (K3 de R35-0b : JNJ pèse
221 993 octets sur trois exercices). **Par défaut, les faits à deux dimensions
au plus sont listés, les autres comptés** (`not_listed`) et servis sur demande
(`max_dimensions`). Mesuré sur les deux gels, au format servi
(`docs/phase0/segments-revenus.md` §6.6 et §6.7) :

- à deux dimensions, le pire exercice d'un titre pèse 15 287 octets (NVO ;
  16 679 avec les libellés lus par le vrai job) — tous sous 17 000 ;
- à une seule, PG, NUE, PLD, VZ et TTAM n'auraient AUCUN fait listé : leur
  découpage n'est publié que croisé (K2) ;
- tout compris, NVO pèse 93 397 octets (168 faits à trois dimensions) et JNJ
  83 376 : sous 100 000, donc la demande n'a pas de plafond à elle.

Trois absences, trois étiquettes, jamais un tableau vide à la place :

- titre sans dépôt SEC → 404 `out_of_coverage` ;
- titre absent du jeu (« non lu ») → 200, `data: null`, `not_in_dataset` ;
- base injoignable → 200, `source: "none"`, `store_unreachable`.

Et un dépôt LU sans découpage (VOXR, NEE) est servi : `covered: false`, aucun
exercice, `detail` « dépôt lu, aucun découpage » — un zéro lu, pas une absence.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import RevenueSegments
from app.exceptions import (
    OutOfCoverageError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routes.ticker import get_services
from app.routing import is_sec_class_ticker, is_us_ticker

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ticker", tags=["fundamentals"])

FAMILY = "revenue_segments"
SOURCE = "revenue_segments_store"
WHAT = "Chiffre d'affaires par segment et par zone"

#: §6.7 : la borne qui liste au moins un fait de CHAQUE titre découpé des gels
#: (PG n'a que des faits à deux dimensions) et les tient tous sous 17 000 octets.
DEFAULT_MAX_DIMENSIONS = 2
#: Au-delà du plus grand nombre de dimensions lu (JNJ, SAP : quatre).
MAX_DIMENSIONS = 10

NOT_IN_DATASET_DETAIL = (
    "Non lu : le jeu ne couvre que la watchlist et les positions ouvertes, "
    "relues chaque lundi à 05:00 UTC ; ce titre n'y est pas encore, ou le job "
    "n'a pas encore tourné depuis son ajout."
)
NOT_COVERED_DETAIL = (
    "Dépôt lu, aucun découpage : le dernier dépôt annuel ne porte pas deux "
    "membres d'un même axe segment ou zone sur l'exercice clos."
)


def today_utc() -> date:
    """Jour de référence des âges servis. UTC, comme `checked_on` écrit par le job."""
    return datetime.now(timezone.utc).date()


async def _read_row(symbol: str) -> RevenueSegments | None:
    """La ligne du titre, ou `None`. Lève `SourceUnavailableError` si la base manque."""
    # Lu SUR LE MODULE à la requête : `AsyncSessionLocal` est figé à l'import.
    factory = db_module.AsyncSessionLocal
    if factory is None:
        raise SourceUnavailableError("postgres", "DATABASE_URL absente")
    try:
        async with factory() as session:
            return (
                await session.execute(
                    select(RevenueSegments).where(RevenueSegments.symbol == symbol)
                )
            ).scalar_one_or_none()
    except Exception as e:  # noqa: BLE001
        logger.warning("revenue-segments %s : lecture impossible : %s", symbol, type(e).__name__)
        raise SourceUnavailableError("postgres", type(e).__name__) from e


def shape_year(year: dict[str, Any], *, max_dimensions: int) -> dict[str, Any]:
    """Un exercice tel que stocké, faits coupés à `max_dimensions` — comptés, jamais
    sommés. L'ordre des faits est celui du dépôt."""
    listed = [f for f in year["facts"] if len(f["dimensions"]) <= max_dimensions]
    return {
        "end": year["end"],
        "by_dimensions": year["by_dimensions"],
        "max_dimensions": max_dimensions,
        "listed": len(listed),
        "not_listed": len(year["facts"]) - len(listed),
        "facts": listed,
    }


def build_payload(
    row: RevenueSegments,
    *,
    today: date,
    fiscal_year_end: str | None,
    max_dimensions: int,
) -> dict[str, Any]:
    """La ligne telle qu'écrite, un exercice, ses âges et le drapeau `stale`.

    Lève `HTTPException(422)` sur un exercice que le jeu ne porte pas, en
    nommant ceux qu'il porte : jamais un repli muet sur le dernier.
    """
    stored = json.loads(row.segments or "{}")
    years = stored.get("fiscal_years") or []
    if fiscal_year_end is None:
        chosen = years[0] if years else None
    else:
        chosen = next((y for y in years if y["end"] == fiscal_year_end), None)
        if chosen is None:
            held = ", ".join(y["end"] for y in years) or "aucun"
            raise HTTPException(
                422,
                f"{WHAT} — exercice {fiscal_year_end} absent du dernier dépôt de "
                f"{row.symbol} ; exercices servis : {held}.",
            )
    threshold = FRESHNESS_MAX_AGE_DAYS[FAMILY]
    checked_age = (today - row.checked_on).days
    return {
        "form": row.form,
        "accession_no": row.accession_no,
        "filing_date": row.filing_date.isoformat(),
        "period_of_report": row.period_of_report.isoformat() if row.period_of_report else None,
        "covered": row.covered,
        "detail": None if row.covered else NOT_COVERED_DETAIL,
        "checked_on": row.checked_on.isoformat(),
        "checked_age_days": checked_age,
        "computed_on": row.computed_on.isoformat(),
        "computed_at": row.computed_at.isoformat() if row.computed_at else None,
        "computed_age_days": (today - row.computed_on).days,
        "stale": checked_age > threshold,
        "stale_after_days": threshold,
        "axes": stored.get("axes") or {},
        "fiscal_years_available": [
            {"end": y["end"], "by_dimensions": y["by_dimensions"]} for y in years
        ],
        "fiscal_year": shape_year(chosen, max_dimensions=max_dimensions) if chosen else None,
    }


async def _absent(symbol: str, edgar: Any) -> dict[str, Any]:
    """Titre absent du jeu : hors SEC (404), ou SEC mais pas suivi (200).

    Même règle que `/presented-statements` : aucune lecture SEC sur une forme
    qui ne peut pas être un symbole SEC ; table illisible → `sec_listed: null`.
    """
    if not (is_us_ticker(symbol) or is_sec_class_ticker(symbol)):
        raise OutOfCoverageError(
            symbol,
            f"{WHAT} — {symbol} n'est pas un symbole SEC : le jeu ne lit que les "
            f"dépôts annuels 10-K, 20-F et 40-F.",
        )
    sec_listed: bool | None
    try:
        await edgar.get_cik(symbol)
        sec_listed = True
    except TickerNotFoundError:
        raise OutOfCoverageError(
            symbol,
            f"{WHAT} — {symbol} n'est pas dans la table company_tickers de la SEC : "
            f"aucun dépôt annuel à lire.",
        )
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning("table SEC illisible pour %s : %s", symbol, type(e).__name__)
        sec_listed = None
    return {
        "source": "none",
        "data": None,
        "unavailable_reason": "not_in_dataset",
        "detail": NOT_IN_DATASET_DETAIL,
        "sec_listed": sec_listed,
        "symbol": symbol,
        "family": FAMILY,
    }


@router.get("/{symbol}/revenue-segments")
async def get_revenue_segments(
    symbol: str,
    fiscal_year_end: date | None = Query(None),
    max_dimensions: int = Query(DEFAULT_MAX_DIMENSIONS, ge=1, le=MAX_DIMENSIONS),
    services: tuple[Any, Any, Any] = Depends(get_services),
) -> dict[str, Any]:
    """Chiffre d'affaires par segment et par zone TEL QUE PUBLIÉ, un exercice.

    Dernier dépôt annuel (10-K, 20-F ou 40-F). Chaque fait porte concept,
    début, fin, valeur, devise et ses dimensions (axe et membre techniques,
    libellé du membre tel que le dépôt le donne, `null` s'il est illisible) ;
    `axes` donne la classe de chaque axe (segment, zone, produit, propre),
    tirée de notre tableau, jamais du libellé. Jamais de somme ni de part.

    `fiscal_year_end` (date de clôture, dernier exercice par défaut) ;
    `max_dimensions` (2 par défaut) : les faits au-delà sont comptés dans
    `not_listed`, `by_dimensions` donne le compte de chaque nombre.
    """
    symbol_u = symbol.upper()
    try:
        row = await _read_row(symbol_u)
    except SourceUnavailableError:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "store_unreachable",
            "symbol": symbol_u,
            "family": FAMILY,
        }
    if row is None:
        _, edgar, _ = services
        return await _absent(symbol_u, edgar)
    return {
        "source": SOURCE,
        "data": build_payload(
            row,
            today=today_utc(),
            fiscal_year_end=fiscal_year_end.isoformat() if fiscal_year_end else None,
            max_dimensions=max_dimensions,
        ),
        "symbol": symbol_u,
        "family": FAMILY,
    }

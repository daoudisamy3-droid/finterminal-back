"""`GET /api/v1/ticker/{symbol}/tenk-sections` — LECTURE seule du jeu (R47-1b).

Sert ce que le job hebdomadaire `tenk_sections` a écrit dans `tenk_section_checks`
et `tenk_sections` : le VOLUME des items 1, 1A, 1C, 7 et 7A des deux derniers
10-K d'un titre, rangé par `app/services/tenk_sections.py`, comparé N contre N−1.

**La route ne lit jamais la SEC pour les sections** : 6,35 à 7,37 s par 10-K en
médiane (R47-0 C1, R47-0b B5). Elle ne touche la SEC (table `company_tickers`,
déjà cachée par `EDGARService`) que pour nommer un titre ABSENT du jeu, comme
`/revenue-segments`.

**Volume seul** (`basis: "volume_only"`, `titles_available: false`) : P3 de
R47-0 a échoué, 1 « nouveau » paragraphe sur 9 relus en était un vrai, les
autres des retouches (effectif mis à jour, phrase réordonnée, paragraphe coupé
par la page). Aucun texte, aucun compte de paragraphes, aucun intitulé de
risque (7 émetteurs sur 19 seulement les isolent, volet B), aucune couleur.

Une section refusée sert `null` ET sa cause, jamais une longueur
(`not_found`, `under_1000_chars`, `summary_only`) ; un écart ne se calcule
qu'entre deux longueurs servies, sinon `null` et `change_reason`.

Quatre absences, quatre étiquettes, jamais un tableau vide à la place :

- titre sans dépôt SEC → 404 `out_of_coverage` ;
- titre absent du jeu (« non lu ») → 200, `data: null`, `not_in_dataset` ;
- base injoignable → 200, `source: "none"`, `store_unreachable` ;
- 10-K illisible → servi, `status: "unreadable"`, `items: null` : « non lu »,
  relu au passage suivant, jamais une section absente.

Et un émetteur LU sans 10-K (RIO, NVO : 20-F) est servi : `tenk_count: 0`,
`latest_reason: "no_10k_filed"` — un zéro lu, pas une absence.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import TenKSection, TenKSectionCheck
from app.exceptions import (
    OutOfCoverageError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routes.ticker import get_services
from app.routing import is_sec_class_ticker, is_us_ticker
from app.services.tenk_sections import ITEMS

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ticker", tags=["filings"])

FAMILY = "tenk_sections"
SOURCE = "tenk_sections_store"
WHAT = "Sections du 10-K"

#: Les intitulés de Regulation S-K (17 CFR 229, items 101, 105, 106, 303, 305).
#: EOG regroupe « Items 1 and 2 » : son Item 1 porte aussi ses propriétés.
LABELS = {
    "1": "Activité",
    "1A": "Facteurs de risque",
    "1C": "Cybersécurité",
    "7": "Rapport de gestion (MD&A)",
    "7A": "Risques de marché",
}

NOT_IN_DATASET_DETAIL = (
    "Non lu : le jeu ne couvre que la watchlist et les positions ouvertes, "
    "relues chaque samedi à 05:00 UTC ; ce titre n'y est pas encore, ou le job "
    "n'a pas encore tourné depuis son ajout."
)
NO_10K_DETAIL = (
    "Index SEC lu, aucun 10-K déposé : l'émetteur dépose un autre rapport annuel "
    "(20-F ou 40-F pour un émetteur étranger), dont les sections ne sont pas lues."
)
UNREADABLE_DETAIL = (
    "Non lu : la SEC n'a pas rendu ce 10-K au dernier passage ; il sera relu au "
    "passage suivant."
)


def today_utc() -> date:
    """Jour de référence des âges servis. UTC, comme `checked_on` écrit par le job."""
    return datetime.now(timezone.utc).date()


async def _read_rows(symbol: str) -> tuple[TenKSectionCheck | None, list[TenKSection]]:
    """La ligne de contrôle du titre et ses 10-K. Lève `SourceUnavailableError` si la base manque."""
    # Lu SUR LE MODULE à la requête : `AsyncSessionLocal` est figé à l'import.
    factory = db_module.AsyncSessionLocal
    if factory is None:
        raise SourceUnavailableError("postgres", "DATABASE_URL absente")
    try:
        async with factory() as session:
            check = await session.get(TenKSectionCheck, symbol)
            rows = list((await session.execute(
                select(TenKSection).where(TenKSection.symbol == symbol)
            )).scalars())
            return check, rows
    except Exception as e:  # noqa: BLE001
        logger.warning("tenk-sections %s : lecture impossible : %s", symbol, type(e).__name__)
        raise SourceUnavailableError("postgres", type(e).__name__) from e


def document_url(cik: int, accession_no: str, primary_document: str | None) -> str:
    """Le document du 10-K sur EDGAR ; son dossier quand l'index ne nommait pas le document."""
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession_no.replace('-', '')}/"
    return folder + primary_document if primary_document else folder


def shape_filing(row: dict[str, Any], *, cik: int) -> dict[str, Any]:
    """Un 10-K tel qu'écrit : ses items `{chars, cause}`, ou `null` s'il est illisible."""
    unreadable = row["error"] is not None
    return {
        "accession_no": row["accession_no"],
        "filing_date": row["filing_date"].isoformat(),
        "period_of_report": row["period_of_report"].isoformat() if row["period_of_report"] else None,
        "document_url": document_url(cik, row["accession_no"], row["primary_document"]),
        "read_on": row["read_on"].isoformat(),
        "status": "unreadable" if unreadable else "read",
        # Le type de l'exception seul : le message d'edgartools n'apprend rien au lecteur.
        "unread_reason": row["error"].split(":")[0] if unreadable else None,
        "detail": UNREADABLE_DETAIL if unreadable else None,
        "items": None if unreadable else json.loads(row["items"]),
    }


def _side(filing: dict[str, Any] | None, item: str) -> tuple[int | None, str | None]:
    if filing is None or filing["items"] is None:
        return None, None
    got = filing["items"].get(item) or {"chars": None, "cause": "not_found"}
    return got["chars"], got["cause"]


def compare(item: str, latest: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    """Une section N contre N−1 : deux longueurs servies, ou l'écart `null` et sa raison."""
    n, n_cause = _side(latest, item)
    p, p_cause = _side(previous, item)
    if latest["items"] is None:
        reason = "latest_unread"
    elif n is None:
        reason = "latest_refused"
    elif previous is None:
        reason = "no_previous_10k"
    elif previous["items"] is None:
        reason = "previous_unread"
    elif p is None:
        reason = "previous_refused"
    else:
        reason = None
    return {
        "item": item,
        "label": LABELS[item],
        "latest_chars": n,
        "previous_chars": p,
        "latest_cause": n_cause,
        "previous_cause": p_cause,
        "change_chars": n - p if reason is None else None,
        # `+ 0.0` : sans lui, une baisse sous 0,05 % s'arrondit en `-0.0` (KO 1C,
        # AAPL 7A sur les gels), un signe pour un écart nul.
        "change_pct": round((n - p) / p * 100, 1) + 0.0 if reason is None else None,
        "change_reason": reason,
    }


def build_payload(
    *,
    cik: int,
    checked_on: date,
    tenk_count: int,
    rows: list[dict[str, Any]],
    today: date,
) -> dict[str, Any]:
    """Les deux derniers 10-K, leurs sections comparées, les âges et `stale`."""
    ordered = sorted(rows, key=lambda r: (r["filing_date"], r["accession_no"]), reverse=True)
    filings = [shape_filing(r, cik=cik) for r in ordered[:2]]
    latest = filings[0] if filings else None
    previous = filings[1] if len(filings) > 1 else None
    if latest is None:
        previous_reason = "no_10k_filed"
    elif previous is None:
        # Le job lit les deux derniers : un seul en base, c'est qu'un seul est déposé.
        previous_reason = "single_10k_filed" if tenk_count <= 1 else "not_in_dataset"
    else:
        previous_reason = None
    threshold = FRESHNESS_MAX_AGE_DAYS[FAMILY]
    checked_age = (today - checked_on).days
    return {
        "basis": "volume_only",
        "titles_available": False,
        "tenk_count": tenk_count,
        "checked_on": checked_on.isoformat(),
        "checked_age_days": checked_age,
        "stale": checked_age > threshold,
        "stale_after_days": threshold,
        "detail": NO_10K_DETAIL if latest is None else None,
        "latest_reason": "no_10k_filed" if latest is None else None,
        "previous_reason": previous_reason,
        "latest": latest,
        "previous": previous,
        "sections": [compare(it, latest, previous) for it in ITEMS] if latest else [],
    }


def _row_dict(row: TenKSection) -> dict[str, Any]:
    return {c: getattr(row, c) for c in ("accession_no", "filing_date", "period_of_report",
                                         "primary_document", "read_on", "items", "error")}


async def _absent(symbol: str, edgar: Any) -> dict[str, Any]:
    """Titre absent du jeu : hors SEC (404), ou SEC mais pas suivi (200).

    Même règle que `/revenue-segments` : aucune lecture SEC sur une forme qui ne
    peut pas être un symbole SEC ; table illisible → `sec_listed: null`.
    """
    if not (is_us_ticker(symbol) or is_sec_class_ticker(symbol)):
        raise OutOfCoverageError(
            symbol,
            f"{WHAT} — {symbol} n'est pas un symbole SEC : le jeu ne lit que les 10-K.",
        )
    sec_listed: bool | None
    try:
        await edgar.get_cik(symbol)
        sec_listed = True
    except TickerNotFoundError:
        raise OutOfCoverageError(
            symbol,
            f"{WHAT} — {symbol} n'est pas dans la table company_tickers de la SEC : "
            f"aucun 10-K à lire.",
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


@router.get("/{symbol}/tenk-sections")
async def get_tenk_sections(
    symbol: str,
    services: tuple[Any, Any, Any] = Depends(get_services),
) -> dict[str, Any]:
    """Volume des sections des deux derniers 10-K (activité, facteurs de risque,
    cybersécurité, rapport de gestion, risques de marché), N contre N−1.

    Longueurs en caractères, écart en caractères et en %, lien vers chaque
    document. Une section refusée : `null` et sa cause. Aucun texte, aucun
    verdict : un volume qui monte ne dit pas quels risques sont nouveaux.
    """
    symbol_u = symbol.upper()
    try:
        check, rows = await _read_rows(symbol_u)
    except SourceUnavailableError:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "store_unreachable",
            "symbol": symbol_u,
            "family": FAMILY,
        }
    if check is None:
        _, edgar, _ = services
        return await _absent(symbol_u, edgar)
    return {
        "source": SOURCE,
        "data": build_payload(
            cik=check.cik,
            checked_on=check.checked_on,
            tenk_count=check.tenk_count,
            rows=[_row_dict(r) for r in rows],
            today=today_utc(),
        ),
        "symbol": symbol_u,
        "family": FAMILY,
    }

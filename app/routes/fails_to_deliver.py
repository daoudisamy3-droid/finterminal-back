"""`GET /api/v1/ticker/{symbol}/fails-to-deliver` — LECTURE seule du jeu (R40-1b).

Sert ce que le job hebdomadaire `fails_to_deliver` a écrit (R40-1a) : un an de
fichiers bimensuels de la SEC, filtrés sur les titres suivis. **La route ne lit
jamais la SEC** : un fichier pèse jusqu'à 1,4 Mo zippé et il en faut 24.

Trois états, et c'est tout le lot (`docs/phase0/fails-to-deliver.md` §0) :

- **un nombre publié** : la ligne du fichier, telle quelle ;
- **`0` cité** : le titre est dans `symbols` du jeu ET la date est couverte par
  un fichier, et aucune ligne — page de la SEC : « no record will be present in
  the file for that date ». Hors de ces deux listes, l'absence n'est PAS un zéro ;
- **hors champ** : un symbole qui n'a pas la forme US sans séparateur
  (AIXA.DE, 6525.T, `BRK-B`) → 404 `out_of_coverage` ; un symbole US non suivi → 200, `not_in_dataset`.

Base injoignable → 200, `store_unreachable`. Un jeu PÉRIMÉ est servi, avec
`stale: true`, au seuil de `/health` sur `checked_on`.

Pas de cache Redis, même arbitrage que `/presented-statements` : lecture dans
notre propre base, ≈ 10 Ko par titre et par an au pire (R40-0, C5).
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import FailsToDeliver, FailsToDeliverFile
from app.exceptions import OutOfCoverageError, SourceUnavailableError
from app.routing import is_sec_class_ticker, is_us_ticker
from app.services.fails_to_deliver import PAGE

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ticker", tags=["smart-money"])

FAMILY = "fails_to_deliver"
SOURCE = "fails_to_deliver_store"
WHAT = "Défauts de livraison"

#: Les deux phrases de la page qui accompagnent CHAQUE réponse servie : le
#: chiffre n'est ni un flux ni une preuve, aucun signal n'en est tiré.
NOTES = [
    "The figure is not a daily amount of fails, but a combined figure that "
    "includes both new fails on the reporting day as well as existing fails. "
    "[...] the age of fails cannot be determined by looking at these numbers.",
    "Fails-to-deliver can occur for a number of reasons on both long and short "
    "sales. Therefore, fails-to-deliver are not necessarily the result of short "
    "selling, and are not evidence of abusive short selling or \"naked\" short "
    "selling.",
]

#: Ce qu'un `0` veut dire, cité, pour qu'il ne se lise pas comme une valeur par défaut.
ZERO_MEANING = (
    "quantity 0 = date couverte par un fichier lu pour ce titre, sans ligne : "
    "« If the aggregate net balance of shares that failed to be delivered is zero "
    "as of a particular settlement date [...] then no record will be present in "
    "the file for that date. »"
)

NOT_IN_DATASET_DETAIL = (
    "Le jeu ne couvre que la watchlist et les positions ouvertes, relues chaque "
    "mercredi à 05:00 UTC : ce titre n'y est pas encore, ou le job n'a pas "
    "encore tourné depuis son ajout."
)


def today_utc() -> date:
    """Jour de référence des âges servis. UTC, comme `checked_on` écrit par le job."""
    return datetime.now(timezone.utc).date()


async def _read(symbol: str) -> tuple[list[FailsToDeliverFile], list[FailsToDeliver]]:
    """Les fichiers du jeu et les lignes du titre. Lève `SourceUnavailableError` si la base manque."""
    # Lu SUR LE MODULE à la requête : `AsyncSessionLocal` est figé à l'import.
    factory = db_module.AsyncSessionLocal
    if factory is None:
        raise SourceUnavailableError("postgres", "DATABASE_URL absente")
    try:
        async with factory() as session:
            files = list((await session.execute(
                select(FailsToDeliverFile).order_by(FailsToDeliverFile.period)
            )).scalars())
            rows = list((await session.execute(
                select(FailsToDeliver)
                .where(FailsToDeliver.symbol == symbol)
                .order_by(FailsToDeliver.settlement_date, FailsToDeliver.cusip)
            )).scalars())
    except Exception as e:  # noqa: BLE001
        logger.warning("fails-to-deliver %s : lecture impossible : %s", symbol, type(e).__name__)
        raise SourceUnavailableError("postgres", type(e).__name__) from e
    return files, rows


def build_payload(
    files: list[FailsToDeliverFile], rows: list[FailsToDeliver], *, today: date,
) -> dict[str, Any]:
    """Une entrée par date de règlement COUVERTE, du plus ancien au plus récent.

    `quantity` : la ligne publiée ; `0` quand la date est couverte et qu'il n'y
    a aucune ligne (le zéro cité) ; `null` quand deux CUSIP portent une ligne le
    même jour — 4 couples ainsi sur un an de tout le marché (R40-1a : TTE, AZN,
    PSQH, HCWC) — jamais sommés, `records` les sert côte à côte.
    """
    covered = sorted({d for f in files for d in json.loads(f.settlement_dates)})
    by_day: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_day.setdefault(r.settlement_date.isoformat(), []).append(
            {"cusip": r.cusip, "quantity": r.quantity, "price": r.price}
        )
    days = []
    for d in covered:
        records = by_day.get(d, [])
        quantity = 0 if not records else records[0]["quantity"] if len(records) == 1 else None
        days.append({"settlement_date": d, "quantity": quantity, "records": records})

    # Un symbole peut traverser un changement de CUSIP : XOM, `30231G102`
    # jusqu'au 2026-07-02 puis `30233Q108` (R40-1a). Chacun est nommé, avec
    # le libellé que le fichier lui donne.
    cusips: dict[str, dict[str, Any]] = {}
    for r in rows:
        c = cusips.setdefault(r.cusip, {
            "cusip": r.cusip, "description": r.description, "rows": 0,
            "first_settlement_date": r.settlement_date.isoformat(),
        })
        c["rows"] += 1
        c["last_settlement_date"] = r.settlement_date.isoformat()
        c["description"] = r.description or c["description"]

    threshold = FRESHNESS_MAX_AGE_DAYS[FAMILY]
    checked_on = min(f.checked_on for f in files)
    checked_age = (today - checked_on).days
    return {
        "periods": [f.period for f in files],
        "first_settlement_date": covered[0] if covered else None,
        "last_settlement_date": covered[-1] if covered else None,
        "days_covered": len(covered),
        "days_with_fails": sum(1 for d in days if d["records"]),
        "checked_on": checked_on.isoformat(),
        "checked_age_days": checked_age,
        "read_on": max(f.read_on for f in files).isoformat(),
        "stale": checked_age > threshold,
        "stale_after_days": threshold,
        "cusips": list(cusips.values()),
        "zero_meaning": ZERO_MEANING,
        "notes": NOTES,
        "source_page": PAGE,
        "days": days,
    }


@router.get("/{symbol}/fails-to-deliver")
async def get_fails_to_deliver(symbol: str) -> dict[str, Any]:
    """Un an de défauts de livraison publiés par la SEC, une entrée par date de règlement.

    Lu dans le jeu reconstruit chaque mercredi, jamais à la SEC. `quantity` :
    le solde publié (« not a daily amount of fails »), `0` cité quand la date
    est couverte sans ligne, `null` quand deux CUSIP le même jour (jamais
    sommés, `records`). Prix « . » du fichier → `price: null`. Symbole hors
    de la forme US sans séparateur → 404 `out_of_coverage` ; titre US non suivi → 200,
    `unavailable_reason: "not_in_dataset"` ; base injoignable → 200,
    `unavailable_reason: "store_unreachable"`.
    """
    symbol_u = symbol.upper()
    # Avant toute lecture : un fichier de la SEC ne porte que des titres
    # compensés au CNS. Mesuré à R40-0 : 0 ligne pour AIXA.DE et 6525.T, dont
    # l'absence n'est PAS un zéro. Une classe à tiret (`BRK-B`) est refusée
    # aussi : son orthographe dans les fichiers n'a pas été mesurée (FINRA
    # l'écrit `BRKB`), et le job filtre sur la chaîne exacte — la servir
    # rendrait un an de zéros faux.
    if not is_us_ticker(symbol_u):
        reason = (
            "la forme d'une classe à tiret dans les fichiers de la SEC n'a pas été mesurée"
            if is_sec_class_ticker(symbol_u)
            else "les fichiers de la SEC ne portent que les titres compensés aux États-Unis (CNS)"
        )
        raise OutOfCoverageError(symbol_u, f"{WHAT} — {symbol_u} : {reason}.")
    try:
        files, rows = await _read(symbol_u)
    except SourceUnavailableError:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "store_unreachable",
            "symbol": symbol_u,
            "family": FAMILY,
        }
    # Le jeu est remplacé ENTIER en une transaction : tous ses fichiers portent
    # les mêmes `symbols`. Un titre hors de cette liste n'a pas été cherché.
    if not files or symbol_u not in json.loads(files[0].symbols):
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "not_in_dataset",
            "detail": NOT_IN_DATASET_DETAIL,
            "symbol": symbol_u,
            "family": FAMILY,
        }
    return {
        "source": SOURCE,
        "data": build_payload(files, rows, today=today_utc()),
        "symbol": symbol_u,
        "family": FAMILY,
    }

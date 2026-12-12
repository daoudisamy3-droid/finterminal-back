"""L'agenda unifié — `GET /api/v1/agenda` (R71).

Décision : `docs/agenda.md`, mesures : `docs/phase0/agenda.md`.

**Cette route COMPOSE six calendriers servis, elle n'en recopie aucun** : elle
appelle leurs fonctions de route, comme `morning.py` et pour la même raison —
une recopie ferait diverger l'agenda des écrans sans qu'aucun test ne casse.

**Un calendrier muet n'emporte pas l'agenda** : il sort `served: false` avec sa
raison, les autres vivent.

**Les deux lectures de la base se suivent**, jamais en parallèle : une
`AsyncSession` ne sert qu'une requête à la fois (D154).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.services import agenda
from app.services import macro_extended as mx
from app.services import yahoo_splits

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["agenda"])

# Quatre-vingt-dix jours : la borne du calendrier FRED, et un défaut mesuré. À
# trente jours, aucun résultat ni dividende des titres de Daoudi n'entrait
# (premier dividende à 34 jours, premier résultat suivi à 52, 2026-12-12).
MAX_DAYS = mx.CALENDAR_MAX_DAYS

# Fenêtre FIXE de `/markets/ipo-calendar`, qui n'a pas de paramètre.
IPO_DAYS = 30


def today_local() -> date:
    """Le seul jour de référence de l'agenda, dans une fonction pour être figé."""
    return date.today()


async def _lire(panneau: str, appel: Awaitable[Any]) -> tuple[Any, str | None]:
    """`(réponse, None)` ou `(None, raison)`. Ne lève jamais."""
    try:
        return await appel, None
    except HTTPException as e:
        logger.warning("agenda : %s refusé (HTTP %s)", panneau, e.status_code)
        return None, f"panel_http_{e.status_code}"
    except Exception as e:  # noqa: BLE001 — un calendrier muet n'emporte pas l'agenda
        logger.warning("agenda : %s illisible : %s", panneau, e)
        return None, "panel_unavailable"


def _muette(family_id: str, rep: Any, raison: str | None) -> dict[str, Any] | None:
    """La famille non servie, ou `None` quand le panneau a répondu."""
    if rep is not None and rep.get("source") != "none":
        return None
    if rep is not None:
        raison = (
            rep.get("unavailable_reason")
            or (rep.get("data") or {}).get("unavailable_reason")
            or agenda.EMPTY_UNAVAILABLE
        )
    return agenda.family(family_id, served=False, unavailable_reason=raison)


async def _macro(request: Request, today: date, days: int) -> dict[str, Any]:
    from app.routes.macro import macro_calendar

    rep, raison = await _lire("macro", macro_calendar(request, days=days))
    muette = _muette("macro", rep, raison)
    if muette:
        return muette
    data = rep["data"]
    events = agenda.macro_events(data)
    borne = None
    if data.get("truncated"):
        # Lignes lues dans l'ordre des dates : au-delà de la dernière, rien ne
        # dit que la source était vide.
        jours = [d for e in events if (d := agenda.parse_day(e["date"]))]
        borne = max(jours, default=today)
    return agenda.family("macro", events, source=rep["source"], covered_until=borne)


async def _fomc(request: Request) -> dict[str, Any]:
    from app.routes.macro import fomc_meetings

    rep, raison = await _lire("fomc", fomc_meetings(request))
    muette = _muette("fomc", rep, raison)
    return muette or agenda.family(
        "fomc", agenda.fomc_events(rep["data"]), source=rep["source"]
    )


async def _introductions(request: Request, today: date) -> dict[str, Any]:
    from app.routes.markets import ipo_calendar

    rep, raison = await _lire("introductions", ipo_calendar(request))
    muette = _muette("introductions", rep, raison)
    return muette or agenda.family(
        "introductions", agenda.ipo_events(rep["data"]), source=rep["source"],
        covered_until=today + timedelta(days=IPO_DAYS),
    )


async def _divisions(request: Request) -> dict[str, Any]:
    from app.routes.markets import splits_calendar

    rep, raison = await _lire(
        "divisions", splits_calendar(request, days=yahoo_splits.MAX_DAYS)
    )
    muette = _muette("divisions", rep, raison)
    if muette:
        return muette
    data = rep["data"]
    return agenda.family(
        "divisions", agenda.split_events(data), source=rep["source"], scoped=True,
        covered_until=agenda.parse_day((data.get("window") or {}).get("to")),
        partial=() if data.get("complete", True) else ("source_rows_missing",),
    )


async def _titres(
    request: Request, db: AsyncSession, today: date
) -> tuple[list[dict[str, Any]], set[str] | None, set[str] | None]:
    """Dividendes et résultats, et les deux listes de titres qui les portent.

    `/watchlist/calendar` ne lit QUE les titres suivis. Mesuré le 2026-12-12 :
    aucune des cinq cotations détenues n'y est, donc l'agenda aurait annoncé le
    dividende d'EOG et tu sa publication. Les titres détenus passent par la
    même fonction, `earnings_rows`.
    """
    from app.routes.portfolio import get_dividends_calendar
    from app.routes.watchlist import earnings_rows, watchlist_calendar

    div, div_raison = await _lire("dividendes", get_dividends_calendar(request, db))
    sui, sui_raison = await _lire("résultats suivis", watchlist_calendar(request, db))

    lignes = (div or {}).get("items") or []
    held = None if div is None else {i["quote_symbol"] for i in lignes}
    rows = list((sui or {}).get("items") or [])
    watched = None if sui is None else {i["symbol"] for i in rows}

    partiel = []
    if held is None:
        partiel.append("held_titles_unavailable")
    if watched is None:
        partiel.append("watched_titles_unavailable")
    elif (sui.get("total") or 0) > len(rows):
        partiel.append("watched_titles_truncated")
    restants = sorted((held or set()) - (watched or set()))
    if restants:
        plus, raison = await _lire(
            "résultats détenus", earnings_rows(request, restants, today)
        )
        rows += plus or []
        if raison:
            partiel.append("held_titles_earnings_unavailable")

    if div is None:
        dividendes = agenda.family("dividendes", served=False, unavailable_reason=div_raison)
    else:
        dividendes = _famille_titres(
            "dividendes", agenda.dividend_events(lignes), "yfinance",
            {i["quote_symbol"] for i in lignes},
            {i["quote_symbol"] for i in lignes if i.get("unavailable_reason") == "source_unavailable"},
        )
    if not rows and (sui is None or "held_titles_earnings_unavailable" in partiel):
        resultats = agenda.family(
            "resultats", served=False, unavailable_reason=sui_raison or "panel_unavailable"
        )
    else:
        resultats = _famille_titres(
            "resultats", agenda.earnings_events(rows), "two_routes",
            {i["symbol"] for i in rows},
            {i["symbol"] for i in rows if i.get("unavailable_reason") == "source_unavailable"},
            partiel,
        )
    return [dividendes, resultats], held, watched


def _famille_titres(
    family_id: str, events: list[dict[str, Any]], source: str,
    symbols: set[str], muets: set[str], partial: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    """Tous les titres muets : la famille l'est. Quelques-uns : ils sont nommés."""
    if symbols and muets == symbols:
        return agenda.family(
            family_id, served=False, unavailable_reason=agenda.EMPTY_UNAVAILABLE,
            partial=partial, silent_symbols=sorted(muets),
        )
    return agenda.family(
        family_id, events, source=source, partial=partial, silent_symbols=sorted(muets)
    )


@router.get("/agenda")
async def agenda_route(
    request: Request,
    days: int = Query(
        MAX_DAYS, ge=1, le=MAX_DAYS,
        description="Horizon en jours à partir d'aujourd'hui (1 à 90).",
    ),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Toutes les dates à venir en une liste : macro, Fed, résultats, dividendes,
    introductions et divisions d'actions. Aucun avis, aucune heure.

    Chaque entrée porte sa `family`, son `days_until` et, pour les résultats,
    son `status` (`confirmed` / `estimated` / `single_source`). Chaque famille
    dit ce qu'elle a lu, ce qu'elle a écarté et jusqu'où elle couvre. Les
    divisions ne gardent que les titres détenus ou suivis (0 sur 180 lignes le
    2026-12-12), le reste est compté. Toujours 200.
    """
    today = today_local()
    macro, fomc, introductions, divisions, (titres, held, watched) = await asyncio.gather(
        _macro(request, today, days),
        _fomc(request),
        _introductions(request, today),
        _divisions(request),
        _titres(request, db, today),
    )
    if divisions["served"]:
        if held is None and watched is None:
            divisions = agenda.family(
                "divisions", served=False, unavailable_reason="titles_unavailable"
            )
        elif held is None:
            divisions["partial"].append("held_titles_unavailable")
        elif watched is None:
            divisions["partial"].append("watched_titles_unavailable")
    return agenda.build(
        [macro, fomc, introductions, divisions, *titres],
        as_of=today, days=days, held=held, watched=watched,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )

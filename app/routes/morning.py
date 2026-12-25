"""La note du matin, faits seuls — `GET /api/v1/morning-note`.

Décision : `docs/note-du-matin.md`, mesures : `docs/phase0/note-du-matin.md`.
Lot issu de l'artefact Parallèle (onglet Veille,
`docs/parallele/veille/anthropic-financial-services.md` §6).

**Cette route COMPOSE des panneaux servis, elle n'en recopie aucun.** Elle
appelle les fonctions de route de `discovery`, `markets`, `macro`, `watchlist`
et `ticker` — le même arbitrage que `earnings_routes.py`, partagé entre la
fiche titre et le panneau calendrier « pour que le panneau voie exactement ce
que la fiche sert ». Une recopie ferait diverger la note des écrans sans
qu'aucun test ne casse.

Et ce n'est **pas** `mcp_server.relay_get` : ce relais journalise chaque appel
dans `mcp_call_log` et applique le plafond de 200 Ko ; une composition interne
polluerait le journal des appels de l'agent.

**Un panneau muet ne peut pas emporter la note.** Chaque appel est isolé : le
bloc sort `served: false` avec sa raison, les autres vivent.

**`blocks` borne l'appelant, pas le budget** (critère D1 de la Phase 0). Le
coût à froid est dominé par les onze lectures Yahoo SÉQUENTIELLES du bloc
sectoriel (D22-0 : à froid, onze lectures simultanées rendent 1 à 9 secteurs
sur 11, Yahoo répondant 401). Le front charge ce qu'il affiche ; on ne
desserre aucun budget de débit pour accélérer une note.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.routing import is_us_ticker
from app.services import morning_note

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["morning"])

# Horizon de l'agenda macro servi dans la note : la semaine qui vient. Mesuré
# le 2026-12-12 (samedi) : `days=2` rend `releases: []` pour 36 lignes FRED
# lues sur 36 — un horizon trop court rend la note vide un week-end sur deux.
AGENDA_DAYS = 7

# Fenêtre des notes de courtier. Mesuré : 0 ligne sur MPWR depuis le
# 2026-11-12 pour 253 lignes disponibles depuis 2012 — la fenêtre doit donc
# servir son compte, pas seulement sa liste.
ACTIONS_MONTHS = 1
ACTIONS_LIMIT = 20

# Plafond de titres interrogés pour les notes de courtier : un appel par
# titre, et la watchlist est bornée à 100 lignes côté `watchlist`.
ACTIONS_MAX_SYMBOLS = 20

LIBELLES: dict[str, str] = {
    "marches_secteurs": "Les onze secteurs à la dernière séance complète",
    "matieres_premieres": "Matières premières",
    "devises": "Devises",
    "notes_analystes": "Notes de courtier sur les titres suivis",
    "resultats_a_venir": "Prochaines publications de résultats des titres suivis",
    "agenda_macro": "Publications macro américaines à venir",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _isole(bloc_id: str, coro: Any) -> dict[str, Any]:
    """Un bloc en panne devient une ligne `served: false`, jamais une exception.

    L'étiquette est volontairement machine et stable : le front et l'agent
    doivent pouvoir distinguer une panne d'un vide, et le détail d'exception
    n'est pas un contrat.
    """
    try:
        return await coro
    except HTTPException as e:  # un panneau qui refuse reste un refus nommé
        logger.warning("note du matin : bloc %s refusé (HTTP %s)", bloc_id, e.status_code)
        return {
            "id": bloc_id,
            "libelle": LIBELLES.get(bloc_id),
            "served": False,
            "unavailable_reason": f"panel_http_{e.status_code}",
        }
    except Exception as e:  # noqa: BLE001 — la note ne tombe jamais pour un bloc
        logger.warning("note du matin : bloc %s illisible : %s", bloc_id, e)
        return {
            "id": bloc_id,
            "libelle": LIBELLES.get(bloc_id),
            "served": False,
            "unavailable_reason": "panel_unavailable",
        }


# --- Les six blocs ----------------------------------------------------------


async def _bloc_secteurs(request: Request) -> dict[str, Any]:
    from app.routes.discovery import sector_performance_route

    rep = await sector_performance_route(request)
    data = rep.get("data") or {}
    lignes = [s for s in (data.get("sectors") or []) if s.get("served")]
    return {
        "id": "marches_secteurs",
        "libelle": LIBELLES["marches_secteurs"],
        "served": bool(lignes),
        "unavailable_reason": None if lignes else "no_etf_series_served",
        "session": data.get("as_of"),
        "rows_in_window": len(lignes),
        "rows_available": data.get("of"),
        "source": rep.get("source"),
        "window": {
            "basis": data.get("basis"),
            "unit": data.get("unit"),
            "horizons": data.get("horizons_definition"),
        },
        "items": lignes,
    }


def _bloc_instantane(bloc_id: str, rep: dict[str, Any]) -> dict[str, Any]:
    """Matières premières et devises : même forme servie, même mise en bloc.

    Les deux panneaux rangent leurs lignes par NOM (`data["EUR/USD"]`) : les
    avoir cherchées dans un `items` rendait les deux blocs muets à chaque appel
    (D154). Chaque ligne garde son nom sous `key`, dans l'ordre servi.

    La SÉANCE n'est pas celle des actions et ce n'est pas un défaut : le change
    ferme du vendredi 17:00 au dimanche 17:00 à New York. On lit donc la date
    des lignes, sans jamais la remplacer par celle de l'ancre, et deux dates
    différentes ne font pas une séance (`null`, chaque ligne porte la sienne).
    """
    data = rep.get("data") or {}
    lignes = [{"key": nom, **(ligne or {})} for nom, ligne in data.items()]
    cotees = [ligne for ligne in lignes if ligne.get("price") is not None]
    dates = {ligne.get("price_date") for ligne in cotees}
    return {
        "id": bloc_id,
        "libelle": LIBELLES[bloc_id],
        "served": bool(cotees),
        "unavailable_reason": None if cotees else "no_row_served",
        "session": dates.pop() if len(dates) == 1 else None,
        "rows_in_window": len(cotees),
        "rows_available": len(lignes),
        "source": rep.get("source"),
        "items": lignes,
    }


async def _bloc_matieres(request: Request) -> dict[str, Any]:
    from app.routes.markets import commodities

    return _bloc_instantane("matieres_premieres", await commodities(request))


async def _bloc_devises(request: Request) -> dict[str, Any]:
    from app.routes.markets import forex

    return _bloc_instantane("devises", await forex(request))


def _calendrier_partage(
    request: Request, db: AsyncSession
) -> Callable[[], Awaitable[dict[str, Any]]]:
    """Le calendrier de la watchlist, lu UNE fois pour les deux blocs qui l'usent.

    Une `AsyncSession` ne sert qu'une requête à la fois : deux lectures lancées
    par `gather` font lever la seconde (« concurrent operations are not
    permitted »), et « résultats à venir » sortait illisible à chaque appel.
    """
    from app.routes.watchlist import watchlist_calendar

    tache: asyncio.Future[dict[str, Any]] | None = None

    def lire() -> Awaitable[dict[str, Any]]:
        nonlocal tache
        if tache is None:
            tache = asyncio.ensure_future(watchlist_calendar(request, db))
        return tache

    return lire


async def _bloc_resultats(
    calendrier: Callable[[], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    rep = await calendrier()
    items = list(rep.get("items") or [])
    return {
        "id": "resultats_a_venir",
        "libelle": LIBELLES["resultats_a_venir"],
        "served": True,  # 200 avec `items: []` est l'état d'une watchlist vide
        "unavailable_reason": None,
        "session": None,  # `as_of` est le jour de la lecture, pas une séance
        "rows_in_window": len(items),
        "rows_available": rep.get("total"),
        "window": {"statuses": rep.get("statuses"), "routes": rep.get("routes")},
        "items": items,
    }


async def _bloc_agenda(request: Request) -> dict[str, Any]:
    from app.routes.macro import macro_calendar

    rep = await macro_calendar(request, days=AGENDA_DAYS)
    data = rep.get("data") or {}
    releases = list(data.get("releases") or [])
    muet = rep.get("source") == "none"
    # `fred_key_missing` est une panne de CONFIGURATION, pas un agenda vide : la
    # distinguer d'un `source_unavailable` transitoire dit à l'appelant si
    # rappeler peut servir. Clé absente -> aucun appel sortant n'a eu lieu.
    raison = (data.get("unavailable_reason") or "source_unavailable") if muet else None
    return {
        "id": "agenda_macro",
        "libelle": LIBELLES["agenda_macro"],
        "served": not muet,
        "unavailable_reason": raison,
        "session": None,  # un agenda porte des dates À VENIR, pas une séance
        "rows_in_window": len(releases),
        "rows_available": len(data.get("tracked") or []),
        "window": data.get("window"),
        "source": rep.get("source"),
        "items": releases,
    }


async def _bloc_notes(
    request: Request, calendrier: Callable[[], Awaitable[dict[str, Any]]]
) -> dict[str, Any]:
    """Les notes de courtier, et le piège de la couverture.

    `/analyst-actions` ne couvre QUE les cotations américaines, ADR compris :
    RIO.L et AIXA.DE ne sont pas servis, et la watchlist porte `6525.T`. Un
    appel sur une cotation non américaine rendrait 200 avec une liste vide,
    donc `nothing_in_window` — ce qui serait FAUX : il ne s'est pas « rien
    passé », la source ne couvre pas la ligne. Les titres hors US sont donc
    écartés AVANT appel et nommés dans `skipped_symbols`, comme Finnhub l'est
    dans `calendar_route_sources`.
    """
    from app.routes.ticker import get_analyst_actions, get_services

    suivis = [
        str(i.get("symbol"))
        for i in (await calendrier()).get("items") or []
        if i.get("symbol")
    ]
    couverts = [s for s in suivis if is_us_ticker(s)][:ACTIONS_MAX_SYMBOLS]
    ecartes = {s: "listing_not_covered" for s in suivis if not is_us_ticker(s)}

    services = get_services(request)

    async def une(symbol: str) -> dict[str, Any]:
        try:
            rep = await get_analyst_actions(
                symbol, months=ACTIONS_MONTHS, limit=ACTIONS_LIMIT, services=services
            )
        except Exception as e:  # noqa: BLE001 — un titre muet n'emporte pas le bloc
            logger.warning("note du matin : notes de %s illisibles : %s", symbol, e)
            return {"symbol": symbol, "served": False, "unavailable_reason": "unavailable"}
        data = rep.get("data") or {}
        fenetre = data.get("window") or {}
        return {
            "symbol": symbol,
            "served": True,
            "source": rep.get("source"),
            "rows_in_window": fenetre.get("rows_in_window"),
            "rows_available": fenetre.get("rows_available"),
            "oldest_available": fenetre.get("oldest_available"),
            "items": list(data.get("items") or []),
        }

    lignes = list(await asyncio.gather(*(une(s) for s in couverts))) if couverts else []
    # Le compte du bloc est celui des NOTES, pas des titres : un bloc à six
    # titres et zéro note est vide, et c'est un fait, pas une panne.
    notes = sum(len(l.get("items") or []) for l in lignes)
    return {
        "id": "notes_analystes",
        "libelle": LIBELLES["notes_analystes"],
        "served": bool(lignes),
        "unavailable_reason": None if lignes else "no_covered_symbol",
        "session": None,  # une note de courtier est un événement daté, pas une séance
        "rows_in_window": notes,
        "rows_available": sum(l.get("rows_available") or 0 for l in lignes) or None,
        "window": {
            "months": ACTIONS_MONTHS,
            "limit_per_symbol": ACTIONS_LIMIT,
            "symbols_queried": couverts,
            "skipped_symbols": ecartes,
        },
        "items": lignes,
    }


# --- La route ---------------------------------------------------------------


def _demandes(blocks: str | None) -> list[str]:
    """Les blocs demandés, validés AVANT tout appel sortant — 422, jamais 500."""
    if blocks is None:
        return list(morning_note.BLOCK_ORDER)
    # D251 (F21) : DEDUPLIQUE, en gardant l'ordre demande. Sans cela
    # `blocks=agenda,agenda,...` repete mille fois faisait calculer mille fois
    # le meme bloc, chacun avec ses appels sortants. Le parametre est valide
    # mais le TRAVAIL etait multiplie par la repetition.
    demandes = list(dict.fromkeys(b.strip() for b in blocks.split(",") if b.strip()))
    inconnus = [b for b in demandes if b not in morning_note.BLOCK_ORDER]
    if inconnus or not demandes:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_blocks",
                "unknown": inconnus,
                "allowed": list(morning_note.BLOCK_ORDER),
            },
        )
    return demandes


@router.get("/morning-note")
async def morning_note_route(
    request: Request,
    blocks: str | None = Query(
        None,
        description=(
            "Blocs à charger, séparés par des virgules. Tous par défaut. "
            "Valeurs : " + ", ".join(morning_note.BLOCK_ORDER)
        ),
    ),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Le relevé de la dernière séance complète, et ce qui vient. Aucun avis.

    **Ce n'est pas un fil d'actualités**, et c'est une mesure qui l'a tranché :
    le 2026-12-12, la prochaine publication de résultats de la watchlist était
    à **46 jours**, les notes de courtier sur MPWR à **0 dans le mois** pour
    253 disponibles depuis 2012, et l'agenda macro à **0 publication sur deux
    jours**. Servie comme un fil, la note serait vide la plupart des matins, et
    un écran vide se lit comme un écran cassé.

    Un bloc vide porte donc sa CAUSE : `nothing_in_window` (la source a
    répondu, il ne s'est rien passé) ou `source_unavailable` (la source est
    muette). Ce sont deux faits différents, jamais la même liste vide.

    Chaque bloc porte **sa** séance, et `aligned_on_anchor` dit si elle
    coïncide avec l'ancre actions : une note n'est pas une séance unique,
    contrairement à une courbe.

    Toujours 200, sauf un `blocks` inconnu qui sort en 422 avant tout appel.
    """
    demandes = _demandes(blocks)
    calendrier = _calendrier_partage(request, db)

    fabriques: dict[str, Any] = {
        "marches_secteurs": lambda: _bloc_secteurs(request),
        "matieres_premieres": lambda: _bloc_matieres(request),
        "devises": lambda: _bloc_devises(request),
        "notes_analystes": lambda: _bloc_notes(request, calendrier),
        "resultats_a_venir": lambda: _bloc_resultats(calendrier),
        "agenda_macro": lambda: _bloc_agenda(request),
    }
    blocs = await asyncio.gather(
        *(_isole(bid, fabriques[bid]()) for bid in demandes)
    )
    note = morning_note.build(blocs, generated_at=_now())
    note["blocks_requested"] = demandes
    return note

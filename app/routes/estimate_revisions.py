"""`GET /api/v1/ticker/{symbol}/estimate-revisions` — LECTURE seule du snapshot.

Sert l'historique que `scripts/snapshot_estimates.py` écrit chaque jour dans
`analyst_estimates_snapshot` et `analyst_estimates_capture`. Aucun appel
réseau : la donnée est dans NOTRE Postgres, et c'est tout son intérêt — un
consensus du 6 septembre ne se redemande à personne.

**Pas de cache Redis**, même arbitrage que `/halal` et le screener : la lecture
porte sur notre propre base, par clé primaire préfixée. Un cache ajouterait
une fenêtre où la capture du jour, écrite à 22:00 UTC, resterait invisible.

Logique de mise en forme : `app/services/estimate_revisions.py`.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.config_routing import ROUTING_POLICY
from app.db import database as db_module
from app.db.models import AnalystEstimatesCapture, AnalystEstimatesSnapshot
from app.exceptions import SourceUnavailableError
from app.routing import try_sources_chain
from app.services.estimate_revisions import (
    DEFAULT_DAYS,
    FAMILY,
    MAX_DAYS,
    SOURCE_SNAPSHOT,
    build_payload,
    candidate_symbols,
    store_unreachable_payload,
)

logger = logging.getLogger(__name__)


def today_local() -> date:
    """Jour de référence de la fenêtre de `/estimate-revisions`. UNE fonction.

    Troisième module du dépôt à porter son horloge dans une fonction, après
    `analysts.now_utc` (back #168) et `macro.today_local` (back #169), et pour la
    même raison : `since` se compte depuis ce jour, et un test qui bâtit ses
    lignes à la COLLECTE les jugeait contre un `date.today()` relu à la REQUÊTE.

    Ce troisième exemplaire était INERTE, et la marge a été mesurée avant d'être
    corrigée : il fallait reculer les lignes de **26 jours** pour le faire
    rougir, parce qu'elles sont aux décalages 0, 1, 2 et 40 jours quand les
    bornes servies sont à 29 et 59 — le COMPTE ne pouvait pas témoigner de la
    borne, exactement le trou de panel qui avait rendu la mutation de #168
    verte. Un défaut qu'aucun panel ne voit n'est pas corrigé : il attend un
    panel. Une ligne ajoutée près de la borne l'aurait armé sans prévenir.

    Reste LOCALE, comme l'était `date.today()` : zéro changement de ce qui est
    servi. Que l'âge d'une donnée doive se compter en UTC est une autre
    question, mesurée pour `freshness` dans `app/routes/health.py`, et elle
    n'est pas tranchée ici.
    """
    return date.today()

router = APIRouter(prefix="/api/v1/ticker", tags=["analysts"])


async def _read(
    symbols: list[str],
    since: date,
    source_filter: str | None,
    session_factory: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(lignes, captures) de la fenêtre. Lève `SourceUnavailableError` si la base manque.

    Jamais `([], [])` sur une panne : « la table ne contient rien » et « je
    n'ai pas pu ouvrir la table » sont deux faits différents — même règle que
    `routes/halal._read_row`.
    """
    if session_factory is None:
        raise SourceUnavailableError("postgres", "DATABASE_URL absente")
    snap = AnalystEstimatesSnapshot
    cap = AnalystEstimatesCapture
    rows_stmt = select(snap).where(
        snap.symbol.in_(symbols), snap.snapshot_date >= since
    )
    caps_stmt = select(cap).where(cap.symbol.in_(symbols), cap.snapshot_date >= since)
    if source_filter is not None:
        rows_stmt = rows_stmt.where(snap.source == source_filter)
        caps_stmt = caps_stmt.where(cap.source == source_filter)
    try:
        async with session_factory() as session:
            rows = (await session.execute(rows_stmt)).scalars().all()
            caps = (await session.execute(caps_stmt)).scalars().all()
    except Exception as e:  # noqa: BLE001
        logger.warning("estimate-revisions %s : lecture impossible : %s", symbols, e)
        raise SourceUnavailableError("postgres", str(e)) from e
    return [r.to_dict() for r in rows], [c.to_dict() for c in caps]


@router.get("/{symbol}/estimate-revisions")
async def get_estimate_revisions(
    symbol: str,
    days: int = Query(
        DEFAULT_DAYS, ge=1, le=MAX_DAYS,
        description="Profondeur de la fenêtre, en jours de capture",
    ),
    source: str | None = Query(
        None, pattern="^(yfinance|fmp)$",
        description="Ne servir qu'une source (yfinance ou fmp)",
    ),
) -> dict[str, Any]:
    """Historique des révisions du consensus, tel que NOUS l'avons capturé chaque jour.

    Une série par `(source, type de période, fin de période)` : EPS et chiffre
    d'affaires moyens et fourchettes, comptes d'analystes par métrique, et —
    chez yfinance — les compteurs de révisions à 7/30 jours et l'EPS à
    7/30/60/90 jours que la source publie. Forme colonnaire : `values[champ][i]`
    correspond à `snapshot_dates[i]`.

    **Jamais deux sources dans une même série**, et aucune source ne comble
    l'autre. `captures` liste chaque tentative de la fenêtre, refus compris.

    **200 dans tous les cas.** Rien capturé -> `series: []` et
    `unavailable_reason` (`no_capture_in_window` ou
    `nothing_written_in_window`). Base injoignable -> `source: "none"` et
    `unavailable_reason: "store_unreachable"`.

    Pas de gate US : le snapshot yfinance couvre justement les lignes non US
    du portefeuille. Le périmètre est celui du job (positions ouvertes et
    titres suivis pour yfinance, univers servi pour FMP), pas celui de la
    route : un titre hors périmètre répond vide, avec sa raison.
    """
    symbol_u = symbol.upper()
    since = today_local() - timedelta(days=days - 1)
    symbols = candidate_symbols(symbol_u)

    async def _fetch() -> dict[str, Any]:
        # `AsyncSessionLocal` lu SUR LE MODULE à la requête — même raison que
        # `/halal` et `/holders` : il est figé à l'import de `app.db.database`.
        rows, captures = await _read(
            symbols, since, source, db_module.AsyncSessionLocal
        )
        return build_payload(
            rows, captures, symbol=symbol_u, days=days, since=since,
            source_filter=source,
        )

    builders = {SOURCE_SNAPSHOT: _fetch}
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY[FAMILY]
        if name in builders
    ]
    name, data = await try_sources_chain(sources, symbol_u)
    if data is None:
        return {
            "source": "none",
            "data": store_unreachable_payload(
                symbol=symbol_u, days=days, since=since, source_filter=source
            ),
            "symbol": symbol_u,
            "family": FAMILY,
        }
    return {"source": name, "data": data, "symbol": symbol_u, "family": FAMILY}

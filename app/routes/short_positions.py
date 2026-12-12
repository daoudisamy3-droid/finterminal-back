"""`GET /api/v1/short-positions/aggregated` — positions vendeuses hors US.

Lecture seule, par ISIN. `app/services/short_positions_intl.py` dit ce que les
deux registres affirment, ce qu'ils n'affirment pas, et pourquoi trois autres
registres mesurés en sont délibérément absents. Décision :
`docs/short-positions-intl.md`.

**Pas de gate US**, et c'est le seul endpoint du dépôt dont c'est la raison
d'être : la famille ne couvre QUE des titres hors États-Unis. Y appeler
`_require_us_coverage` reviendrait à fermer la porte sur laquelle on a écrit
« entrée ».

**Pas de symbole dans le chemin.** La clé des deux registres est l'ISIN, et le
dépôt a déjà mesuré que l'univers ne résout pas un ISIN de façon fiable
(`docs/phase0/isin-ticker.md` §4 : RIO, ADR, n'y figure pas sous le sien).
Servir cette famille sous `/ticker/{symbol}/…` obligerait à deviner l'ISIN, et
une position vendeuse attribuée au mauvais émetteur est exactement le genre
d'erreur qu'on ne voit pas.

Registres muets → **200** avec `source: "none"` et `unavailable_reason`, jamais
500. Un seul registre muet n'emporte pas l'autre : il sort en `unavailable`
nommé dans `registers`, et les lignes du vivant sont servies.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Query, Request

from app.services import short_positions_intl as sp

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/short-positions", tags=["short-positions"])

#: Plafond de la liste. Les deux registres pèsent ensemble 479 lignes au
#: 2026-12-12 ; une ligne normalisée fait ~150 octets, donc le tout tient
#: largement sous le plafond MCP de 200 Ko. La borne existe pour que le jour où
#: un registre triple de taille, le refus soit un `truncated` lisible et non un
#: refus de plafond.
MAX_LIMIT = 500

_UNAVAILABLE = "registers_unreachable"

NATURE = (
    "Position nette vendeuse AGRÉGÉE par émetteur, en pourcentage du capital, "
    "telle que l'autorité nationale la publie. Agrégée veut dire : tous les "
    "détenteurs confondus, sans nommer personne."
)


@router.get("/aggregated")
async def aggregated_short_positions(
    request: Request,
    isin: list[str] | None = Query(
        None, description="Un ou plusieurs ISIN (répétable)."
    ),
    register: str | None = Query(None, pattern="^(uk|dk)$"),
    min_position_pct: float | None = Query(None, ge=0.0, le=100.0),
    q: str | None = Query(None, min_length=2, max_length=80),
    limit: int = Query(100, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    """Les positions vendeuses déclarées hors US, par ISIN, avec LEUR DATE.

    Deux registres : la FCA britannique et le Finanstilsynet danois. Chaque
    ligne porte sa `position_date` — **une position « courante » n'est pas une
    position du jour**, elle le reste tant qu'elle n'a pas changé, et le résumé
    sert `rows_at_latest_position_date` pour que ça se voie. Le registre danois
    porte en plus `reported_at`, horodaté à la seconde ; le britannique rend ce
    champ `null` plutôt qu'une heure inventée.

    Un ISIN absent n'est **pas** une position nulle : chaque registre ne couvre
    que son marché, et `null ≠ 0` vaut aussi pour l'absence de ligne.
    """
    client = getattr(request.app.state, "short_positions_intl", None)
    payload = await client.get_registers() if client is not None else None
    if payload is None:
        if client is None:
            logger.warning("short_positions_intl : service non initialisé")
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": _UNAVAILABLE,
            "family": sp.FAMILY,
        }

    rows = payload["rows"]
    registers = payload["registers"]
    kept = sp.filter_rows(
        rows,
        isin=isin,
        register=register,
        min_position_pct=min_position_pct,
        q=q,
    )
    window = kept[offset : offset + limit]
    responded = sorted(
        spec["authority"]
        for spec in registers.values()
        if spec.get("status") == "ok"
    )
    return {
        "source": ", ".join(responded) if responded else "none",
        "data": {
            "nature": NATURE,
            "aggregate_is_not_a_sum": sp.AGGREGATE_IS_NOT_A_SUM,
            "current_is_not_recent": sp.CURRENT_IS_NOT_RECENT,
            "not_a_volume": sp.NOT_A_VOLUME,
            "individual_disclosure_threshold_pct": (
                sp.INDIVIDUAL_DISCLOSURE_THRESHOLD_PCT
            ),
            "registers": registers,
            "filtered": {
                "positions": len(kept),
                "offset": offset,
                "limit": limit,
                "served": len(window),
                "truncated": offset + limit < len(kept),
            },
            "positions": window,
        },
        "family": sp.FAMILY,
    }

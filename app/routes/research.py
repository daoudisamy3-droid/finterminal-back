"""`GET /api/v1/research/signals` — catalogue des signaux de la littérature (P18).

Lecture seule. `app/services/research_signals.py` dit ce que le jeu affirme et
ce qu'il n'affirme pas ; mesures : `docs/phase0/parallele-signaux-litterature.md`.

**Pas de gate US.** Le catalogue est de la littérature, pas de la donnée de
titre : il n'a aucun symbole, donc aucune couverture à vérifier.

Hôte muet → **200** avec `source: "none"` et `unavailable_reason`, jamais 500 :
un catalogue indisponible n'empêche pas le reste de la page de vivre.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.services import research_signals as rs

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/research", tags=["research"])

#: Plafond de la liste, et il est MESURÉ, pas estimé. Les 331 entrées compactes
#: pèsent **189 690 octets, soit 92,6 % du plafond MCP de 200 Ko** — la première
#: version de ce commentaire annonçait « ~95 Ko », sur une estimation à la main
#: qui était fausse d'un facteur deux. À 250 entrées : ~145 Ko, 71 %, donc une
#: marge réelle, et `offset` permet de parcourir le reste. Le jeu grossit à
#: chaque publication annuelle : une borne à 331 se serait périmée toute seule.
MAX_LIMIT = 250

_UNAVAILABLE = "catalogue_unreachable"


def _envelope(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """L'enveloppe commune : la licence et l'attribution partent à CHAQUE réponse.

    CC BY-4.0 exige l'attribution. La reléguer dans un fichier de documentation
    que personne ne sert reviendrait à ne pas l'honorer.
    """
    if payload is None:
        return None
    return {
        "license": rs.LICENSE,
        "attribution": rs.ATTRIBUTION,
        "source_page": rs.SOURCE_PAGE,
        "dataset_last_modified": payload.get("dataset_last_modified"),
        "meaning": rs.MEANING,
        "multiple_testing_note": rs.MULTIPLE_TESTING_NOTE,
        "t_stat_reference_threshold": rs.T_STAT_REFERENCE_THRESHOLD,
    }


async def _catalogue(request: Request) -> dict[str, Any] | None:
    client = getattr(request.app.state, "research_signals", None)
    if client is None:
        logger.warning("research_signals : service non initialisé")
        return None
    return await client.get_catalogue()


@router.get("/signals")
async def list_signals(
    request: Request,
    kind: str | None = Query(None, description="Predictor ou Placebo"),
    economic_category: str | None = Query(None),
    data_category: str | None = Query(None),
    replication_in_op: str | None = Query(None),
    journal: str | None = Query(None),
    min_t_stat: float | None = Query(None, ge=0.0),
    q: str | None = Query(None, min_length=2, max_length=80),
    limit: int = Query(50, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    """Les signaux publiés de la littérature, filtrables, avec leur preuve d'origine.

    Chaque entrée porte son article (auteurs, année, revue), sa période
    d'échantillon, et le rendement long-short et le t-stat **que cet article
    annonce** — pas une performance d'aujourd'hui : les échantillons s'arrêtent
    au plus tard en 2014. Les **placebos sont dans le jeu** et se demandent par
    `kind=Placebo`. Malgré son nom, `replication_in_op` n'est pas la
    reproduction : c'est la preuve publiée dans l'article d'origine, et
    `4_not` veut dire « non significative ». La reproduction est
    `replication_quality`. `min_t_stat` porte sur la valeur absolue et
    **exclut** les entrées sans t-stat publié (`null` n'est pas `0`).
    `summary` compte le jeu entier, `filtered` le sous-ensemble servi.
    """
    payload = await _catalogue(request)
    if payload is None:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": _UNAVAILABLE,
            "family": rs.FAMILY,
        }
    entries = payload["entries"]
    kept = rs.filter_entries(
        entries,
        kind=kind,
        economic_category=economic_category,
        data_category=data_category,
        replication_in_op=replication_in_op,
        journal=journal,
        min_t_stat=min_t_stat,
        q=q,
    )
    window = kept[offset : offset + limit]
    data = _envelope(payload) or {}
    data.update(
        {
            "summary": rs.summarise(entries),
            "filtered": {
                "signals": len(kept),
                "offset": offset,
                "limit": limit,
                "served": len(window),
                "truncated": offset + limit < len(kept),
            },
            "signals": [rs.compact(e) for e in window],
        }
    )
    return {"source": rs.SOURCE, "data": data, "family": rs.FAMILY}


@router.get("/signals/{acronym}")
async def get_signal(request: Request, acronym: str) -> dict[str, Any]:
    """La fiche complète d'un signal : sa définition détaillée et sa preuve publiée.

    C'est ici que vivent les textes longs — définition opératoire, résumé de la
    preuve, filtre d'échantillon, notes — que la liste laisse de côté pour
    rester sous le plafond MCP. Acronyme inconnu → **404**, et la réponse ne
    propose aucun voisin : rapprocher deux acronymes serait une impression.
    """
    payload = await _catalogue(request)
    if payload is None:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": _UNAVAILABLE,
            "acronym": acronym,
            "family": rs.FAMILY,
        }
    wanted = acronym.strip().lower()
    match = next(
        (e for e in payload["entries"] if (e.get("acronym") or "").lower() == wanted), None
    )
    if match is None:
        raise HTTPException(
            status_code=404,
            detail=f"Aucun signal d'acronyme « {acronym} » dans le catalogue.",
        )
    data = _envelope(payload) or {}
    data["signal"] = match
    return {"source": rs.SOURCE, "data": data, "acronym": match["acronym"], "family": rs.FAMILY}

"""`GET /api/v1/portfolio/halal-etf-costs` — frais et rendements publiés des fonds halal US (R52-1).

Lecture seule. Ce que SPUS, HLAL, UMMA et les classes Amana ont coûté et
rendu à leur dernier rapport annuel N-CSR, à côté de l'indice large que la
règle impose. Jamais un classement : `app/services/halal_etf_costs.py` dit
pourquoi, et la Phase 0 (`docs/phase0/etf-halal-frais.md`) ce qui l'a tranché.

Rangé sous le portefeuille parce qu'il s'affiche dans Portefeuille ›
Benchmark (R52-2) ; il ne lit rien du portefeuille de l'utilisateur.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Request

from app.services import halal_etf_costs

router = APIRouter(prefix="/api/v1/portfolio", tags=["halal-etf-costs"])


@router.get("/halal-etf-costs")
async def get_halal_etf_costs(request: Request) -> dict[str, Any]:
    """Par classe : frais constatés, rendements publiés, indice large, date du rapport.

    `expense_ratio_pct` EN POUR CENT (0,65 = 0,65 % de l'actif sur
    l'exercice clos), `expenses_paid_per_10k_usd`, `returns` par horizon
    (`1y`, `5y`, `10y`, `other` = depuis le lancement, avec ses deux dates),
    `broad_indexes` (rattachés, sinon vide avec `index_not_attributable`),
    `period_end`, `age_days`, `stale` (au-delà de 495 jours).

    SEC injoignable -> 503, rien n'est servi : une panne ne se lit jamais
    « frais absents ».
    """
    snapshot = await halal_etf_costs.read_snapshot(request.app.state.edgar)
    return {"source": halal_etf_costs.SOURCE, "family": halal_etf_costs.FAMILY,
            "data": halal_etf_costs.build_payload(snapshot, date.today())}

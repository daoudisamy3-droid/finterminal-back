"""Simulateur d'objectif : valeur future, versement mensuel, durée.

    GET /api/v1/goal/simulate?solve=fv|pmt|nper&annual_rate_pct=…

Calcul pur, sans source ni cache : `app/services/goal_simulator.py`, décisions
et mesures dans `docs/phase0/simulateur-objectif.md`. Le taux est SAISI, jamais
proposé : sans `annual_rate_pct`, 422.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services.goal_simulator import MAX_MONTHS, MIN_MONTHS, simulate

router = APIRouter(prefix="/api/v1/goal", tags=["goal"])


@router.get("/simulate")
async def get_goal_simulation(
    solve: str = Query(..., description="fv (valeur future), pmt (versement mensuel) ou nper (durée)"),
    annual_rate_pct: float = Query(..., description="taux annuel EFFECTIF saisi, en %, dans ]-99 ; 100]"),
    present_value: float = Query(0.0, ge=0, description="montant de départ, en euros"),
    monthly_contribution: float | None = Query(None, ge=0, description="versement mensuel, en euros"),
    target_value: float | None = Query(None, gt=0, description="objectif, en euros"),
    months: int | None = Query(None, ge=MIN_MONTHS, le=MAX_MONTHS, description="durée en mois"),
    timing: str = Query("end", description="end (fin de mois) ou begin (début de mois)"),
) -> dict[str, Any]:
    """Résout une grandeur à partir des autres, au taux effectif saisi.

    La valeur à la convention d'Exceljet (`taux/12`) est servie à côté
    (`witness`) avec son écart : sur 30 ans à 10 %, elle promet 9,66 % de plus.
    Aucun impôt, aucun frais, aucune inflation, aucun taux par défaut.
    """
    try:
        data = simulate(
            solve,
            annual_rate_pct,
            present_value=present_value,
            monthly_contribution=monthly_contribution,
            target_value=target_value,
            months=months,
            timing=timing,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"source": "computed", "data": data}

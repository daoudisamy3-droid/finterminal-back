"""`GET /api/v1/ticker/{symbol}/shariah-ratios` — les ratios MSCI et S&P servis (lot 3-1b).

Lecture seule. Le calcul est `app/services/shariah_ratios.py` (lot 3-1a) ; cette
route ne fait que lire chez Yahoo ce que la sonde 3-0 lisait — bilan et compte
de résultat annuels, clôtures mensuelles cotées, divisions, nombres d'actions
datés, devises — et le lui passer. Décision : `docs/filtre-sectoriel-charia.md`.

Aucune entrée n'est remplacée : Yahoo qui ne répond pas est un 503, jamais un
ratio calculé sur ce qui restait.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Request

from app.services import shariah_ratios

router = APIRouter(prefix="/api/v1/ticker", tags=["shariah-ratios"])

FAMILY = "shariah_ratios"
# 36 mois de fenêtre plus le premier mois coté d'une société jeune : 5 ans couvrent les deux.
HISTORY_PERIOD = "5y"


def _today() -> date:
    return datetime.now(timezone.utc).date()


@router.get("/{symbol}/shariah-ratios")
async def get_shariah_ratios(symbol: str, request: Request) -> dict[str, Any]:
    """Les ratios financiers de MSCI (actif total) et de S&P (capitalisation 36 mois), côte à côte.

    Chaque ratio porte sa valeur en POUR CENT, sa position face au seuil
    publié (`reading`, libellés dans `readings`) et la page qui le cite ; un
    `null` porte sa raison. **Aucun statut d'ensemble** : il exige les revues
    précédentes et le filtre d'activité, que `not_served` nomme.

    Le dernier mois clos est calculé à la requête (UTC) : en décembre, la
    fenêtre S&P finit en novembre.
    """
    symbol_u = symbol.upper()
    yf = request.app.state.yfinance
    balance, income, history, splits, shares, info = await asyncio.gather(
        yf.get_balance_sheet(symbol_u, period="annual"),
        yf.get_financials(symbol_u, period="annual"),
        yf.get_history(symbol_u, period=HISTORY_PERIOD, interval="1mo", auto_adjust=False),
        yf.get_splits(symbol_u),
        yf.get_shares_full(symbol_u),
        yf.get_info(symbol_u),
    )
    data = shariah_ratios.from_sources(
        balance=balance or {},
        income=income or {},
        history=history or [],
        splits=splits or {},
        shares=shares or {},
        info=info or {},
        today=_today(),
    )
    return {"source": "yfinance", "data": data, "symbol": symbol_u, "family": FAMILY}

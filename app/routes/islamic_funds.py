"""`GET /api/v1/ticker/{symbol}/islamic-funds` — présence dans les fonds islamiques US (R14-1).

Lecture seule. Un signal « détenu par des fonds charia au rapport du … »,
jamais un verdict : `app/services/islamic_funds.py` dit pourquoi, et la Phase 0
(`docs/phase0/fonds-islamiques.md`) ce qui l'a tranché.

Pas de gate US : le rapprochement se fait par ISIN, et un fonds US détient des
titres étrangers (RIO dans Amana Developing World, 3,69 % au 2026-08-31).
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy import select

from app.db import database as db_module
from app.db.models import Transaction
from app.services import islamic_funds

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ticker", tags=["islamic-funds"])

REASON_PORTFOLIO_UNREADABLE = "portfolio_store_unreachable"


async def _fmp_isin(fmp: Any, symbol: str) -> str | None:
    """L'ISIN du profil FMP, ou `None` si FMP ne couvre pas le titre (AIXA.DE)."""
    try:
        data = await fmp.get_profile(symbol)
    except Exception as e:  # noqa: BLE001 — l'absence est servie (`isin_source`), et journalisée
        logger.info("islamic_funds %s : profil FMP indisponible (%s)", symbol, type(e).__name__)
        return None
    row = data[0] if isinstance(data, list) and data else data
    return row.get("isin") if isinstance(row, dict) else None


async def _portfolio_isins(symbol: str) -> set[str] | None:
    """Les ISIN saisis dans `transactions` pour ce symbole ; `None` si la base ne répond pas.

    Lecture seule de la table : aucune écriture, aucune session ouverte en
    écriture.
    """
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return None
    try:
        async with factory() as session:
            rows = (await session.execute(
                select(Transaction.isin).where(Transaction.ticker == symbol).distinct()
            )).scalars().all()
    except Exception as e:  # noqa: BLE001 — « je n'ai pas pu regarder » a sa raison
        logger.warning("islamic_funds %s : transactions illisibles (%s)", symbol, type(e).__name__)
        return None
    return {r for r in rows if r}


@router.get("/{symbol}/islamic-funds")
async def get_islamic_funds(symbol: str, request: Request) -> dict[str, Any]:
    """Le titre est-il détenu par SPUS, HLAL, UMMA et les fonds Amana, à leur dernier N-PORT ?

    Par fonds : `held` (`true` / `false` / `null`), et s'il est détenu
    `percent_of_net_assets` (en POUR CENT, tel que déposé : 0,20 = 0,20 %),
    `value_usd`, `balance` ; toujours `report_date` (date du rapport, pas la
    fin d'exercice), `filing_date`, `age_days` et le lien du dépôt.

    `held: false` se lit « non détenu au rapport du `report_date` », jamais
    « non conforme ». `held: null` porte sa raison : `no_equities` (fonds de
    sukuk), `isin_unknown` / `isin_conflict` (aucun ISIN sûr pour ce titre),
    `no_public_nport`, `series_mismatch`, `document_unreadable`.

    SEC injoignable -> 503, rien n'est servi : une panne ne se lit jamais
    « non détenu ».
    """
    symbol_u = symbol.upper()
    edgar = request.app.state.edgar
    fmp = request.app.state.fmp
    snapshot = await islamic_funds.read_snapshot(edgar)
    entered = await _portfolio_isins(symbol_u)
    isin, source, reason = islamic_funds.choose_isin(await _fmp_isin(fmp, symbol_u), entered or set())
    if isin is None and reason == islamic_funds.REASON_ISIN_UNKNOWN and entered is None:
        reason = REASON_PORTFOLIO_UNREADABLE
    data = islamic_funds.build_payload(symbol_u, isin, source, reason, snapshot, date.today())
    return {"source": islamic_funds.SOURCE, "data": data, "symbol": symbol_u,
            "family": islamic_funds.FAMILY}

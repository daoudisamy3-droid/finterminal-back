"""Endpoints REST du module Portfolio (préfixe /api/v1/portfolio).

Module 100% séparé : ne touche pas au router ticker existant.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import Cache
from app.config import CACHE_TTL
from app.config_portfolio import (
    commodity_display_name,
    get_commodities_for_ticker,
    get_index_for_ticker,
    index_display_name,
)
from app.db.database import get_db
from app.db.models import Transaction
from app.exceptions import ImportAbortedError, SourceUnavailableError
from app.services.fx import FXService
from app.services.portfolio_engine import compute_positions
from app.services.portfolio_import import import_from_excel
from app.services.portfolio_service import PortfolioService, load_split_map
from app.services.risk import RiskService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/portfolio", tags=["portfolio"])


class TransactionIn(BaseModel):
    """Création/édition manuelle d'une transaction."""

    date: date
    transaction_type: str  # BUY | SELL | DIVIDEND
    ticker: str
    company: str | None = None
    isin: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    currency: str = "EUR"
    fees: float = 0.0
    net_cash_flow: float | None = None
    fx_rate_to_eur: float | None = None
    dividend_amount: float | None = None
    notes: str | None = None


def get_fx(request: Request) -> FXService:
    return request.app.state.fx


def get_portfolio_service(request: Request) -> PortfolioService:
    return request.app.state.portfolio


async def _resolve_fx_rate(
    payload: TransactionIn, fx: FXService
) -> tuple[float | None, str]:
    """Détermine fx_rate_to_eur + source pour une transaction manuelle."""
    currency = payload.currency.upper()
    if currency == "EUR":
        return 1.0, "auto"
    if payload.fx_rate_to_eur is not None:
        return payload.fx_rate_to_eur, "manual"
    eurusd = await fx.get_eurusd_rate_at_date(payload.date)
    return FXService.usd_to_eur_rate(eurusd), "auto"


@router.post("/transactions")
async def create_transaction(
    payload: TransactionIn,
    db: AsyncSession = Depends(get_db),
    fx: FXService = Depends(get_fx),
) -> dict[str, Any]:
    """Crée une transaction. Le taux EUR/USD est résolu auto si non fourni."""
    ttype = payload.transaction_type.upper()
    if ttype not in ("BUY", "SELL", "DIVIDEND"):
        raise HTTPException(400, f"transaction_type invalide : {payload.transaction_type}")

    fx_rate, fx_source = await _resolve_fx_rate(payload, fx)
    dividend_amount = payload.dividend_amount
    if ttype == "DIVIDEND" and dividend_amount is None:
        dividend_amount = payload.net_cash_flow

    tx = Transaction(
        date=payload.date,
        transaction_type=ttype,
        ticker=payload.ticker.upper(),
        company=payload.company,
        isin=payload.isin,
        quantity=payload.quantity,
        unit_price=payload.unit_price,
        currency=payload.currency.upper(),
        fees=payload.fees,
        net_cash_flow=payload.net_cash_flow,
        fx_rate_to_eur=fx_rate,
        fx_rate_source=fx_source,
        dividend_amount=dividend_amount,
        notes=payload.notes,
    )
    db.add(tx)
    await db.commit()
    await db.refresh(tx)
    return tx.to_dict()


@router.get("/transactions")
async def list_transactions(
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Liste toutes les transactions (ordre chronologique)."""
    result = await db.execute(
        select(Transaction).order_by(Transaction.date, Transaction.id)
    )
    return [tx.to_dict() for tx in result.scalars().all()]


@router.get("/transactions/{tx_id}")
async def get_transaction(
    tx_id: int, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Récupère une transaction par id."""
    tx = await db.get(Transaction, tx_id)
    if tx is None:
        raise HTTPException(404, f"Transaction {tx_id} introuvable")
    return tx.to_dict()


@router.put("/transactions/{tx_id}")
async def update_transaction(
    tx_id: int,
    payload: TransactionIn,
    db: AsyncSession = Depends(get_db),
    fx: FXService = Depends(get_fx),
) -> dict[str, Any]:
    """Met à jour une transaction existante."""
    tx = await db.get(Transaction, tx_id)
    if tx is None:
        raise HTTPException(404, f"Transaction {tx_id} introuvable")

    ttype = payload.transaction_type.upper()
    if ttype not in ("BUY", "SELL", "DIVIDEND"):
        raise HTTPException(400, f"transaction_type invalide : {payload.transaction_type}")

    fx_rate, fx_source = await _resolve_fx_rate(payload, fx)
    dividend_amount = payload.dividend_amount
    if ttype == "DIVIDEND" and dividend_amount is None:
        dividend_amount = payload.net_cash_flow

    tx.date = payload.date
    tx.transaction_type = ttype
    tx.ticker = payload.ticker.upper()
    tx.company = payload.company
    tx.isin = payload.isin
    tx.quantity = payload.quantity
    tx.unit_price = payload.unit_price
    tx.currency = payload.currency.upper()
    tx.fees = payload.fees
    tx.net_cash_flow = payload.net_cash_flow
    tx.fx_rate_to_eur = fx_rate
    tx.fx_rate_source = fx_source
    tx.dividend_amount = dividend_amount
    tx.notes = payload.notes

    await db.commit()
    await db.refresh(tx)
    return tx.to_dict()


@router.delete("/transactions/{tx_id}")
async def delete_transaction(
    tx_id: int, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Supprime une transaction."""
    tx = await db.get(Transaction, tx_id)
    if tx is None:
        raise HTTPException(404, f"Transaction {tx_id} introuvable")
    await db.delete(tx)
    await db.commit()
    return {"deleted": tx_id}


@router.get("/summary")
async def get_summary(
    db: AsyncSession = Depends(get_db),
    service: PortfolioService = Depends(get_portfolio_service),
) -> dict[str, Any]:
    """Positions ouvertes/clôturées valorisées + agrégats EUR."""
    return await service.get_portfolio_summary(db)


# `response_model=None` est OBLIGATOIRE ici, et l'oubli ne se voit pas en
# relecture : FastAPI construit le modèle de réponse depuis l'annotation de
# retour AU MOMENT D'ENREGISTRER LA ROUTE, donc à l'import du module. Un
# `dict[str, Any] | JSONResponse` n'est pas un type Pydantic valide, et la
# tentative lève `FastAPIError` — l'application ne démarre plus du tout. Même
# famille de piège que le `from __future__ import annotations` interdit dans les
# modules MCP : une annotation qui casse le boot, pas la requête.
@router.post("/import", response_model=None)
async def import_excel(
    file: UploadFile = File(...),
    replace: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    fx: FXService = Depends(get_fx),
) -> dict[str, Any] | JSONResponse:
    """Importe les transactions depuis un fichier Excel (feuille Transactions).

    `replace=true` purge `transactions` avant d'importer — le seul chemin du
    dépôt qui puisse détruire la seule table non reconstructible. Deux
    garde-fous, décrits dans `portfolio_import.py` :

    - **400 `import_aborted`** quand la purge n'a rien remplacé. La purge est
      annulée par `rollback` et la table est intacte. Le corps porte le nombre
      de lignes présentes et le détail des lignes illisibles — c'est ce que
      l'ancien `200 {"imported": 0, "errors": []}` taisait.
    - **`replaced`** dans la réponse de succès : les lignes écrasées, sous la
      forme exacte que sert `GET /transactions`.

    400 et non 422 : le multipart est bien formé, c'est son contenu qui est
    inexploitable. 400 et non 500 : rien n'a échoué, on a refusé.
    """
    content = await file.read()
    try:
        return await import_from_excel(content, db, fx, replace=replace)
    except ImportAbortedError as e:
        # `JSONResponse` et non `HTTPException` : FastAPI imbriquerait le corps
        # sous `detail`, alors que le dépôt sert des corps PLATS sur ses
        # erreurs étiquetées (`out_of_coverage`, `data_unavailable`). Un
        # troisième format d'erreur obligerait le front à savoir lequel il tient
        # avant de savoir ce qu'il lit.
        #
        # `ErrorResponse` n'est pas réutilisé ici : son troisième champ est
        # `symbol`, qui n'a aucun sens pour un import, et le remplir de `null`
        # pour respecter une forme serait plus trompeur que de ne pas la
        # respecter.
        logger.error("Import refusé : %s", e)
        return JSONResponse(
            status_code=400,
            content={
                "error": "import_aborted",
                "detail": str(e),
                "existing": e.existing,
                "unreadable_rows": e.unreadable_rows,
                "errors": e.errors,
            },
        )


@router.get("/fx/eurusd")
async def get_fx_eurusd(fx: FXService = Depends(get_fx)) -> dict[str, Any]:
    """Taux EUR/USD courant (utile au front pour le formulaire de saisie)."""
    eurusd = await fx.get_eurusd_rate_current()
    return {
        "pair": "EURUSD",
        "rate": eurusd,
        "usd_to_eur": FXService.usd_to_eur_rate(eurusd),
    }


@router.get("/risk")
async def get_risk(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Mesure de risque du portefeuille : covariance empirique + GARCH(1,1).

    Deux blocs, deux niveaux de confiance (`app/services/risk.py`). Positions
    lues dynamiquement depuis les transactions, aucun ticker en dur. Mesure
    seulement : aucune allocation n'est proposée.

    404 `out_of_coverage` quand le portefeuille est vide — il n'y a alors pas
    de ressource à servir, et il n'y en aura pas tant qu'aucune transaction
    n'est saisie. 503 quand **aucune** ligne n'a d'historique de prix : c'est
    une panne de source, pas un portefeuille sans risque. Une ligne isolée qui
    tombe dégrade sa ligne, pas la réponse.
    """
    service: RiskService = request.app.state.risk

    result = await db.execute(select(Transaction).order_by(Transaction.date))
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    # Meme raison qu'au `/summary` : `close_native` vient d'un historique
    # retro-ajuste, `quantity` de la base. Sans le plan de splits,
    # `market_value_usd` et donc les POIDS de la covariance seraient faux sur
    # une ligne splittee.
    splits = await load_split_map(
        request.app.state.yfinance, (tx["ticker"] for tx in transactions)
    )
    positions = compute_positions(transactions, splits=splits)["open_positions"]

    try:
        return await service.compute(positions)
    except SourceUnavailableError as e:
        logger.warning("risk : sources indisponibles (%s)", e.reason)
        raise HTTPException(503, "Sources de prix indisponibles")


@router.get("/macro-context")
async def macro_context(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Croise positions ouvertes × indices de référence × commodities corrélées.

    Mapping configurable dans `app/config_portfolio.py`. Si une position n'a
    pas de mapping, `index_ref` vaut null et `commodities` est vide (pas de crash).
    Cache Redis 5 min.
    """
    cache = request.app.state.cache
    yfinance = request.app.state.yfinance

    cache_key = Cache.build_key("portfolio", "macro_context")
    cached = await cache.get(cache_key)
    if cached is not None:
        return cached

    result = await db.execute(select(Transaction).order_by(Transaction.date))
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    # Pas de plan de splits ici, et c'est delibere : `/macro-context` ne lit que
    # `ticker`, `company` et `currency` — aucune quantite, aucun prix. Aller
    # chercher les splits couterait un appel reseau par ligne pour un champ que
    # cette route n'ouvre jamais.
    computed = compute_positions(transactions)

    # Collecte des tickers à interroger pour parallélisation.
    unique_tickers: set[str] = set()
    mappings: list[tuple[dict, str | None, list[str]]] = []
    for pos in computed["open_positions"]:
        ticker = pos["ticker"]
        idx = get_index_for_ticker(ticker)
        coms = get_commodities_for_ticker(ticker)
        if idx:
            unique_tickers.add(idx)
        unique_tickers.update(coms)
        mappings.append((pos, idx, coms))

    ordered = sorted(unique_tickers)
    quotes = await asyncio.gather(
        *(yfinance.get_yahoo_quote(t) for t in ordered),
        return_exceptions=True,
    )
    quote_map: dict[str, dict | None] = {}
    for ticker, q in zip(ordered, quotes):
        quote_map[ticker] = None if isinstance(q, Exception) else q

    def _summarize(symbol: str, name: str, quote: dict | None) -> dict | None:
        if not quote:
            return None
        return {
            "symbol": symbol,
            "name": name,
            "price": quote.get("price"),
            "percent_change": quote.get("percent_change"),
        }

    positions_with_index: list[dict[str, Any]] = []
    for pos, idx, coms in mappings:
        index_ref = (
            _summarize(idx, index_display_name(idx), quote_map.get(idx))
            if idx
            else None
        )
        commodities: list[dict] = []
        for ct in coms:
            summary = _summarize(
                ct, commodity_display_name(ct), quote_map.get(ct)
            )
            if summary is not None:
                commodities.append(summary)
        positions_with_index.append(
            {
                "ticker": pos["ticker"],
                "company": pos.get("company"),
                "currency": pos.get("currency"),
                "index_ref": index_ref,
                "commodities": commodities,
            }
        )

    payload = {"positions_with_index": positions_with_index}
    await cache.set(cache_key, payload, CACHE_TTL["markets"])
    return payload

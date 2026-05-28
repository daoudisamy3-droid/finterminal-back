"""Valorisation live des positions + agrégation en EUR.

S'appuie sur portfolio_engine (calcul natif) puis enrichit chaque position
ouverte avec le prix actuel et la conversion EUR. L'effet devise est isolé
et décomposé, jamais mélangé à la performance d'actif.

Réutilise les services ticker existants en lecture seule (yfinance pour les
prix live, robuste au rate limit FMP). Ne modifie aucun endpoint ticker.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Transaction
from app.services.fx import FXService
from app.services.portfolio_engine import compute_positions
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.yfinance_service import YFinanceService

logger = logging.getLogger(__name__)

_PRICE_KEYS = (
    "currentPrice",
    "regularMarketPrice",
    "regularMarketPreviousClose",
    "previousClose",
)


class PortfolioService:
    """Orchestration : transactions DB -> positions -> valorisation EUR."""

    def __init__(self, cache: Any, fx: FXService, yfinance: YFinanceService) -> None:
        self.cache = cache
        self.fx = fx
        self.yfinance = yfinance

    async def _load_transactions(self, db: AsyncSession) -> list[dict[str, Any]]:
        result = await db.execute(select(Transaction).order_by(Transaction.date))
        return [tx.to_dict() for tx in result.scalars().all()]

    async def _get_current_price(self, ticker: str) -> float | None:
        """Prix live via yfinance (.info). None si indisponible (pas de crash).

        Le ticker portfolio est résolu vers son symbole de cotation yfinance
        (ex: AIXA -> AIXA.DE) uniquement pour cet appel de prix.
        """
        quote_ticker = resolve_quote_ticker(ticker)
        try:
            info = await self.yfinance.get_info(quote_ticker)
        except Exception as e:
            logger.warning("Prix live indisponible pour %s : %s", quote_ticker, e)
            return None
        for key in _PRICE_KEYS:
            value = info.get(key)
            if value:
                try:
                    return float(value)
                except (TypeError, ValueError):
                    continue
        return None

    @staticmethod
    def _pct(numerator: float | None, denominator: float | None) -> float | None:
        if numerator is None or not denominator:
            return None
        return numerator / denominator

    async def get_portfolio_summary(self, db: AsyncSession) -> dict[str, Any]:
        """Construit le résumé complet du portefeuille en EUR."""
        transactions = await self._load_transactions(db)
        computed = compute_positions(transactions)

        eurusd = await self.fx.get_eurusd_rate_current()
        usd_to_eur_now = FXService.usd_to_eur_rate(eurusd)

        open_positions: list[dict[str, Any]] = []
        totals = {
            "invested_eur": 0.0,
            "current_value_eur": 0.0,
            "capital_pnl_eur": 0.0,
            "dividends_eur": 0.0,
            "fx_effect_eur": 0.0,
            "total_pnl_eur": 0.0,
            "realized_pnl_eur": 0.0,
        }
        any_value = False

        for pos in computed["open_positions"]:
            ticker = pos["ticker"]
            currency = (pos["currency"] or "EUR").upper()
            qty = pos["quantity_held"]
            pru = pos["pru"]
            invested_native = pos["total_invested_native"]
            dividends_native = pos["dividends_received_native"]

            is_eur = currency == "EUR"
            weighted_buy_fx = 1.0 if is_eur else pos["weighted_fx_rate"]
            rate_now = 1.0 if is_eur else usd_to_eur_now

            price = await self._get_current_price(ticker)
            if price is not None:
                current_value_native: float | None = qty * price
                capital_pnl_native: float | None = current_value_native - invested_native
            else:
                current_value_native = None
                capital_pnl_native = None

            capital_pnl_pct = self._pct(capital_pnl_native, invested_native)
            dividend_yield_on_cost = self._pct(dividends_native, invested_native)
            total_return_native = (
                capital_pnl_native + dividends_native
                if capital_pnl_native is not None
                else None
            )
            total_return_pct = self._pct(total_return_native, invested_native)

            invested_eur = (
                invested_native * weighted_buy_fx
                if weighted_buy_fx is not None
                else None
            )

            current_value_eur: float | None = None
            fx_effect_eur: float | None = None
            capital_pnl_eur: float | None = None
            if current_value_native is not None and rate_now is not None:
                current_value_eur = current_value_native * rate_now
                if weighted_buy_fx is not None:
                    capital_pnl_eur = capital_pnl_native * weighted_buy_fx
                    fx_effect_eur = current_value_native * (rate_now - weighted_buy_fx)

            dividends_eur = (
                dividends_native * weighted_buy_fx
                if weighted_buy_fx is not None
                else None
            )

            open_positions.append(
                {
                    "ticker": ticker,
                    "company": pos["company"],
                    "isin": pos["isin"],
                    "currency": currency,
                    "quantity": qty,
                    "pru_native": pru,
                    "current_price_native": price,
                    "invested_native": invested_native,
                    "current_value_native": current_value_native,
                    "capital_pnl_native": capital_pnl_native,
                    "capital_pnl_pct": capital_pnl_pct,
                    "dividends_native": dividends_native,
                    "dividend_yield_on_cost_pct": dividend_yield_on_cost,
                    "total_return_native": total_return_native,
                    "total_return_pct": total_return_pct,
                    "invested_eur": invested_eur,
                    "current_value_eur": current_value_eur,
                    "capital_pnl_eur": capital_pnl_eur,
                    "fx_effect_eur": fx_effect_eur,
                    "dividends_eur": dividends_eur,
                    "weighted_buy_fx": weighted_buy_fx,
                }
            )

            if invested_eur is not None:
                totals["invested_eur"] += invested_eur
            if dividends_eur is not None:
                totals["dividends_eur"] += dividends_eur
            if current_value_eur is not None:
                any_value = True
                totals["current_value_eur"] += current_value_eur
            if capital_pnl_eur is not None:
                totals["capital_pnl_eur"] += capital_pnl_eur
            if fx_effect_eur is not None:
                totals["fx_effect_eur"] += fx_effect_eur

        closed_positions: list[dict[str, Any]] = []
        for pos in computed["closed_positions"]:
            currency = (pos["currency"] or "EUR").upper()
            realized_native = pos["realized_pnl_native"]
            dividends_native = pos["dividends_received_native"]
            conv = 1.0 if currency == "EUR" else usd_to_eur_now
            realized_eur = realized_native * conv if conv is not None else None
            if realized_eur is not None:
                totals["realized_pnl_eur"] += realized_eur
            closed_positions.append(
                {
                    "ticker": pos["ticker"],
                    "company": pos["company"],
                    "isin": pos["isin"],
                    "currency": currency,
                    "realized_pnl_native": realized_native,
                    "realized_pnl_eur": realized_eur,
                    "dividends_native": dividends_native,
                    "status": "CLOSED",
                }
            )

        totals["total_pnl_eur"] = (
            totals["capital_pnl_eur"] + totals["dividends_eur"] + totals["fx_effect_eur"]
        )
        totals["total_pnl_pct"] = self._pct(
            totals["total_pnl_eur"], totals["invested_eur"] or None
        )
        if not any_value:
            totals["current_value_eur"] = None

        return {
            "base_currency": "EUR",
            "fx_rate_eurusd": eurusd,
            "open_positions": open_positions,
            "closed_positions": closed_positions,
            "totals": totals,
        }

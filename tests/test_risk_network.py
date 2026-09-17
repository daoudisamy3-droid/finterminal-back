"""Intégration du module risque contre les sources réelles (ECB + yfinance).

`pytest -m "not network"` les exclut. Aucun mock ici non plus : c'est le point
de ces tests — vérifier que la chaîne complète tient sur la donnée du jour,
pas sur une fixture.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from app.cache import Cache
from app.services.ecb import EcbClient
from app.services.risk import (
    MIN_SESSIONS_GARCH,
    PORTFOLIO_SHAPE_VERSION,
    TICKER_VOLATILITY_SHAPE_VERSION,
    RiskService,
    last_closed_session_date,
)
from app.services.yfinance_service import YFinanceService
from tests.conftest import FakeCache

pytestmark = pytest.mark.network

# Deux lignes USD et une ligne EUR : la conversion de change et l'intersection
# de calendriers sont toutes deux exercées.
POSITIONS = [
    {"ticker": "EOG", "currency": "USD", "quantity_held": 0.37901706},
    {"ticker": "RIO", "currency": "USD", "quantity_held": 0.54168507},
    {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.00136051},
]


def _run(coro):
    return asyncio.run(coro)


def test_ecb_serves_the_daily_eurusd_reference_rates():
    async def _go():
        client = EcbClient(cache=FakeCache())
        try:
            cutoff = last_closed_session_date()
            return await client.get_eurusd_reference_rates(
                cutoff - timedelta(days=30), cutoff
            )
        finally:
            await client.close()

    rates = _run(_go())
    assert rates, "série EUR/USD ECB indisponible"
    # ~21 jours ouvrés TARGET sur 30 jours calendaires, aucun week-end.
    assert 15 <= len(rates) <= 25
    assert all(0.5 < rate < 2.0 for rate in rates.values())


def test_live_risk_payload_serves_both_blocks():
    async def _go():
        cache = FakeCache()
        yfinance = YFinanceService(cache=Cache())
        ecb = EcbClient(cache=Cache())
        try:
            service = RiskService(cache=cache, yfinance=yfinance, ecb=ecb)
            return await service.compute(POSITIONS)
        finally:
            await yfinance.close()
            await ecb.close()

    payload = _run(_go())

    assert payload["base_currency"] == "USD"
    # Épinglée sur la CONSTANTE, pas sur un littéral. Le littéral disait
    # encore `v1` alors que la prod servait `v4` : trois bumps l'avaient
    # laissée en arrière, et le test échouait sur sa première assertion sans
    # jamais atteindre ce qu'il existe pour vérifier. Ce que le payload doit
    # prouver ici, c'est qu'il PORTE la version du module, pas laquelle.
    assert payload["shape_version"] == PORTFOLIO_SHAPE_VERSION
    assert payload["fx"]["available"] is True

    # `as_of` est une séance close : jamais postérieure à la dernière possible.
    assert payload["as_of"] <= last_closed_session_date().isoformat()

    portfolio = payload["portfolio"]
    assert portfolio["degraded_reason"] is None
    assert portfolio["volatility"]["annualized_pct"] > 0
    assert portfolio["n_sessions"] >= 1000
    assert set(portfolio["pairwise_sessions"]) == {"EOG|RIO", "EOG|AIXA", "RIO|AIXA"}

    for ticker in ("EOG", "RIO"):
        block = payload["garch"][ticker]
        assert block["degraded_reason"] is None, ticker
        assert block["sessions_used"] >= MIN_SESSIONS_GARCH
        assert block["omega"] > 0
        assert block["alpha"] > 0
        assert block["persistence"] < 1.0
        manual = (
            block["omega"]
            + block["alpha"] * block["last_shock_squared"]
            + block["beta"] * block["last_variance"]
        )
        assert manual == pytest.approx(block["variance_h1"], rel=1e-12)


def test_eur_line_is_converted_before_the_return_is_computed():
    async def _go():
        yfinance = YFinanceService(cache=Cache())
        ecb = EcbClient(cache=Cache())
        try:
            service = RiskService(cache=FakeCache(), yfinance=yfinance, ecb=ecb)
            return await service.compute(POSITIONS)
        finally:
            await yfinance.close()
            await ecb.close()

    payload = _run(_go())
    aixa = next(row for row in payload["positions"] if row["ticker"] == "AIXA")

    assert aixa["currency"] == "EUR"
    assert aixa["quote_ticker"] == "AIXA.DE"
    assert aixa["close_usd"] > aixa["close_native"] > 0  # EUR/USD > 1
    assert aixa["market_value_usd"] == pytest.approx(
        aixa["quantity"] * aixa["close_usd"]
    )
    # Zéro séance perdue au change : mesuré sur 5 ans à l'étape 0.
    assert aixa["fx_sessions_dropped"] == 0


def test_live_ticker_volatility_on_a_us_and_a_xetra_line():
    """Les deux places, en direct : devise locale, calendrier local, bloc plein."""

    async def _go():
        yfinance = YFinanceService(cache=Cache())
        try:
            service = RiskService(cache=FakeCache(), yfinance=yfinance, ecb=None)
            return {
                symbol: await service.compute_ticker_volatility(symbol)
                for symbol in ("EOG", "AIXA.DE")
            }
        finally:
            await yfinance.close()

    payloads = _run(_go())

    assert payloads["EOG"]["currency"] == "USD"
    assert payloads["EOG"]["exchange_timezone"] == "America/New_York"
    assert payloads["AIXA.DE"]["currency"] == "EUR"
    assert payloads["AIXA.DE"]["exchange_timezone"] == "Europe/Berlin"

    for symbol, payload in payloads.items():
        garch = payload["garch"]
        assert payload["params"]["fx_converted"] is False, symbol
        # La constante, jamais la valeur écrite en dur : ce test portait « v1 »
        # et la PR #104 a bumpé la version sans qu'il casse, parce que seul le
        # marqueur `network` l'écarte de la commande recommandée.
        assert payload["shape_version"] == TICKER_VOLATILITY_SHAPE_VERSION, symbol
        assert garch["degraded_reason"] is None, symbol
        assert garch["sessions_used"] >= MIN_SESSIONS_GARCH, symbol
        assert garch["omega"] > 0 and garch["alpha"] > 0, symbol
        assert garch["persistence"] < 1.0, symbol

        manual = (
            garch["omega"]
            + garch["alpha"] * garch["last_shock_squared"]
            + garch["beta"] * garch["last_variance"]
        )
        assert manual == pytest.approx(garch["variance_h1"], rel=1e-12), symbol

        # `as_of` ne peut pas dépasser la dernière séance close de SA place.
        assert payload["as_of"] <= last_closed_session_date(
            timezone_name=payload["exchange_timezone"]
        ).isoformat(), symbol

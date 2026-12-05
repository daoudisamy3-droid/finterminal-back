"""D106 — la « clôture » des bougies d'une paire de change se dit.

Mesures : `docs/phase0/devises-cloture.md` (quotidien) et
`docs/phase0/devises-bougies.md` (hebdomadaire, mensuel, reconnaissance par le
suffixe `=X`).
"""

from __future__ import annotations

import pytest

from app.services.ohlcv_intervals import fx_closes_block
from tests.test_ohlcv_close_meanings import (
    _INTRADAY,
    _QUOTIDIEN,
    _client,
    _mcp_description,
)


@pytest.mark.parametrize(
    "timeframe,basis,reason",
    [
        ("1day", "fx_daily_bar_near_open", None),
        ("1week", None, "fx_weekly_close_not_established"),
        ("1month", "fx_month_bar_not_period_close", None),
    ],
)
def test_the_route_names_what_the_close_of_a_pair_is(timeframe, basis, reason):
    body = (
        _client(_QUOTIDIEN)
        .get(f"/api/v1/ticker/eurusd=x/ohlcv?timeframe={timeframe}&period=1mo")
        .json()
    )

    assert body["closes_basis"] == basis
    assert body["closes_basis_unavailable_reason"] == reason
    # Aucune bougie recalculée.
    assert body["data"] == _QUOTIDIEN


@pytest.mark.parametrize("timeframe", ["1hour", "4hour"])
def test_intraday_bars_of_a_pair_carry_no_field(timeframe):
    body = (
        _client(_INTRADAY)
        .get(f"/api/v1/ticker/eurusd=x/ohlcv?timeframe={timeframe}&period=1mo")
        .json()
    )

    assert "closes_basis" not in body


@pytest.mark.parametrize("symbol", ["mpwr", "gc=f", "btc-usd", "dx-y.nyb"])
def test_another_instrument_carries_no_field(symbol):
    body = _client(_QUOTIDIEN).get(f"/api/v1/ticker/{symbol}/ohlcv?period=1mo").json()

    assert "closes_basis" not in body
    assert "closes_basis_unavailable_reason" not in body


@pytest.mark.parametrize("source", ["fmp", "twelvedata", "none", None])
def test_a_fallback_source_does_not_get_the_yfinance_measure(source):
    assert fx_closes_block("EURUSD=X", "1d", source) == {
        "closes_basis": None,
        "closes_basis_unavailable_reason": "fx_close_unmeasured_for_source",
    }


def test_the_mcp_description_names_every_value():
    description = _mcp_description()

    for mot in (
        "fx_daily_bar_near_open",
        "fx_month_bar_not_period_close",
        "fx_weekly_close_not_established",
        "fx_close_unmeasured_for_source",
        "docs/phase0/devises-bougies.md",
    ):
        assert mot in description, mot

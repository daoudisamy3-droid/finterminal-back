"""Tests de la classification ticker US vs non-US (heuristique par suffixe)."""

import pytest

from app.utils.ticker_classifier import is_us_ticker


@pytest.mark.parametrize("ticker", ["AAPL", "MSFT", "RIO", "EOG", "VOXR", "GOOGL", "TSLA", "BRK"])
def test_us_tickers(ticker):
    assert is_us_ticker(ticker) is True


@pytest.mark.parametrize(
    "ticker",
    [
        "AIXA.DE", "SAP.DE", "LVMH.PA", "ASML.AS", "7203.T",
        "RIO.L", "TSCO.L", "SHOP.TO", "0700.HK", "RELIANCE.NS",
        "TSLA.MX", "PETR4.SA", "ENGI.PA", "ROG.SW",
    ],
)
def test_non_us_tickers(ticker):
    assert is_us_ticker(ticker) is False


def test_empty_and_none():
    assert is_us_ticker("") is False
    assert is_us_ticker(None) is False  # type: ignore[arg-type]
    assert is_us_ticker("   ") is False


def test_case_insensitive():
    assert is_us_ticker("aixa.de") is False
    assert is_us_ticker("Aixa.De") is False
    assert is_us_ticker("aapl") is True

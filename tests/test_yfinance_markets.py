"""Tests des snapshots marchés via yfinance (fetcher mocké)."""

import asyncio

from app.services.yfinance_service import YFinanceService
from tests.conftest import FakeCache


def _run(coro):
    return asyncio.run(coro)


def _make_service(fake_fetch):
    svc = YFinanceService(cache=FakeCache())
    svc._sync_fetch_market_quote = fake_fetch  # type: ignore[assignment]
    return svc


def test_indices_snapshot_returns_normalized_format():
    def fake_fetch(yahoo_ticker):
        return {"price": 100.0, "prev_close": 98.0, "currency": "USD"}

    svc = _make_service(fake_fetch)
    snap = _run(svc.get_indices_snapshot())
    assert set(snap.keys()) == set(YFinanceService.YAHOO_INDICES.keys())
    entry = snap["SP500"]
    for key in ("symbol", "name", "price", "change", "percent_change", "currency"):
        assert key in entry
    assert entry["price"] == 100.0
    assert entry["change"] == 2.0
    assert entry["percent_change"] == 2.0 / 98.0 * 100.0
    assert entry["currency"] == "USD"


def test_indices_partial_failure_returns_others():
    def fake_fetch(yahoo_ticker):
        if yahoo_ticker == "^IXIC":
            raise RuntimeError("simulated failure")
        if yahoo_ticker == "^DJI":
            return None
        return {"price": 50.0, "prev_close": 50.0, "currency": "USD"}

    svc = _make_service(fake_fetch)
    snap = _run(svc.get_indices_snapshot())
    assert snap["NASDAQ"] is None  # exception → None
    assert snap["DOW"] is None  # fetch returned None
    assert snap["SP500"] is not None
    assert snap["SP500"]["price"] == 50.0


def test_forex_and_commodities_snapshots_use_same_format():
    def fake_fetch(_):
        return {"price": 1.08, "prev_close": 1.07, "currency": "USD"}

    svc = _make_service(fake_fetch)
    fx = _run(svc.get_yfx_snapshot())
    cm = _run(svc.get_ycommodities_snapshot())
    assert "EUR/USD" in fx
    assert "GOLD" in cm
    for d in (fx["EUR/USD"], cm["GOLD"]):
        assert {"symbol", "name", "price", "change", "percent_change", "currency"} <= set(d)


def test_get_yahoo_quote_returns_none_on_no_data():
    def fake_fetch(_):
        return None

    svc = _make_service(fake_fetch)
    assert _run(svc.get_yahoo_quote("^GSPC")) is None

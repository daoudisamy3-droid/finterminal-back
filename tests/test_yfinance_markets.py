"""Tests des snapshots marchés via yfinance (fetcher mocké)."""

import asyncio

from app.services.yfinance_service import YFinanceService
from tests.conftest import FakeCache


def _run(coro):
    return asyncio.run(coro)


def _synthetic_closes(n: int = 260, start: float = 100.0, step: float = 0.1):
    """Retourne n closes croissants commençant en 2025-01-01 (jours ouvrés simulés)."""
    from datetime import date, timedelta

    out: list[tuple[str, float]] = []
    d = date(2025, 1, 1)
    for i in range(n):
        out.append((d.isoformat(), start + i * step))
        d += timedelta(days=1)
    return out


def _make_service(fake_history):
    svc = YFinanceService(cache=FakeCache())
    svc._sync_fetch_market_history = fake_history  # type: ignore[assignment]
    return svc


def test_indices_snapshot_returns_enriched_format():
    closes = _synthetic_closes(260)

    def fake(yahoo_ticker):
        return {"closes": closes, "currency": "USD"}

    svc = _make_service(fake)
    snap = _run(svc.get_indices_snapshot())
    assert set(snap.keys()) == set(YFinanceService.YAHOO_INDICES.keys())
    entry = snap["SP500"]
    expected_keys = {
        "symbol", "name", "price", "change", "percent_change", "currency",
        "perf_5d_pct", "perf_1mo_pct", "perf_ytd_pct",
        "high_52w", "low_52w", "position_in_52w_pct",
        "sparkline_30d", "previous_close",
    }
    assert expected_keys <= set(entry)
    assert entry["currency"] == "USD"
    assert entry["high_52w"] >= entry["low_52w"]
    assert len(entry["sparkline_30d"]) == 30


def test_indices_partial_failure_returns_others():
    closes = _synthetic_closes(260)

    def fake(yahoo_ticker):
        if yahoo_ticker == "^IXIC":
            raise RuntimeError("simulated failure")
        if yahoo_ticker == "^DJI":
            return None
        return {"closes": closes, "currency": "USD"}

    svc = _make_service(fake)
    snap = _run(svc.get_indices_snapshot())
    assert snap["NASDAQ"] is None
    assert snap["DOW"] is None
    assert snap["SP500"] is not None
    assert "sparkline_30d" in snap["SP500"]


def test_forex_and_commodities_snapshots_use_same_format():
    def fake(_):
        return {"closes": _synthetic_closes(60), "currency": "USD"}

    svc = _make_service(fake)
    fx = _run(svc.get_yfx_snapshot())
    cm = _run(svc.get_ycommodities_snapshot())
    assert "EUR/USD" in fx
    assert "GOLD" in cm
    for d in (fx["EUR/USD"], cm["GOLD"]):
        for key in (
            "symbol", "name", "price", "change", "percent_change", "currency",
            "perf_5d_pct", "high_52w", "low_52w", "sparkline_30d",
        ):
            assert key in d


def test_enriched_quote_reads_official_quote_from_fetch():
    """D59 : le cours et la veille viennent de la cotation officielle relevée au fetch."""
    closes = _synthetic_closes(60)

    def fake(_):
        return {
            "closes": closes,
            "currency": "USD",
            "quote": {
                "price": 200.0,
                "previous_close": 190.0,
                "time": 1795798800,
                "timezone": "UTC",
            },
        }

    svc = _make_service(fake)
    out = _run(svc.get_yahoo_quote_enriched("^GSPC"))
    assert out["price"] == 200.0
    assert out["previous_close"] == 190.0
    assert out["price_date"] == "2026-11-27"


class _SaturdayTicker:
    """`yf.Ticker` d'un samedi : métadonnées datées du 05/12, barres d'une heure."""

    calls: list[dict] = []
    hourly_fails = False
    history_metadata = {
        "regularMarketPrice": 173.25,
        "previousClose": 173.985,
        "regularMarketTime": 1796479607,
        "exchangeTimezoneName": "Europe/London",
        "currency": "JPY",
        "instrumentType": "CURRENCY",
    }

    def __init__(self, *_args, **_kwargs):
        pass

    def history(self, **kwargs):
        import pandas as pd

        type(self).calls.append(kwargs)
        if kwargs.get("interval") == "1h":
            if self.hourly_fails:
                raise RuntimeError("simulated failure")
            index = ["2026-12-04 21:00+00:00", "2026-12-04 22:00+00:00"]
            values = [173.951, 173.996]
        else:
            index = ["2026-12-04 00:00+00:00", "2026-12-05 00:00+00:00"]
            values = [174.017, 173.25]
        return pd.DataFrame({"Close": values}, index=pd.to_datetime(index))


def test_saturday_quote_reads_hourly_bars(monkeypatch):
    """D103 : une cotation datée du samedi fait relire le dernier échange du vendredi."""
    from app.services import yfinance_service

    _SaturdayTicker.calls, _SaturdayTicker.hourly_fails = [], False
    monkeypatch.setattr(yfinance_service.yf, "Ticker", _SaturdayTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("EURJPY=X"))
    assert out["price"] == 173.951
    assert out["price_time"] == "2026-12-04T21:00:00Z"
    assert [c.get("interval") for c in _SaturdayTicker.calls] == [None, "1h"]


def test_saturday_quote_with_unreadable_hourly_bars_still_serves(monkeypatch):
    from app.services import yfinance_service

    _SaturdayTicker.calls, _SaturdayTicker.hourly_fails = [], True
    monkeypatch.setattr(yfinance_service.yf, "Ticker", _SaturdayTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("EURJPY=X"))
    assert out["price"] == 174.017
    assert out["discarded_quote"]["replaced_by"] == "last_weekday_daily_bar"


def test_get_yahoo_quote_enriched_returns_none_on_no_data():
    def fake(_):
        return None

    svc = _make_service(fake)
    assert _run(svc.get_yahoo_quote_enriched("^GSPC")) is None

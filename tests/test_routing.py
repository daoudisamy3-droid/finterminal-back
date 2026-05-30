"""Tests du routeur multi-source (try_sources_chain) et de la normalisation."""

import asyncio

import pytest

from app.routing import try_sources_chain
from app.services import normalize


def _run(coro):
    return asyncio.run(coro)


def test_routing_returns_first_success():
    calls = []

    async def s1():
        calls.append("s1")
        return {"ok": 1}

    async def s2():
        calls.append("s2")
        return {"ok": 2}

    name, data = _run(try_sources_chain([("s1", s1), ("s2", s2)], "AAPL"))
    assert name == "s1"
    assert data == {"ok": 1}
    assert calls == ["s1"]  # s2 jamais appelée


def test_routing_falls_back_on_failure():
    calls = []

    async def s1():
        calls.append("s1")
        raise RuntimeError("boom")

    async def s2():
        calls.append("s2")
        return [1, 2, 3]

    name, data = _run(try_sources_chain([("s1", s1), ("s2", s2)], "AAPL"))
    assert name == "s2"
    assert data == [1, 2, 3]
    assert calls == ["s1", "s2"]


def test_routing_falls_back_on_none():
    async def s1():
        return None

    async def s2():
        return {"v": 1}

    name, data = _run(try_sources_chain([("s1", s1), ("s2", s2)], "AAPL"))
    assert name == "s2"
    assert data == {"v": 1}


def test_routing_returns_none_if_all_fail():
    async def s1():
        raise RuntimeError("x")

    async def s2():
        return None

    name, data = _run(try_sources_chain([("s1", s1), ("s2", s2)], "AAPL"))
    assert name == "none"
    assert data is None


def test_normalization_finnhub_news_to_fmp_format():
    finnhub_items = [
        {
            "headline": "Apple hits record",
            "summary": "AAPL up",
            "datetime": 1716900000,
            "source": "Reuters",
            "url": "https://example.com/a",
            "image": "https://example.com/img.png",
            "related": "AAPL",
            "category": "company",
        }
    ]
    out = normalize.finnhub_news_to_fmp(finnhub_items, "AAPL")
    assert len(out) == 1
    item = out[0]
    for key in ("symbol", "publishedDate", "title", "image", "site", "text", "url"):
        assert key in item
    assert item["symbol"] == "AAPL"
    assert item["title"] == "Apple hits record"
    assert item["site"] == "Reuters"
    assert item["text"] == "AAPL up"
    assert item["publishedDate"] is not None


def test_normalization_finnhub_news_empty():
    assert normalize.finnhub_news_to_fmp(None, "AAPL") == []
    assert normalize.finnhub_news_to_fmp([], "AAPL") == []


def test_normalization_yfinance_quote_to_fmp_format():
    info = {
        "shortName": "Apple Inc.",
        "currentPrice": 200.5,
        "regularMarketChangePercent": 1.23,
        "regularMarketChange": 2.4,
        "dayLow": 198.0,
        "dayHigh": 202.0,
        "marketCap": 3_000_000_000,
        "volume": 12345,
        "open": 199.0,
        "previousClose": 198.1,
    }
    out = normalize.yfinance_quote_to_fmp(info, "AAPL")
    assert len(out) == 1
    q = out[0]
    for key in ("symbol", "name", "price", "changePercentage", "change", "volume"):
        assert key in q
    assert q["symbol"] == "AAPL"
    assert q["price"] == 200.5
    assert q["changePercentage"] == 1.23


def test_normalization_twelvedata_quote_to_fmp_format():
    quote = {
        "name": "Apple",
        "close": "200.5",
        "percent_change": "1.23",
        "change": "2.4",
        "low": "198.0",
        "high": "202.0",
        "volume": "12345",
        "open": "199.0",
        "previous_close": "198.1",
        "fifty_two_week": {"high": "210", "low": "150"},
    }
    out = normalize.twelvedata_quote_to_fmp(quote, "AAPL")
    assert len(out) == 1
    q = out[0]
    assert q["symbol"] == "AAPL"
    assert q["price"] == 200.5
    assert q["changePercentage"] == 1.23
    assert q["yearHigh"] == 210.0


def test_normalization_finnhub_earnings_to_fmp_format():
    payload = {
        "earningsCalendar": [
            {
                "date": "2026-05-01",
                "symbol": "AAPL",
                "epsActual": 1.5,
                "epsEstimate": 1.4,
                "revenueActual": 100,
                "revenueEstimate": 95,
                "quarter": 2,
                "year": 2026,
            }
        ]
    }
    out = normalize.finnhub_earnings_to_fmp(payload)
    assert len(out) == 1
    e = out[0]
    assert e["symbol"] == "AAPL"
    assert e["actualEarningResult"] == 1.5
    assert e["estimatedEarning"] == 1.4

"""Tests du client Finnhub (httpx mocké)."""

import asyncio

import httpx

from app.services.finnhub import FinnhubClient
from tests.conftest import FakeCache, attach_mock


def _client(handler) -> FinnhubClient:
    c = FinnhubClient(api_key="test", cache=FakeCache())
    attach_mock(c, handler)
    return c


def _run(coro):
    return asyncio.run(coro)


def test_get_quote_ok():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/quote")
        return httpx.Response(200, json={"c": 200.1, "d": 1.2, "dp": 0.6})

    c = _client(handler)
    data = _run(c.get_quote("AAPL"))
    assert data["c"] == 200.1


def test_get_company_news_ok():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[{"headline": "x", "datetime": 1716900000}])

    c = _client(handler)
    data = _run(c.get_company_news("AAPL", "2026-05-01", "2026-05-28"))
    assert isinstance(data, list)
    assert data[0]["headline"] == "x"


def test_rate_limit_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={})

    c = _client(handler)
    assert _run(c.get_quote("AAPL")) is None


def test_unauthorized_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={})

    c = _client(handler)
    assert _run(c.get_quote("AAPL")) is None


def test_invalid_json_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not json")

    c = _client(handler)
    assert _run(c.get_quote("AAPL")) is None


def test_missing_key_returns_none():
    c = FinnhubClient(api_key=None, cache=FakeCache())
    assert _run(c.get_quote("AAPL")) is None

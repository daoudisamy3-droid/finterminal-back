"""Tests du client TwelveData (httpx mocké), dont snapshot partiel."""

import asyncio

import httpx

from app.services.twelvedata import TwelveDataClient
from tests.conftest import FakeCache, attach_mock


def _client(handler) -> TwelveDataClient:
    c = TwelveDataClient(api_key="test", cache=FakeCache())
    attach_mock(c, handler)
    return c


def _run(coro):
    return asyncio.run(coro)


def test_get_quote_ok():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"symbol": "AAPL", "close": "200.5"})

    c = _client(handler)
    data = _run(c.get_quote("AAPL"))
    assert data["close"] == "200.5"


def test_api_error_status_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "error", "message": "bad symbol"})

    c = _client(handler)
    assert _run(c.get_quote("ZZZZ")) is None


def test_rate_limit_message_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"status": "error", "code": 429, "message": "API limit reached"}
        )

    c = _client(handler)
    assert _run(c.get_quote("AAPL")) is None


def test_index_snapshot_partial_failure():
    # SPX ok, tous les autres en erreur API : les autres valent None, pas de crash.
    def handler(request: httpx.Request) -> httpx.Response:
        symbol = request.url.params.get("symbol")
        if symbol == "SPX":
            return httpx.Response(200, json={"symbol": "SPX", "close": "5000"})
        return httpx.Response(200, json={"status": "error", "message": "limit"})

    c = _client(handler)
    snap = _run(c.get_index_snapshot())
    assert snap["SP500"]["close"] == "5000"
    assert snap["NASDAQ"] is None
    # toutes les clés d'indices sont présentes
    assert set(snap.keys()) == set(TwelveDataClient.INDICES.keys())


def test_http_429_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={})

    c = _client(handler)
    assert _run(c.get_quote("AAPL")) is None


def test_missing_key_returns_none():
    c = TwelveDataClient(api_key=None, cache=FakeCache())
    assert _run(c.get_quote("AAPL")) is None

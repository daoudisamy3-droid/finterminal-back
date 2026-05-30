"""Tests du client FRED (httpx mocké), dont le cas value='.'."""

import asyncio

import httpx

from app.services.fred import FredClient
from tests.conftest import FakeCache, attach_mock


def _client(handler) -> FredClient:
    c = FredClient(api_key="test", cache=FakeCache())
    attach_mock(c, handler)
    return c


def _run(coro):
    return asyncio.run(coro)


def test_get_series_observations_ok():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"observations": [{"date": "2026-05-01", "value": "5.25"}]},
        )

    c = _client(handler)
    data = _run(c.get_series_observations("FEDFUNDS"))
    assert data["observations"][0]["value"] == "5.25"


def test_get_series_latest_skips_missing_dot():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "observations": [
                    {"date": "2026-05-03", "value": "."},
                    {"date": "2026-05-02", "value": "."},
                    {"date": "2026-05-01", "value": "5.25"},
                ]
            },
        )

    c = _client(handler)
    latest = _run(c.get_series_latest("FEDFUNDS"))
    assert latest == {"value": 5.25, "date": "2026-05-01"}


def test_get_series_latest_all_missing_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"observations": [{"date": "x", "value": "."}]})

    c = _client(handler)
    assert _run(c.get_series_latest("DGS10")) is None


def test_macro_dashboard_partial_failure():
    # FEDFUNDS ok, autres '.', le dashboard reste robuste.
    def handler(request: httpx.Request) -> httpx.Response:
        series = request.url.params.get("series_id")
        if series == "FEDFUNDS":
            return httpx.Response(
                200, json={"observations": [{"date": "2026-05-01", "value": "5.25"}]}
            )
        return httpx.Response(200, json={"observations": [{"date": "x", "value": "."}]})

    c = _client(handler)
    dash = _run(c.get_macro_dashboard())
    assert dash["fed_funds_rate"] == {"value": 5.25, "date": "2026-05-01"}
    assert dash["treasury_10y"] is None


def test_http_error_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={})

    c = _client(handler)
    assert _run(c.get_series_observations("FEDFUNDS")) is None


def test_parse_value():
    assert FredClient._parse_value(".") is None
    assert FredClient._parse_value("") is None
    assert FredClient._parse_value(None) is None
    assert FredClient._parse_value("3.14") == 3.14

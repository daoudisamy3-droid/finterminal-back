"""Tests du client FRED (httpx mocké), dont le cas value='.'."""

import asyncio

import httpx
import pytest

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
    # FEDFUNDS retourne plusieurs obs valides, les autres séries n'ont que des '.'
    fedfunds_payload = {
        "observations": [
            {"date": "2026-05-01", "value": "5.25"},
            {"date": "2025-11-01", "value": "5.10"},
            {"date": "2025-05-01", "value": "4.50"},
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        series = request.url.params.get("series_id")
        if series == "FEDFUNDS":
            return httpx.Response(200, json=fedfunds_payload)
        return httpx.Response(200, json={"observations": [{"date": "x", "value": "."}]})

    c = _client(handler)
    dash = _run(c.get_macro_dashboard())
    assert dash["treasury_10y"] is None
    enriched = dash["fed_funds_rate"]
    assert enriched is not None
    assert enriched["value"] == 5.25
    assert enriched["date"] == "2026-05-01"
    # FED_FUNDS_RATE est rate-like
    assert enriched["change_1y_pct"] is None
    # value_1y_ago doit retomber sur 4.50 (mai 2025)
    assert enriched["value_1y_ago"] == 4.50
    assert enriched["change_1y_abs"] == pytest.approx(0.75)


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

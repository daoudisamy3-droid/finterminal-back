"""Tests du client ECB (parsing SDMX-JSON, dashboard zone euro)."""

import asyncio

import httpx

from app.services.ecb import EcbClient
from tests.conftest import FakeCache, attach_mock


def _run(coro):
    return asyncio.run(coro)


def _sdmx_response(observations: list[tuple[str, float | None]]) -> dict:
    """Construit une réponse SDMX-JSON minimale à partir d'une liste (date, value)."""
    obs_map: dict[str, list] = {}
    values: list[dict] = []
    for i, (label, val) in enumerate(observations):
        obs_map[str(i)] = [val, 0, 0]
        values.append({"id": label, "name": label})
    return {
        "header": {},
        "dataSets": [{"series": {"0:0:0:0:0:0:0": {"observations": obs_map}}}],
        "structure": {
            "dimensions": {
                "observation": [{"id": "TIME_PERIOD", "values": values}]
            }
        },
    }


def _client(handler) -> EcbClient:
    c = EcbClient(cache=FakeCache())
    attach_mock(c, handler)
    return c


def test_parse_latest_picks_last_non_null():
    payload = _sdmx_response(
        [("2026-03-15", 4.25), ("2026-04-15", 4.50), ("2026-05-15", None)]
    )
    res = EcbClient._parse_latest(payload)
    # Trie par index décroissant ; "2" est le plus récent mais None, donc "1" gagne.
    assert res == {"value": 4.50, "date": "2026-04-15"}


def test_parse_latest_returns_none_on_empty():
    assert EcbClient._parse_latest(None) is None
    assert EcbClient._parse_latest({}) is None
    assert EcbClient._parse_latest({"dataSets": []}) is None


def test_get_series_latest_ok():
    payload = _sdmx_response([("2026-04-15", 4.50)])

    def handler(request: httpx.Request) -> httpx.Response:
        # URL : /service/data/FM/D.U2.EUR.4F.KR.MRR_FR.LEV
        assert "/service/data/FM/" in request.url.path
        return httpx.Response(200, json=payload)

    c = _client(handler)
    res = _run(c.get_series_latest("ECB_MAIN_RATE"))
    assert res == {"value": 4.50, "date": "2026-04-15"}


def test_get_series_latest_unknown_returns_none():
    c = _client(lambda r: httpx.Response(200, json={}))
    assert _run(c.get_series_latest("DOES_NOT_EXIST")) is None


def test_http_error_returns_none():
    c = _client(lambda r: httpx.Response(500, json={}))
    assert _run(c.get_series_latest("HICP")) is None


def test_dashboard_partial_failure():
    main_rate_payload = _sdmx_response(
        [
            ("2025-04-15", 3.50),
            ("2025-10-15", 3.00),
            ("2026-01-15", 2.50),
            ("2026-04-15", 4.50),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("MRR_FR.LEV"):
            return httpx.Response(200, json=main_rate_payload)
        return httpx.Response(500, json={})

    c = _client(handler)
    dash = _run(c.get_macro_dashboard_eu())
    assert dash["hicp"] is None
    assert dash["gdp_eur"] is None
    assert set(dash.keys()) == {k.lower() for k in EcbClient.SERIES}
    enriched = dash["ecb_main_rate"]
    assert enriched is not None
    assert enriched["value"] == 4.50
    assert enriched["date"] == "2026-04-15"
    # rate-like : change_*_pct doit être null
    assert enriched["change_1y_pct"] is None
    # value_1y_ago doit retrouver 3.50 (avril 2025)
    assert enriched["value_1y_ago"] == 3.50
    assert enriched["change_1y_abs"] == 1.0
    assert "history_12mo" in enriched

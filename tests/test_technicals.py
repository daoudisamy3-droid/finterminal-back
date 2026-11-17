"""Indicateurs techniques servis (R32-1) — rejoués sur le gel de la Phase 0 R32-0.

Mesures : `docs/phase0/indicateurs-techniques.md`. Le gel porte les six séries
`1day` de 3 ans lues au MCP le 2026-11-17 ; `indicateurs-techniques.json` porte,
par titre, la valeur de RÉFÉRENCE (`c3`, colonne `b`) calculée par la sonde.
Le module de l'application doit rendre ces 54 nombres, à la quatrième décimale.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.services import technicals as T

DOCS = Path(__file__).resolve().parent.parent / "docs" / "phase0"
GEL = json.loads((DOCS / "indicateurs-techniques-gel.json").read_text(encoding="utf-8"))
MESURE = json.loads((DOCS / "indicateurs-techniques.json").read_text(encoding="utf-8"))


def _bars(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Les lignes gelées sous la forme que yfinance SERT (`Date`, `Close`...)."""
    return [
        {"Date": r["date"] + "T00:00:00-05:00", "Open": r["o"], "High": r["h"],
         "Low": r["l"], "Close": r["c"]}
        for r in rows
    ]


def _flat(n: int, start: float = 100.0, step: float = 1.0) -> list[dict[str, Any]]:
    return [
        {"Date": f"2025-01-{1 + i:02d}" if i < 28 else f"2025-02-{i - 27:02d}",
         "Open": start + i * step, "High": start + i * step + 1,
         "Low": start + i * step - 1, "Close": start + i * step}
        for i in range(n)
    ]


@pytest.mark.parametrize("symbol", list(GEL["titles"]))
def test_the_module_returns_the_phase0_reference_values(symbol: str) -> None:
    block = T.build(symbol, _bars(GEL["titles"][symbol]["rows"]), None, "source_adj_close")
    expected = MESURE["titles"][symbol]["c3"]
    for name in T.INDICATORS:
        got = block["latest"][name]["value"]
        assert got == pytest.approx(expected[name]["b"], abs=1.5e-4), (symbol, name)
        assert block["latest"][name]["unavailable_reason"] is None
    assert block["as_of"] == GEL["titles"][symbol]["rows"][-1]["date"]


def test_rsi_is_100_when_the_average_loss_is_zero() -> None:
    # Le front rendait 99,0099 ici (Phase 0 C3) : 29 hausses, aucune baisse.
    block = T.build("X", _flat(30), None, None)
    assert block["latest"]["rsi_14"]["value"] == 100.0


def test_short_history_is_null_with_its_reason_never_a_computed_value() -> None:
    block = T.build("X", _flat(60), None, None)
    latest = block["latest"]
    assert latest["sma_50"]["value"] is not None
    for name in ("sma_200",):
        assert latest[name]["value"] is None
        assert latest[name]["unavailable_reason"] == T.REASON_INSUFFICIENT
    assert block["min_sessions"]["sma_200"] == 200
    assert block["min_sessions"]["macd_signal"] == 34


def test_macd_signal_needs_exactly_34_sessions() -> None:
    assert T.build("X", _flat(33), None, None)["latest"]["macd_signal"]["value"] is None
    on_34 = T.build("X", _flat(34), None, None)["latest"]
    assert on_34["macd_signal"]["value"] is not None
    assert on_34["macd"]["value"] is not None
    assert T.build("X", _flat(25), None, None)["latest"]["macd"]["value"] is None


def test_a_null_close_row_is_dropped_and_counted() -> None:
    bars = _flat(40)
    bars.append({"Date": "2025-03-01", "Open": None, "High": None, "Low": None,
                 "Close": None, "Volume": 462651})
    block = T.build("AIXA.DE", bars, None, None)
    assert block["dropped_null_close"] == 1
    assert block["sessions"] == 40
    assert block["as_of"] == bars[39]["Date"][:10]


def test_the_partial_candle_is_excluded_and_named() -> None:
    bars = _flat(40)
    last = {"date": bars[-1]["Date"], "reason": "seance_de_la_place_en_cours"}
    block = T.build("X", bars, last, None)
    assert block["excluded_partial"] == bars[-1]["Date"][:10]
    assert block["sessions"] == 39
    assert T.build("X", bars, None, None)["excluded_partial"] is None


def test_missing_high_low_nulls_only_the_atr_and_says_why() -> None:
    bars = _flat(40)
    bars[10]["High"] = None
    latest = T.build("X", bars, None, None)["latest"]
    assert latest["atr_14"]["value"] is None
    assert latest["atr_14"]["unavailable_reason"] == T.REASON_HIGH_LOW_MISSING
    assert latest["rsi_14"]["value"] is not None


def test_empty_series_serves_a_reason_for_each_indicator() -> None:
    block = T.build("X", [], None, None)
    assert block["as_of"] is None and block["close"] is None
    assert {v["unavailable_reason"] for v in block["latest"].values()} == {T.REASON_NO_SESSION}


def test_series_ends_on_the_latest_values_and_is_capped_by_sessions() -> None:
    rows = GEL["titles"]["EOG"]["rows"]
    block = T.build("EOG", _bars(rows), None, "source_adj_close", with_series=True, sessions=10)
    series = block["series"]
    assert series["sessions"] == 10 and len(series["rows"]) == 10
    assert series["columns"] == ["date", "close", *T.INDICATORS]
    last = dict(zip(series["columns"], series["rows"][-1]))
    for name in T.INDICATORS:
        assert last[name] == block["latest"][name]["value"]
    assert last["date"] == block["as_of"]
    assert "series" not in T.build("EOG", _bars(rows), None, None)


def test_series_weight_stays_under_the_phase0_bound() -> None:
    rows = GEL["titles"]["RIO"]["rows"]
    block = T.build("RIO", _bars(rows), None, "source_adj_close", with_series=True, sessions=504)
    size = len(json.dumps(block, ensure_ascii=False, separators=(",", ":")).encode())
    assert size < 102_400


# --- La route -----------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import TickerNotFoundError
    from app.routes import ticker as routes

    state: dict[str, Any] = {"bars": _bars(GEL["titles"]["NVO"]["rows"])}

    class _YF:
        async def get_history(self, symbol: str, period: str = "max", interval: str = "1d"):
            state["asked"] = (symbol, period, interval)
            if symbol == "NOPE":
                raise TickerNotFoundError(symbol)
            return state["bars"]

    app = FastAPI()
    app.include_router(routes.router)
    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = _YF()
    c = TestClient(app)
    c.state = state  # type: ignore[attr-defined]
    return c


def test_the_route_serves_the_latest_values_by_default(client) -> None:
    body = client.get("/api/v1/ticker/nvo/technicals").json()
    assert body["source"] == "yfinance" and body["symbol"] == "NVO"
    assert body["family"] == "technicals"
    assert client.state["asked"] == ("NVO", "max", "1d")
    assert body["data"]["close_basis"] == "source_adj_close"
    assert body["data"]["latest"]["rsi_14"]["value"] is not None
    assert "series" not in body["data"]
    assert "partial_candles" in body


def test_the_route_serves_series_on_request_and_bounds_sessions(client) -> None:
    body = client.get("/api/v1/ticker/NVO/technicals?series=true&sessions=5").json()
    assert body["data"]["series"]["sessions"] == 5
    assert client.get("/api/v1/ticker/NVO/technicals?series=true&sessions=505").status_code == 422


def test_an_unknown_symbol_is_a_404(client) -> None:
    assert client.get("/api/v1/ticker/NOPE/technicals").status_code == 404

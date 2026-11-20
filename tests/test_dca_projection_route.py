"""R50-2 — la route `/portfolio/dca/projection` et son outil MCP.

L'arithmétique de la fourchette a ses tests dans `tests/test_dca_projection.py`
(R50-1, au centime sur la Phase 0). Ce qui se teste ici est le CÂBLAGE : que la
série projetée soit bien celle du bloc `portfolio_eur` de `/portfolio/risk`
(sa σ égale la volatilité servie), que le départ soit la valeur en euros du
même instant, et que les saisies hors borne sortent en 422.
"""

from __future__ import annotations

import asyncio
import math
from datetime import date
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.routes.portfolio as portfolio_routes
from app.db.database import get_db
from app.services import dca_projection, risk as risk_mod
from app.services.risk import ANNUALIZATION_FACTOR, RiskService, weighted_matrix
from tests.conftest import FakeCache
from tests.test_risk import _closes, _rates, _rows

POSITIONS = [
    {"ticker": "EOG", "currency": "USD", "quantity_held": 0.37901706},
    {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.00136051},
]
QUOTES = ["EOG", "AIXA.DE"]
CUTOFF = date(2026, 8, 19)


def _histories() -> list[dict[date, float]]:
    return [_closes("closes_EOG.json"), _closes("closes_AIXA_DE.json")]


def _service() -> RiskService:
    return RiskService(cache=FakeCache(), yfinance=None, ecb=None)


# --- La série : celle du bloc euro, au bit près -------------------------------


def test_the_series_sigma_is_the_served_eur_volatility():
    """La vérification que R50-2 demande, faite hors réseau : σ de
    `weights @ matrix` (ddof=1, √252) == `portfolio_eur.volatility`."""
    service = _service()
    payload = service._assemble(POSITIONS, QUOTES, _histories(), _rates(), CUTOFF)
    series = service._series(POSITIONS, QUOTES, _histories(), _rates())
    tickers = [row["ticker"] for row in series["rows"]]
    weighted = weighted_matrix(series["eur_returns"], series["eur_weights"], tickers)
    values = weighted["weights"] @ weighted["matrix"]

    sigma = float(np.std(values, ddof=1) * math.sqrt(ANNUALIZATION_FACTOR) * 100)
    block = payload["portfolio_eur"]
    assert sigma == pytest.approx(block["volatility"]["annualized_pct"], rel=1e-12)
    assert len(values) == block["n_sessions"]
    assert weighted["sessions"][0].isoformat() == block["first_session"]
    assert weighted["sessions"][-1].isoformat() == block["last_session"]


def test_the_split_leaves_the_risk_payload_unchanged():
    """`_assemble` passe désormais par `_series` et `weighted_matrix` : les deux
    blocs et les poids servis doivent rester ceux d'avant le découpage."""
    payload = _service()._assemble(POSITIONS, QUOTES, _histories(), _rates(), CUTOFF)
    for key in ("portfolio", "portfolio_eur"):
        assert payload[key]["volatility"]["annualized_pct"] is not None
        assert payload[key]["n_sessions"] >= risk_mod.MIN_SESSIONS_PORTFOLIO
    assert {r["ticker"] for r in payload["positions"]} == {"EOG", "AIXA"}
    assert sum(r["weight_eur"] for r in payload["positions"]) == pytest.approx(1.0)


def test_weighted_matrix_names_the_guard_that_refuses():
    one = {"EOG": {date(2026, 1, 2): 0.01}}
    assert weighted_matrix(one, {"EOG": 1.0}, ["EOG"])["reason"] == "insufficient_positions"
    two = {"A": {date(2026, 1, 2): 0.01}, "B": {date(2026, 1, 2): 0.02}}
    short = weighted_matrix(two, {"A": 0.5, "B": 0.5}, ["A", "B"])
    assert short["reason"] == "insufficient_intersection" and len(short["sessions"]) == 1


class _FakeYf:
    async def get_history(self, symbol: str, period: str, interval: str) -> list[dict]:
        return _rows({"EOG": "closes_EOG.json", "AIXA.DE": "closes_AIXA_DE.json"}[symbol])


class _FakeEcb:
    async def get_eurusd_reference_rates(self, start: date, end: date) -> dict[str, float]:
        return _rates()


def test_compute_eur_series_serves_the_value_and_the_sessions(monkeypatch):
    monkeypatch.setattr(risk_mod, "last_closed_session_date", lambda: CUTOFF)
    service = RiskService(cache=FakeCache(), yfinance=_FakeYf(), ecb=_FakeEcb())
    out = asyncio.run(service.compute_eur_series(POSITIONS))
    payload = service._assemble(POSITIONS, QUOTES, _histories(), _rates(), CUTOFF)

    assert out["reason"] is None and out["lines"] == 2
    assert out["as_of"] == payload["as_of"]
    assert len(out["returns"]) == payload["portfolio_eur"]["n_sessions"]
    assert out["eur_market_value"] > 0


# --- La route ------------------------------------------------------------------


class _FakeRisk:
    def __init__(self, series: dict[str, Any]) -> None:
        self.series = series

    async def compute_eur_series(self, positions: Any) -> dict[str, Any]:
        return self.series


def _client(monkeypatch, series: dict[str, Any]) -> TestClient:
    async def fake_positions(request: Any, db: Any) -> list[dict[str, Any]]:
        return POSITIONS

    monkeypatch.setattr(portfolio_routes, "_risk_positions", fake_positions)
    app = FastAPI()
    app.state.risk = _FakeRisk(series)
    app.include_router(portfolio_routes.router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def _real_series() -> dict[str, Any]:
    service = _service()
    s = service._series(POSITIONS, QUOTES, _histories(), _rates())
    w = weighted_matrix(s["eur_returns"], s["eur_weights"], [r["ticker"] for r in s["rows"]])
    return {
        "returns": dict(zip(w["sessions"], (float(v) for v in w["weights"] @ w["matrix"]))),
        "reason": None,
        "as_of": s["as_of"].isoformat(),
        "eur_market_value": s["eur_market_value"],
        "lines": 2,
    }


def test_the_route_projects_from_the_portfolio_value(monkeypatch):
    series = _real_series()
    r = _client(monkeypatch, series).get(
        "/api/v1/portfolio/dca/projection",
        params={"annual_rate_pct": 7, "monthly_contribution": 150, "months": 36},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["as_of"] == series["as_of"] and body["account_currency"] == "EUR"
    assert body["inputs"]["present_value_eur"] == pytest.approx(series["eur_market_value"])
    assert body["paid_in_eur"] == pytest.approx(series["eur_market_value"] + 150 * 36)
    # Même chiffre que le module appelé directement sur la même série.
    direct = dca_projection.project(
        series["returns"], 7, present_value=series["eur_market_value"],
        monthly_contribution=150, months=36,
    )
    assert body["replay"] == pytest.approx(direct["replay"])
    assert body["witness_normal"]["sigma_annualized_pct"] == pytest.approx(
        direct["witness_normal"]["sigma_annualized_pct"]
    )
    assert body["unavailable_reason"] is None


@pytest.mark.parametrize(
    "params",
    [
        {"annual_rate_pct": 7, "monthly_contribution": 150, "months": 121},
        {"annual_rate_pct": 7, "monthly_contribution": 150, "months": 0},
        {"annual_rate_pct": 7, "monthly_contribution": -1, "months": 12},
        {"annual_rate_pct": -99, "monthly_contribution": 150, "months": 12},
        {"annual_rate_pct": 7, "monthly_contribution": 150},
        {"monthly_contribution": 150, "months": 12},
    ],
)
def test_out_of_bounds_inputs_are_a_422(monkeypatch, params):
    r = _client(monkeypatch, _real_series()).get("/api/v1/portfolio/dca/projection", params=params)
    assert r.status_code == 422


def test_the_block_guard_is_named_not_disguised(monkeypatch):
    series = {"returns": {}, "reason": "insufficient_intersection", "as_of": "2026-08-19",
              "eur_market_value": 319.0, "lines": 2}
    r = _client(monkeypatch, series).get(
        "/api/v1/portfolio/dca/projection",
        params={"annual_rate_pct": 7, "monthly_contribution": 150, "months": 36},
    )
    body = r.json()
    assert r.status_code == 200
    assert body["replay"] is None and body["unavailable_reason"] == "insufficient_intersection"
    assert body["goal_simulator_fv_eur"] is not None


# --- L'outil MCP ---------------------------------------------------------------


def test_the_mcp_tool_relays_the_three_inputs(monkeypatch):
    import app.mcp_tools_data as tools_mod
    from app.mcp_server import build_server

    seen: dict = {}

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        seen.update(path=path, params=params)
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(tools_mod, "relay_get", fake_relay)
    asyncio.run(build_server().call_tool(
        "portfolio_dca_projection", {"annual_rate_pct": 7, "monthly_contribution": 150, "months": 36}
    ))
    assert seen["path"] == "/api/v1/portfolio/dca/projection"
    assert seen["params"] == {"annual_rate_pct": 7, "monthly_contribution": 150, "months": 36}

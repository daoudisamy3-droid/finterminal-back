"""R2-2 — le témoin trimestriel 10-Q servi : service, route, outil MCP.

Le module (`app/services/xbrl_quarters.py`) est testé dans
`tests/test_xbrl_quarters.py` ; ici, ce qui le sert. Le service se rejoue sur
les gels SEC de `tests/fixtures/cik_resolution/` (XOM : la holding de la table
et l'entité qui dépose les comptes).
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.routes.ticker import QUARTERS_10Q_MAX, router
from app.routing import _INTL_ROUTING, _US_ROUTING
from app.services import xbrl_quarters as xq
from tests.test_cik_resolution import _service, case
from tests.test_xbrl_quarters import NEW, OLD, RESOLUTION


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# le service


def test_xom_fusionne_la_holding_et_l_entite_qui_depose():
    calls: dict[str, int] = {}
    out = _run(_service("XOM", calls).get_quarters_10q("XOM"))
    src = out["cik_source"]
    assert src["cik"] == case("XOM")["mapped_cik"]
    assert src["merged"] is True
    assert src["reporting_cik"] == "0000034088"
    assert src["overlap"]["contradicted"] == 0
    ciks = {p["cik"] for c in out["concepts"].values() for p in c["quarters"]}
    assert ciks == {src["cik"], "0000034088"}
    assert calls["search"] == 1  # la résolution annuelle a été consultée


def test_emetteur_ordinaire_jamais_resolu():
    """Un CIK qui porte ses rapports annuels ne déclenche aucune recherche."""
    calls: dict[str, int] = {}
    svc = _service("XOM", calls)
    facts = case("XOM")["candidate_facts"]["0000034088"]

    async def _facts(symbol: str) -> Any:
        return facts

    svc.get_company_facts = _facts  # type: ignore[method-assign]
    out = _run(svc.get_quarters_10q("XOM"))
    assert out["cik_source"]["merged"] is False
    assert "search" not in calls
    assert all("cik" not in p for c in out["concepts"].values() for p in c["quarters"])


# ---------------------------------------------------------------------------
# la route


class _FakeEdgar:
    def __init__(self, payload: dict[str, Any] | Exception) -> None:
        self.payload = payload

    async def get_quarters_10q(self, symbol: str) -> dict[str, Any]:
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


@pytest.fixture
def client() -> Any:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def _with(client: Any, edgar: Any) -> None:
    from app.routes.ticker import get_services

    client.app.dependency_overrides[get_services] = lambda: (None, edgar, None)


MERGED = xq.merge_reporting_entity(
    xq.extract_quarters(NEW), xq.extract_quarters(OLD), RESOLUTION)


def test_route_enveloppe_et_profondeur_par_defaut(client: Any):
    _with(client, _FakeEdgar(MERGED))
    r = client.get("/api/v1/ticker/XOM/fundamentals/quarters")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "edgar"
    assert body["family"] == "fundamentals_quarters_10q"
    data = body["data"]
    assert data["depth"] == 12
    rev = data["concepts"]["revenues"]
    assert rev["quarter_ends_available"] == 6
    assert len(rev["quarters"]) == 6
    assert data["cik_source"]["merged"] is True


def test_route_coupe_apres_le_cache(client: Any):
    _with(client, _FakeEdgar(MERGED))
    data = client.get("/api/v1/ticker/XOM/fundamentals/quarters?quarters=2").json()["data"]
    assert [p["end"] for p in data["concepts"]["revenues"]["quarters"]] == [
        "2026-06-30", "2026-03-31"]
    assert len(MERGED["concepts"]["revenues"]["quarters"]) == 6


@pytest.mark.parametrize("n", [0, QUARTERS_10Q_MAX + 1])
def test_route_borne_la_profondeur(client: Any, n: int):
    _with(client, _FakeEdgar(MERGED))
    assert client.get(f"/api/v1/ticker/XOM/fundamentals/quarters?quarters={n}").status_code == 422


def test_route_hors_us_404_out_of_coverage(client: Any):
    from app.main import app as real_app

    _with(client, _FakeEdgar(MERGED))
    with TestClient(real_app) as real:
        real_app.dependency_overrides.update(client.app.dependency_overrides)
        try:
            r = real.get("/api/v1/ticker/RIO.L/fundamentals/quarters")
        finally:
            real_app.dependency_overrides.clear()
    assert r.status_code == 404
    assert r.json()["error"] == "out_of_coverage"


def test_route_ticker_inconnu_404_et_source_en_panne_503(client: Any):
    _with(client, _FakeEdgar(TickerNotFoundError()))
    assert client.get("/api/v1/ticker/ZZZZ/fundamentals/quarters").status_code == 404
    _with(client, _FakeEdgar(SourceUnavailableError("edgar", "HTTP 503")))
    r = client.get("/api/v1/ticker/XOM/fundamentals/quarters")
    assert r.status_code == 503
    assert "HTTP 503" not in r.text


def test_famille_sec_seule():
    assert _US_ROUTING["fundamentals_quarters_10q"] == ["edgar"]
    assert _INTL_ROUTING["fundamentals_quarters_10q"] == []


# ---------------------------------------------------------------------------
# l'outil MCP : le `period` de `ticker_fundamentals_long`, pas un outil de plus


def _tool():
    from app.mcp_server import build_server

    return {t.name: t for t in _run(build_server().list_tools())}["ticker_fundamentals_long"]


def test_outil_mcp_declare_la_periode_et_la_profondeur():
    tool = _tool()
    props = tool.inputSchema["properties"]
    assert "quarters" in props
    assert "quarters" not in tool.inputSchema.get("required", [])
    assert "quarters_10q" in tool.description


def test_outil_mcp_relaie_vers_la_route(monkeypatch: pytest.MonkeyPatch):
    from app import mcp_tools_ticker
    from app.mcp_server import build_server

    seen: list[tuple[str, Any]] = []

    async def fake_relay(path: str, params: Any = None, **_: Any) -> dict[str, Any]:
        seen.append((path, params))
        return {"ok": True}

    monkeypatch.setattr(mcp_tools_ticker, "relay_get", fake_relay)
    server = build_server()
    _run(server.call_tool("ticker_fundamentals_long",
                          {"symbol": "XOM", "period": "quarters_10q"}))
    _run(server.call_tool("ticker_fundamentals_long",
                          {"symbol": "XOM", "period": "quarters_10q", "quarters": 40}))
    assert seen == [
        ("/api/v1/ticker/XOM/fundamentals/quarters", None),
        ("/api/v1/ticker/XOM/fundamentals/quarters", {"quarters": 40}),
    ]

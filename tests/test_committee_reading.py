"""Lot 11c-2c — la lecture des affirmations du comité et de leurs verdicts.

Même banc que `test_committee_pass.py` : un `sqlite+aiosqlite` en mémoire, les
vraies tables, le vrai passage pour figer, et la même source double. La lecture
doit dire ce que le passage a figé, et rien de plus.
"""

from __future__ import annotations

import asyncio
import inspect
from datetime import date, datetime, timezone
from typing import Any

import pytest

from app.routes import fund as fund_routes
from app.services.committee_pass import CURRENCY_UNKNOWN, SERIES_UNAVAILABLE, run_pass
from app.services.committee_reading import (
    AWAITING_EVENING_PASS,
    RULE_REFUSED,
    STATES,
    build_entry,
    read_committee,
)
from app.services.committee_resolution import PENDING_MATURITY
from tests.test_committee_pass import NOW, FakeYF, _claim, _db


def _read(yf: Any, claims: list[dict[str, Any]], *, freeze: bool = False,
          now: datetime = NOW, **kw: Any) -> dict[str, Any]:
    async def go() -> dict[str, Any]:
        engine, factory = await _db()
        try:
            for over in claims:
                await _claim(factory, **over)
            if freeze:
                await run_pass(factory, yf, now=now)
            return await read_committee(factory, yf, now=now, **kw)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def test_une_ligne_figee_sert_son_verdict_et_ne_relit_pas_la_source():
    yf = FakeYF()
    data = _read(yf, [{}], freeze=True)
    (entry,) = data["entries"]
    assert entry["state"] == "frozen" and entry["state_reason"] is None
    assert entry["verdict"]["total_return_pct"] == -13.589887
    assert entry["verdict"]["claim_holds"] is False
    assert entry["claim"]["argument"] == "Le minerai recule."
    # Le passage a lu RIO une fois ; la lecture n'y est pas retournée.
    assert yf.symbols == ["RIO"]


def test_une_ligne_tranchable_non_figee_ne_sert_aucun_verdict():
    """La règle trancherait, mais seul le passage du soir fige : pas de rendement."""
    data = _read(FakeYF(), [{}])
    (entry,) = data["entries"]
    assert entry["state"] == "awaiting_pass"
    assert entry["state_reason"] == AWAITING_EVENING_PASS
    assert entry["verdict"] is None
    assert "total_return_pct" not in str(entry["schedule"])
    assert entry["schedule"] == {"base_session": "2026-07-31", "maturity_date": "2026-10-30"}


def test_une_ligne_non_echue_attend_avec_ses_dates():
    data = _read(FakeYF(), [{"horizon_days": 200}])
    (entry,) = data["entries"]
    assert entry["state"] == "pending" and entry["state_reason"] == PENDING_MATURITY
    assert entry["schedule"]["maturity_date"] == "2027-02-16"


def test_une_serie_coupee_est_unresolved_pas_fausse():
    data = _read(FakeYF(closes={date(2026, 7, 31): 94.769}), [{"horizon_days": 30}])
    (entry,) = data["entries"]
    assert entry["state"] == "unresolved"
    assert entry["state_reason"] == "no_session_after_maturity"
    assert entry["verdict"] is None


@pytest.mark.parametrize(
    "yf, reason",
    [(FakeYF(fail=True), SERIES_UNAVAILABLE), (FakeYF(currency=None), CURRENCY_UNKNOWN),
     (None, SERIES_UNAVAILABLE)],
)
def test_ne_pas_pouvoir_regarder_n_est_jamais_attendre(yf, reason):
    data = _read(yf, [{}])
    (entry,) = data["entries"]
    assert entry["state"] == "unknown" and entry["state_reason"] == reason
    assert data["counts"]["pending"] == 0


def test_une_regle_qui_refuse_est_nommee():
    data = _read(FakeYF(), [{"return_basis": "price"}])
    (entry,) = data["entries"]
    assert entry["state"] == "unknown" and entry["state_reason"] == RULE_REFUSED


def test_les_comptes_couvrent_tous_les_etats_et_la_fenetre_dit_la_coupe():
    data = _read(FakeYF(), [{}, {"horizon_days": 200}, {"agent": "x"}], limit=2)
    assert set(data["counts"]) == set(STATES)
    assert sum(data["counts"].values()) == 2
    assert data["window"] == {"limit": 2, "rows_returned": 2, "rows_available": 3,
                              "truncated": True}
    # Plus récente d'abord.
    assert [e["claim"]["id"] for e in data["entries"]] == [3, 2]


def test_les_filtres_et_le_cote_invalide():
    data = _read(FakeYF(), [{}, {"side": "BULL", "comparator": ">=", "threshold": 5.0}],
                 side="BULL")
    assert [e["claim"]["side"] for e in data["entries"]] == ["BULL"]
    assert data["window"]["rows_available"] == 1
    with pytest.raises(ValueError):
        _read(FakeYF(), [], side="LONG")


def test_une_lecture_par_symbole_et_par_requete():
    yf = FakeYF()
    _read(yf, [{}, {"agent": "b"}, {"symbol": "AIXA"}])
    assert yf.symbols == ["AIXA.DE", "RIO"]


def test_build_entry_ne_fabrique_jamais_un_verdict():
    claim = {"id": 1}
    entry = build_entry(claim, None, {"status": "resolved", "claim_holds": True,
                                      "total_return_pct": 12.0, "base_session": None,
                                      "maturity_date": None})
    assert entry["verdict"] is None and entry["state"] == "awaiting_pass"


def test_aucune_route_d_ecriture_sur_le_comite():
    """L'absence de route est la garantie, comme pour le journal du fonds."""
    methods = {m for r in fund_routes.router.routes for m in getattr(r, "methods", ())}
    assert methods <= {"GET", "HEAD"}
    assert "committee" in inspect.getsource(fund_routes)


def test_la_route_sert_store_unreachable_sans_base(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setattr(fund_routes.db_module, "AsyncSessionLocal", None)
    with TestClient(app) as client:
        r = client.get("/api/v1/fund/committee")
    assert r.status_code == 200
    assert r.json()["data"] == {"unavailable_reason": "store_unreachable"}
    with TestClient(app) as client:
        assert client.get("/api/v1/fund/committee?side=LONG").status_code == 422


def test_la_borne_de_la_route_est_celle_que_la_phase_0_mesure():
    """200 lignes figées débordent le plafond MCP même sans argument (Phase 0)."""
    import json
    from pathlib import Path

    mesure = json.loads(Path("docs/phase0/comite-lecture.json").read_text(encoding="utf-8"))
    budget = mesure["argument_budget_by_limit"]
    assert fund_routes._COMMITTEE_MAX_LIMIT == 100
    assert budget["100"]["argument_bytes_per_entry"] > 0
    assert budget["200"]["argument_bytes_per_entry"] < 0
    assert fund_routes._COMMITTEE_DEFAULT_LIMIT == 50


# --- 11c-2c-2 : l'outil MCP qui relaie la route ------------------------------


def _committee_tool(monkeypatch):
    """L'outil enregistré, et la liste des appels qu'il fait au relais."""
    from mcp.server.fastmcp import FastMCP

    import app.mcp_tools_data as module

    calls: list[tuple] = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params, narrow_with))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-comite")
    module.register_discovery(server)
    return server, calls


def test_l_outil_relaie_la_route_sans_transmettre_un_filtre_absent(monkeypatch):
    """`None` partirait en chaîne « None » et filtrerait sur un agent fantôme."""
    server, calls = _committee_tool(monkeypatch)

    asyncio.run(server.call_tool("fund_committee", {}))
    asyncio.run(server.call_tool(
        "fund_committee", {"symbol": "ASML.AS", "agent": "bear-1", "side": "BEAR", "limit": 10},
    ))

    assert calls[0][:2] == ("/api/v1/fund/committee", {"limit": 50})
    assert calls[1][:2] == (
        "/api/v1/fund/committee",
        {"limit": 10, "symbol": "ASML.AS", "agent": "bear-1", "side": "BEAR"},
    )
    # Le plafond MCP se dépasse par l'argument libre : le refus doit dire quoi réduire.
    assert all(narrow == "un `limit` plus petit" for _, _, narrow in calls)


def test_l_outil_a_le_defaut_de_la_route():
    """Deux défauts différents serviraient deux fenêtres pour la même question."""
    from mcp.server.fastmcp import FastMCP

    import app.mcp_tools_data as module

    server = FastMCP("test-comite-schema")
    module.register_discovery(server)
    tool = {t.name: t for t in asyncio.run(server.list_tools())}["fund_committee"]
    props = tool.inputSchema["properties"]
    assert props["limit"]["default"] == fund_routes._COMMITTEE_DEFAULT_LIMIT
    assert tool.inputSchema.get("required", []) == []


def test_la_description_dit_que_seul_frozen_est_un_verdict():
    """C'est la phrase qu'un modèle doit lire AVANT de compter un succès."""
    from mcp.server.fastmcp import FastMCP

    import app.mcp_tools_data as module

    server = FastMCP("test-comite-desc")
    module.register_discovery(server)
    text = {t.name: t for t in asyncio.run(server.list_tools())}["fund_committee"].description
    for needle in ("LECTURE SEULE", "SEUL", "`frozen`", "`awaiting_pass`", "`unknown`",
                   "`pending`", "`unresolved`", "`claim_holds`", "record_claim",
                   "100", "truncated"):
        assert needle in text, needle

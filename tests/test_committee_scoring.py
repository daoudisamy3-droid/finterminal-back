"""Lot 11c-3a — le taux de réussite par agent et par côté.

Les tests purs fixent la convention ; ceux en base passent par le VRAI passage
du soir (`run_pass`) sur le banc de `test_committee_pass.py`, pour vérifier que
seul ce qu'il a figé entre dans un taux.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.services.committee_pass import run_pass
from app.services.committee_scoring import COUNTED_STATE, hit_rate, hit_rates, read_hit_rates
from app.services.fund_scorecard import MIN_CLOSED_FOR_HIT_RATE
from app.services.risk_metrics import REASON_INSUFFICIENT_HISTORY
from tests.test_committee_pass import NOW, FakeYF, _claim, _db


def _settled(agent: str, side: str, holds: bool, n: int) -> list[dict[str, Any]]:
    return [{"agent": agent, "side": side, "claim_holds": holds}] * n


def test_le_seuil_est_celui_du_lot_1_et_vaut_25():
    """Importé, pas recopié : deux seuils pour la même statistique seraient indéfendables."""
    assert MIN_CLOSED_FOR_HIT_RATE == 25


def test_sous_25_soldes_le_taux_est_null_avec_ses_deux_comptes():
    block = hit_rate([True] * 24)
    assert block == {
        "value": None,
        "unavailable_reason": REASON_INSUFFICIENT_HISTORY,
        "observations": 24,
        "observations_required": 25,
    }


def test_a_25_soldes_le_taux_est_servi():
    block = hit_rate([True] * 15 + [False] * 10)
    assert block["value"] == pytest.approx(0.6)
    assert block["unavailable_reason"] is None and block["observations"] == 25


def test_aucun_solde_n_est_pas_un_zero():
    block = hit_rate([])
    assert block["value"] is None and block["observations"] == 0


def test_une_reussite_est_claim_holds_quel_que_soit_le_cote():
    """Le baissier dont le « ≤ −15 % » se vérifie a RÉUSSI : on ne retourne pas le verdict."""
    data = hit_rates(_settled("baissier", "BEAR", True, 25))
    assert data["by_side"]["BEAR"]["value"] == 1.0
    (agent,) = data["by_agent"]
    assert agent["agent"] == "baissier" and agent["by_side"]["BEAR"]["value"] == 1.0
    assert agent["by_side"]["BULL"]["observations"] == 0


def test_par_agent_et_par_cote_les_seuils_se_comptent_separement():
    rows = (_settled("A", "BULL", True, 20) + _settled("A", "BULL", False, 5)
            + _settled("A", "BEAR", False, 10))
    data = hit_rates(rows)
    (agent,) = data["by_agent"]
    assert agent["all"]["value"] == pytest.approx(20 / 35)
    assert agent["by_side"]["BULL"]["value"] == pytest.approx(0.8)
    # 10 soldes baissiers : pas de chiffre, même si l'agent en a 35 au total.
    assert agent["by_side"]["BEAR"]["value"] is None
    assert agent["by_side"]["BEAR"]["observations"] == 10


def test_l_agent_est_la_chaine_inscrite_sans_regroupement():
    """Regrouper par casse serait décider à la place du registre qui est qui."""
    data = hit_rates(_settled("Haussier", "BULL", True, 1) + _settled("haussier", "BULL", True, 1))
    assert [a["agent"] for a in data["by_agent"]] == ["Haussier", "haussier"]


def test_la_convention_est_servie():
    conv = hit_rates([])["convention"]
    assert conv == {"counted_state": "frozen", "success": "claim_holds",
                    "min_settled": 25, "agent_key": "as_recorded"}
    assert COUNTED_STATE == "frozen"


@pytest.mark.parametrize("bad", [None, "true", 1])
def test_une_ligne_sans_verdict_booleen_leve(bad: Any):
    """Une ligne non figée mélangée aux soldes fausserait le taux sans le dire."""
    with pytest.raises(ValueError, match="verdict figé"):
        hit_rates([{"agent": "A", "side": "BULL", "claim_holds": bad}])


def test_un_cote_inconnu_leve():
    with pytest.raises(ValueError, match="BULL ou BEAR"):
        hit_rates([{"agent": "A", "side": "bull", "claim_holds": True}])


def _read(claims: list[dict[str, Any]], *, freeze: bool) -> dict[str, Any]:
    async def go() -> dict[str, Any]:
        engine, factory = await _db()
        try:
            for over in claims:
                await _claim(factory, **over)
            if freeze:
                await run_pass(factory, FakeYF(), now=NOW)
            return await read_hit_rates(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def test_en_base_seul_ce_que_le_passage_a_fige_compte():
    """RIO juillet → octobre 2026 : −13,59 % en total. Le « ≤ −15 % » est faux, le « ≥ −15 % » vrai.

    La troisième affirmation n'est pas échue : elle ne compte ni pour ni contre.
    """
    data = _read([
        {},
        {"agent": "comité · haussier", "side": "BULL", "comparator": ">="},
        {"horizon_days": 200},
    ], freeze=True)
    assert data["overall"]["observations"] == 2
    by_agent = {a["agent"]: a for a in data["by_agent"]}
    assert by_agent["comité · baissier"]["by_side"]["BEAR"]["observations"] == 1
    assert by_agent["comité · haussier"]["by_side"]["BULL"]["observations"] == 1
    # Sous le seuil : pas de chiffre, même pour un 1 sur 1.
    assert by_agent["comité · haussier"]["all"]["value"] is None


def test_en_base_sans_passage_rien_n_est_compte():
    """La règle trancherait déjà, mais rien n'est figé : zéro solde, pas un taux."""
    data = _read([{}], freeze=False)
    assert data["overall"]["observations"] == 0 and data["by_agent"] == []


def test_en_base_le_taux_lit_le_verdict_fige():
    """25 affirmations figées : le chiffre sort, et il vaut ce que le passage a tranché."""
    data = _read([{"agent": "B", "side": "BULL", "comparator": ">="}] * 25, freeze=True)
    (agent,) = data["by_agent"]
    assert agent["by_side"]["BULL"]["value"] == 1.0
    assert data["overall"]["observations"] == 25


def test_sans_base_on_leve():
    with pytest.raises(RuntimeError):
        asyncio.run(read_hit_rates(None))


# --- 11c-3b : la fenêtre servie, la route et l'outil -------------------------


def _three_agents() -> dict[str, Any]:
    return hit_rates(
        _settled("a-peu", "BULL", True, 3)
        + _settled("b-beaucoup", "BEAR", False, 30)
        + _settled("c-moyen", "BULL", True, 10)
    )


def test_la_fenetre_sert_d_abord_l_agent_le_plus_solde():
    """Couper par ordre alphabétique cacherait l'agent qui a le plus de soldes."""
    from app.services.committee_scoring import serve_hit_rates

    data = serve_hit_rates(_three_agents(), agent=None, limit=2)
    assert [a["agent"] for a in data["by_agent"]] == ["b-beaucoup", "c-moyen"]
    assert data["window"] == {"limit": 2, "agents_returned": 2, "agents_available": 3,
                              "truncated": True}


def test_la_fenetre_ne_touche_ni_l_ensemble_ni_les_cotes():
    """Le filtre et la coupe ne portent que sur la liste des agents."""
    from app.services.committee_scoring import serve_hit_rates

    full = _three_agents()
    data = serve_hit_rates(full, agent="a-peu", limit=100)
    assert data["overall"] == full["overall"] and data["by_side"] == full["by_side"]
    assert [a["agent"] for a in data["by_agent"]] == ["a-peu"]
    assert data["filters"] == {"agent": "a-peu"}
    assert data["window"]["truncated"] is False


def test_un_agent_inconnu_rend_une_liste_vide_pas_un_zero():
    from app.services.committee_scoring import serve_hit_rates

    data = serve_hit_rates(_three_agents(), agent="personne", limit=100)
    assert data["by_agent"] == [] and data["window"]["agents_available"] == 0


def test_le_payload_dit_que_les_soldes_ne_sont_pas_independants():
    """C'est la limite écrite au lot 11c-3a : 25 soldes sur une série n'en valent pas 25."""
    from app.services.committee_scoring import serve_hit_rates

    data = serve_hit_rates(hit_rates([]), agent=None, limit=100)
    assert data["independence"]["assumed"] is False
    assert "même" in data["independence"]["note"]
    assert data["convention"]["counted_state"] == "frozen"


def test_la_borne_de_la_route_est_celle_que_la_phase_0_mesure():
    """482 agents de 40 caractères tiennent sous le plafond MCP ; 200 laissent de la marge."""
    import json
    from pathlib import Path

    from app.routes import fund as fund_routes

    mesure = json.loads(Path("docs/phase0/comite-taux.json").read_text(encoding="utf-8"))
    assert mesure["criterion_holds"] is False
    per_agent = mesure["mean_bytes_per_agent_name40"]
    envelope = mesure["envelope_bytes_no_agent"]
    assert envelope + fund_routes._SCORES_MAX_LIMIT * per_agent < mesure["payload_limit_bytes"] / 2
    assert mesure["agents_that_fit_name40"] > fund_routes._SCORES_MAX_LIMIT
    assert fund_routes._SCORES_DEFAULT_LIMIT == 100 and fund_routes._SCORES_MAX_LIMIT == 200


def test_la_route_des_taux_sert_store_unreachable_sans_base(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.routes import fund as fund_routes

    monkeypatch.setattr(fund_routes.db_module, "AsyncSessionLocal", None)
    with TestClient(app) as client:
        r = client.get("/api/v1/fund/committee/scores")
        assert r.status_code == 200
        assert r.json()["data"] == {"unavailable_reason": "store_unreachable"}
        assert client.get("/api/v1/fund/committee/scores?limit=201").status_code == 422
        assert client.get("/api/v1/fund/committee/scores?limit=0").status_code == 422


def test_la_route_des_taux_lit_les_verdicts_figes(monkeypatch):
    """Bout à bout : passage du soir, puis la route — seul le figé est compté."""
    from app.routes import fund as fund_routes

    async def go() -> dict[str, Any]:
        _, factory = await _db()
        await _claim(factory, agent="baissier")
        await _claim(factory, agent="baissier", horizon_days=4000)  # non échue
        await run_pass(factory, FakeYF(), now=NOW)
        monkeypatch.setattr(fund_routes.db_module, "AsyncSessionLocal", factory)
        return await fund_routes.get_fund_committee_scores(agent=None, limit=100)

    body = asyncio.run(go())
    assert body["source"] == "committee_verdict"
    data = body["data"]
    assert data["overall"]["observations"] == 1 and data["overall"]["value"] is None
    assert [a["agent"] for a in data["by_agent"]] == ["baissier"]


def _scores_tool(monkeypatch):
    from mcp.server.fastmcp import FastMCP

    import app.mcp_tools_data as module

    calls: list[tuple] = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params, narrow_with))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-taux")
    module.register_discovery(server)
    return server, calls


def test_l_outil_des_taux_relaie_la_route_sans_filtre_absent(monkeypatch):
    server, calls = _scores_tool(monkeypatch)
    asyncio.run(server.call_tool("fund_committee_scores", {}))
    asyncio.run(server.call_tool("fund_committee_scores", {"agent": "baissier", "limit": 5}))
    assert calls[0][:2] == ("/api/v1/fund/committee/scores", {"limit": 100})
    assert calls[1][:2] == ("/api/v1/fund/committee/scores", {"limit": 5, "agent": "baissier"})
    assert all(n == "un `limit` plus petit ou le filtre `agent`" for _, _, n in calls)


def test_l_outil_des_taux_a_le_defaut_de_la_route_et_dit_ses_limites():
    from mcp.server.fastmcp import FastMCP

    import app.mcp_tools_data as module
    from app.routes import fund as fund_routes

    server = FastMCP("test-taux-schema")
    module.register_discovery(server)
    tool = {t.name: t for t in asyncio.run(server.list_tools())}["fund_committee_scores"]
    assert tool.inputSchema["properties"]["limit"]["default"] == fund_routes._SCORES_DEFAULT_LIMIT
    assert tool.inputSchema.get("required", []) == []
    for needle in ("LECTURE SEULE", "`frozen`", "`unresolved`", "25", "`claim_holds`",
                   "indépendant", "truncated", "200"):
        assert needle in tool.description, needle

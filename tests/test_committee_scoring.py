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

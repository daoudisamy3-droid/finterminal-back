"""Lot 11c-3c-1b — le classement du comité par Bradley-Terry, décisives seules.

Le module pur se juge sur des parties simulées à forces connues, graine fixe,
et contre l'ajustement de la Phase 0 (`scripts/measure_comite_nul`) à deux
agents. La lecture en base passe par un moteur `sqlite+aiosqlite` en mémoire,
les vraies tables et leurs vraies contraintes.
"""

from __future__ import annotations

import asyncio
import math
import random
from datetime import date
from typing import Any

import pytest
from sqlalchemy import insert

from app.db.models import CommitteeClaimDraw, CommitteeDraw, CommitteeVerdict
from app.services.committee_ranking import (
    MIN_GAMES_PER_AGENT,
    NO_DECISIVE_GAME,
    NOT_CONNECTED,
    NOT_IDENTIFIED,
    TOO_FEW_AGENTS,
    fit_bradley_terry,
    games_from_links,
    rank,
    read_ranking,
)
from app.services.risk_metrics import REASON_INSUFFICIENT_HISTORY
from scripts.measure_comite_nul import _fit_logistic
from tests.test_committee_pass import _claim, _db

SIDE = math.log(0.72 / 0.28)  # le terme de côté de la Phase 0, case 3m_pm10


def _simulate(theta: dict[str, float], pairs: list[tuple[str, str]], n: int,
              seed: int, draw_share: float = 0.375) -> list[dict[str, Any]]:
    """`n` tirages par paire, pièce à ½, nul indépendant de la force (monde 1 de la Phase 0)."""
    rng = random.Random(seed)
    games = []
    for a, b in pairs:
        for _ in range(n):
            bull, bear = (a, b) if rng.random() < 0.5 else (b, a)
            if rng.random() < draw_share:
                winner = None
            else:
                p = 1.0 / (1.0 + math.exp(-(SIDE + theta[bull] - theta[bear])))
                winner = "BULL" if rng.random() < p else "BEAR"
            games.append({"bull": bull, "bear": bear, "winner": winner})
    return games


def _by_agent(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {a["agent"]: a for a in result["by_agent"]}


# --- Le seuil -----------------------------------------------------------------


def test_le_seuil_est_celui_mesure_en_phase_0_et_vaut_100():
    """91,4 % de signe juste à 100 tirages, 79,0 % à 50 : `docs/phase0/comite-nul.md` §3."""
    assert MIN_GAMES_PER_AGENT == 100


# --- Les parties --------------------------------------------------------------


def _link(draw_id: int, side: str, agent: str, holds: bool,
          base: date = date(2026, 7, 31), end: date = date(2026, 10, 30)) -> dict[str, Any]:
    return {"draw_id": draw_id, "side": side, "agent": agent, "claim_holds": holds,
            "base_session": base, "end_session": end}


def test_une_partie_exige_les_deux_cotes_figes_sur_la_meme_fenetre():
    played = games_from_links([
        _link(1, "BULL", "A", True), _link(1, "BEAR", "B", False),       # A gagne
        _link(2, "BULL", "B", True), _link(2, "BEAR", "A", True),        # nul : les deux tiennent
        _link(3, "BULL", "A", False), _link(3, "BEAR", "B", False),      # nul : aucune
        _link(4, "BULL", "A", True),                                     # baissier pas figé
        _link(5, "BULL", "A", True),
        _link(5, "BEAR", "B", False, base=date(2026, 8, 3)),             # autre séance de base
    ])
    assert [(g["draw_id"], g["winner"]) for g in played["games"]] == [
        (1, "BULL"), (2, None), (3, None),
    ]
    assert played["not_played"] == {"one_side_frozen": 1, "window_mismatch": 1}


def test_deux_affirmations_du_meme_cote_pour_un_tirage_levent():
    """Le schéma l'interdit (UNIQUE draw_id, side) : en recevoir deux est un mélange de lignes."""
    with pytest.raises(ValueError):
        games_from_links([_link(1, "BULL", "A", True), _link(1, "BULL", "B", False)])


def test_un_verdict_non_fige_leve():
    with pytest.raises(ValueError):
        games_from_links([{**_link(1, "BULL", "A", True), "claim_holds": None}])


# --- L'ajustement -------------------------------------------------------------


def test_a_deux_agents_l_ecart_est_celui_de_la_phase_0():
    """Même vraisemblance que `_fit_logistic` (x = +1 si A est haussier) : même δ̂."""
    games = _simulate({"A": 0.2, "B": -0.2}, [("A", "B")], 300, seed=1)
    decisive = [(g["bull"], g["bear"], g["winner"] == "BULL") for g in games if g["winner"]]
    fit = fit_bradley_terry(decisive, ["A", "B"])
    rows = [(1 if bull == "A" else -1, 1.0 if won else 0.0) for bull, _, won in decisive]
    delta = _fit_logistic(rows)
    assert fit["strength"]["A"] - fit["strength"]["B"] == pytest.approx(delta, abs=1e-8)
    assert fit["strength"]["A"] + fit["strength"]["B"] == pytest.approx(0.0, abs=1e-12)


def test_a_trois_agents_les_forces_connues_sont_retrouvees():
    """θ = (+0,4 ; 0 ; −0,4), 2 000 tirages par paire : chaque force à moins de 2,5 erreurs-types."""
    theta = {"A": 0.4, "B": 0.0, "C": -0.4}
    games = _simulate(theta, [("A", "B"), ("B", "C"), ("A", "C")], 2000, seed=20261115)
    result = rank(games)
    assert result["fit"]["unavailable_reason"] is None
    assert result["fit"]["side_advantage"] == pytest.approx(SIDE, abs=0.1)
    agents = _by_agent(result)
    for name, true in theta.items():
        s = agents[name]["strength"]
        assert abs(s["value"] - true) < 2.5 * s["standard_error"], name
    assert sum(agents[n]["strength"]["value"] for n in theta) == pytest.approx(0.0, abs=1e-9)


def test_le_terme_de_cote_n_est_pas_lu_comme_une_force():
    """Forces égales, haussier gagnant 72 % : aucun agent ne se détache, `s` porte le marché."""
    games = _simulate({"A": 0.0, "B": 0.0, "C": 0.0}, [("A", "B"), ("B", "C"), ("A", "C")],
                      2000, seed=7)
    result = rank(games)
    for a in result["by_agent"]:
        assert abs(a["strength"]["value"]) < 2.5 * a["strength"]["standard_error"]
    assert result["fit"]["side_advantage"] > 0.7


# --- Les comptes et les nuls --------------------------------------------------


def test_les_nuls_sont_comptes_a_part_et_n_entrent_pas_dans_la_force():
    games = _simulate({"A": 0.3, "B": -0.3}, [("A", "B")], 400, seed=3)
    with_draws = rank(games)
    without = rank([g for g in games if g["winner"]])
    a1, a2 = _by_agent(with_draws)["A"], _by_agent(without)["A"]
    assert a1["strength"]["value"] == pytest.approx(a2["strength"]["value"], abs=1e-12)
    assert a1["draws"] > 0 and a2["draws"] == 0
    assert a1["games"] == a1["wins"] + a1["losses"] + a1["draws"] == 400
    assert a1["as_bull"] + a1["as_bear"] == a1["games"]
    assert with_draws["games"]["draws"] == a1["draws"]


def test_sous_100_parties_la_force_est_null_avec_ses_deux_comptes():
    """C n'a joué que 60 parties : ajusté (il sert l'échelle des autres), pas servi."""
    games = (_simulate({"A": 0.2, "B": -0.2}, [("A", "B")], 300, seed=4)
             + _simulate({"A": 0.2, "C": 0.0}, [("A", "C")], 30, seed=5)
             + _simulate({"B": -0.2, "C": 0.0}, [("B", "C")], 30, seed=6))
    result = rank(games)
    c = _by_agent(result)["C"]["strength"]
    assert c == {
        "value": None,
        "unavailable_reason": REASON_INSUFFICIENT_HISTORY,
        "observations": 60,
        "observations_required": 100,
        "standard_error": None,
    }
    assert result["fit"]["agents_fitted"] == 3
    assert _by_agent(result)["A"]["strength"]["value"] is not None


# --- Les null nommés ----------------------------------------------------------


def test_un_seul_agent_ou_aucune_partie_rend_too_few_agents():
    assert rank([])["fit"]["unavailable_reason"] == TOO_FEW_AGENTS
    only_draws = [{"bull": "A", "bear": "B", "winner": None}] * 150
    result = rank(only_draws)
    assert result["fit"]["unavailable_reason"] == TOO_FEW_AGENTS
    assert _by_agent(result)["A"]["strength"]["unavailable_reason"] == NO_DECISIVE_GAME


def test_deux_groupes_sans_partie_commune_ne_sont_pas_classes():
    """Une somme nulle mettrait de force sur une même échelle des agents jamais confrontés."""
    games = (_simulate({"A": 0.2, "B": -0.2}, [("A", "B")], 200, seed=8)
             + _simulate({"C": 0.2, "D": -0.2}, [("C", "D")], 200, seed=9))
    result = rank(games)
    assert result["fit"]["unavailable_reason"] == NOT_CONNECTED
    assert result["fit"]["components"] == 2
    assert all(a["strength"]["value"] is None for a in result["by_agent"])
    assert all(a["strength"]["unavailable_reason"] == NOT_CONNECTED for a in result["by_agent"])


def test_un_agent_qui_a_tout_gagne_n_a_pas_de_force_finie():
    """Séparation complète : l'estimateur diverge, `null` nommé, jamais une force bornée."""
    games = ([{"bull": "A", "bear": "B", "winner": "BULL"}] * 60
             + [{"bull": "B", "bear": "A", "winner": "BEAR"}] * 60)
    result = rank(games)
    assert result["fit"]["unavailable_reason"] == NOT_IDENTIFIED
    assert result["fit"]["side_advantage"] is None
    assert _by_agent(result)["A"]["strength"]["value"] is None


def test_un_cote_qui_a_tout_gagne_n_est_pas_identifiable():
    """Le haussier gagne toujours : `s` diverge, et avec lui tout l'ajustement."""
    games = ([{"bull": "A", "bear": "B", "winner": "BULL"}] * 70
             + [{"bull": "B", "bear": "A", "winner": "BULL"}] * 70)
    assert rank(games)["fit"]["unavailable_reason"] == NOT_IDENTIFIED


def test_un_agent_qui_n_a_joue_qu_un_cote_n_est_pas_identifiable():
    """A toujours haussier contre B : θ_A − θ_B et `s` se confondent (§11c-3c, point 4)."""
    games = ([{"bull": "A", "bear": "B", "winner": "BULL"}] * 80
             + [{"bull": "A", "bear": "B", "winner": "BEAR"}] * 40)
    assert rank(games)["fit"]["unavailable_reason"] == NOT_IDENTIFIED


# --- La lecture en base -------------------------------------------------------


async def _draw(factory: Any, bull: str, bear: str) -> int:
    a, b = sorted((bull, bear))
    async with factory() as session:
        result = await session.execute(insert(CommitteeDraw).values(
            symbol="RIO", agent_a=a, agent_b=b, bull_agent=bull, horizon_days=91,
            method="secrets.randbelow(2)"))
        await session.commit()
        return result.inserted_primary_key[0]


async def _play(factory: Any, draw_id: int, side: str, agent: str, holds: bool | None,
                linked: bool = True) -> None:
    claim_id = await _claim(factory, agent=agent, side=side)
    async with factory() as session:
        if linked:
            await session.execute(insert(CommitteeClaimDraw).values(
                claim_id=claim_id, draw_id=draw_id, side=side))
        if holds is not None:
            await session.execute(insert(CommitteeVerdict).values(
                claim_id=claim_id, rule="r", evaluated_at="maturity_session",
                base_session=date(2026, 7, 31), base_close=94.769,
                maturity_date=date(2026, 10, 30), end_session=date(2026, 10, 30),
                end_close=81.89, total_return_pct=-13.59, claim_holds=holds,
                series_source="yfinance", adjustment_rule="source_adj_close"))
        await session.commit()


def test_en_base_seuls_les_tirages_figes_des_deux_cotes_jouent():
    async def go() -> dict[str, Any]:
        engine, factory = await _db()
        try:
            d1 = await _draw(factory, "A", "B")
            await _play(factory, d1, "BULL", "A", True)
            await _play(factory, d1, "BEAR", "B", False)
            d2 = await _draw(factory, "B", "A")
            await _play(factory, d2, "BULL", "B", True)
            await _play(factory, d2, "BEAR", "A", None)      # pas encore figé
            await _play(factory, 0, "BULL", "C", True, linked=False)  # sans tirage
            return await read_ranking(factory)
        finally:
            await engine.dispose()

    result = asyncio.run(go())
    assert result["games"]["played"] == 1 and result["games"]["decisive"] == 1
    assert result["games"]["not_played"] == {"one_side_frozen": 1, "window_mismatch": 0}
    agents = _by_agent(result)
    assert set(agents) == {"A", "B"}
    assert agents["A"]["wins"] == 1 and agents["B"]["losses"] == 1
    # Une partie : séparation complète, et sous le seuil de toute façon.
    assert result["fit"]["unavailable_reason"] == NOT_IDENTIFIED


def test_sans_base_on_leve():
    with pytest.raises(RuntimeError):
        asyncio.run(read_ranking(None))

"""Lot 15-1 — la porte de limites du portefeuille fictif.

Les règles viennent de la décision de Daoudi sur `#714`, transcrite dans
`docs/phase0/porte-limites.md` §7 : valeur du fonds = positions + liquidités,
capital fictif de 10 000 €, contrôle APRÈS l'achat frais de 1 % compris,
ligne ≤ 20 %, secteur ≤ 40 %, une dérive bloque l'achat sans forcer la vente,
le −15 % est un stop par ligne depuis le prix d'entrée.
"""

from __future__ import annotations

import pytest

from app.services import fund_limits
from app.services.fund_limits import (
    BLOCK,
    LIMITS,
    PASS,
    REVIEW,
    STATE_ALLOWED,
    STATE_REDUCING,
    check_proposal,
    fund_snapshot,
)
from app.services.order_ticket import FEE_LIMIT_RATIO

FEE = 0.9971  # frais observé de la fiche d'ordre, Phase 0 §4


def _buy(symbol: str, amount: float = 1000.0) -> dict:
    return {"symbol": symbol, "action": "BUY", "notional_eur": amount}


def _book(*lines: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Trois tables à partir de lignes décrites en clair.

    Chaque ligne : `symbol`, `amount`, et au choix `pending` (pas d'entrée),
    `value` (dernière valorisation, en EUR), `close`/`entry` (cours natifs,
    pour le stop), `exit_proceeds` (ligne soldée : quantité 1 au prix donné).

    **Une ligne soldée porte AUSSI la valorisation de sa séance de sortie**
    (D275), comme en production : `_resolve_exit` et `_append_valuation`
    tournent dans le même passage du job, donc une sortie posée sans sa
    valorisation n'existe pas. C'est dans cette marque que le produit se lit
    désormais, le recalculer croisant une quantité gelée à l'entrée avec un
    prix de sortie rétro-ajusté. `exit_sans_marque` rejoue à dessein le cas
    où elle manque.
    """
    proposals, positions, valuations = [], [], []
    for i, line in enumerate(lines, 1):
        proposals.append({"id": i, "symbol": line["symbol"], "notional_eur": line["amount"]})
        position = {
            "id": i,
            "proposal_id": i,
            "symbol": line["symbol"],
            "entry_price": None if line.get("pending") else line.get("entry", 100.0),
            "quantity": None if line.get("pending") else 1.0,
            "exit_price": None,
            "exit_fx_rate_to_eur": None,
        }
        if "exit_proceeds" in line:
            position["exit_price"] = line["exit_proceeds"]
            position["exit_fx_rate_to_eur"] = 1.0
        positions.append(position)
        if "value" in line:
            valuations.append(
                {
                    "position_id": i,
                    "session_date": "2026-11-27",
                    "value_eur": line["value"],
                    "close_native": line.get("close", 100.0),
                }
            )
        elif "exit_proceeds" in line and not line.get("exit_sans_marque"):
            valuations.append(
                {
                    "position_id": i,
                    "session_date": "2026-11-28",
                    "value_eur": line["exit_proceeds"],
                    "cost_eur": line["amount"],
                    "close_native": line["exit_proceeds"],
                }
            )
    return proposals, positions, valuations


def _snap(*lines: dict) -> dict:
    return fund_snapshot(*_book(*lines))


def _codes(result: dict) -> set[str]:
    return {r["code"] for r in result["reasons"]}


# --- Le fichier de limites ---------------------------------------------------------


def test_le_fichier_de_limites_porte_la_decision_de_714_et_ne_se_modifie_pas():
    assert LIMITS["starting_capital_eur"] == 10_000.0
    assert LIMITS["max_line_weight"] == 0.20
    assert LIMITS["max_sector_weight"] == 0.40
    assert LIMITS["assumed_fee_rate"] == 0.01
    assert LIMITS["stop_loss"] == -0.15
    with pytest.raises(TypeError):
        LIMITS["max_line_weight"] = 0.5  # type: ignore[index]


def test_le_seuil_de_frais_est_celui_de_la_fiche_d_ordre():
    """Deux seuils de 1 % qui divergeraient diraient deux choses du même ordre."""
    assert LIMITS["fee_review_ratio"] == FEE_LIMIT_RATIO


# --- La valeur du fonds -------------------------------------------------------------


def test_un_fonds_neuf_vaut_son_capital_en_liquidites():
    snap = _snap()
    assert snap["cash_eur"] == 10_000.0
    assert snap["value_eur"] == 10_000.0
    assert snap["exposure_eur"] == {}


def test_un_achat_retire_son_montant_et_un_pour_cent_des_liquidites():
    snap = _snap({"symbol": "MPWR", "amount": 1000.0, "value": 1100.0})
    assert snap["cash_eur"] == pytest.approx(8990.0)
    assert snap["value_eur"] == pytest.approx(8990.0 + 1100.0)  # au prix du marché


def test_une_ligne_en_attente_d_entree_vaut_son_montant():
    """À l'entrée, quantité × prix = montant par construction de `quantity_for`."""
    snap = _snap({"symbol": "MPWR", "amount": 1000.0, "pending": True})
    assert snap["exposure_eur"] == {"MPWR": 1000.0}
    assert snap["value_eur"] == pytest.approx(9990.0)


def test_une_ligne_soldee_rend_son_produit_aux_liquidites_moins_son_frais():
    """`#1317` : 1 % du montant vendu, 12 € sur 1 200 €."""
    snap = _snap({"symbol": "MPWR", "amount": 1000.0, "exit_proceeds": 1200.0})
    assert snap["exposure_eur"] == {}
    assert snap["cash_eur"] == pytest.approx(10_000.0 - 1010.0 + 1200.0 - 12.0)


def test_une_ligne_ouverte_sans_valorisation_rend_la_valeur_INCONNUE_et_pas_partielle():
    snap = _snap(
        {"symbol": "MPWR", "amount": 1000.0, "value": 1000.0},
        {"symbol": "EOG", "amount": 1000.0},
    )
    assert snap["value_eur"] is None
    assert [u["symbol"] for u in snap["unvalued"]] == ["EOG"]


def test_le_stop_se_mesure_depuis_le_prix_d_entree_en_devise_de_cotation():
    snap = _snap(
        {"symbol": "MPWR", "amount": 1000.0, "value": 850.0, "entry": 100.0, "close": 85.0},
        {"symbol": "EOG", "amount": 1000.0, "value": 860.0, "entry": 100.0, "close": 86.0},
    )
    assert [s["symbol"] for s in snap["stops_hit"]] == ["MPWR"]
    assert snap["stops_hit"][0]["return_since_entry"] == pytest.approx(-0.15)


# --- La porte -----------------------------------------------------------------------


def test_un_BUY_au_montant_par_defaut_sur_un_fonds_neuf_PASSE():
    result = check_proposal(_buy("MPWR"), _snap(), {"MPWR": "Technology"}, FEE)
    assert result["verdict"] == PASS
    assert result["reasons"] == []
    assert result["weights"]["line_after"] == pytest.approx(1000.0 / 9990.0)
    assert result["state"] == STATE_ALLOWED


def test_la_ligne_se_juge_APRES_l_achat_frais_compris():
    """1 996 € passe, 1 997 € non : A ≤ 0,20 × (10 000 − 0,01 A)."""
    sectors = {"MPWR": "Technology"}
    assert check_proposal(_buy("MPWR", 1996.0), _snap(), sectors, FEE)["verdict"] == PASS
    blocked = check_proposal(_buy("MPWR", 1997.0), _snap(), sectors, FEE)
    assert blocked["verdict"] == BLOCK
    assert _codes(blocked) == {"line_limit"}


def test_la_ligne_compte_toutes_les_positions_du_meme_symbole():
    snap = _snap({"symbol": "MPWR", "amount": 1000.0, "value": 1000.0})
    result = check_proposal(_buy("MPWR", 1000.0), snap, {"MPWR": "Technology"}, FEE)
    assert result["weights"]["line_before"] == pytest.approx(1000.0 / 9990.0)
    assert result["weights"]["line_after"] == pytest.approx(2000.0 / 9980.0)
    assert result["verdict"] == BLOCK  # 20,04 %


def test_le_secteur_au_dela_de_40_pour_cent_BLOQUE():
    snap = _snap(
        {"symbol": "A", "amount": 1500.0, "value": 1500.0},
        {"symbol": "B", "amount": 1500.0, "value": 1500.0},
    )
    sectors = {"A": "Energy", "B": "Energy", "C": "Energy"}
    result = check_proposal(_buy("C", 1000.0), snap, sectors, FEE)
    assert result["verdict"] == BLOCK
    assert _codes(result) == {"sector_limit"}
    assert result["weights"]["sector_after"] == pytest.approx(4000.0 / (10_000.0 - 30.0 - 10.0))


def test_les_liquidites_insuffisantes_BLOQUENT_le_fonds_n_emprunte_pas():
    lines = [{"symbol": f"S{i}", "amount": 1000.0, "value": 1000.0} for i in range(9)]
    sectors = {f"S{i}": f"secteur {i}" for i in range(10)}
    result = check_proposal(_buy("S9"), _snap(*lines), sectors, FEE)
    assert result["verdict"] == BLOCK
    assert "insufficient_cash" in _codes(result)
    assert result["weights"]["cash_after_eur"] == pytest.approx(910.0 - 1010.0)


def test_une_ligne_qui_a_monte_au_dela_de_20_pour_cent_passe_en_REDUCING_sans_vente():
    snap = _snap({"symbol": "MPWR", "amount": 1000.0, "value": 4000.0})
    sectors = {"MPWR": "Technology", "EOG": "Energy"}
    on_it = check_proposal(_buy("MPWR", 10.0), snap, sectors, FEE)
    assert on_it["state"] == STATE_REDUCING
    assert on_it["verdict"] == BLOCK
    assert "line_over_limit_by_drift" in _codes(on_it)
    # Une autre ligne reste achetable : la dérive ne bloque que la ligne qui a monté.
    other = check_proposal(_buy("EOG"), snap, sectors, FEE)
    assert other["verdict"] == PASS
    assert other["state"] == STATE_REDUCING
    # Et une sortie passe toujours.
    exit_ = check_proposal({"symbol": "MPWR", "action": "EXIT"}, snap, sectors, FEE)
    assert exit_["verdict"] == PASS


def test_un_EXIT_passe_toujours_meme_quand_le_fonds_est_illisible():
    snap = _snap({"symbol": "MPWR", "amount": 1000.0})
    result = check_proposal({"symbol": "MPWR", "action": "EXIT"}, snap, {}, None)
    assert result["verdict"] == PASS
    assert result["reasons"] == []


def test_une_valeur_de_fonds_inconnue_donne_REVIEW_et_aucun_poids():
    snap = _snap({"symbol": "MPWR", "amount": 1000.0})
    result = check_proposal(_buy("EOG"), snap, {"EOG": "Energy", "MPWR": "Tech"}, FEE)
    assert result["verdict"] == REVIEW
    assert "fund_value_unknown" in _codes(result)
    assert result["weights"] is None
    assert result["state"] is None


def test_un_titre_sans_secteur_ne_passe_pas_la_limite_de_secteur_en_silence():
    result = check_proposal(_buy("MPWR"), _snap(), {"MPWR": None}, FEE)
    assert result["verdict"] == REVIEW
    assert _codes(result) == {"sector_unknown"}
    assert result["weights"]["sector_after"] is None


def test_une_ligne_detenue_sans_secteur_rend_le_secteur_illisible():
    snap = _snap({"symbol": "X", "amount": 1000.0, "value": 1000.0})
    result = check_proposal(_buy("MPWR"), snap, {"MPWR": "Technology", "X": None}, FEE)
    assert result["verdict"] == REVIEW
    assert _codes(result) == {"sector_unknown"}


def test_un_BUY_sur_une_ligne_a_son_stop_passe_en_REVIEW():
    snap = _snap(
        {"symbol": "MPWR", "amount": 1000.0, "value": 800.0, "entry": 100.0, "close": 80.0}
    )
    result = check_proposal(_buy("MPWR", 500.0), snap, {"MPWR": "Technology"}, FEE)
    assert result["verdict"] == REVIEW
    assert _codes(result) == {"stop_loss_hit"}


def test_des_frais_observes_au_dessus_de_1_pour_cent_donnent_REVIEW_jamais_BLOCK():
    result = check_proposal(_buy("MPWR", 99.0), _snap(), {"MPWR": "Technology"}, FEE)
    assert result["verdict"] == REVIEW
    assert _codes(result) == {"fee_over_limit"}
    assert check_proposal(_buy("MPWR", 100.0), _snap(), {"MPWR": "Technology"}, FEE)[
        "verdict"
    ] == PASS


def test_un_frais_inconnu_n_est_pas_un_frais_nul():
    result = check_proposal(_buy("MPWR"), _snap(), {"MPWR": "Technology"}, None)
    assert result["verdict"] == REVIEW
    assert _codes(result) == {"fee_unknown"}


def test_BLOCK_l_emporte_sur_REVIEW():
    result = check_proposal(_buy("MPWR", 5000.0), _snap(), {"MPWR": None}, None)
    assert result["verdict"] == BLOCK
    assert {"line_limit", "sector_unknown", "fee_unknown"} <= _codes(result)


def test_HALTED_n_est_jamais_rendu():
    """Son seul déclencheur, le −15 % du livre, est devenu un stop par ligne (#714)."""
    assert not hasattr(fund_limits, "STATE_HALTED")


def test_le_rejeu_de_la_phase_0_donne_neuf_sur_dix():
    """Le dernier bloc de `scripts.measure_porte_limites`, par le module servi."""
    proposals: list[dict] = []
    positions: list[dict] = []
    sectors = {f"T{i}": f"S{i // 2}" for i in range(10)}
    verdicts = []
    for i in range(10):
        snap = fund_snapshot(proposals, positions, [])
        result = check_proposal(_buy(f"T{i}"), snap, sectors, FEE)
        verdicts.append(result["verdict"])
        if result["verdict"] != BLOCK:
            proposals.append({"id": i + 1, "symbol": f"T{i}", "notional_eur": 1000.0})
            positions.append(
                {"id": i + 1, "proposal_id": i + 1, "symbol": f"T{i}",
                 "entry_price": None, "exit_price": None}
            )
    assert verdicts == [PASS] * 9 + [BLOCK]

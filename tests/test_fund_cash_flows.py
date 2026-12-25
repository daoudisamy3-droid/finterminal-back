"""R114 / P10-2 — la trésorerie du livre : flux signés, et l'asymétrie des frais.

**La prémisse du lot était fausse, et ces tests l'épinglent.** `p10-specs.md`
affirme que « le livre n'a pas de trésorerie », sur la foi d'un `grep` fait sur
`fund_book.py` et `fund_journal.py` — deux fichiers dont `fund_limits.py` ne
faisait pas partie, alors que c'est là qu'elle vit. Mesures :
`docs/phase0/tresorerie-livre.md`.

Ce que ce fichier verrouille : la trésorerie existe et vaut le capital sur un
livre vide, un achat non couvert est déjà refusé en BLOCK, le solde n'est
JAMAIS stocké, chaque opération porte son impact SIGNÉ, et l'aller-retour
prélève **deux** frais, un par jambe, chacun sur le montant de son ordre —
décision de Daoudi au ticket `#1317` (2026-12-22), qui ferme la dette D241 :
R114 avait mesuré qu'il n'en prélevait qu'un.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

import pytest

from app.db import models
from app.services.fund_limits import (
    BLOCK,
    LIMITS,
    check_proposal,
    fund_snapshot,
)

CAPITAL = LIMITS["starting_capital_eur"]
FEE = LIMITS["assumed_fee_rate"]


def _livre(notional: float, *, solde: bool, prix_sortie: float = 100.0):
    proposals: list[dict[str, Any]] = [
        {"id": 1, "symbol": "EOG", "notional_eur": notional, "action": "ENTRY"}
    ]
    position: dict[str, Any] = {
        "id": 1,
        "proposal_id": 1,
        "symbol": "EOG",
        "quote_symbol": "EOG",
        "currency": "USD",
        "entry_date": date(2026, 12, 1),
        "entry_price": 100.0,
        "entry_fx_rate_to_eur": 1.0,
        "quantity": notional / 100.0,
        "entry_resolved_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
    }
    valuations = [
        {
            "id": 1,
            "position_id": 1,
            "session_date": date(2026, 12, 18),
            "close_native": prix_sortie,
            "currency": "USD",
            "fx_rate_to_eur": 1.0,
            "value_eur": prix_sortie * (notional / 100.0),
        }
    ]
    if solde:
        position.update(
            exit_proposal_id=2,
            exit_date=date(2026, 12, 18),
            exit_price=prix_sortie,
            exit_fx_rate_to_eur=1.0,
            exit_resolved_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
        )
        proposals.append(
            {"id": 2, "symbol": "EOG", "notional_eur": notional, "action": "EXIT"}
        )
    return proposals, [position], valuations


# ---------------------------------------------------------------------------
# La prémisse : ce qui EXISTE déjà
# ---------------------------------------------------------------------------


def test_an_empty_book_has_a_cash_balance_and_it_IS_the_capital():
    s = fund_snapshot([], [], [])
    assert s["cash_eur"] == CAPITAL
    assert s["capital_eur"] == CAPITAL
    assert s["cash_flows"] == []


def test_an_uncovered_purchase_is_ALREADY_blocked_on_cash():
    """S1 demande ce refus, et il était déjà là — codé `insufficient_cash`."""
    verdict = check_proposal(
        {"symbol": "EOG", "notional_eur": CAPITAL * 2, "action": "ENTRY"},
        fund_snapshot([], [], []),
        {"EOG": "Energy"},
        None,
    )
    assert verdict["verdict"] == BLOCK
    assert "insufficient_cash" in [r["code"] for r in verdict["reasons"]]


def test_NO_table_of_the_book_stores_a_balance():
    """Le solde est DÉRIVÉ, comme `position_status` et le PRU du portefeuille
    réel. Un solde stocké serait faux dès l'écriture suivante."""
    suspects = [
        f"{t}.{c.name}"
        for t in ("FundProposal", "FundPosition", "FundValuation", "FundRefusal")
        for c in getattr(models, t).__table__.columns
        if any(m in c.name.lower() for m in ("cash", "solde", "balance", "liquid"))
    ]
    assert suspects == []


# ---------------------------------------------------------------------------
# C1 — le solde est la somme de ses flux, et les trois termes sont servis
# ---------------------------------------------------------------------------


def test_the_cash_is_exactly_the_capital_plus_the_sum_of_its_flows():
    props, pos, vals = _livre(1000.0, solde=False)
    s = fund_snapshot(props, pos, vals)
    assert s["cash_reconciles"] is True
    assert s["cash_eur"] == pytest.approx(CAPITAL + s["cash_flows_total_eur"], abs=1e-9)


def test_an_entry_carries_a_NEGATIVE_impact_and_names_its_fee():
    props, pos, vals = _livre(1000.0, solde=False)
    flux = fund_snapshot(props, pos, vals)["cash_flows"]
    assert len(flux) == 1
    assert flux[0]["kind"] == "entry"
    assert flux[0]["cash_impact_eur"] == pytest.approx(-1010.0)
    assert flux[0]["fee_eur"] == pytest.approx(10.0)
    assert flux[0]["cash_impact_eur"] < 0, "un achat SORT de la tresorerie"


def test_an_exit_carries_a_POSITIVE_impact_NET_of_its_own_fee():
    props, pos, vals = _livre(1000.0, solde=True)
    flux = fund_snapshot(props, pos, vals)["cash_flows"]
    sortie = next(f for f in flux if f["kind"] == "exit")
    assert sortie["notional_eur"] == pytest.approx(1000.0), "le montant de l'ordre de vente"
    assert sortie["fee_eur"] == pytest.approx(10.0)
    assert sortie["cash_impact_eur"] == pytest.approx(990.0)
    assert sortie["cash_impact_eur"] > 0


def test_INVERTING_a_sign_still_reconciles_which_is_why_the_sign_is_tested():
    """Un signe faux referme la somme tout aussi bien — leçon de R115.

    On ne peut donc pas se fier au rapprochement pour attraper une inversion :
    c'est le SIGNE lui-même qu'il faut éprouver, et c'est ce que font les deux
    tests ci-dessus.
    """
    props, pos, vals = _livre(1000.0, solde=True)
    flux = fund_snapshot(props, pos, vals)["cash_flows"]
    inverses = [-f["cash_impact_eur"] for f in flux]
    assert sum(inverses) == pytest.approx(-sum(f["cash_impact_eur"] for f in flux))
    # Et la somme inversée referme une AUTRE trésorerie, parfaitement cohérente.
    assert CAPITAL + sum(inverses) != pytest.approx(CAPITAL + sum(
        f["cash_impact_eur"] for f in flux
    ))


# ---------------------------------------------------------------------------
# Les frais aux deux jambes (`#1317`), et la convention SERVIE
# ---------------------------------------------------------------------------


def test_a_FLAT_round_trip_costs_TWO_fees_one_per_leg():
    """La mesure de R114 retournée : 10,00 € prélevés sur 1 000 € quand un
    courtier en prend environ 20. Sortie au prix d'entrée, ni gain ni perte :
    le coût est exactement les deux frais."""
    props, pos, vals = _livre(1000.0, solde=True, prix_sortie=100.0)
    s = fund_snapshot(props, pos, vals)
    cout = CAPITAL - s["cash_eur"]
    assert cout == pytest.approx(2 * 1000.0 * FEE)
    assert cout == pytest.approx(20.0)
    assert s["cash_reconciles"] is True


def test_the_SELL_fee_is_taken_on_the_SALE_amount_not_on_the_purchase():
    """« Calculé à chaque fois sur le montant de l'ordre » : une ligne de
    1 000 € revendue 1 500 € paie 15 € à la vente, pas 10."""
    props, pos, vals = _livre(1000.0, solde=True, prix_sortie=150.0)
    s = fund_snapshot(props, pos, vals)
    sortie = next(f for f in s["cash_flows"] if f["kind"] == "exit")
    assert sortie["fee_eur"] == pytest.approx(15.0)
    assert sortie["cash_impact_eur"] == pytest.approx(1485.0)
    assert s["cash_eur"] == pytest.approx(CAPITAL - 1010.0 + 1485.0)


def test_the_fee_convention_is_SERVED_because_the_number_cannot_say_it():
    conv = fund_snapshot([], [], [])["fee_convention"]
    assert conv["charged_on"] == "buy_and_sell"
    assert conv["fee_basis"] == "order_amount"
    assert conv["round_trip_fees_charged"] == 2
    assert conv["round_trip_fees_real"] == 2
    assert conv["assumed_fee_rate"] == FEE
    assert conv["stop_loss_basis"] == "price_excluding_fees"
    assert conv["decision"] == "#1317"


@pytest.mark.parametrize("part, frais_attendus", [(0.05, 10.0), (0.10, 20.0), (0.20, 40.0)])
def test_a_flat_round_trip_costs_two_fees_at_every_line_size(part, frais_attendus):
    """Les trois tailles de R114 : le manque de 5, 10 et 20 € est comblé."""
    montant = CAPITAL * part
    props, pos, vals = _livre(montant, solde=True, prix_sortie=100.0)
    s = fund_snapshot(props, pos, vals)
    assert s["cash_eur"] == pytest.approx(CAPITAL - frais_attendus)


def test_the_STOP_stays_measured_on_the_PRICE_fees_excluded():
    """`#1317` : « le stop de −15 % reste mesuré sur le prix, hors frais ».
    Une clôture à −14 % ne le déclenche pas, même si −14 % moins deux frais
    passerait sous −15 %."""
    props, pos, vals = _livre(1000.0, solde=False, prix_sortie=86.0)
    assert fund_snapshot(props, pos, vals)["stops_hit"] == []
    props, pos, vals = _livre(1000.0, solde=False, prix_sortie=85.0)
    assert len(fund_snapshot(props, pos, vals)["stops_hit"]) == 1


# ---------------------------------------------------------------------------
# Les trous : `null` et non `0`
# ---------------------------------------------------------------------------


def test_an_unknown_exit_proceeds_makes_the_cash_UNKNOWN_not_partial():
    """Le trou se fabrique par la MARQUE ABSENTE — et il a fallu trois essais.

    Premier essai : `exit_price` à `None`. Il a échoué, et c'était le TEST qui
    avait tort. `position_status` ne rend `STATUS_CLOSED` que si `exit_price`
    existe, donc le `price is None` de la branche des soldées était
    **inatteignable par construction** : la porte d'état l'avait déjà écarté.

    Deuxième essai : `exit_fx_rate_to_eur` à `None`, « le cas d'une BCE muette
    à la sortie (D240) ». **Inatteignable aussi, et pour exactement la même
    raison** — `_resolve_exit` rend `False` avant l'`UPDATE` quand le change
    manque, donc prix et change de sortie sont écrits ensemble ou pas du tout,
    et une BCE muette laisse la ligne OUVERTE. Le test passait parce que le
    produit était alors RECALCULÉ depuis ce champ ; depuis D275 il se lit dans
    la valorisation, et le faux trou s'est refermé.

    Le trou réel est la **valorisation de la séance de sortie absente** : aucune
    clôture servie ce jour-là, ou le plan de divisions non lu (D239). C'est le
    seul cas où une ligne soldée existe sans que son produit soit connu.
    """
    props, pos, vals = _livre(1000.0, solde=True)
    s = fund_snapshot(props, pos, [])
    assert s["cash_eur"] is None
    assert s["cash_flows_total_eur"] is None
    assert s["cash_reconciles"] is None
    assert any(u["reason"] == "exit_proceeds_unknown" for u in s["unvalued"])


def test_a_closed_position_without_an_exit_price_is_simply_OPEN():
    """Le corollaire, épinglé : la porte d'état rend le garde-fou du prix mort."""
    from app.services.fund_journal import STATUS_OPEN, position_status

    props, pos, vals = _livre(1000.0, solde=True)
    pos[0]["exit_price"] = None
    assert position_status(pos[0]) == STATUS_OPEN
    s = fund_snapshot(props, pos, vals)
    assert s["cash_eur"] == pytest.approx(CAPITAL - 1010.0)
    assert s["cash_reconciles"] is True


# ---------------------------------------------------------------------------
# C1, seconde moitié : les trois termes doivent être SERVIS, pas seulement
# calculés. Le premier jet ne les faisait pas sortir de `fund_snapshot`, donc
# aucun appelant ne les voyait et le critère n'était pas tenu.
# ---------------------------------------------------------------------------


def test_the_verdict_SERVES_the_three_cash_terms_next_to_the_refusal():
    """`insufficient_cash` se décide dans la porte : la soustraction doit se
    vérifier là, sans refaire le parcours des positions."""
    v = check_proposal(
        {"symbol": "EOG", "notional_eur": CAPITAL * 2, "action": "ENTRY"},
        fund_snapshot([], [], []),
        {"EOG": "Energy"},
        None,
    )
    assert v["verdict"] == BLOCK
    c = v["cash"]
    assert c["capital_eur"] == CAPITAL
    assert c["cash_eur"] == pytest.approx(CAPITAL + c["cash_flows_total_eur"])
    assert c["reconciles"] is True
    assert c["fee_convention"]["charged_on"] == "buy_and_sell"


def test_an_EXIT_serves_the_cash_too_although_it_short_circuits_the_gate():
    """Une sortie réduit l'exposition et passe toujours — mais elle ne doit pas
    perdre la trésorerie au passage : c'est le chemin le plus facile à oublier,
    puisqu'il rend avant tous les contrôles."""
    v = check_proposal(
        {"symbol": "EOG", "notional_eur": 100.0, "action": "EXIT"},
        fund_snapshot([], [], []),
        {"EOG": "Energy"},
        None,
    )
    assert v["weights"] is None, "la sortie court-circuite bien les poids"
    assert v["cash"]["cash_eur"] == CAPITAL


def test_the_served_flows_are_the_same_objects_as_the_snapshot_s():
    """Une COPIE divergerait du jour où l'un des deux chemins changerait."""
    props, pos, vals = _livre(1000.0, solde=False)
    s = fund_snapshot(props, pos, vals)
    v = check_proposal(
        {"symbol": "RIO", "notional_eur": 500.0, "action": "ENTRY"},
        s,
        {"RIO": "Materials", "EOG": "Energy"},
        None,
    )
    assert v["cash"]["flows"] is s["cash_flows"]


# ---------------------------------------------------------------------------
# L'écran de saisie : servir la trésorerie ne suffit pas si personne ne la voit
# ---------------------------------------------------------------------------


def test_l_ecran_de_saisie_montre_la_TRESORERIE_et_pas_le_seul_verdict(capsys):
    """`insufficient_cash` se décide sur trois nombres : ils doivent être à
    l'écran, pour que la soustraction se refasse sans relire le code."""
    from scripts.record_proposal import _render_gate

    v = check_proposal(
        {"symbol": "EOG", "notional_eur": CAPITAL * 2, "action": "ENTRY"},
        fund_snapshot([], [], []),
        {"EOG": "Energy"},
        None,
    )
    _render_gate(v)
    sortie = capsys.readouterr().out
    assert "trésorerie : capital 10000.00 €" in sortie
    assert "= " in sortie or "=  " in sortie
    assert "insufficient_cash" in sortie


def test_l_ecran_DIT_la_convention_des_frais_devant_celui_qui_decide(capsys):
    """La convention est servie dans le payload ET dite à l'écran : celui qui
    inscrit une sortie doit savoir qu'elle paie son propre frais."""
    from scripts.record_proposal import _render_gate

    v = check_proposal(
        {"symbol": "EOG", "notional_eur": 100.0, "action": "EXIT"},
        fund_snapshot([], [], []),
        {"EOG": "Energy"},
        None,
    )
    _render_gate(v)
    sortie = capsys.readouterr().out
    assert "1.00% à l'achat et à la vente" in sortie
    assert "montant de chaque ordre" in sortie
    assert "#1317" in sortie
    assert "D241" not in sortie, "la dette est close, l'écran ne la cite plus"


def test_l_ecran_dit_INCONNU_et_jamais_un_zero_quand_la_tresorerie_manque(capsys):
    """`null ≠ 0` jusque dans l'affichage : un solde inconnu présenté comme
    0,00 € se lirait comme un fonds vide."""
    from scripts.record_proposal import _render_gate

    # Le trou passe par la MARQUE absente depuis D275, et non plus par le
    # change de sortie : cf. le test du même trou, qui porte les trois essais.
    props, pos, _ = _livre(1000.0, solde=True)
    v = check_proposal(
        {"symbol": "RIO", "notional_eur": 100.0, "action": "ENTRY"},
        fund_snapshot(props, pos, []),
        {"RIO": "Materials", "EOG": "Energy"},
        None,
    )
    _render_gate(v)
    sortie = capsys.readouterr().out
    assert "INCONNU" in sortie
    assert "0.00 €  =" not in sortie

"""D241-2 — le rendement du livre fictif, séance par séance, NET des deux frais.

`#1317` (Daoudi) : « les rendements se calculent nets de frais ». Le taux de
réussite l'était depuis `#1329` ; le TWR, le drawdown et l'alpha restaient
bruts parce que la PREMIÈRE cohorte du livre n'avait pas de séance d'entrée
dans la chaîne. Mesuré sur le job lui-même
(`docs/phase0/d241-2-premiere-cohorte.md`, C1 et C2 à 5 sur 5) : la séance
d'entrée est TOUJOURS valorisée, et sa valeur est le coût. La première cohorte
paie donc son frais au premier rendement chaîné, comme une ligne qui entre
plus tard ; la vente paie le sien à la séance de sortie.

Fixtures construites pour exercer une règle, pas des mesures de marché.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from app.services.fund_limits import LIMITS
from app.services.fund_scorecard import (
    build_scorecard,
    chain_linked_returns,
    chain_linked_returns_net,
    realized_return,
)

F = LIMITS["assumed_fee_rate"]
J20, J21, J22, J23 = (date(2026, 10, d) for d in (20, 21, 22, 23))


def _position(**kwargs: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 1, "proposal_id": 1, "symbol": "X", "quote_symbol": "X", "currency": "EUR",
        "entry_date": J20, "entry_price": 100.0, "entry_fx_rate_to_eur": 1.0,
        "quantity": 10.0, "exit_date": None, "exit_price": None, "exit_fx_rate_to_eur": None,
    }
    base.update(kwargs)
    return base


def _marque(pid: int, jour: date, valeur: float, cout: float = 1000.0) -> dict[str, Any]:
    return {"position_id": pid, "session_date": jour, "value_eur": valeur, "cost_eur": cout}


def test_la_PREMIERE_cohorte_paie_son_frais_d_entree_au_premier_rendement():
    """Une ligne plate, valorisée à sa séance d'entrée : brut 0, net −f/(1+f)."""
    positions = [_position()]
    valuations = [_marque(1, J20, 1000.0), _marque(1, J21, 1000.0)]
    days, net, non_preleves = chain_linked_returns_net(positions, valuations, F)
    assert days == [J21]
    assert net == [pytest.approx(1000.0 / (1000.0 * (1 + F)) - 1.0)]
    assert non_preleves == {"entry": 0, "exit": 0}
    assert chain_linked_returns(positions, valuations) == ([J21], [pytest.approx(0.0)])


def test_une_ligne_qui_entre_PLUS_TARD_paie_le_meme_frais_que_la_premiere():
    positions = [_position(id=1), _position(id=2, proposal_id=2, entry_date=J21)]
    valuations = [_marque(1, J20, 1000.0), _marque(1, J21, 1000.0), _marque(2, J21, 1000.0)]
    _, net, non_preleves = chain_linked_returns_net(positions, valuations, F)
    assert net == [pytest.approx(2000.0 / (2000.0 * (1 + F)) - 1.0)]
    assert non_preleves == {"entry": 0, "exit": 0}


def test_un_aller_retour_SEUL_rend_au_livre_le_rendement_realise_NET_de_la_ligne():
    """La garde de cohérence : le TWR d'un livre d'une seule ligne soldée est
    le rendement réalisé net de cette ligne, au centime près. Deux chemins, un
    chiffre."""
    position = _position(exit_date=J22, exit_price=110.0, exit_fx_rate_to_eur=1.0)
    valuations = [_marque(1, J20, 1000.0), _marque(1, J21, 1040.0), _marque(1, J22, 1100.0)]
    _, net, non_preleves = chain_linked_returns_net([position], valuations, F)
    twr = 1.0
    for r in net:
        twr *= 1.0 + r
    assert twr - 1.0 == pytest.approx(realized_return(position, F, valuations[-1]))
    assert non_preleves == {"entry": 0, "exit": 0}


def test_une_entree_HORS_de_la_chaine_n_est_PAS_devinee_elle_est_comptee():
    """Séance d'entrée non valorisée (le 20) : on ne sait pas ce que valait la
    ligne en entrant, donc on ne prélève rien — et le payload le dit."""
    positions = [_position()]
    valuations = [_marque(1, J21, 1000.0), _marque(1, J22, 1010.0)]
    days, net, non_preleves = chain_linked_returns_net(positions, valuations, F)
    assert net == [pytest.approx(0.01)], "aucun frais inventé"
    assert non_preleves == {"entry": 1, "exit": 0}
    assert chain_linked_returns(positions, valuations) == (days, net)


def test_une_sortie_tombee_dans_une_seance_ECARTEE_est_comptee_non_prelevee():
    positions = [
        _position(id=1, exit_date=J22, exit_price=100.0, exit_fx_rate_to_eur=1.0),
        _position(id=2, proposal_id=2),
    ]
    valuations = [
        _marque(1, J20, 1000.0), _marque(2, J20, 1000.0),
        _marque(1, J21, 1000.0), _marque(2, J21, 1000.0),
        _marque(1, J22, 1000.0), _marque(2, J22, None),  # séance du 22 écartée
        _marque(2, J23, 1000.0),
    ]
    _, _, non_preleves = chain_linked_returns_net(positions, valuations, F)
    assert non_preleves == {"entry": 0, "exit": 1}


def test_le_payload_sert_le_livre_NET_et_le_brut_a_cote():
    positions = [_position()]
    valuations = [_marque(1, J20, 1000.0), _marque(1, J21, 900.0)]
    proposals = [{"id": 1, "role": "FO", "action": "BUY", "conviction": 3.0,
                  "horizon_days": 90, "symbol": "X"}]
    payload = build_scorecard(proposals, positions, valuations, {}, as_of=J21)
    book = payload["book"]
    assert book["twr_pct_gross"] == pytest.approx(-10.0)
    assert book["twr_pct"] == pytest.approx((900.0 / (1000.0 * (1 + F)) - 1.0) * 100)
    assert book["drawdown"]["max_drawdown_pct"] == pytest.approx(book["twr_pct"])
    assert book["fees_not_charged"] == {"entry": 0, "exit": 0}
    fees = payload["convention"]["fees"]
    assert fees["book_returns"] == "net"
    assert {"book.twr_pct", "book.drawdown", "book.regression"} <= set(fees["net_of_fees"])
    assert payload["by_role"][0]["book"]["twr_pct"] == pytest.approx(book["twr_pct"])

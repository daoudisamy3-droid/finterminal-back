"""12e garde — un ordre DIT ce qu'il a coûté ou rapporté.

Le constat (`docs/phase0/bloc_c_corrections.md` §10) : `net_cash_flow` était
optionnel sur `BUY`/`SELL` et **jamais calculé**. L'import Excel le
remplissait, l'écran de saisie du Bloc B ne l'envoyait pas — quatre
transactions réelles sont donc en base à `null` (#16, #18, #21, #22), et le
XIRR reconstruit leurs montants depuis `quantité × prix ± frais`.

Les quatre sont rejouées ici **comme des payloads de saisie**, avec le montant
que la reconstruction produit : ce sont les cas que la garde doit laisser
passer, pas ceux qu'elle doit attraper. La #22 est le contre-exemple qui donne
sa forme à la règle — une vente à net NÉGATIF (0,03 $ de brut, 1,15 $ de
frais), donc aucune contrainte de signe possible sur les ventes.

Le fichier couvre aussi le symétrique : la restauration en masse rejoue une
histoire déjà écrite et ne doit PAS être jugée par la garde, sans quoi la
sauvegarde antérieure à ce chantier deviendrait irrécupérable — 26 lignes
refusées pour 4 trous, règle du tout ou rien oblige.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.routes.portfolio import (
    _NET_CASH_FLOW_TOLERANCE_ABS,
    _NET_CASH_FLOW_TOLERANCE_PCT,
    TransactionIn,
    TransactionRestoreIn,
    expected_net_cash_flow,
)

_DUMP = (
    Path(__file__).parent / "fixtures" / "portfolio" / "transactions_2026_08_22.json"
)


def _rows() -> list[dict[str, Any]]:
    """Le dump réel du 2026-08-22 : 26 lignes, dont les 4 trous."""
    return json.loads(_DUMP.read_text(encoding="utf-8"))


def _row(tx_id: int) -> dict[str, Any]:
    return next(r for r in _rows() if r["id"] == tx_id)


def _saisie(row: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    """Une ligne du dump ramenée à ce qu'un écran de saisie enverrait."""
    payload = {
        k: v for k, v in row.items() if k not in ("id", "created_at", "fx_rate_source")
    }
    payload.update(overrides)
    return payload


def _refuse(payload: dict[str, Any]) -> str:
    with pytest.raises(ValidationError) as caught:
        TransactionIn(**payload)
    return str(caught.value)


# --- les quatre lignes réelles, rejouées comme saisies -----------------------

# id, montant reconstruit par `quantité × prix ± frais` — celui que le XIRR
# emploie déjà faute de `net_cash_flow`, et celui que le message d'erreur
# nomme.
_LES_QUATRE = [
    (16, -74.98),  # BUY  TMDX 0.9975679  x 74.01 + 1.15 de frais
    (18, -20.00),  # BUY  VOXR 3.93700787 x  5.08, sans frais
    (21, 43.76),  # SELL VOXR 9.2024156  x  4.88 - 1.15
    (22, -1.12),  # SELL VOXR 0.007       x  4.29 - 1.15 : net NÉGATIF, et réel
]


@pytest.mark.parametrize("tx_id, montant", _LES_QUATRE, ids=lambda v: str(v))
def test_the_four_null_lines_pass_once_their_amount_is_supplied(
    tx_id: int, montant: float
) -> None:
    """Ce que la garde exige doit être ce que la ligne réelle porte.

    Une garde qui refuserait le montant reconstruit rendrait les quatre
    corrections manuelles impossibles — elle aurait verrouillé la saisie ET
    son rattrapage.
    """
    tx = TransactionIn(**_saisie(_row(tx_id), net_cash_flow=montant))
    assert tx.net_cash_flow == montant


def test_the_sell_that_costs_more_than_it_brings_stays_representable() -> None:
    """La #22, et c'est elle qui interdit une contrainte de signe sur SELL.

    0,007 action à 4,29 $ = 3 centimes de brut, contre 1,15 $ de frais. Le net
    est **négatif sur une vente**, et c'est un fait, pas une faute de saisie :
    c'est une ligne de solde de position.
    """
    row = _row(22)
    attendu = expected_net_cash_flow(
        "SELL", row["quantity"], row["unit_price"], row["fees"]
    )

    assert attendu < 0
    assert TransactionIn(**_saisie(row, net_cash_flow=-1.12)).net_cash_flow == -1.12


# --- les refus ---------------------------------------------------------------


@pytest.mark.parametrize("tx_id", [16, 18, 21, 22])
def test_a_missing_net_cash_flow_is_now_refused_on_every_order(tx_id: int) -> None:
    """Le défaut lui-même : c'est exactement ce que le Bloc B écrivait."""
    row = _row(tx_id)

    message = _refuse(_saisie(row, net_cash_flow=None))

    assert f"{row['transaction_type']} exige net_cash_flow" in message


def test_the_error_message_names_the_expected_amount() -> None:
    """Une saisie doit se corriger en LISANT le refus, sans calculette.

    Le message porte le montant attendu ET son calcul : le second permet de
    voir laquelle des trois entrées est fausse quand c'est la quantité ou le
    prix qui a été mal tapé, et non le net.
    """
    message = _refuse(_saisie(_row(16), net_cash_flow=None))

    assert "-74.98" in message
    assert "74.01" in message  # le prix unitaire
    assert "1.15" in message  # les frais


def test_a_buy_with_a_positive_net_is_refused() -> None:
    """L'inversion de signe : un achat décaisse."""
    message = _refuse(_saisie(_row(16), net_cash_flow=74.98))

    assert "négatif ou nul" in message
    assert "-74.98" in message


def test_a_sell_with_the_sign_inverted_is_refused_by_the_coherence_guard() -> None:
    """Aucune contrainte de signe ne peut viser SELL — la #22 l'interdit.

    C'est donc la comparaison au montant attendu, SIGNÉE, qui attrape
    l'inversion : 43,76 attendu contre −43,76 reçu fait un écart de 87,52,
    très au-delà des deux tolérances.
    """
    assert "incohérent" in _refuse(_saisie(_row(21), net_cash_flow=-43.76))


@pytest.mark.parametrize("recu", [-7.50, -749.80, -0.75])
def test_an_order_of_magnitude_error_is_refused(recu: float) -> None:
    """La virgule mal placée, dans les deux sens."""
    assert "incohérent" in _refuse(_saisie(_row(16), net_cash_flow=recu))


# --- ce que la tolérance laisse passer, et pourquoi --------------------------


def test_the_real_broker_net_is_never_the_computed_one_and_that_is_fine() -> None:
    """Mesuré sur les 13 ordres réels dont `net_cash_flow` est rempli.

    Écart relatif maximal : **0,0035 %**, sur la vente NVO #10 (98,08 déclaré
    contre 98,0835 calculé). Une garde serrée à l'arrondi refuserait la moitié
    d'un relevé de courtier ; celle-ci vise l'ordre de grandeur.
    """
    ecarts = []
    for row in _rows():
        if row["transaction_type"] not in ("BUY", "SELL"):
            continue
        if row["net_cash_flow"] is None:
            continue
        attendu = expected_net_cash_flow(
            row["transaction_type"], row["quantity"], row["unit_price"], row["fees"]
        )
        ecarts.append(abs(row["net_cash_flow"] - attendu) / abs(attendu))
        TransactionIn(**_saisie(row))  # ne doit pas lever

    assert len(ecarts) == 13
    assert max(ecarts) < 0.001


def test_the_two_tolerances_are_taken_the_most_PERMISSIVE_way() -> None:
    """Le pourcentage seul écraserait les petites lignes.

    5 % de 1,12 $ vaut 6 centimes : sur la #22, dont le net est presque
    entièrement composé de frais, ce n'est pas une tolérance. Les ±2 unités
    prennent le relais — et symétriquement, sur une grosse ligne ce sont les
    5 % qui l'emportent.
    """
    petite = _row(22)
    attendu = expected_net_cash_flow(
        "SELL", petite["quantity"], petite["unit_price"], petite["fees"]
    )
    assert abs(attendu) * _NET_CASH_FLOW_TOLERANCE_PCT < _NET_CASH_FLOW_TOLERANCE_ABS

    assert TransactionIn(**_saisie(petite, net_cash_flow=attendu + 1.9))
    assert "incohérent" in _refuse(_saisie(petite, net_cash_flow=attendu + 2.1))

    # Le sens inverse, sur une ligne où 5 % dépasse largement les 2 unités.
    grosse = _saisie(_row(16), quantity=1000.0, unit_price=74.01, fees=1.15)
    attendu_grosse = expected_net_cash_flow("BUY", 1000.0, 74.01, 1.15)
    assert abs(attendu_grosse) * _NET_CASH_FLOW_TOLERANCE_PCT > _NET_CASH_FLOW_TOLERANCE_ABS
    assert TransactionIn(**{**grosse, "net_cash_flow": attendu_grosse + 1000.0})


def test_a_free_allotment_at_zero_price_and_zero_net_still_passes() -> None:
    """`unit_price` nul est un cas réel (attribution gratuite, scission).

    Le net attendu y vaut 0, et « négatif OU NUL » est ce qui l'autorise.
    """
    tx = TransactionIn(
        date="2026-08-06",
        transaction_type="BUY",
        ticker="RIO",
        currency="EUR",
        quantity=3.0,
        unit_price=0.0,
        fees=0.0,
        net_cash_flow=0.0,
    )

    assert tx.net_cash_flow == 0.0


# --- ce que la garde ne touche PAS ------------------------------------------


def test_dividends_and_deposits_keep_their_own_rules() -> None:
    """La 12e garde vise les ORDRES.

    Un dividende garde son repli sur `dividend_amount`, un versement garde son
    exigence de net strictement positif — déborder sur eux aurait été un
    élargissement non demandé.
    """
    autres = [r for r in _rows() if r["transaction_type"] not in ("BUY", "SELL")]

    assert len(autres) == 9  # 4 dividendes, 5 versements
    for row in autres:
        TransactionIn(**_saisie(row))  # ne doit pas lever


def test_a_dividend_still_needs_no_quantity_to_carry_its_net() -> None:
    tx = TransactionIn(**_saisie(_row(11)))

    assert (tx.quantity, tx.unit_price) == (None, None)
    assert tx.net_cash_flow == 0.66


# --- la restauration rejoue l'histoire, elle ne la juge pas ------------------


def test_the_whole_real_dump_still_restores_including_its_four_holes() -> None:
    """LE contrôle de non-régression de cette PR.

    `transactions` est la seule table non reconstructible du dépôt, la
    restauration est en tout ou rien, et la sauvegarde de Daoudi est
    ANTÉRIEURE à cette garde. Si `TransactionRestoreIn` héritait de l'exigence,
    ses 26 lignes seraient refusées pour 4 trous — la garde aurait détruit de
    la donnée au lieu d'en protéger.
    """
    rows = _rows()
    trous = sorted(r["id"] for r in rows if r["net_cash_flow"] is None)
    assert trous == [16, 18, 21, 22]

    for row in rows:
        restored = TransactionRestoreIn(**row)
        assert restored.net_cash_flow == row["net_cash_flow"]


def test_the_restore_path_says_so_explicitly_rather_than_by_accident() -> None:
    """Le drapeau est une DÉCISION, pas un effet de bord de l'héritage."""
    assert TransactionIn._REPLAYS_HISTORY is False
    assert TransactionRestoreIn._REPLAYS_HISTORY is True


# --- la formule, isolée ------------------------------------------------------


def test_expected_net_cash_flow_signs_the_two_directions() -> None:
    assert expected_net_cash_flow("BUY", 2.0, 10.0, 1.0) == -21.0
    assert expected_net_cash_flow("SELL", 2.0, 10.0, 1.0) == 19.0


def test_expected_net_cash_flow_matches_what_the_xirr_reconstructs() -> None:
    """La garde et le rattrapage doivent parler du même montant.

    `portfolio_engine._xirr_flows` reconstruit le flux d'un ordre sans
    `net_cash_flow` exactement ainsi. Si les deux formules divergeaient, le
    message d'erreur nommerait une valeur que le XIRR n'emploie pas.
    """
    from app.services.portfolio_engine import portfolio_cash_flows

    # Change neutralisé : le moteur convertit ses flux en EUR, la garde
    # raisonne dans la devise de la ligne. À taux 1, les deux doivent coïncider
    # au centime près — c'est la formule qu'on compare, pas la conversion.
    row = {**_row(16), "fx_rate_to_eur": 1.0}
    flows, raison, without = portfolio_cash_flows([row])

    assert (raison, without) == (None, 1)
    assert flows[0][1] == pytest.approx(
        expected_net_cash_flow("BUY", row["quantity"], row["unit_price"], row["fees"])
    )

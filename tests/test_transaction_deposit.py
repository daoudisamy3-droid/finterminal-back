"""Tests du quatrième type de transaction — le versement d'espèces.

Avant, un dépôt n'était représentable par aucune des trois voies : `POST`
rendait 400, `_SENS_MAP` ne connaissait pas le mot, et une insertion directe en
base produisait — mesuré — une **position fantôme** :

    closed: [{ "ticker": "CASH", "company": "Versement", "quantity_held": 0.0,
               "pru": 0.0, "total_invested_native": 0.0, "status": "CLOSED" }]

Elle s'affichait dans le bloc « Positions clôturées » de la page avec
« +0,00 € ». Le contournement n'échouait pas : il mentait.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from app.routes.portfolio import CASH_TICKER, TRANSACTION_TYPES, TransactionIn
from app.services.portfolio_engine import compute_positions


def _deposit(**overrides: Any) -> dict[str, Any]:
    payload = {
        "date": "2026-06-01",
        "transaction_type": "DEPOSIT",
        "currency": "EUR",
        "net_cash_flow": 200.0,
    }
    payload.update(overrides)
    return payload


# --- le type existe et se saisit ---------------------------------------------


def test_deposit_is_a_known_type() -> None:
    assert "DEPOSIT" in TRANSACTION_TYPES


def test_a_deposit_needs_no_ticker_and_gets_the_conventional_one() -> None:
    """Un versement n'achète rien. Mais `transactions.ticker` est NOT NULL, et
    altérer une table peuplée est ce que le dépôt ne sait pas faire sans
    Alembic — d'où la convention, qui coûte zéro migration."""
    tx = TransactionIn(**_deposit())
    assert tx.ticker == CASH_TICKER


def test_the_synonyms_of_the_excel_import_are_wired() -> None:
    """Un export de courtier ne choisit pas son vocabulaire pour nous, et un
    sens non reconnu est désormais compté en ligne illisible — donc bruyant."""
    from app.services.portfolio_import import _SENS_MAP

    for mot in ("depot", "dépôt", "versement", "deposit"):
        assert _SENS_MAP[mot] == "DEPOSIT"


# --- ce qu'un versement ne peut pas être -------------------------------------


def test_a_deposit_carries_no_quantity_and_no_price() -> None:
    """Les accepter ferait entrer une ligne à mi-chemin entre un dépôt et un
    achat, que rien en aval ne saurait interpréter."""
    with pytest.raises(ValidationError, match="n'achète rien"):
        TransactionIn(**_deposit(quantity=1.0))
    with pytest.raises(ValidationError, match="n'achète rien"):
        TransactionIn(**_deposit(unit_price=100.0))


def test_a_deposit_needs_its_amount() -> None:
    with pytest.raises(ValidationError, match="exige net_cash_flow"):
        TransactionIn(**_deposit(net_cash_flow=None))


def test_a_withdrawal_is_NOT_a_negative_deposit() -> None:
    """Un retrait est un mouvement distinct.

    Le représenter en dépôt négatif ferait dire « versé » à un décaissement, et
    la cadence DCA compterait un retrait comme un apport — un mois où l'on
    retire 200 € ressemblerait à un mois où l'on en verse 200.
    """
    with pytest.raises(ValidationError, match="pas un versement négatif"):
        TransactionIn(**_deposit(net_cash_flow=-200.0))
    with pytest.raises(ValidationError, match="strictement positif"):
        TransactionIn(**_deposit(net_cash_flow=0.0))


def test_the_other_types_still_require_their_ticker() -> None:
    """`ticker` devient optionnel POUR LES SEULS versements. L'ouvrir tout
    court laisserait passer un achat sans titre."""
    with pytest.raises(ValidationError, match="exige un ticker"):
        TransactionIn(
            date="2026-03-05", transaction_type="BUY",
            quantity=1.0, unit_price=93.44, currency="USD", fx_rate_to_eur=0.86,
        )


# --- LE POINT : aucune position fantôme --------------------------------------


def test_a_deposit_creates_NO_position_at_all() -> None:
    """Écarté AVANT le groupement, donc aucune clé, donc aucune position.

    C'est l'ordre qui porte la garantie : filtrer après coup laisserait la
    position exister, et il faudrait la reconnaître pour la retirer — refaire
    à l'envers ce que le `continue` évite.
    """
    computed = compute_positions([
        {"date": "2026-06-01", "transaction_type": "DEPOSIT", "ticker": "CASH",
         "currency": "EUR", "net_cash_flow": 200.0, "fx_rate_to_eur": 1.0},
        {"date": "2026-06-02", "transaction_type": "BUY", "ticker": "EOG",
         "quantity": 1.0, "unit_price": 100.0, "currency": "USD", "fees": 1.0,
         "fx_rate_to_eur": 0.85},
    ])

    assert [p["ticker"] for p in computed["open_positions"]] == ["EOG"]
    assert computed["closed_positions"] == []


def test_deposits_alone_produce_an_empty_portfolio_not_a_ghost_one() -> None:
    computed = compute_positions([
        {"date": "2026-06-01", "transaction_type": "DEPOSIT", "ticker": "CASH",
         "currency": "EUR", "net_cash_flow": 200.0, "fx_rate_to_eur": 1.0},
    ])

    assert computed == {"open_positions": [], "closed_positions": []}


def test_a_deposit_changes_nothing_to_the_lines_around_it() -> None:
    """Contrôle de non-régression : les mêmes achats, avec et sans versement
    intercalé, doivent rendre exactement les mêmes positions."""
    achats = [
        {"date": "2026-03-05", "transaction_type": "BUY", "ticker": "RIO",
         "quantity": 0.265625, "unit_price": 93.44, "currency": "USD",
         "fees": 1.16, "fx_rate_to_eur": 0.8594300551683779},
        {"date": "2026-03-06", "transaction_type": "BUY", "ticker": "RIO",
         "quantity": 0.27606007, "unit_price": 90.56, "currency": "USD",
         "fees": 0, "fx_rate_to_eur": 0.8614699938413674},
    ]
    versement = {"date": "2026-03-05", "transaction_type": "DEPOSIT",
                 "ticker": "CASH", "currency": "EUR", "net_cash_flow": 200.0,
                 "fx_rate_to_eur": 1.0}

    assert compute_positions(achats) == compute_positions([versement, *achats])


def test_the_case_of_the_ticker_is_normalised_like_the_others() -> None:
    assert TransactionIn(**_deposit(ticker="cash")).ticker == "CASH"

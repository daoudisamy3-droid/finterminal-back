"""D65-2a — les deux jambes d'un change : `FX_CONVERSION_OUT` et `FX_CONVERSION_IN`.

Décision de Daoudi au ticket `#654` (2026-11-28) : un change euro → dollar ne doit
plus compter comme un versement. Deux types et non un, pour que le SENS reste
porté par le type et que requalifier une ligne ne change que son type
(`docs/phase0/type-change.md` §1).

Le livre est le réel : `transactions_2026_09_13.json`, les 46 lignes que le MCP
sert encore le 2026-11-28. L'exemple requalifié est celui du ticket : `#41` et
`#42` (72,74 € sortis le 3 mars), `#43` (83,93 $ entrés).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.routes.portfolio import (
    CASH_TICKER,
    TRANSACTION_TYPES,
    TransactionIn,
    TransactionRestoreIn,
)
from app.services.portfolio_cash import compute_cash
from app.services.portfolio_dca import compute_dca
from app.services.portfolio_engine import compute_positions, portfolio_cash_flows

FIXTURE = Path(__file__).parent / "fixtures" / "portfolio" / "transactions_2026_09_13.json"

OUT = "FX_CONVERSION_OUT"
IN = "FX_CONVERSION_IN"


def book() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def requalified() -> list[dict[str, Any]]:
    rows = book()
    for row in rows:
        if row["id"] in (41, 42):
            row["transaction_type"] = OUT
        elif row["id"] == 43:
            row["transaction_type"] = IN
    return rows


def _leg(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "date": "2026-03-03",
        "transaction_type": OUT,
        "currency": "EUR",
        "net_cash_flow": 22.74,
    }
    payload.update(overrides)
    return payload


# --- la saisie ----------------------------------------------------------------


def test_the_two_legs_are_known_types() -> None:
    assert OUT in TRANSACTION_TYPES
    assert IN in TRANSACTION_TYPES


def test_a_leg_needs_no_ticker_and_gets_the_conventional_one() -> None:
    assert TransactionIn(**_leg()).ticker == CASH_TICKER
    leg = TransactionIn(**_leg(transaction_type="fx_conversion_in", currency="USD",
                               net_cash_flow=83.93, fx_rate_to_eur=0.8549))
    assert leg.transaction_type == IN
    assert leg.currency == "USD"


@pytest.mark.parametrize("ttype", [OUT, IN])
def test_a_leg_amount_is_POSITIVE_the_type_carries_the_direction(ttype: str) -> None:
    """Un seul type au montant signé aurait obligé à changer le signe en
    requalifiant un retrait ; un oubli faisait ENTRER la somme. Ici le signe
    négatif est refusé, comme sur `DEPOSIT` et `WITHDRAWAL`."""
    with pytest.raises(ValidationError, match="strictement positif"):
        TransactionIn(**_leg(transaction_type=ttype, net_cash_flow=-22.74))
    with pytest.raises(ValidationError, match="strictement positif"):
        TransactionIn(**_leg(transaction_type=ttype, net_cash_flow=0.0))


def test_a_leg_carries_no_quantity_and_no_price() -> None:
    with pytest.raises(ValidationError, match="n'a ni quantity ni unit_price"):
        TransactionIn(**_leg(quantity=1.0))


def test_a_leg_in_a_third_currency_is_refused() -> None:
    with pytest.raises(ValidationError, match="devise non gérée"):
        TransactionIn(**_leg(currency="GBP"))


def test_the_bulk_restore_accepts_a_leg_too() -> None:
    row = requalified()
    leg = next(r for r in row if r["id"] == 43)
    assert TransactionRestoreIn(**leg).transaction_type == IN


# --- le solde : une jambe de change reste un vrai mouvement du compte ------------


def test_requalifying_the_march_pair_leaves_every_pocket_identical() -> None:
    """Le critère de la Phase 0 (§3) : 130,0000 € et +0,0114 $ avant et après."""
    before = compute_cash(book(), usd_to_eur=0.86)
    after = compute_cash(requalified(), usd_to_eur=0.86)
    assert after["cash_diagnostics"]["pockets_native"] == pytest.approx(
        before["cash_diagnostics"]["pockets_native"], abs=1e-12
    )
    assert after["cash_eur"] == pytest.approx(before["cash_eur"], abs=1e-12)
    assert after["cash_diagnostics"]["computed_eur"] == pytest.approx(
        before["cash_diagnostics"]["computed_eur"], abs=1e-9
    )


def test_the_legs_are_counted_apart_from_deposits_and_withdrawals() -> None:
    diag = compute_cash(requalified(), usd_to_eur=0.86)["cash_diagnostics"]
    before = compute_cash(book(), usd_to_eur=0.86)["cash_diagnostics"]
    assert diag["fx_conversions_out_count"] == 2
    assert diag["fx_conversions_in_count"] == 1
    assert diag["fx_conversions_out_eur"] == pytest.approx(72.74)
    assert diag["fx_conversions_in_eur"] == pytest.approx(83.93 * 0.8549000064714134)
    assert diag["deposits_count"] == before["deposits_count"] - 1
    assert diag["withdrawals_count"] == before["withdrawals_count"] - 2


def test_a_leg_without_a_rate_nulls_the_euro_components_not_the_pockets() -> None:
    rows = requalified()
    for row in rows:
        if row["id"] == 43:
            row["fx_rate_to_eur"] = None
    cash = compute_cash(rows, usd_to_eur=0.86)
    assert cash["cash_diagnostics"]["fx_conversions_in_eur"] is None
    assert cash["cash_diagnostics"]["computed_eur"] is None
    assert cash["cash_eur"] is not None


def test_a_leg_is_not_a_deposit_for_the_no_deposit_reason() -> None:
    """Un compte qui n'a reçu qu'une entrée de change n'a pas été ALIMENTÉ : la
    devise est venue d'ailleurs sur ce même compte."""
    only_leg = [r for r in requalified() if r["id"] == 43]
    assert compute_cash(only_leg, usd_to_eur=0.86)["cash_unavailable_reason"] == (
        "no_deposit_recorded"
    )


# --- les versements, le rendement, les positions -------------------------------


def _month(dca: dict[str, Any], key: str) -> dict[str, Any]:
    return next(m for m in dca["months"] if m["month"] == key)


def test_the_march_deposits_lose_the_incoming_leg() -> None:
    target = {"min_eur": 150.0, "max_eur": None}
    before = _month(compute_dca(book(), target, date(2026, 11, 28)), "2026-03")
    after = _month(compute_dca(requalified(), target, date(2026, 11, 28)), "2026-03")
    assert before["deposited_eur"] == pytest.approx(225.08, abs=0.005)
    assert after["deposited_eur"] == pytest.approx(153.32, abs=0.005)
    assert 43 not in [d["id"] for d in after["deposits"]]


def test_the_xirr_flows_are_identical() -> None:
    assert portfolio_cash_flows(requalified()) == portfolio_cash_flows(book())


def test_no_position_is_made_of_a_leg() -> None:
    assert compute_positions(requalified()) == compute_positions(book())

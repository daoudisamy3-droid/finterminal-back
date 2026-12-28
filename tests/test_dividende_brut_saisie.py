"""Lot 22-3b — le brut et la retenue d'un dividende, de la saisie à la lecture.

22-3a a rendu les deux colonnes et leurs six règles ; Daoudi a passé le DDL en
production le 2026-12-27 (`transactions_contract_ddl` → 0). Ici : la création,
la modification, la restauration et l'import les acceptent, `GET
/transactions` les sert, et une modification qui ne les envoie pas — le
formulaire du front aujourd'hui — ne les efface pas.

Le dividende témoin est celui d'EOG mesuré à 22-0 §4 : 0,32 $ reçu pour
0,3866 $ brut et 0,058 $ de retenue américaine (15 %).
"""

from __future__ import annotations

import asyncio
from datetime import date
from io import BytesIO
from typing import Any

import pandas as pd
import pytest
from pydantic import ValidationError

from app.db.models import Transaction
from app.routes.portfolio import (
    TransactionIn,
    TransactionRestoreIn,
    _resolved_fields,
    update_transaction,
)
from app.services.portfolio_import import import_from_excel


def run(coro: Any) -> Any:
    return asyncio.run(coro)


class _FX:
    async def get_eurusd_rate_at_date(self, _d: date) -> tuple[float, str]:
        return 1.17, "auto_bce"

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


EOG: dict[str, Any] = {
    "date": "2026-07-31",
    "transaction_type": "DIVIDEND",
    "ticker": "EOG",
    "currency": "USD",
    "net_cash_flow": 0.32,
    "dividend_amount": 0.32,
    "fx_rate_to_eur": 0.85,
    "dividend_gross_amount": 0.3866,
    "dividend_withholding_tax": 0.058,
}


# --- création et restauration : le même chemin, `_resolved_fields` ----------


def test_la_saisie_porte_le_brut_et_la_retenue_jusqu_a_la_ligne_ecrite():
    fields = run(_resolved_fields(TransactionIn(**EOG), _FX()))
    assert (fields["dividend_gross_amount"], fields["dividend_withholding_tax"]) == (0.3866, 0.058)
    # Devise native, comme `dividend_amount` : aucune conversion.
    assert fields["dividend_amount"] == 0.32


def test_sans_brut_ni_retenue_la_saisie_reste_celle_d_avant():
    body = {k: v for k, v in EOG.items() if not k.startswith(("dividend_gross", "dividend_with"))}
    fields = run(_resolved_fields(TransactionIn(**body), _FX()))
    assert fields["dividend_gross_amount"] is None
    assert fields["dividend_withholding_tax"] is None


@pytest.mark.parametrize("field", ["dividend_gross_amount", "dividend_withholding_tax"])
def test_un_montant_negatif_est_refuse_avant_la_base(field):
    with pytest.raises(ValidationError) as excinfo:
        TransactionIn(**{**EOG, field: -0.01})
    assert field in str(excinfo.value)


def test_le_dump_servi_revient_intact_par_la_restauration():
    """`GET /transactions` sert les deux champs ; `POST /transactions/bulk` les réavale."""
    served = Transaction(
        id=31, date=date(2026, 7, 31), transaction_type="DIVIDEND", ticker="EOG",
        currency="USD", fees=0.0, net_cash_flow=0.32, fx_rate_to_eur=0.85,
        fx_rate_source="auto_bce", dividend_amount=0.32,
        dividend_gross_amount=0.3866, dividend_withholding_tax=0.058,
    ).to_dict()
    fields = run(_resolved_fields(TransactionRestoreIn(**served), _FX()))
    assert (fields["dividend_gross_amount"], fields["dividend_withholding_tax"]) == (0.3866, 0.058)


# --- modification : le formulaire d'aujourd'hui n'envoie pas les deux champs --


class _Session:
    def __init__(self, tx: Transaction) -> None:
        self.tx = tx

    async def get(self, _model: Any, _id: int) -> Transaction:
        return self.tx

    async def commit(self) -> None:
        pass

    async def refresh(self, _tx: Any) -> None:
        pass


def _stored() -> Transaction:
    return Transaction(
        id=31, date=date(2026, 7, 31), transaction_type="DIVIDEND", ticker="EOG",
        currency="USD", fees=0.0, net_cash_flow=0.32, fx_rate_to_eur=0.85,
        fx_rate_source="auto_bce", dividend_amount=0.32,
        dividend_gross_amount=0.3866, dividend_withholding_tax=0.058,
    )


def _modifier(body: dict[str, Any]) -> dict[str, Any]:
    return run(update_transaction(31, TransactionIn(**body), _Session(_stored()), _FX()))


def _sans_brut(**changes: Any) -> dict[str, Any]:
    body = {k: v for k, v in EOG.items() if not k.startswith(("dividend_gross", "dividend_with"))}
    return {**body, **changes}


def test_modifier_la_note_ne_vide_pas_le_brut_saisi():
    out = _modifier(_sans_brut(notes="relu"))
    assert (out["dividend_gross_amount"], out["dividend_withholding_tax"]) == (0.3866, 0.058)
    assert out["notes"] == "relu"


def test_un_null_envoye_vide_le_brut():
    out = _modifier(_sans_brut(dividend_gross_amount=None, dividend_withholding_tax=None))
    assert (out["dividend_gross_amount"], out["dividend_withholding_tax"]) == (None, None)


def test_un_brut_envoye_remplace_le_brut_saisi():
    out = _modifier({**EOG, "dividend_gross_amount": 0.40, "dividend_withholding_tax": 0.06})
    assert (out["dividend_gross_amount"], out["dividend_withholding_tax"]) == (0.40, 0.06)


def test_une_ligne_qui_n_est_plus_un_dividende_ne_garde_pas_le_brut():
    """Sinon la base refuserait la modification (`brut_reserve_au_dividende`)."""
    out = _modifier({
        "date": "2026-07-31", "transaction_type": "BUY", "ticker": "EOG",
        "currency": "USD", "quantity": 1.0, "unit_price": 120.0, "fees": 0.0,
        "net_cash_flow": -120.0, "fx_rate_to_eur": 0.85,
    })
    assert (out["dividend_gross_amount"], out["dividend_withholding_tax"]) == (None, None)


# --- import Excel ------------------------------------------------------------


class _ImportSession:
    def __init__(self) -> None:
        self.added: list[Transaction] = []

    async def scalar(self, _stmt: Any) -> int:
        return 0

    def add(self, obj: Transaction) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        pass


def _xlsx(frame: pd.DataFrame) -> bytes:
    buffer = BytesIO()
    frame.to_excel(buffer, sheet_name="Transactions", index=False)
    return buffer.getvalue()


def test_l_import_lit_les_colonnes_du_brut_et_de_la_retenue():
    frame = pd.DataFrame({
        "Date": ["31/07/2026", "05/03/2026"],
        "Sens": ["Dividende", "Achat"],
        "Ticker": ["EOG", "RIO"],
        "Quantité": [None, 1.5],
        "Prix unitaire": [None, 93.44],
        "Devise": ["USD", "USD"],
        "Frais": [0, 1.16],
        "Flux net": [0.32, -141.32],
        "Dividende brut": [0.3866, None],
        "Retenue à la source": [0.058, None],
    })
    db = _ImportSession()
    report = run(import_from_excel(_xlsx(frame), db, _FX()))  # type: ignore[arg-type]
    assert report["imported"] == 2
    eog, rio = db.added
    assert (eog.dividend_gross_amount, eog.dividend_withholding_tax) == (0.3866, 0.058)
    assert (rio.dividend_gross_amount, rio.dividend_withholding_tax) == (None, None)


def test_un_classeur_sans_ces_colonnes_s_importe_comme_avant():
    frame = pd.DataFrame({
        "Date": ["31/07/2026"], "Sens": ["Dividende"], "Ticker": ["EOG"],
        "Devise": ["USD"], "Flux net": [0.32],
    })
    db = _ImportSession()
    run(import_from_excel(_xlsx(frame), db, _FX()))  # type: ignore[arg-type]
    (eog,) = db.added
    assert (eog.dividend_gross_amount, eog.dividend_withholding_tax) == (None, None)

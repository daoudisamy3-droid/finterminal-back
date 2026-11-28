"""D62-2 — une modification ne récrit pas le change enregistré.

Le formulaire du front n'envoie pas `fx_rate_to_eur` : modifier une ligne
(même sa note) recalculait le taux. Avec un changement de source, ç'aurait été
récrire l'historique.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest

from app.db.models import Transaction
from app.routes.portfolio import TransactionIn, update_transaction


class _FX:
    async def get_eurusd_rate_at_date(self, _d: date) -> tuple[float, str]:
        return 1.25, "auto_bce"


class _Session:
    def __init__(self, tx: Transaction) -> None:
        self.tx = tx

    async def get(self, _model: Any, _id: int) -> Transaction:
        return self.tx

    async def commit(self) -> None:
        pass

    async def refresh(self, _tx: Any) -> None:
        pass


LIGNE: dict[str, Any] = {
    "date": "2026-03-05",
    "transaction_type": "BUY",
    "ticker": "RIO",
    "quantity": 0.265625,
    "unit_price": 93.44,
    "currency": "USD",
    "fees": 1.16,
    "net_cash_flow": -25.98,
}


def _modifier(**changes: Any) -> dict[str, Any]:
    stored = Transaction(
        id=7,
        date=date(2026, 3, 5),
        transaction_type="BUY",
        ticker="RIO",
        currency="USD",
        fx_rate_to_eur=0.9,
        fx_rate_source="auto",
    )
    payload = TransactionIn(**{**LIGNE, **changes})
    return asyncio.run(update_transaction(7, payload, _Session(stored), _FX()))


def test_une_modification_garde_le_taux_et_sa_provenance() -> None:
    out = _modifier(notes="relu")

    assert (out["fx_rate_to_eur"], out["fx_rate_source"]) == (0.9, "auto")


def test_changer_la_date_resout_de_nouveau_le_taux() -> None:
    out = _modifier(date="2026-03-06")

    assert (out["fx_rate_to_eur"], out["fx_rate_source"]) == (0.8, "auto_bce")


def test_passer_en_euros_remet_le_taux_a_un() -> None:
    assert _modifier(currency="EUR")["fx_rate_to_eur"] == 1.0


def test_un_taux_fourni_l_emporte() -> None:
    out = _modifier(fx_rate_to_eur=0.85)

    assert (out["fx_rate_to_eur"], out["fx_rate_source"]) == (0.85, "manual")

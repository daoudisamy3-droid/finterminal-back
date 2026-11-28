"""D61 — `/portfolio/fx/eurusd` sert le taux courant, daté, pas la barre du jour.

La clôture d'une barre quotidienne Yahoo sur une paire de change est le cours
d'OUVERTURE de la journée (`docs/phase0/fx-courant.md`).
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.routes.portfolio import get_fx_eurusd


class _FX:
    def __init__(self, snapshot: dict[str, Any]) -> None:
        self.snapshot = snapshot

    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        return self.snapshot

    async def get_eurusd_rate_current(self) -> float | None:
        return 1.0972130298614502  # ouverture du 27/11, ce que la route servait


def test_la_route_sert_le_taux_du_releve_avec_son_heure() -> None:
    fx = _FX({"rate": 1.0938525, "as_of": "2026-11-27T22:29:46+00:00"})

    out = asyncio.run(get_fx_eurusd(fx=fx))

    assert out == {
        "pair": "EURUSD",
        "rate": 1.0938525,
        "usd_to_eur": 1.0 / 1.0938525,
        "fx_source": "yfinance",
        "fx_as_of": "2026-11-27T22:29:46+00:00",
    }


def test_une_source_muette_ne_nomme_ni_source_ni_heure() -> None:
    out = asyncio.run(get_fx_eurusd(fx=_FX({"rate": None, "as_of": None})))

    assert out["rate"] is None
    assert out["usd_to_eur"] is None
    assert out["fx_source"] is None
    assert out["fx_as_of"] is None

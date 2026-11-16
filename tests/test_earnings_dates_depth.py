"""R17 : `get_earnings_dates` demande 40 trimestres, pas les 12 par defaut.

Mesure : `docs/phase0/surprises-profondeur.md`. La propriete `earnings_dates`
de yfinance n'en demande que 12 (EOG : 25 lignes, depuis 2021-02) ; la methode
avec `limit=40` en rend 50, depuis 2014-11.
"""

from __future__ import annotations

import asyncio

import pandas as pd

from app.services import yfinance_service as yfs
from app.services.yfinance_service import YFinanceService


class _NoCache:
    async def get(self, *_a, **_k):
        return None

    async def set(self, *_a, **_k):
        return None


def test_earnings_dates_ask_for_forty_quarters(monkeypatch):
    demandes: list[int] = []

    class _Ticker:
        def get_earnings_dates(self, limit=12):
            demandes.append(limit)
            idx = pd.DatetimeIndex(["2026-11-05"], name="Earnings Date")
            return pd.DataFrame({"Reported EPS": [4.87]}, index=idx)

    monkeypatch.setattr(yfs.yf, "Ticker", lambda symbol, session=None: _Ticker())
    out = asyncio.run(YFinanceService(_NoCache()).get_earnings_dates("EOG"))
    assert demandes == [40]
    assert len(out) == 1

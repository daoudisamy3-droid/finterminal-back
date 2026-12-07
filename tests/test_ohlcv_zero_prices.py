"""D121 — un prix à 0 n'est plus servi dans une bougie hebdomadaire ou mensuelle.

Séries réelles gelées par `scripts/measure_bougies_aberrantes.py` (2026-12-06) :
`^KS11`, dont Yahoo ajoute une ligne « en direct » à 0, et `RIO`, saine.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.services import yfinance_service as yfs
from app.services.ohlcv_intervals import correct_missing_prices, missing_price_fields
from app.services.yfinance_service import YFinanceService

FROZEN = json.loads(
    (Path(__file__).resolve().parents[1] / "docs/phase0/bougies-aberrantes.json").read_text(
        encoding="utf-8"
    )
)["symbols"]


def _rows(symbol: str, interval: str) -> list[dict[str, Any]]:
    return [
        {
            "Date": f"{day}T00:00:00+09:00", "Open": o, "High": h, "Low": low, "Close": c,
            "Volume": volume, "Dividends": 0.0, "Stock Splits": 0.0,
        }
        for day, o, h, low, c, volume, _ in FROZEN[symbol][interval]
    ]


def _candle(**fields: Any) -> dict[str, Any]:
    return {
        "Date": "2026-11-30T00:00:00+09:00", "Open": 10.0, "High": 12.0, "Low": 9.0,
        "Close": 11.0, "Volume": 5, "Dividends": 0.0, "Stock Splits": 0.0, **fields,
    }


class _NoCache:
    enabled = False

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


class _Ticker:
    history_metadata = {"currency": "KRW"}

    def __init__(self, symbol: str, calls: list, daily_error: Exception | None) -> None:
        self._symbol, self._calls, self._daily_error = symbol, calls, daily_error

    def history(self, interval, auto_adjust, period=None, start=None):
        self._calls.append((period or start, interval, auto_adjust))
        if interval == "1d" and self._daily_error:
            raise self._daily_error
        frame = pd.DataFrame(_rows(self._symbol, interval))
        frame["Date"] = pd.to_datetime(frame["Date"])
        if not auto_adjust:  # aucun dividende dans ces séries : facteur 1
            frame["Adj Close"] = frame["Close"]
        return frame.set_index("Date")


def _served(monkeypatch, symbol: str, interval: str, daily_error: Exception | None = None):
    calls: list = []
    monkeypatch.setattr(
        yfs.yf, "Ticker", lambda s, session=None: _Ticker(s, calls, daily_error)
    )
    service = YFinanceService(cache=_NoCache())
    rows = asyncio.run(service.get_history(symbol, period="1y", interval=interval))
    return rows, calls


@pytest.mark.parametrize(
    ("interval", "low"), [("1wk", 5012.8701171875), ("1mo", 5220.5498046875)]
)
def test_the_zero_low_of_the_kospi_is_the_low_of_its_sessions(monkeypatch, interval, low):
    source = _rows("^KS11", interval)
    assert source[-1]["Low"] == 0.0
    rows, calls = _served(monkeypatch, "^KS11", interval)
    assert rows[-1]["Low"] == low
    assert rows[-1]["corrected_fields"] == {"Low": "daily_sessions"}
    assert {k: rows[-1][k] for k in ("Open", "High", "Close", "Volume")} == {
        k: source[-1][k] for k in ("Open", "High", "Close", "Volume")
    }
    assert not any("corrected_fields" in r for r in rows[:-1])
    assert len(rows) == len(source)
    first = date.fromisoformat(source[0]["Date"][:10])
    assert calls == [
        ("1y", interval, True), ((first - timedelta(days=31)).isoformat(), "1d", False),
    ]


def test_a_healthy_series_is_not_marked(monkeypatch):
    """D123 a levé « une série saine ne coûte aucun appel » : une ouverture fictive
    ne se voit qu'en lisant les séances."""
    rows, calls = _served(monkeypatch, "RIO", "1wk")
    assert [interval for _, interval, _ in calls] == ["1wk", "1d"]
    assert [r["Low"] for r in rows] == [r["Low"] for r in _rows("RIO", "1wk")]
    assert not any("corrected_fields" in r for r in rows)


def test_unreadable_sessions_give_null_never_zero(monkeypatch):
    rows, _ = _served(monkeypatch, "^KS11", "1wk", daily_error=RuntimeError("muet"))
    assert rows[-1]["Low"] is None
    assert rows[-1]["corrected_fields"] == {"Low": "unavailable"}
    assert rows[-1]["Close"] == 5241.5498046875


def test_a_bucket_with_a_split_is_not_recomputed():
    """Non mesuré, donc `null`. Le dividende, refusé par D121, est mesuré par D127-0
    (138 bougies sur 138) : il n'est plus refusé."""
    [row] = correct_missing_prices([_candle(Low=0.0)], [_candle(**{"Stock Splits": 2.0})], "1wk")
    assert row["Low"] is None
    assert row["corrected_fields"] == {"Low": "unavailable"}


def test_the_low_is_lent_at_the_factor_of_the_candle():
    """D124 : les séances sont lues en prix cotés, la bougie est ajustée."""
    session = {**_candle(), "Adj Close": 5.5}
    [row] = correct_missing_prices([_candle(Low=0.0)], [session], "1wk", adjusted=True)
    assert row["Low"] == 4.5


def test_an_impossible_session_lends_nothing():
    [row] = correct_missing_prices([_candle(Low=0.0)], [_candle(Low=0.0)], "1wk")
    assert row["Low"] is None


def test_an_open_at_zero_is_the_open_of_the_first_session():
    """D121 rendait `null`, faute de mesure ; D127-0 l'a faite (2 736 sur 2 736)."""
    [row] = correct_missing_prices([_candle(Open=0.0)], [_candle(Open=9.5)], "1wk")
    assert row["Open"] == 9.5
    assert row["corrected_fields"] == {"Open": "daily_sessions"}


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({}, []),
        ({"Low": 0.0}, ["Low"]),
        ({"High": 0}, ["High"]),
        ({"Close": None}, ["Close"]),
        # `ISDW.L` : la clôture dépasse le plus haut, séance et semaine d'accord.
        ({"High": 10.99}, []),
        # Le pétrole a coté sous zéro le 2020-04-20 : un prix négatif se sert.
        ({"Open": 17.7, "High": 17.8, "Low": -40.3, "Close": -37.6}, []),
        ({"Open": -5.0, "High": -5.0, "Low": -5.0, "Close": -5.0}, []),
    ],
)
def test_only_a_zero_or_an_absence_is_judged(fields, expected):
    assert missing_price_fields(_candle(**fields)) == expected


def test_the_tool_names_the_corrected_candle():
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    description = tools["ticker_ohlcv"].description
    for token in ("corrected_fields", "daily_sessions", "docs/phase0/bougies-aberrantes.md"):
        assert token in description, token

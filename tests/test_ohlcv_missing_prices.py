"""D127 — le lundi, la bougie de la semaine en cours garde ses prix.

Séries réelles gelées par `scripts/measure_bougies_sans_prix.py`, le lundi 2026-12-07 :
`6525.T`, dont la bougie sort sans prix, et `^N225`, à volume nul, dont elle disparaît.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.services import yfinance_service as yfs
from app.services.ohlcv_intervals import (
    add_missing_last_candle,
    correct_holiday_opens,
    correct_missing_prices,
)
from app.services.yfinance_service import YFinanceService

FROZEN = json.loads(
    (Path(__file__).resolve().parents[1] / "docs/phase0/bougies-sans-prix-1.json").read_text(
        encoding="utf-8"
    )
)["symbols"]
PRICES = ("Open", "High", "Low", "Close")
ALL_FROM_SESSIONS = dict.fromkeys(PRICES, "daily_sessions")


class _NoCache:
    enabled = False

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


class _Ticker:
    history_metadata = {"currency": "JPY"}

    def __init__(self, symbol: str, daily_error: Exception | None) -> None:
        self._symbol, self._daily_error = symbol, daily_error

    def history(self, interval, auto_adjust, period=None, start=None):
        if interval == "1d" and self._daily_error:
            raise self._daily_error
        columns = ["Date", *PRICES, "Volume"]
        if interval == "1d":
            columns = ["Date", *PRICES, "Adj Close", "Volume", "Dividends", "Stock Splits"]
        frame = pd.DataFrame(FROZEN[self._symbol][interval], columns=columns)
        frame["Date"] = pd.to_datetime(frame["Date"])
        if interval != "1d":
            frame["Dividends"] = frame["Stock Splits"] = 0.0
        return frame.set_index("Date")


def _served(monkeypatch, symbol: str, interval: str = "1wk", daily_error=None):
    monkeypatch.setattr(yfs.yf, "Ticker", lambda s, session=None: _Ticker(s, daily_error))
    service = YFinanceService(cache=_NoCache())
    return asyncio.run(service.get_history(symbol, period="6mo", interval=interval))


def test_the_week_in_progress_takes_its_prices_from_its_session(monkeypatch):
    source = FROZEN["6525.T"]["1wk"]
    assert source[-1][1:5] == [None] * 4
    rows = _served(monkeypatch, "6525.T")
    assert [rows[-1][k] for k in PRICES] == [5317.0, 5318.0, 4804.0, 5008.0]
    assert rows[-1]["Volume"] == source[-1][5]
    assert rows[-1]["corrected_fields"] == ALL_FROM_SESSIONS
    assert len(rows) == len(source)


def test_the_week_dropped_for_its_null_volume_is_served(monkeypatch):
    source = FROZEN["^N225"]["1wk"]
    assert source[-1][0].startswith("2026-11-30")
    rows = _served(monkeypatch, "^N225")
    assert len(rows) == len(source) + 1
    assert rows[-1]["Date"] == "2026-12-07T00:00:00+09:00"
    assert [rows[-1][k] for k in PRICES] == [60407.2305, 60737.5703, 59328.7617, 59625.1289]
    assert rows[-1]["Volume"] == 0
    assert rows[-1]["corrected_fields"] == ALL_FROM_SESSIONS
    assert set(rows[-1]) - {"corrected_fields"} == set(rows[-2]) - {"corrected_fields"}


@pytest.mark.parametrize("symbol", ["6525.T", "^N225"])
def test_the_month_already_whole_gains_no_candle(monkeypatch, symbol):
    rows = _served(monkeypatch, symbol, "1mo")
    assert len(rows) == len(FROZEN[symbol]["1mo"])
    assert "corrected_fields" not in rows[-1]


def test_unreadable_sessions_name_the_absence(monkeypatch):
    rows = _served(monkeypatch, "6525.T", daily_error=RuntimeError("muet"))
    assert [rows[-1][k] for k in PRICES] == [None] * 4
    assert rows[-1]["corrected_fields"] == dict.fromkeys(PRICES, "unavailable")


@pytest.mark.parametrize("symbol", ["EURUSD=X", "CL=F"])
def test_currencies_and_futures_borrow_nothing(monkeypatch, symbol):
    """D127-0 : leurs séances ne redonnent pas la bougie (clôture 35 sur 240, 205 sur 216)."""
    monkeypatch.setitem(FROZEN, symbol, FROZEN["6525.T"])
    assert _served(monkeypatch, symbol)[-1]["corrected_fields"] == dict.fromkeys(
        PRICES, "unavailable"
    )
    monkeypatch.setitem(FROZEN, symbol, FROZEN["^N225"])
    assert len(_served(monkeypatch, symbol)) == len(FROZEN["^N225"]["1wk"])


def _session(day: str, **fields: Any) -> dict[str, Any]:
    return {
        "Date": f"{day}T00:00:00+09:00", "Open": 10.0, "High": 12.0, "Low": 9.0, "Close": 11.0,
        "Adj Close": 11.0, "Volume": 5, "Dividends": 0.0, "Stock Splits": 0.0, **fields,
    }


def _candle(day: str, **fields: Any) -> dict[str, Any]:
    row = _session(day, **fields)
    del row["Adj Close"]
    return row


def test_only_the_absent_field_is_filled():
    """En prix cotés, Yahoo n'omet que la clôture."""
    candle = _candle("2026-12-07", High=12.5, Close=None)
    [row] = correct_missing_prices([candle], [_session("2026-12-07")], "1wk")
    assert row == {**candle, "Close": 11.0, "corrected_fields": {"Close": "daily_sessions"}}


def test_the_four_prices_come_from_the_whole_bucket():
    sessions = [
        _session("2026-12-07"),
        _session("2026-12-08", Open=11.0, High=14.0, Low=8.0, Close=13.0, **{"Adj Close": 6.5}),
    ]
    candle = _candle("2026-12-07", **dict.fromkeys(PRICES))
    [row] = correct_missing_prices([candle], sessions, "1wk", adjusted=True)
    assert [row[k] for k in PRICES] == [5.0, 7.0, 4.0, 6.5]


def test_a_session_without_price_lends_nothing():
    candle = _candle("2026-12-07", **dict.fromkeys(PRICES))
    [row] = correct_missing_prices([candle], [_session("2026-12-07", Low=None)], "1wk")
    assert row["corrected_fields"] == dict.fromkeys(PRICES, "unavailable")


def test_a_lost_candle_with_a_split_is_served_without_price():
    sessions = [_session("2026-12-04"), _session("2026-12-07", **{"Stock Splits": 2.0})]
    rows = add_missing_last_candle([_candle("2026-11-30")], sessions, "1wk")
    assert len(rows) == 2 and rows[-1]["Stock Splits"] == 2.0
    [_, last] = correct_missing_prices(rows, sessions, "1wk")
    assert last["corrected_fields"] == dict.fromkeys(PRICES, "unavailable")


@pytest.mark.parametrize("sessions", [[], [_session("2026-12-04")]])
def test_nothing_is_added_without_a_later_session(sessions):
    rows = [_candle("2026-11-30")]
    assert add_missing_last_candle(rows, sessions, "1wk") == rows


def test_a_week_not_anchored_on_monday_is_matched_to_its_own_sessions():
    """`^GSPC` en `max` : semaines datées du DIMANCHE. Celle du 29/11 porte les
    séances du 30/11 au 04/12 ; rien ne manque, et rien n'est repris de la semaine d'avant.

    D129 : son prix absent est repris de SA séance du 30/11 (D127 le rendait `null`,
    faute de mesure ; D128-0 en a donné une, 205 / 205)."""
    sessions = [_session("2026-11-20"), _session("2026-11-24", Open=10.5), _session("2026-11-30")]
    rows = [_candle("2026-11-29", Open=11.0)]
    assert add_missing_last_candle(rows, sessions, "1wk") == rows
    assert correct_holiday_opens(rows, sessions, "1wk") == rows
    [row] = correct_missing_prices([_candle("2026-11-29", Low=0.0)], sessions, "1wk")
    assert row["Low"] == 9.0
    assert row["corrected_fields"] == {"Low": "daily_sessions"}


def test_the_tool_says_it():
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    assert "docs/phase0/bougies-sans-prix.md" in tools["ticker_ohlcv"].description

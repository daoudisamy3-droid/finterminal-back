"""D123 — une semaine ou un mois qui commence par un férié n'ouvre plus à la veille.

Séries réelles gelées par `scripts/measure_bougies_aberrantes.py` (2026-12-06) :
`6525.T` (Golden Week, septembre), `^STOXX50E` (une séance manque au quotidien),
`RIO` (fériés américains, que Yahoo ne remplit pas).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.services.ohlcv_intervals import correct_holiday_opens, sessions_window_start
from tests.test_ohlcv_zero_prices import _rows, _served


def _row(day: str, o: float, h: float, low: float, c: float, volume: float = 10, **extra: Any):
    return {
        "Date": f"{day}T00:00:00+09:00", "Open": o, "High": h, "Low": low, "Close": c,
        "Volume": volume, "Dividends": 0.0, "Stock Splits": 0.0, **extra,
    }


# Lundi 2026-05-04 férié. La veille ferme à 100, la première séance ouvre à 105.
BEFORE = _row("2026-04-27", 98.0, 101.0, 97.0, 100.0)
FRIDAY = _row("2026-05-01", 99.0, 101.0, 98.0, 100.0)
TUESDAY = _row("2026-05-05", 105.0, 110.0, 103.0, 108.0)
CANDLE = _row("2026-05-04", 100.0, 110.0, 100.0, 108.0)


def _by_day(rows: list[dict[str, Any]], day: str) -> dict[str, Any]:
    [row] = [r for r in rows if r["Date"].startswith(day)]
    return row


@pytest.mark.parametrize(
    ("day", "opened", "low"),
    [("2026-05-04", 6975.569840315934, 6727.438855996124),
     ("2026-09-21", 9151.94774590164, 8946.666688012294)],
)
def test_a_holiday_week_takes_its_open_and_low_from_its_sessions(monkeypatch, day, opened, low):
    rows, calls = _served(monkeypatch, "6525.T", "1wk")
    source = _by_day(_rows("6525.T", "1wk"), day)
    row = _by_day(rows, day)
    assert source["Open"] == source["Low"] != low
    assert (row["Open"], row["Low"]) == (opened, low)
    assert row["corrected_fields"] == {"Open": "daily_sessions", "Low": "daily_sessions"}
    assert {k: row[k] for k in ("High", "Close", "Volume")} == {
        k: source[k] for k in ("High", "Close", "Volume")
    }
    assert [interval for _, interval, _ in calls] == ["1wk", "1d"]


def test_the_other_candles_are_untouched(monkeypatch):
    rows, _ = _served(monkeypatch, "6525.T", "1wk")
    source = _rows("6525.T", "1wk")
    assert len(rows) == len(source)
    touched = [r["Date"][:10] for r, s in zip(rows, source) if r["Open"] != s["Open"]]
    assert touched == ["2026-05-04", "2026-09-21"]
    assert [r["Date"][:10] for r in rows if "corrected_fields" in r] == touched


def test_a_session_missing_from_the_daily_series_lends_nothing():
    """`^STOXX50E`, mai 2026 : le volume de la bougie dépasse ses séances de 13 %.

    L'ouverture est celle de la veille, donc `null` ; le plus haut vient de la
    séance que le quotidien n'a pas, et il reste.
    """
    source = _rows("^STOXX50E", "1mo")
    rows = correct_holiday_opens(source, _rows("^STOXX50E", "1d"), "1mo")
    row = _by_day(rows, "2026-05-01")
    assert row["Open"] is None
    assert row["High"] == 6144.64013671875
    assert row["corrected_fields"] == {"Open": "unavailable"}


def test_the_us_holidays_are_already_right():
    source = _rows("RIO", "1wk")
    assert correct_holiday_opens(source, _rows("RIO", "1d"), "1wk") == source


def _corrected(candle=CANDLE, daily=(FRIDAY, TUESDAY)):
    return correct_holiday_opens([BEFORE, candle], daily, "1wk")[1]


def test_the_rule_on_a_plain_case():
    row = _corrected()
    assert (row["Open"], row["High"], row["Low"], row["Close"]) == (105.0, 110.0, 103.0, 108.0)
    assert row["corrected_fields"] == {"Open": "daily_sessions", "Low": "daily_sessions"}


def test_a_low_really_traded_under_the_previous_close_stays():
    tuesday = {**TUESDAY, "Low": 96.0}
    row = _corrected({**CANDLE, "Low": 96.0}, (FRIDAY, tuesday))
    assert (row["Open"], row["Low"]) == (105.0, 96.0)
    assert row["corrected_fields"] == {"Open": "daily_sessions"}


def test_a_different_volume_gives_null_never_a_guess():
    row = _corrected({**CANDLE, "Volume": 12})
    assert (row["Open"], row["High"], row["Low"]) == (None, 110.0, None)
    assert row["corrected_fields"] == {"Open": "unavailable", "Low": "unavailable"}


@pytest.mark.parametrize(
    "daily",
    [
        pytest.param((FRIDAY, _row("2026-05-04", 100, 110, 100, 108)), id="seance-le-lundi"),
        pytest.param((FRIDAY, {**TUESDAY, "Stock Splits": 2.0}), id="division"),
        pytest.param((FRIDAY, {**TUESDAY, "Low": 0.0}), id="seance-a-zero"),
        pytest.param((FRIDAY, {**TUESDAY, "Open": None}), id="seance-sans-ouverture"),
        pytest.param((TUESDAY,), id="veille-inconnue"),
        pytest.param((FRIDAY,), id="aucune-seance"),
        pytest.param((), id="quotidien-illisible"),
        pytest.param((FRIDAY, {**TUESDAY, "Open": 100.0, "Low": 100.0}), id="ouvre-vraiment-a-la-veille"),
    ],
)
def test_what_is_not_the_measured_case_is_served_as_is(daily):
    assert _corrected(daily=daily) == CANDLE


# D124 — le même seau avec un dividende de 2 détaché le mardi. Cours cotés ci-dessus ;
# un second dividende, plus tard, met la bougie et sa dernière séance au facteur 0,5.
# La veille, d'avant le détachement, porte 0,5 x 0,98.
EX_FRIDAY = {**FRIDAY, "Adj Close": 49.0}
EX_TUESDAY = {**TUESDAY, "Dividends": 2.0, "Adj Close": 54.0}
EX_CANDLE = {
    **CANDLE, "Open": 50.0, "High": 55.0, "Low": 50.0, "Close": 54.0, "Dividends": 2.0,
}


def _ex(candle=EX_CANDLE, daily=(EX_FRIDAY, EX_TUESDAY), adjusted=True):
    return correct_holiday_opens([BEFORE, candle], daily, "1wk", adjusted=adjusted)[1]


def test_a_dividend_week_is_repaired_at_the_factor_of_the_candle():
    row = _ex()
    assert (row["Open"], row["High"], row["Low"], row["Close"]) == (52.5, 55.0, 51.5, 54.0)
    assert row["corrected_fields"] == {"Open": "daily_sessions", "Low": "daily_sessions"}


def test_a_dividend_week_in_quoted_prices_takes_no_factor():
    row = _ex({**CANDLE, "Dividends": 2.0}, adjusted=False)
    assert (row["Open"], row["Low"]) == (105.0, 103.0)


def test_a_dividend_week_with_another_volume_gives_null():
    row = _ex({**EX_CANDLE, "Volume": 12})
    assert (row["Open"], row["High"], row["Low"]) == (None, 55.0, None)


@pytest.mark.parametrize("missing", [None, float("nan"), 0.0])
def test_without_an_adjusted_close_nothing_is_judged(missing):
    assert _ex(daily=(EX_FRIDAY, {**EX_TUESDAY, "Adj Close": missing})) == EX_CANDLE


def test_every_frozen_dividend_case_is_repaired():
    """Les deux gels de D124-0, rejoués par la fonction servie, bougie ajustée."""
    root = Path(__file__).resolve().parents[1] / "docs/phase0"
    corrected = lent = 0
    for name in ("bougies-feries-dividende.json", "bougies-feries-dividende-e.json"):
        frozen = json.loads((root / name).read_text(encoding="utf-8"))["symbols"]
        for bucket in (b for buckets in frozen.values() for b in buckets):
            o, h, low, c, adj, volume = bucket["candle"]
            so, sh, sl, sc, sadj, total = bucket["sessions"]
            close, close_adj = bucket["veille"]
            if not all((o, h, low, c, adj, so, sh, sl, sc, sadj, close, close_adj)):
                continue
            factor = adj / c
            candle = _row(bucket["date"], o * factor, h * factor, low * factor, adj, volume)
            # Veille : n'importe quel jour du seau d'avant.
            day = bucket["date"][:8] + "01" if bucket["interval"] == "1mo" else bucket["date"]
            before = (pd.Timestamp(day) - pd.Timedelta(days=3)).date().isoformat()
            daily = [
                {**_row(before, close, close, close, close), "Adj Close": close_adj},
                {**_row(bucket["first_session"], so, sh, sl, sc, total), "Adj Close": sadj,
                 "Dividends": 1.0, "Stock Splits": float(bucket["split"])},
            ]
            [row] = correct_holiday_opens([candle], daily, bucket["interval"], adjusted=True)
            fields = row.get("corrected_fields", {})
            if not fields:
                assert row == candle
                continue
            assert bucket["gap"] and not bucket["split"]
            corrected += 1
            if fields["Open"] == "daily_sessions":
                lent += 1
                assert row["Open"] == pytest.approx(so * factor, rel=2e-5)
                assert row["High"] == pytest.approx(sh * factor, rel=1.1e-4)
                assert row["Low"] == pytest.approx(sl * factor, rel=1.1e-4)
    assert (corrected, lent) == (90 + 19, 89 + 19)


def test_an_open_away_from_the_previous_close_is_served_as_is():
    candle = {**CANDLE, "Open": 100.5}
    assert _corrected(candle) == candle


def test_the_zero_correction_is_kept_beside_the_holiday_one():
    candle = {**CANDLE, "High": None, "corrected_fields": {"High": "unavailable"}}
    assert _corrected(candle)["corrected_fields"] == {
        "High": "unavailable", "Open": "daily_sessions", "Low": "daily_sessions",
    }


def test_the_first_candle_is_judged_too(monkeypatch):
    """Janvier 2026, première bougie mensuelle : plus bas = clôture du 30/12."""
    source = _rows("6525.T", "1mo")[0]
    row = _served(monkeypatch, "6525.T", "1mo")[0][0]
    assert source["Date"].startswith("2026-01-01") and source["Open"] == source["Low"]
    assert row["Low"] > source["Low"] * 1.04
    assert row["corrected_fields"] == {"Open": "daily_sessions", "Low": "daily_sessions"}


def test_the_daily_window_starts_a_month_before_the_first_candle():
    assert sessions_window_start([CANDLE, BEFORE]) == "2026-04-03"
    assert sessions_window_start([]) is None


def test_unreadable_sessions_leave_the_open_as_served(monkeypatch):
    """Ouvrir à la veille ne prouve pas un férié : sans séances, rien n'est jugé."""
    rows, _ = _served(monkeypatch, "6525.T", "1wk", daily_error=RuntimeError("muet"))
    assert [r["Open"] for r in rows] == [r["Open"] for r in _rows("6525.T", "1wk")]
    assert not any("corrected_fields" in r for r in rows)


def test_the_tool_says_it():
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    description = tools["ticker_ohlcv"].description
    assert "docs/phase0/bougies-feries.md" in description
    assert "docs/phase0/bougies-feries-dividende.md" in description

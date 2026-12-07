"""D129 — une semaine ancrée hors du lundi reprend ses prix absents de SES séances.

Gel de D128-0 (`docs/phase0/semaines-ancrage.json`) : `AMZN.MX` en `max`, semaines
datées du mardi, sort la semaine du 2026-12-01 avec un plus bas à 0 (ligne « en
direct » de Yahoo). Les séances de [date, date + 6] redonnent la bougie close
205 fois sur 205 (A3), celles de la semaine ISO jamais.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.services.ohlcv_intervals import (
    add_missing_last_candle,
    correct_holiday_opens,
    correct_missing_prices,
)

FROZEN = json.loads(
    (Path(__file__).parents[1] / "docs/phase0/semaines-ancrage.json").read_text(encoding="utf-8")
)["symbols"]
PRICES = ("Open", "High", "Low", "Close")
ANCHORED = sorted(
    s for s, r in FROZEN.items()
    if "1d" in r and date.fromisoformat(r["1wk"][-1][0][:10]).weekday() != 0
)


def _weeks(symbol: str) -> list[dict[str, Any]]:
    keys = ("Date", *PRICES, "Volume", "Stock Splits")
    return [dict(zip(keys, row)) for row in FROZEN[symbol]["1wk"]]


def _days(symbol: str) -> list[dict[str, Any]]:
    keys = ("Date", *PRICES, "Volume")
    return [dict(zip(keys, row)) for row in FROZEN[symbol]["1d"]]


def test_the_gel_holds_series_anchored_off_monday():
    assert {"AMZN.MX", "^GSPC", "^DJI"} <= set(ANCHORED)


def test_the_tuesday_week_takes_its_low_from_its_own_sessions():
    weeks = _weeks("AMZN.MX")
    assert weeks[-1]["Date"].startswith("2026-12-01") and weeks[-1]["Low"] == 0.0
    rows = correct_missing_prices(weeks, _days("AMZN.MX"), "1wk")
    # Séances du mardi 01/12 au vendredi 04/12 : plus bas 4 990 le 04/12, celui de `received`.
    assert rows[-1]["Low"] == 4990.0
    assert rows[-1]["corrected_fields"] == {"Low": "daily_sessions"}
    assert rows[:-1] == weeks[:-1]


#: `AMZN.NE` et `NFLX.NE` n'ont qu'une bougie, en cours : rien de clos à juger.
@pytest.mark.parametrize("symbol", [s for s in ANCHORED if len(FROZEN[s]["1wk"]) > 1])
def test_each_closed_week_is_given_back_by_its_sessions(symbol):
    """A3 rejouée par le code servi : chaque bougie close dont toutes les séances
    sont dans le gel, privée de ses quatre prix, les retrouve à 0,01 %."""
    weeks, days = _weeks(symbol), _days(symbol)
    first_session = date.fromisoformat(days[0]["Date"][:10])
    judged = 0
    for week in weeks[:-1]:
        if date.fromisoformat(week["Date"][:10]) < first_session:
            continue
        blank = {**week, **dict.fromkeys(PRICES)}
        [row] = correct_missing_prices([blank], days, "1wk")
        assert row["corrected_fields"] == dict.fromkeys(PRICES, "daily_sessions"), week["Date"]
        for key in PRICES:
            assert row[key] == pytest.approx(week[key], rel=1e-4), (week["Date"], key)
        judged += 1
    assert judged > 0


def _session(day: str, **fields: Any) -> dict[str, Any]:
    return {
        "Date": f"{day}T00:00:00-05:00", "Open": 10.0, "High": 12.0, "Low": 9.0, "Close": 11.0,
        "Volume": 5, "Dividends": 0.0, "Stock Splits": 0.0, **fields,
    }


def test_the_sunday_week_is_matched_to_its_own_sessions():
    """`^GSPC` en `max` : la semaine datée du dimanche 29/11 porte les séances du
    30/11 au 04/12, pas celles de la semaine d'avant."""
    sessions = [
        _session("2026-11-24", Low=7.0),
        _session("2026-11-30", Low=9.5),
        _session("2026-12-04", Low=8.5),
    ]
    rows = [_session("2026-11-22"), _session("2026-11-29", Low=0.0)]
    [_, row] = correct_missing_prices(rows, sessions, "1wk")
    assert row["Low"] == 8.5
    assert row["corrected_fields"] == {"Low": "daily_sessions"}


def test_a_wednesday_week_spanning_two_iso_weeks_is_one_candle():
    """`^DJI` : la semaine du mercredi 02/12 court jusqu'au mardi 08/12."""
    sessions = [
        _session("2026-12-02", Open=10.0, High=12.0),
        _session("2026-12-07", High=15.0, Low=6.0),
        _session("2026-12-08", Close=13.0),
    ]
    candle = _session("2026-12-02", **dict.fromkeys(PRICES))
    [row] = correct_missing_prices([candle], sessions, "1wk")
    assert [row[k] for k in PRICES] == [10.0, 15.0, 6.0, 13.0]


def test_the_lost_week_of_an_anchored_series_is_dated_by_its_anchor():
    """D127 sur une série du mardi : la bougie rendue porte la date de son mardi."""
    rows = [_session("2026-11-24")]
    sessions = [_session("2026-11-27"), _session("2026-12-01"), _session("2026-12-03")]
    added = add_missing_last_candle(rows, sessions, "1wk")
    assert len(added) == 2
    assert added[-1]["Date"] == "2026-12-01T00:00:00-05:00"
    assert added[-1]["Volume"] == 10
    [_, last] = correct_missing_prices(added, sessions, "1wk")
    assert last["corrected_fields"] == dict.fromkeys(PRICES, "daily_sessions")


def test_a_row_off_the_series_anchor_lends_nothing():
    """Une ligne datée hors de l'ancrage de la série n'est pas un seau : rien n'est repris."""
    sessions = [_session("2026-12-01"), _session("2026-12-03")]
    rows = [_session("2026-11-24"), _session("2026-11-26", Low=0.0)]
    assert add_missing_last_candle(rows, sessions, "1wk") == rows
    [_, row] = correct_missing_prices(rows, sessions, "1wk")
    assert row["corrected_fields"] == {"Low": "unavailable"}


def test_holiday_opens_stay_on_monday_weeks():
    """D123 n'est pas étendue : « premier jour ouvré » n'a pas le même sens hors lundi."""
    sessions = [_session("2026-11-27", Close=7.0), _session("2026-12-03", Open=10.0)]
    rows = [_session("2026-12-01", Open=7.0)]
    assert correct_holiday_opens(rows, sessions, "1wk") == rows

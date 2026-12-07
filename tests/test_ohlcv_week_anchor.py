"""D128 — en `max`, Yahoo peut ouvrir ses semaines un autre jour que le lundi.

Mesures : `docs/phase0/semaines-ancrage.md`. Les bougies lues ici sont celles du gel.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.services.ohlcv_intervals import BUCKET_RULES, partial_candles

FROZEN = json.loads(
    (Path(__file__).parents[1] / "docs/phase0/semaines-ancrage.json").read_text(encoding="utf-8")
)["symbols"]


def _bars(symbol: str) -> list[dict]:
    return [{"Date": row[0]} for row in FROZEN[symbol]["1wk"]]


def _block(bars: list[dict], day: str, window_start: date | None = None) -> dict:
    now = datetime.fromisoformat(f"{day}T15:00:00+00:00")
    return partial_candles(bars, "1wk", window_start=window_start, now=now)


@pytest.mark.parametrize(
    ("symbol", "start", "weekday"),
    [
        ("^GSPC", "2026-11-29", "dimanche"),
        ("^DJI", "2026-12-02", "mercredi"),
        ("^NZ50", "2026-12-02", "mercredi"),
        ("AMZN.MX", "2026-12-01", "mardi"),
    ],
)
def test_the_week_runs_six_days_past_the_date_of_its_candle(symbol, start, weekday):
    bars = _bars(symbol)
    first = date.fromisoformat(start)
    end = first + timedelta(days=6)
    for day in (first, end):
        block = _block(bars, day.isoformat())
        assert block["last"] == {
            "date": bars[-1]["Date"],
            "bucket_start": start,
            "bucket_end": end.isoformat(),
            "reason": "seau_calendaire_en_cours",
        }
        assert weekday in block["bucket"]
        assert "lundi" not in block["bucket"]
    after = _block(bars, (end + timedelta(days=1)).isoformat())
    assert after["last"] is None
    # L'ancrage reste nommé quand la dernière bougie est close.
    assert weekday in after["bucket"]


def test_a_monday_series_keeps_its_bucket_and_its_sunday_end():
    bars = [{"Date": "2026-11-30T00:00:00-05:00"}]
    block = _block(bars, "2026-12-06")
    assert block["bucket"] == BUCKET_RULES["1wk"]
    assert block["last"]["bucket_start"] == "2026-11-30"
    assert block["last"]["bucket_end"] == "2026-12-06"
    assert _block(bars, "2026-12-07")["last"] is None


def test_the_left_edge_reads_the_date_of_the_candle_too():
    """Une semaine ouverte le mercredi n'a pas commencé le lundi d'avant."""
    bars = _bars("^DJI")
    first = date.fromisoformat(bars[0]["Date"][:10])
    assert first.weekday() == 2
    assert _block(bars, "2026-12-07", window_start=first)["first"] is None
    cut = _block(bars, "2026-12-07", window_start=first + timedelta(days=1))
    assert cut["first"]["bucket_start"] == first.isoformat()

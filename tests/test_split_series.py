"""D144 — la série quotidienne est divisée avant de porter sa division : le prix est refusé.

Mesures : `docs/phase0/division-serie.md`. Les lectures sont celles du gel de la sonde
(`division-serie.json`, cinq passages du 08/12 au 11/12, et 137 témoins américains) :
la règle de l'application est rejouée sur chacune, et doit rendre ce que la sonde a jugé.
Seules les pannes sont jouées.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from app.services import quality, relative_value, split_series
from scripts import measure_division_serie as sonde
from tests.test_prix_manquant_cache import SHORT, _Edgar, _history, _Yf

PHASE0 = Path(__file__).parents[1] / "docs" / "phase0"
FROZEN = json.loads((PHASE0 / "division-serie.json").read_text(encoding="utf-8"))
WITNESSES = json.loads((PHASE0 / "division-serie-temoins.json").read_text(encoding="utf-8"))["rows"]
REASON = "split_not_yet_in_price_series"


def _records(series: list) -> list[dict[str, Any]]:
    """Les lignes du gel sous la forme de `get_history` : `Date`, `Close`, `Stock Splits`."""
    return [{"Date": day, "Close": close, "Stock Splits": ratio} for day, close, ratio in series]


def _judged(row: dict[str, Any]) -> bool:
    return "series" in row and "events" in row


def _verdict(row: dict[str, Any]) -> str | None:
    found = split_series.refusal(_records(row["series"]), row.get("quote"), row["events"])
    return None if found is None else found["rule"]


def test_every_frozen_reading_gets_the_verdict_of_the_probe():
    readings = [row for p in FROZEN for row in p["rows"].values() if _judged(row)]
    readings += [row for row in WITNESSES.values() if _judged(row)]
    assert len(readings) > 300
    for row in readings:
        expected = sonde.refused(row["series"], row["events"], sonde.traded(row.get("quote")))
        assert _verdict(row) == expected, row["read_at"]


def test_t2_the_four_us_reverse_splits_of_the_11th_are_refused_before_new_york_opens():
    last = FROZEN[-1]["rows"]
    assert {s: _verdict(last[s]) for s in ("BLNK", "CETX", "CYPH", "JDZG")} == dict.fromkeys(
        ("BLNK", "CETX", "CYPH", "JDZG"), "cotation"
    )


def test_t2_an_announced_split_the_series_does_not_carry_yet_is_refused():
    assert _verdict(FROZEN[3]["rows"]["4464.KL"]) == "plan"


def test_t1_no_us_witness_without_a_split_is_refused():
    read = [
        row for row in WITNESSES.values()
        if _judged(row) and not row["events"] and sonde.traded(row.get("quote"))
    ]
    assert len(read) >= 100
    assert [row["read_at"] for row in read if _verdict(row)] == []


def test_t3_a_series_that_carries_its_split_is_never_refused():
    carried = [
        row for p in FROZEN for row in p["rows"].values()
        if _judged(row) and any(ratio for _, _, ratio in row["series"])
    ]
    assert len(carried) >= 100
    assert [row["read_at"] for row in carried if _verdict(row)] == []


def test_without_a_dated_quote_only_the_plan_can_refuse():
    row = FROZEN[-1]["rows"]["BLNK"]
    assert split_series.refusal(_records(row["series"]), None, row["events"]) is None
    assert split_series.refusal(_records(row["series"]), {}, row["events"]) is None


def test_the_refusal_names_what_disagrees():
    row = FROZEN[-1]["rows"]["BLNK"]
    found = split_series.refusal(_records(row["series"]), row["quote"], row["events"])
    assert found["traded_day"] == "2026-12-10"
    assert found["traded_price"] == pytest.approx(0.1998)
    assert found["series_close"] == pytest.approx(5.994, rel=1e-3)
    assert found["rule_text"] == split_series.RULES["cotation"]


# ---------------------------------------------------------------------------
# Dans les trois réponses qui lisent `quality.load_prices`
# ---------------------------------------------------------------------------


class _Divided(_Yf):
    """`BLNK` le 11/12 à 03:48 UTC : série au 1 pour 30, cotation et plan d'avant."""

    ROW = FROZEN[-1]["rows"]["BLNK"]

    async def get_history(self, symbol: str, period: str = "max", *, auto_adjust: bool = True) -> Any:
        return _records(self.ROW["series"])

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        return self.ROW["quote"]

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return self.ROW["events"]


class _Checked(_Yf):
    """AAPL de la fixture, cotée au cours de sa dernière clôture, plan lu."""

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        last = [row for row in _history() if row["Close"]][-1]
        return {
            "regularMarketPrice": last["Close"],
            # 20:00 UTC : 15:00 à New York, le jour de la dernière clôture.
            "regularMarketTime": int(
                datetime.fromisoformat(str(last["Date"])[:10] + "T20:00:00+00:00").timestamp()
            ),
            "exchangeTimezoneName": "America/New_York",
        }

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_load_prices_refuses_a_divided_series_and_names_why():
    market = run(quality.load_prices("BLNK", _Divided()))
    assert market["status"] == "unavailable"
    assert market["reason"] == REASON
    assert "closes" not in market and "splits" not in market
    assert market["split_check"]["rule"] == "cotation"


def test_a_consistent_series_is_served_and_says_it_was_checked():
    market = run(quality.load_prices("AAPL", _Checked()))
    assert market["status"] == "loaded"
    assert market["split_check"] == {"status": "consistent"}


@pytest.mark.parametrize(("broken", "reason"), [
    ("get_quote_snapshot", "quote_unreadable"),
    ("get_split_events", "split_plan_unreadable"),
])
def test_an_unreadable_check_serves_the_price_and_says_so(broken, reason):
    class _Broken(_Checked):
        pass

    async def fail(self, symbol):
        raise RuntimeError("HTTP 503")

    setattr(_Broken, broken, fail)
    market = run(quality.load_prices("AAPL", _Broken()))
    assert market["status"] == "loaded"
    assert market["split_check"] == {"status": "unverifiable", "reason": reason}


def test_the_three_answers_name_the_refusal_and_keep_it_ten_minutes():
    edgar = _Edgar()
    assert run(quality.get_quality("BLNK", edgar, _Divided()))["market_data"]["reason"] == REASON
    assert edgar.cache.only_ttl("quality") == SHORT
    bands = run(relative_value.get_valuation_bands("BLNK", edgar, _Divided()))
    assert bands["price_basis"]["reason"] == REASON
    assert edgar.cache.only_ttl("relative_valuation") == SHORT
    block = run(relative_value.load_peer_block("BLNK", [], edgar, _Divided()))
    assert block["multiples"]["pe"]["target_reason"] == REASON
    assert edgar.cache.only_ttl("relative_valuation_peers") == SHORT


def test_the_three_caches_were_bumped():
    """Une réponse calculée sur une série divisée avant l'heure vivrait encore 24 h."""
    assert int(quality.QUALITY_CACHE_VERSION[1:]) >= 8
    assert int(relative_value.RELATIVE_VALUATION_CACHE_VERSION[1:]) >= 7
    assert int(relative_value.PEERS_CACHE_VERSION[1:]) >= 6

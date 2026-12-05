"""D90 — un payload de risque rangé sous une séance que la source n'a pas close.

Mesuré le 2026-12-05 (`docs/phase0/risque-cloture.md`) : `/portfolio/risk` servait
`as_of` 2026-12-04 avec cinq lignes sur six arrêtées au 03/12, parce que Yahoo
servait la ligne du 04 sans clôture, et le payload restait rangé sous la clé du
04 jusqu'à sa rotation (24 h au plus). La règle : une ligne est EN RETARD quand
le calendrier publié de sa place porte une séance après sa dernière clôture et
au plus tard à la séance de la clé. Un payload qui a une ligne en retard vit
dix minutes et la nomme ; un férié de la place n'est pas un retard.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pytest

from app.config import CACHE_TTL
from app.services import risk as risk_mod
from app.services.portfolio_stress import STRESS_SHAPE_VERSION, PortfolioStressService
from app.services.risk import RiskService, missed_sessions, session_check_block
from app.services.risk_metrics import TICKER_RISK_METRICS_SHAPE_VERSION
from app.services.volatility_cones import CONE_SHAPE_VERSION
from tests.test_risk import _closes, _rates, _rows

NY, BERLIN = "America/New_York", "Europe/Berlin"
POSITIONS = [
    {"ticker": "EOG", "currency": "USD", "quantity_held": 0.37901706},
    {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.00136051},
]
# Les fixtures s'arrêtent au mercredi 2026-08-19.
LAST = date(2026, 8, 19)


# --- La règle --------------------------------------------------------------------


def test_a_line_one_session_behind_a_traded_day_is_behind():
    # Le cas mesuré : dernière clôture le 03/12, séance de la clé le 04/12.
    assert missed_sessions(date(2026, 12, 3), date(2026, 12, 4), NY) is True
    assert missed_sessions(date(2026, 12, 3), date(2026, 12, 4), BERLIN) is True


def test_a_line_closed_on_the_session_is_not_behind():
    assert missed_sessions(date(2026, 12, 4), date(2026, 12, 4), NY) is False


def test_a_weekend_key_still_sees_the_friday_it_missed():
    # Samedi après 16:00 New York, la clé porte le samedi : le vendredi manqué
    # reste un retard, le samedi lui-même n'en est pas un.
    assert missed_sessions(date(2026, 12, 3), date(2026, 12, 5), NY) is True
    assert missed_sessions(date(2026, 12, 4), date(2026, 12, 5), NY) is False


def test_a_frankfurt_holiday_where_new_york_trades_is_not_a_gap():
    # 24/12/2026 : New York cote (séance courte), Francfort est fermé
    # (Phase 0 §M3, neuf jours de ce type en 2025-2026).
    assert missed_sessions(date(2026, 12, 23), date(2026, 12, 24), BERLIN) is False
    assert missed_sessions(date(2026, 12, 23), date(2026, 12, 24), NY) is True


def test_an_untabulated_place_is_not_judged():
    assert missed_sessions(date(2026, 12, 3), date(2026, 12, 4), "Asia/Tokyo") is None
    assert missed_sessions(date(2026, 12, 3), date(2026, 12, 4), None) is None


def test_a_day_beyond_the_calendar_bounds_is_not_judged():
    assert missed_sessions(date(2030, 1, 1), date(2030, 1, 3), NY) is None


# --- Le bloc servi ----------------------------------------------------------------


def test_the_block_names_the_late_lines_and_the_unjudged_ones_apart():
    lines = [
        ("EOG", "EOG", date(2026, 12, 3), NY),
        ("AIXA", "AIXA.DE", date(2026, 12, 3), BERLIN),
        ("TTAN", "TTAN", date(2026, 12, 4), NY),
        ("6525.T", "6525.T", date(2026, 12, 3), "Asia/Tokyo"),
        ("X", "X", None, NY),
        ("Y", "Y", date(2026, 12, 3), None),
    ]
    block = session_check_block(date(2026, 12, 4), lines)

    assert block["session"] == "2026-12-04"
    assert [row["ticker"] for row in block["lines_behind"]] == ["EOG", "AIXA"]
    assert block["lines_behind"][1] == {
        "ticker": "AIXA", "quote_ticker": "AIXA.DE",
        "last_close": "2026-12-03", "exchange_calendar": "XETR",
    }
    assert {row["ticker"]: row["reason"] for row in block["lines_not_checked"]} == {
        "6525.T": "exchange_not_tabulated",
        "X": "no_series",
        "Y": "timezone_unavailable",
    }
    assert block["complete"] is False
    assert block["cache_ttl_seconds"] == CACHE_TTL["risk_open"] == 600


def test_a_full_session_keeps_the_seven_days():
    lines = [("EOG", "EOG", date(2026, 12, 4), NY), ("AIXA", "AIXA.DE", date(2026, 12, 4), BERLIN)]
    block = session_check_block(date(2026, 12, 4), lines)
    assert block["lines_behind"] == [] and block["lines_not_checked"] == []
    assert block["complete"] is True
    assert block["cache_ttl_seconds"] == CACHE_TTL["risk"]


def test_an_unjudged_line_alone_does_not_shorten_the_cache_but_is_not_complete():
    block = session_check_block(date(2026, 12, 4), [("6525.T", "6525.T", date(2026, 12, 3), "Asia/Tokyo")])
    assert block["complete"] is None
    assert block["cache_ttl_seconds"] == CACHE_TTL["risk"]


# --- Le câblage dans `compute` ------------------------------------------------------


class _Yf:
    TZ = {"EOG": NY, "AIXA.DE": BERLIN}

    async def get_history(self, symbol: str, period: str, interval: str) -> list[dict]:
        return _rows({"EOG": "closes_EOG.json", "AIXA.DE": "closes_AIXA_DE.json"}[symbol])

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {"exchangeTimezoneName": self.TZ[symbol]}


class _Ecb:
    async def get_eurusd_reference_rates(self, start: date, end: date) -> dict[str, float]:
        return _rates()


class _RecordingCache:
    def __init__(self) -> None:
        self.ttls: list[int] = []

    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.ttls.append(ttl)

    @staticmethod
    def build_key(namespace: str, *parts: Any) -> str:
        return ":".join([namespace, *map(str, parts)])


def _compute(monkeypatch, cutoff: date, positions=POSITIONS) -> tuple[dict, list[int]]:
    monkeypatch.setattr(risk_mod, "last_closed_session_date", lambda: cutoff)
    cache = _RecordingCache()
    payload = asyncio.run(RiskService(cache=cache, yfinance=_Yf(), ecb=_Ecb()).compute(positions))
    return payload, cache.ttls


def test_compute_keeps_a_complete_session_for_seven_days(monkeypatch):
    assert max(_closes("closes_EOG.json")) == LAST
    payload, ttls = _compute(monkeypatch, LAST, POSITIONS[:1])
    assert payload["session_check"]["complete"] is True
    assert ttls == [CACHE_TTL["risk"]]


def test_the_frozen_fixtures_already_carry_the_defect(monkeypatch):
    # La fixture AIXA.DE s'arrête au mardi 18/08, celle d'EOG au 19/08 : sous la
    # clé du 19, Francfort a coté le 19 et la ligne ne le porte pas.
    assert max(_closes("closes_AIXA_DE.json")) == date(2026, 8, 18)
    payload, ttls = _compute(monkeypatch, LAST)
    check = payload["session_check"]
    assert [row["ticker"] for row in check["lines_behind"]] == ["AIXA"]
    assert ttls == [CACHE_TTL["risk_open"]]


def test_compute_names_the_late_lines_and_lives_ten_minutes(monkeypatch):
    payload, ttls = _compute(monkeypatch, date(2026, 8, 20))
    check = payload["session_check"]
    assert [row["ticker"] for row in check["lines_behind"]] == ["EOG", "AIXA"]
    assert ttls == [CACHE_TTL["risk_open"]]
    # Aucune clôture reportée ni inventée : `as_of` reste la dernière clôture
    # lue, la séance de la clé est servie à part, et chaque ligne garde la sienne.
    assert payload["as_of"] == "2026-08-19" and check["session"] == "2026-08-20"
    assert {row["last_session"] for row in payload["positions"]} == {"2026-08-19", "2026-08-18"}


def test_the_shape_version_moved_with_the_block():
    assert int(risk_mod.PORTFOLIO_SHAPE_VERSION.removeprefix("v")) >= 12


# --- Le stress historique (D90-2) ---------------------------------------------------


class _StressYf(_Yf):
    async def get_history(
        self, symbol: str, period: str, interval: str, *, auto_adjust: bool = True
    ) -> list[dict]:
        # La référence ne date que des épisodes passés : elle n'est pas jugée.
        return await super().get_history("EOG" if symbol == "^GSPC" else symbol, period, interval)


class _StressEcb:
    async def get_eurusd_reference_rates(self, start: date, end: date) -> dict[str, float]:
        return _rates()


def _stress(day: date, yfinance=None) -> tuple[dict, list[int]]:
    cache = _RecordingCache()
    service = PortfolioStressService(cache=cache, yfinance=yfinance or _StressYf(), ecb=_StressEcb())
    # 23:00 UTC : après 16:00 New York, la clé porte `day`.
    clock = datetime(day.year, day.month, day.day, 23, 0, tzinfo=timezone.utc)
    return asyncio.run(service.compute(POSITIONS, now=clock)), cache.ttls


def test_stress_names_the_late_lines_and_lives_ten_minutes():
    payload, ttls = _stress(date(2026, 8, 20))
    check = payload["session_check"]
    assert [row["ticker"] for row in check["lines_behind"]] == ["EOG", "AIXA"]
    assert check["cache_ttl_seconds"] == CACHE_TTL["risk_open"]
    assert ttls == [CACHE_TTL["risk_open"]]
    # Chaque ligne garde la séance qui l'a réellement valorisée.
    assert payload["as_of"] == "2026-08-20"
    assert payload["weights"]["per_line_sessions"] == {"EOG": "2026-08-19", "AIXA": "2026-08-18"}


def test_stress_keeps_a_complete_session_for_its_own_duration(monkeypatch):
    class _OnTime(_StressYf):
        async def get_history(self, symbol, period, interval, *, auto_adjust=True):
            return await super().get_history("EOG", period, interval)

    monkeypatch.setitem(CACHE_TTL, "portfolio_stress", 1234)
    payload, ttls = _stress(LAST, _OnTime())
    assert payload["session_check"]["complete"] is True
    assert payload["session_check"]["cache_ttl_seconds"] == 1234
    assert ttls == [1234]


def test_stress_without_a_timezone_says_so_instead_of_claiming_complete():
    class _NoInfo(_StressYf):
        async def get_info(self, symbol):
            raise RuntimeError("source muette")

    payload, ttls = _stress(date(2026, 8, 20), _NoInfo())
    check = payload["session_check"]
    assert {row["reason"] for row in check["lines_not_checked"]} == {"timezone_unavailable"}
    assert check["complete"] is None
    assert ttls == [CACHE_TTL["portfolio_stress"]]


def test_the_stress_shape_version_moved_with_the_block():
    assert int(STRESS_SHAPE_VERSION.removeprefix("v")) >= 3


# --- Les trois payloads d'un titre (D90-3) ------------------------------------------


class _TickerYf:
    """`symbole -> (fixture, fuseau)`. Mêmes séries que le portefeuille."""

    def __init__(self, book: dict[str, tuple[str, str]]) -> None:
        self.book = book

    async def get_history(
        self, symbol: str, period: str, interval: str, *, auto_adjust: bool = True
    ) -> list[dict]:
        return _rows(self.book[symbol][0])

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {"exchangeTimezoneName": self.book[symbol][1], "currency": "USD"}


def _ticker(method: str, yfinance: _TickerYf, *args: str, day: date, hour: int = 23):
    cache = _RecordingCache()
    service = RiskService(cache=cache, yfinance=yfinance, ecb=_Ecb())
    clock = datetime(day.year, day.month, day.day, hour, 0, tzinfo=timezone.utc)
    payload = asyncio.run(getattr(service, method)(*args, now=clock))
    return payload, cache.ttls


METRICS = "compute_ticker_risk_metrics"
SINGLE = ["compute_ticker_volatility", "compute_ticker_volatility_cones"]


@pytest.mark.parametrize("method", SINGLE)
def test_a_ticker_payload_behind_its_session_lives_ten_minutes(method):
    yf = _TickerYf({"EOG": ("closes_EOG.json", NY)})
    late, ttls = _ticker(method, yf, "EOG", day=date(2026, 8, 20))
    assert late["as_of"] == "2026-08-19"
    assert [row["last_close"] for row in late["session_check"]["lines_behind"]] == ["2026-08-19"]
    assert ttls == [CACHE_TTL["risk_open"]]

    full, ttls = _ticker(method, yf, "EOG", day=LAST)
    assert full["session_check"]["complete"] is True
    assert ttls == [CACHE_TTL["risk"]]


@pytest.mark.parametrize("method", [*SINGLE, METRICS])
def test_an_untabulated_place_says_it_is_not_judged(method):
    tokyo = ("closes_EOG.json", "Asia/Tokyo")
    yf = _TickerYf({"6525.T": tokyo, "^N225": tokyo})
    args = ("6525.T", "^N225") if method == METRICS else ("6525.T",)
    payload, ttls = _ticker(method, yf, *args, day=date(2026, 8, 21))
    check = payload["session_check"]
    assert {row["reason"] for row in check["lines_not_checked"]} == {"exchange_not_tabulated"}
    assert check["complete"] is None
    assert ttls == [CACHE_TTL["risk_metrics" if method == METRICS else "risk"]]


def test_risk_metrics_name_a_late_benchmark():
    yf = _TickerYf({"EOG": ("closes_EOG.json", NY), "^GSPC": ("closes_AIXA_DE.json", NY)})
    payload, ttls = _ticker(METRICS, yf, "EOG", "^GSPC", day=LAST)
    assert [row["ticker"] for row in payload["session_check"]["lines_behind"]] == ["^GSPC"]
    assert ttls == [CACHE_TTL["risk_open"]]


def test_risk_metrics_keep_a_complete_session_for_their_own_duration(monkeypatch):
    monkeypatch.setitem(CACHE_TTL, "risk_metrics", 4321)
    yf = _TickerYf({"EOG": ("closes_EOG.json", NY), "^GSPC": ("closes_EOG.json", NY)})
    payload, ttls = _ticker(METRICS, yf, "EOG", "^GSPC", day=LAST)
    assert payload["session_check"]["complete"] is True
    assert ttls == [4321]


def test_a_new_york_index_is_not_late_while_new_york_is_still_open():
    # 17:00 UTC le 19 : Francfort a clos (19:00), New York non (13:00). La clé
    # porte le 19 ; l'indice arrêté au 18 n'a rien manqué.
    yf = _TickerYf(
        {"AIXA.DE": ("closes_EOG.json", BERLIN), "^GSPC": ("closes_AIXA_DE.json", NY)}
    )
    payload, ttls = _ticker(METRICS, yf, "AIXA.DE", "^GSPC", day=LAST, hour=17)
    assert payload["session_check"]["session"] == "2026-08-19"
    assert payload["session_check"]["lines_behind"] == []
    assert ttls == [CACHE_TTL["risk_metrics"]]


def test_a_silent_benchmark_is_still_not_cached_and_the_block_says_so():
    class _Silent(_TickerYf):
        async def get_history(self, symbol, period, interval, *, auto_adjust=True):
            if symbol == "^GSPC":
                raise RuntimeError("indice muet")
            return await super().get_history(symbol, period, interval)

    both = ("closes_EOG.json", NY)
    payload, ttls = _ticker(METRICS, _Silent({"EOG": both, "^GSPC": both}), "EOG", "^GSPC", day=LAST)
    check = payload["session_check"]
    assert check["complete"] is None and check["cache_ttl_seconds"] is None
    assert ttls == []


def test_the_three_ticker_shape_versions_moved_with_the_block():
    assert int(risk_mod.TICKER_VOLATILITY_SHAPE_VERSION.removeprefix("v")) >= 4
    assert int(CONE_SHAPE_VERSION.removeprefix("v")) >= 2
    assert int(TICKER_RISK_METRICS_SHAPE_VERSION.removeprefix("v")) >= 2

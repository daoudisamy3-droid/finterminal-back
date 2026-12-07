"""D139 — un calendrier de dividendes non lu n'est pas « aucun dividende détaché ».

Mesures : `docs/phase0/calendrier-dividendes.md`. Les réponses de Yahoo sont
réduites à ce que le lecteur lit ; dates et montants sont ceux du gel.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from curl_cffi import requests as curl_requests

from app.config import CACHE_TTL
from app.exceptions import RateLimitError, SourceUnavailableError, TickerNotFoundError
from app.services.dividend_reconciliation import parse_dividends, reconcile_ticker
from app.services.portfolio_service import load_dividend_map
from app.services.yfinance_service import YFinanceService
from tests.test_plan_divisions import _Cache, _Response, _tx

run = asyncio.run
NEW_YORK = "America/New_York"


def _at(day: str, zone: str = NEW_YORK) -> int:
    return int(datetime.fromisoformat(f"{day}T09:30:00").replace(tzinfo=ZoneInfo(zone)).timestamp())


def _chart(*events: tuple[int, float], zone: str = NEW_YORK, candles: int = 300) -> _Response:
    result: dict[str, Any] = {
        "meta": {"exchangeTimezoneName": zone},
        "timestamp": list(range(candles)),
    }
    if events:
        result["events"] = {
            "dividends": {str(when): {"date": when, "amount": amount} for when, amount in events}
        }
    return _Response({"chart": {"result": [result], "error": None}})


class _Session:
    """Une réponse par pas de la série ; une exception se lève."""

    def __init__(self, daily: Any, monthly: Any) -> None:
        self.answers = {"1d": daily, "1mo": monthly}
        self.calls: list[str] = []

    def get(self, url: str, *, params: dict[str, Any], **_: Any) -> Any:
        self.calls.append(params["interval"])
        answer = self.answers[params["interval"]]
        if isinstance(answer, Exception):
            raise answer
        return answer


class _TimedCache(_Cache):
    def __init__(self) -> None:
        super().__init__()
        self.ttl: dict[str, int] = {}

    async def set(self, key: str, value: Any, ttl: int) -> None:
        await super().set(key, value, ttl)
        self.ttl[key] = ttl


def _yf(daily: Any, monthly: Any) -> YFinanceService:
    service = YFinanceService(_TimedCache())
    service.session = _Session(daily, monthly)
    return service


def test_the_calendar_keeps_the_shape_the_readers_parse():
    both = _chart((_at("2026-07-17"), 1.02), (_at("2026-10-16"), 1.02))

    raw = run(_yf(both, both).get_dividends("EOG"))

    assert raw == {"2026-07-17 00:00:00-04:00": 1.02, "2026-10-16 00:00:00-04:00": 1.02}


def test_two_detachments_of_the_same_month_are_both_kept():
    """`MAIN` : le mensuel n'en garde qu'un par mois, 33 perdus sur 257."""
    daily = _chart((_at("2026-09-08"), 0.265), (_at("2026-09-21"), 0.3))
    monthly = _chart((_at("2026-09-08"), 0.265))

    assert list(run(_yf(daily, monthly).get_dividends("MAIN")).values()) == [0.265, 0.3]


def test_the_eve_of_a_split_the_calendar_is_whole_and_in_order():
    """`RC` le 2026-12-07 : 1 détachement sur 57 dans le quotidien, 0 servi."""
    daily = _chart((_at("2026-09-30"), 0.01), candles=1)
    monthly = _chart((_at("2026-03-31"), 0.01), (_at("2026-06-30"), 0.01), (_at("2026-09-30"), 0.01))

    raw = run(_yf(daily, monthly).get_dividends("RC"))

    assert [str(day) for day, _ in parse_dividends(raw)] == ["2026-03-31", "2026-06-30", "2026-09-30"]
    assert list(raw) == sorted(raw)


def test_a_detachment_still_to_come_is_left_out():
    """`5606.KL`, lue la veille au soir : le dividende du 08/12 y était déjà."""
    soon = int((datetime.now(timezone.utc) + timedelta(hours=7)).timestamp())
    both = _chart((_at("2026-06-08"), 0.07), (soon, 0.075))

    assert list(run(_yf(both, both).get_dividends("5606.KL")).values()) == [0.07]


def test_no_dividend_is_an_answer_kept_as_long_as_the_split_plan():
    """Le montant est à l'échelle des divisions : il ne survit pas à leur plan."""
    service = _yf(_chart(), _chart())

    assert run(service.get_dividends("TTAN")) == {}
    assert run(service.get_dividends("TTAN")) == {}
    assert service.session.calls == ["1d", "1mo"]
    assert list(service.cache.ttl.values()) == [CACHE_TTL["splits"]]


@pytest.mark.parametrize("broken", ["1d", "1mo"])
@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (curl_requests.exceptions.Timeout("coupé"), SourceUnavailableError),
        (_Response(status=503), SourceUnavailableError),
        (_Response(status=429), RateLimitError),
        (_Response(status=404), TickerNotFoundError),
        (_chart(candles=0), SourceUnavailableError),
    ],
    ids=["reseau", "503", "429", "404", "sans-bougie"],
)
def test_one_unread_series_raises_and_nothing_is_kept(
    broken: str, answer: Any, error: type[Exception]
):
    whole = _chart((_at("2026-10-16"), 1.02))
    service = _yf(whole, whole)
    service.session.answers[broken] = answer

    with pytest.raises(error):
        run(service.get_dividends("EOG"))
    assert service.cache.store == {}

    service.session.answers[broken] = whole
    assert list(run(service.get_dividends("EOG")).values()) == [1.02]


def test_an_outage_makes_the_line_unknown_never_none_detached():
    """Mesuré en D137 : `none_detached` et 0.0, sept jours durant."""
    cut = curl_requests.exceptions.Timeout("coupé")
    txs = [_tx("BUY", "2026-04-20", 1.0, 100.0, "EOG")]
    as_of = datetime(2026, 12, 7).date()

    plan = run(load_dividend_map(_yf(cut, cut), ["EOG"]))
    assert plan == {"EOG": None}
    line = reconcile_ticker(txs, plan["EOG"], as_of=as_of)
    assert (line["status"], line["dividends_native"]) == ("unknown", None)

    whole = _chart((_at("2026-07-17"), 1.02))
    plan = run(load_dividend_map(_yf(whole, whole), ["EOG"]))
    line = reconcile_ticker(txs, plan["EOG"], as_of=as_of)
    assert (line["status"], line["dividends_native"]) == ("unrecorded_detachment", None)

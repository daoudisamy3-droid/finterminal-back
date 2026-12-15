"""D146 — le soir, la ligne du jour d'un ETF sectoriel se sert une heure après la cloche.

Mesures et règle R2 : `docs/phase0/ligne-du-soir.md`. Calendrier XNYS publié,
horloge injectée.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pytest

from app.services import sector_performance as S
from app.services import yfinance_service as ys

#: Lundi 14/12/2026, cloche à 21:00 UTC (16:00 à New York).
D = date(2026, 12, 14)


def _utc(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "now, expected",
    [
        (_utc(14, 20, 59), None),  # en séance
        (_utc(14, 21, 59), None),  # moins d'une heure après la cloche
        (_utc(14, 22, 0), D),
        (_utc(15, 4, 59), D),  # encore le 14 à New York
        (_utc(15, 5, 0), None),  # minuit à New York : la règle d'avant suffit
        (_utc(12, 23, 0), None),  # samedi
        (_utc(25, 23, 0), None),  # férié
        (_utc(24, 18, 59), None),  # séance écourtée : cloche à 18:00 UTC
        (_utc(24, 19, 0), date(2026, 12, 24)),
    ],
)
def test_the_evening_session_is_the_published_one(now: datetime, expected: date | None) -> None:
    assert S.settled_evening(now) == expected


def test_an_unreadable_calendar_settles_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_: Any) -> None:
        raise RuntimeError("calendrier")

    monkeypatch.setattr(S, "last_closed_session", _boom)
    assert S.settled_evening(_utc(14, 23)) is None


def _bars(*days: int) -> list[dict[str, Any]]:
    return [{"Date": f"2026-12-{d:02d}T00:00:00-05:00", "Close": 100.0 + d} for d in days]


@pytest.fixture()
def route(monkeypatch: pytest.MonkeyPatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes import discovery as routes

    state: dict[str, Any] = {"bars": _bars(11, 14), "settled": []}

    class _YF:
        async def get_history(self, symbol: str, period: str = "max", interval: str = "1d",
                              *, settled_day: date | None = None):
            state["settled"].append(settled_day)
            return state["bars"]

    app = FastAPI()
    app.include_router(routes.router)
    app.state.yfinance = _YF()
    app.state.yahoo_discovery = None

    def read(now: datetime) -> dict[str, Any]:
        monkeypatch.setattr(routes, "_utcnow", lambda: now)
        body = TestClient(app).get("/api/v1/markets/sector-performance").json()
        return body["data"]["sectors"][0]

    read.state = state  # type: ignore[attr-defined]
    return read


def test_an_hour_after_the_bell_the_day_is_served(route) -> None:
    row = route(_utc(14, 22, 30))
    assert row["d"] == "2026-12-14" and row["excluded_partial"] is None
    assert row["horizons"]["day"]["ref_date"] == "2026-12-11"
    assert set(route.state["settled"]) == {D}


def test_within_the_hour_the_day_stays_excluded(route) -> None:
    row = route(_utc(14, 21, 30))
    assert row["d"] == "2026-12-11" and row["excluded_partial"] == "2026-12-14"
    assert set(route.state["settled"]) == {None}


def test_a_missing_line_keeps_the_dated_session_before(route) -> None:
    # De 01:04 à 02:00 UTC le 12/12, la source a retiré la ligne des onze.
    route.state["bars"] = _bars(10, 11)
    row = route(_utc(15, 1, 30))
    assert row["d"] == "2026-12-11" and row["excluded_partial"] is None


@pytest.mark.parametrize(
    "days, ttl_key",
    [((11, 14), "ohlcv_daily"), ((10, 11), "ohlcv_daily_open")],
)
def test_the_evening_read_has_its_own_cache_entry(
    monkeypatch: pytest.MonkeyPatch, days: tuple[int, ...], ttl_key: str
) -> None:
    # Une série lue à 16:05 ne doit pas servir de clôture à 18:00 ; une ligne
    # absente ne doit pas se garder 24 h.
    namespaces: list[str] = []
    ttls: list[str] = []

    async def _capture(self, symbol, namespace, ttl, fetch, *, ttl_key_of=None):
        namespaces.append(namespace)
        ttls.append(ttl_key_of(_bars(*days)))
        return _bars(*days)

    monkeypatch.setattr(ys.YFinanceService, "_get_or_fetch", _capture)
    monkeypatch.setattr(ys, "last_closed_session_date", lambda: D)
    service = ys.YFinanceService.__new__(ys.YFinanceService)
    asyncio.run(service.get_history("XLK", period="2y"))
    asyncio.run(service.get_history("XLK", period="2y", settled_day=D))
    plain, settled = namespaces
    assert settled == f"{plain}_settled_2026-12-14"
    assert ttls[1] == ttl_key

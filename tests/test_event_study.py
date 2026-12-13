"""R82-1 : l'étude d'événements, rejouée sur le gel de sa Phase 0.

Mesures : `docs/phase0/etudes-evenements.md`. La sonde calcule sans importer
ce module : sur les mêmes séances, les deux doivent rendre les mêmes cumuls.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import OutOfCoverageError, SourceUnavailableError, TickerNotFoundError
from app.main import out_of_coverage_handler
from app.routes.ticker import get_services, router
from app.services import event_study as E
from scripts import measure_etudes_evenements as m

GEL = json.loads(m.FROZEN.read_text(encoding="utf-8"))
KINDS = {"earnings": "resultats", "dividends": "detachements", "fed": "fed",
         "filings": "depots_sec"}


def _days(raw: dict[str, float]) -> dict[date, float]:
    return {date.fromisoformat(d): v for d, v in raw.items()}


def _raw_events(symbol: str, kind: str) -> list[dict[str, Any]]:
    title = GEL["titles"][symbol]
    return [{"at": at} for at in {
        "earnings": title["earnings"],
        "dividends": list(title["dividends"]),
        "fed": [f"{d}T14:00:00-05:00" for d in GEL["fomc"]],
        "filings": [f[0] for f in title["filings"]],
    }[kind]]


def _build(symbol: str, kind: str, earnings: Any = "gel") -> dict[str, Any]:
    title, index = GEL["titles"][symbol], m.PANEL[symbol]
    return E.build(
        kind, _raw_events(symbol, kind),
        title["earnings"] if earnings == "gel" else earnings,
        closes=_days(title["closes"]), dividends=_days(title["dividends"]),
        index=_days(GEL["indices"][index]), timezone_name=m.ZONES[index],
    )


@pytest.mark.parametrize("symbol", list(m.PANEL))
@pytest.mark.parametrize("kind", E.KINDS)
def test_the_abnormal_returns_are_the_phase0_ones(symbol: str, kind: str) -> None:
    sessions, y, x = m.series(GEL, symbol)
    ranks = m.event_ranks(GEL, symbol, sessions)
    skip = {r + k for r in ranks["resultats"] for k in (-1, 0, 1)}
    expected = {
        sessions[r]: [round(float(v) * 100, 4) for v in found[0]]
        for r in ranks[KINDS[kind]]
        if (found := m.abnormal(y, x, r, 120, skip=skip)) is not None
    }
    data = _build(symbol, kind)
    assert {e["day_zero"]: e["abnormal_pct"] for e in data["events"]} == expected
    assert data["summary"]["events"] == len(expected)


def test_the_mean_its_standard_error_and_the_size_are_those_of_the_events() -> None:
    data = _build("TMDX", "earnings")
    cars = np.array([e["car_pct"] for e in data["events"]])
    s = data["summary"]
    assert s["mean_car_pct"] == pytest.approx(cars.mean(), abs=1e-3)
    assert s["standard_error_pct"] == pytest.approx(
        cars.std(ddof=1) / math.sqrt(len(cars)), abs=1e-3)
    assert s["mean_abs_car_pct"] == pytest.approx(np.abs(cars).mean(), abs=1e-3)
    # L'ampleur bouge, pas le sens : le constat de R82-0, relu ici.
    assert s["mean_abs_car_pct"] > 2 * data["ordinary"]["mean_abs_car_pct"]
    assert abs(s["mean_car_pct"]) < 2 * s["standard_error_pct"]
    assert data["summary_without_confounded"] is None


def test_past_earnings_leave_the_estimation_and_are_counted() -> None:
    for e in _build("EOG", "earnings")["events"]:
        block = e["estimation"]
        assert block["sessions_used"] + block["sessions_excluded"] == 120
    assert any(e["estimation"]["sessions_excluded"] for e in _build("EOG", "earnings")["events"])


def test_filings_next_to_earnings_are_marked_and_the_mean_exists_without_them() -> None:
    confounded = total = 0
    for symbol in m.PANEL:
        data = _build(symbol, "filings")
        marks = [e["confounded_with_earnings"] for e in data["events"]]
        assert data["summary_without_confounded"]["events"] == marks.count(False)
        confounded, total = confounded + sum(marks), total + len(marks)
    assert 0.10 < confounded / total < 0.15  # C7 : 12,4 % sur tous les dépôts


def test_under_four_events_there_is_no_mean_but_the_events_stay() -> None:
    data = E.build(
        "earnings", _raw_events("EOG", "earnings")[-3:], GEL["titles"]["EOG"]["earnings"],
        closes=_days(GEL["titles"]["EOG"]["closes"]), dividends={},
        index=_days(GEL["indices"]["^GSPC"]), timezone_name="America/New_York")
    assert 1 <= len(data["events"]) <= 3
    for key in ("mean_car_pct", "standard_error_pct", "mean_abs_car_pct", "mean_abs_day_zero_pct"):
        assert data["summary"][key] is None
    assert data["summary"]["unavailable_reason"] == "fewer_than_four_events"


def test_unreadable_earnings_dates_are_said_never_assumed_absent() -> None:
    data = _build("EOG", "filings", earnings=None)
    assert data["earnings_excluded_from_estimation"] is False
    assert data["earnings_unavailable_reason"] == "earnings_dates_unavailable"
    assert {e["confounded_with_earnings"] for e in data["events"]} == {None}
    assert data["summary"]["mean_car_pct"] is not None
    assert data["summary_without_confounded"]["mean_car_pct"] is None
    assert data["summary_without_confounded"]["events"] is None
    assert data["ordinary"]["mean_abs_car_pct"] is None


def test_no_earnings_date_in_the_series_is_not_no_earnings() -> None:
    # RIO : onze résultats servis, tous antérieurs à la série.
    data = _build("EOG", "dividends", earnings=["2012-02-01T08:00:00-05:00"])
    assert data["earnings_unavailable_reason"] == "no_earnings_date_in_series"
    assert data["earnings_excluded_from_estimation"] is False
    assert {e["confounded_with_earnings"] for e in data["events"]} == {None}
    assert data["ordinary"]["unavailable_reason"] == "no_earnings_date_in_series"


SESSIONS = [date(2026, 11, 25), date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1)]


@pytest.mark.parametrize("instant,zone,expected", [
    ("2026-11-30T15:59:00-05:00", "America/New_York", 2),
    ("2026-11-30T16:00:00-05:00", "America/New_York", 3),
    ("2026-11-28T09:00:00-05:00", "America/New_York", 2),  # samedi
    ("2026-11-30T21:30:00Z", "America/New_York", 3),  # 16 h 30 à New York
    ("2026-11-30T17:45:00+01:00", "Europe/Berlin", 3),  # après l'enchère, avant 18 h
    ("2026-11-26", "America/New_York", 1),  # date sans heure, jour férié
    ("2026-11-27", "Asia/Tokyo", 1),  # sans heure, aucune clôture requise
])
def test_day_zero_is_the_first_session_closing_after_the_instant(
    instant: str, zone: str, expected: int
) -> None:
    assert E.day_zero(SESSIONS, instant, zone) == (expected, None)


@pytest.mark.parametrize("instant,zone,reason", [
    ("2026-11-27T09:00:00+09:00", "Asia/Tokyo", "close_hour_not_measured"),
    ("2026-11-27T09:00:00+09:00", None, "close_hour_not_measured"),
    ("2026-11-01", "America/New_York", "before_series"),
    ("2026-12-01T17:00:00-05:00", "America/New_York", "window_not_complete"),
])
def test_an_event_that_cannot_be_placed_names_its_reason(
    instant: str, zone: str | None, reason: str
) -> None:
    assert E.day_zero(SESSIONS, instant, zone) == (None, reason)


def test_two_filings_on_one_session_are_one_event() -> None:
    title = GEL["titles"]["EOG"]
    days = sorted(title["closes"])
    day = days[-40]
    raw = [{"at": f"{day}T14:00:00Z", "accession": "a"}, {"at": f"{day}T15:00:00Z", "accession": "b"},
           {"at": None, "accession": "c"}]
    data = E.build("filings", raw, [], closes=_days(title["closes"]), dividends={},
                   index=_days(GEL["indices"]["^GSPC"]), timezone_name="America/New_York")
    assert [len(e["published"]) for e in data["events"]] == [2]
    assert data["not_measured"] == [
        {"at": None, "accession": "c", "reason": "acceptance_time_missing"}]


def test_source_rows_are_filtered_the_phase0_way() -> None:
    assert E.earnings_instants([
        {"Earnings Date": "2026-11-05T17:00:00-05:00", "Reported EPS": 1.2},
        {"Earnings Date": "2027-02-05T17:00:00-05:00", "Reported EPS": float("nan")},
        {"Earnings Date": "2027-05-05T17:00:00-04:00", "Reported EPS": None},
    ]) == ["2026-11-05T17:00:00-05:00"]
    meeting = {"meeting_date": "2026-07-29", "held": True, "scheduled": True, "statement_url": "u"}
    assert E.fed_instants([
        meeting, {**meeting, "held": False}, {**meeting, "scheduled": False},
        {**meeting, "statement_url": None}, {**meeting, "meeting_date": None},
    ]) == ["2026-07-29T14:00:00-04:00"]
    row = {"form": "8-K", "items": ["2.02", "5.02"], "accepted_at": "2026-11-05T21:00:00Z",
           "filing_date": "2026-11-05", "accession": "a", "url": "u"}
    kept = E.filing_events([row, {**row, "items": ["2.02", "9.01"]}, {**row, "form": "10-Q"},
                            {**row, "items": None}])
    assert len(kept) == 1 and kept[0]["at"] == "2026-11-05T21:00:00Z"
    assert kept[0]["types"] == [E.ITEM_TO_TYPE["5.02"]]


# --- Route ---------------------------------------------------------------------


class FakeYahoo:
    def __init__(self, market: str | None = "us_market", silent: tuple[str, ...] = (),
                 earnings_down: bool = False) -> None:
        self.market, self.silent, self.earnings_down = market, silent, earnings_down

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {"market": self.market, "exchangeTimezoneName": "America/New_York",
                "currency": "USD"}

    async def get_history(self, symbol: str, period: str, interval: str, *, auto_adjust: bool):
        assert (period, interval, auto_adjust) == ("10y", "1d", False)
        if symbol in self.silent:
            raise SourceUnavailableError("yfinance", "muet")
        if symbol.startswith("^"):
            closes, dividends = GEL["indices"][symbol], {}
        elif symbol in GEL["titles"]:
            closes = GEL["titles"][symbol]["closes"]
            dividends = GEL["titles"][symbol]["dividends"]
        else:
            raise TickerNotFoundError()
        return [{"Date": f"{d}T00:00:00-05:00", "Close": c, "Dividends": dividends.get(d, 0.0)}
                for d, c in closes.items()]

    async def get_earnings_dates(self, symbol: str) -> list[dict[str, Any]]:
        if self.earnings_down:
            raise SourceUnavailableError("yfinance", "muet")
        return [{"Earnings Date": i, "Reported EPS": 1.0} for i in GEL["titles"][symbol]["earnings"]]


class FakeEdgar:
    async def get_cik(self, symbol: str) -> str:
        raise TickerNotFoundError()

    async def get_submissions_resolved(self, symbol: str) -> tuple[dict[str, Any], dict[str, Any]]:
        rows = GEL["titles"][symbol]["filings"]
        return {"cik": "821189", "filings": {"recent": {
            "form": ["8-K"] * len(rows), "filingDate": [r[0][:10] for r in rows],
            "accessionNumber": [f"a{i}" for i in range(len(rows))],
            "acceptanceDateTime": [r[0] for r in rows],
            "items": [",".join(r[1]) for r in rows]}}}, {"merged": False}


class FakeFomc:
    def __init__(self, down: bool = False) -> None:
        self.down = down

    async def get_meetings(self, today: date) -> tuple[dict[str, Any] | None, str | None]:
        if self.down:
            return None, "fed_unreachable"
        return {"meetings": [{"meeting_date": d, "held": True, "scheduled": True,
                              "statement_url": "u"} for d in GEL["fomc"]]}, None


def _client(yahoo: FakeYahoo | None = None, fomc: FakeFomc | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.dependency_overrides[get_services] = lambda: (None, FakeEdgar(), yahoo or FakeYahoo())
    app.state.fomc = fomc or FakeFomc()
    return TestClient(app)


@pytest.mark.parametrize("kind,source", [
    ("earnings", "yfinance"), ("dividends", "yfinance"),
    ("fed", "federal_reserve"), ("filings", "edgar")])
def test_the_route_serves_each_type_with_its_index_and_its_sources(kind: str, source: str) -> None:
    response = _client().get(f"/api/v1/ticker/eog/event-study?type={kind}")
    assert response.status_code == 200
    body = response.json()
    assert (body["source"], body["symbol"], body["family"]) == ("computed", "EOG", "event_study")
    data = body["data"]
    assert data["benchmark"] == {"symbol": "^GSPC", "name": "S&P 500",
                                 "selection": "market_rule", "rule_key": "us_market"}
    assert data["sources"]["events"] == source and data["sources"]["prices"] == "yfinance"
    assert data["sources"]["events_from"] == {
        "fed": GEL["fomc"][0], "filings": min(f[0] for f in GEL["titles"]["EOG"]["filings"])[:10],
    }.get(kind)
    assert data["summary"]["events"] >= 4 and data["summary"]["mean_car_pct"] is not None
    assert len(response.content) < 200_000


def test_the_route_serves_what_the_module_computes() -> None:
    body = _client().get("/api/v1/ticker/EOG/event-study?type=filings").json()["data"]
    expected = _build("EOG", "filings")
    assert body["summary"] == expected["summary"]
    assert body["summary_without_confounded"] == expected["summary_without_confounded"]


def test_the_listing_market_chooses_the_index_not_the_portfolio_mapping() -> None:
    # Le portefeuille range RIO sous le FTSE ; l'ADR cote à New York, et un
    # indice clos à 11 h 30 locales ne dit rien de son après-midi.
    from app.config_portfolio import PORTFOLIO_INDEX_MAPPING

    assert PORTFOLIO_INDEX_MAPPING["RIO"] == "^FTSE"
    GEL["titles"]["RIO"] = GEL["titles"]["EOG"]
    try:
        data = _client().get("/api/v1/ticker/RIO/event-study?type=earnings").json()["data"]
    finally:
        del GEL["titles"]["RIO"]
    assert data["benchmark"]["symbol"] == "^GSPC"


def test_refusals_keep_their_own_names() -> None:
    url = "/api/v1/ticker/{}/event-study?type={}"
    assert _client().get(url.format("ZZZZ", "earnings")).status_code == 404
    assert _client().get(url.format("EOG", "recessions")).status_code == 422
    assert _client().get("/api/v1/ticker/EOG/event-study").json()["data"]["type"] == "earnings"
    for response in (
        _client(FakeYahoo(market="br_market")).get(url.format("EOG", "earnings")),
        _client().get(url.format("AIXA.DE", "filings")),
    ):
        assert response.status_code == 404 and response.json()["error"] == "out_of_coverage"


def test_a_silent_source_is_a_503_never_an_empty_study() -> None:
    url = "/api/v1/ticker/EOG/event-study?type={}"
    assert _client(FakeYahoo(silent=("^GSPC",))).get(url.format("fed")).status_code == 503
    assert _client(FakeYahoo(silent=("EOG",))).get(url.format("fed")).status_code == 503
    assert _client(fomc=FakeFomc(down=True)).get(url.format("fed")).status_code == 503
    down = _client(FakeYahoo(earnings_down=True))
    assert down.get(url.format("earnings")).status_code == 503
    degraded = down.get(url.format("dividends"))
    assert degraded.status_code == 200
    assert degraded.json()["data"]["earnings_unavailable_reason"] == "earnings_dates_unavailable"


def test_the_session_in_progress_never_enters() -> None:
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()

    class WithOpenBar(FakeYahoo):
        async def get_history(self, symbol: str, *args: Any, **kw: Any):
            rows = await super().get_history(symbol, *args, **kw)
            return [*rows, {"Date": tomorrow, "Close": 1.0, "Dividends": 0.0}]

    body = _client(WithOpenBar()).get("/api/v1/ticker/EOG/event-study?type=fed").json()["data"]
    assert body["series"]["last_session"] == max(GEL["titles"]["EOG"]["closes"])

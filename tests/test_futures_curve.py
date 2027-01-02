"""R171 : la courbe des échéances, gardée chaque soir (lot P22).

Yahoo ne garde pas les contrats échus (R160) : ce que la seconde étape de
`valuation_multiples` écrit est la seule mémoire de la courbe. La base est un
vrai SQLite en mémoire ; aucun réseau. `CLH27.NYM` à 80,40 le 2026-12-31 et
`GCG27.CMX` à 3 596,70 sont les clôtures lues par `mesures/r171_sonde.py` le
2027-01-02.
"""

import asyncio
import json
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.database import Base
from app.db.models import FuturesCurveClose
from app.exceptions import TickerNotFoundError
from app.routes import futures_curve as route
from app.services import futures_curve as fc
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_futures_curve as job

TODAY = date(2027, 1, 2)
NAN = float("nan")


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _bars(*pairs):
    return [{"Date": f"{d}T00:00:00-05:00", "Close": c} for d, c in pairs]


#: Deux matières lues, tout le reste « non coté » : la forme d'un soir réel.
HISTORIES = {
    "CLG27.NYM": _bars(("2026-12-30", 81.02), ("2026-12-31", 80.95)),
    "CLH27.NYM": _bars(("2026-12-30", 80.51), ("2026-12-31", 80.40)),
    # Une séance sans clôture (NaN) : aucune ligne, jamais celle de la veille.
    "CLJ27.NYM": _bars(("2026-12-30", 79.90), ("2026-12-31", NAN)),
    "GCG27.CMX": _bars(("2026-12-31", 3596.7)),
}


def _fetch(histories=HISTORIES, broken=()):
    async def fetch(symbol):
        if symbol in broken:
            raise TimeoutError("lecture")
        if symbol not in histories:
            raise TickerNotFoundError()
        return histories[symbol]

    return fetch


def _reader(histories=HISTORIES, broken=()):
    async def read(today):
        return await job.capture(_fetch(histories, broken), today=today)

    return read


def _run(factory, read=None, today=TODAY, dry_run=False) -> int:
    return asyncio.run(job.run(session_factory=factory, today=today, dry_run=dry_run, read=read or _reader()))


def _count(factory) -> int:
    async def q():
        async with factory() as s:
            return (await s.execute(select(func.count()).select_from(FuturesCurveClose))).scalar()

    return asyncio.run(q())


# --- Le registre et les symboles ------------------------------------------------


def test_the_registry_is_the_twenty_one_commodities_of_r160():
    assert len(fc.COMMODITIES) == 21
    assert all(set(c.months) <= set(fc.MONTH_CODES) and c.months for c in fc.COMMODITIES.values())


def test_a_monthly_curve_is_probed_from_last_month_to_twenty_four_months():
    cl = fc.contracts_for("CL=F", TODAY)
    assert (cl[0].symbol, cl[0].delivery_month) == ("CLZ26.NYM", "2026-12")
    assert (cl[-1].symbol, cl[-1].delivery_month) == ("CLF29.NYM", "2029-01")
    assert len(cl) == 26


def test_a_cycle_curve_is_probed_only_on_its_listed_months():
    zw = fc.contracts_for("ZW=F", TODAY)
    assert [c.symbol for c in zw[:3]] == ["ZWZ26.CBT", "ZWH27.CBT", "ZWK27.CBT"]
    assert all(c.symbol[2] in "HKNUZ" for c in zw)


def test_a_missing_nan_or_non_positive_close_is_never_a_row():
    contract = fc.contracts_for("CL=F", TODAY)[2]
    rows = fc.rows_from_history(
        contract,
        _bars(("2026-12-29", None), ("2026-12-30", NAN), ("2026-12-31", 0.0), ("2027-01-01", -3.0)),
        captured_on=TODAY,
    )
    assert rows == []


def test_the_history_window_is_a_month_never_five_days():
    # Mesuré le samedi 2027-01-02 : `5d` rend 0 ligne pour les contrats CME.
    assert fc.HISTORY_PERIOD == "1mo"


# --- La capture -------------------------------------------------------------------


def test_the_capture_names_unlisted_symbols_errors_and_commodities_without_close():
    rows, report = asyncio.run(job.capture(_fetch(broken={"GCG27.CMX"}), today=TODAY))
    assert report["probed"] == len(fc.all_contracts(TODAY))
    assert report["source_errors"] == ["GCG27.CMX: TimeoutError"]
    assert report["contracts_with_close"]["CL=F"] == 3
    assert "GC=F" in report["without_any_close"] and "CL=F" not in report["without_any_close"]
    assert len(rows) == 5  # 2 + 2 + 1 (la séance NaN de CLJ27 n'a pas de ligne)


def test_the_job_writes_then_a_rerun_replaces_never_duplicates():
    factory = _factory()
    # 19 matières sans aucune clôture dans la doublure : sortie 1, lignes écrites.
    assert _run(factory) == job.EXIT_PARTIAL
    assert _count(factory) == 6
    assert _run(factory) == job.EXIT_PARTIAL
    assert _count(factory) == 6


def test_the_job_exits_0_when_every_commodity_has_a_close():
    histories = {fc.contracts_for(k, TODAY)[1].symbol: _bars(("2026-12-31", 10.0)) for k in fc.COMMODITIES}
    factory = _factory()
    assert _run(factory, _reader(histories)) == job.EXIT_OK
    assert _count(factory) == 21


def test_dry_run_writes_nothing_and_no_database_is_exit_3():
    factory = _factory()
    assert _run(factory, dry_run=True) == job.EXIT_PARTIAL
    assert _count(factory) == 0
    assert _run(None) == job.EXIT_NO_DATABASE


def test_it_is_the_second_step_of_the_weekday_multiples_job():
    j = JOBS["valuation_multiples"]
    assert j.steps == (("scripts.refresh_capture_multiples",), ("scripts.refresh_futures_curve",))
    widest = max_interval_between_runs(j.cron).days
    assert j.min_interval_days < widest < FRESHNESS_MAX_AGE_DAYS["futures_curve"]


def test_health_and_the_watchdog_read_the_day_of_the_capture():
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    assert _FRESHNESS_SOURCES["futures_curve"] is FuturesCurveClose.captured_on
    assert _SNAPSHOT_COLUMNS["futures_curve"] is FuturesCurveClose.captured_on
    assert all(j.dataset != "futures_curve" for j in JOBS.values())


def test_the_reader_retries_once_then_names_the_error_and_never_retries_an_unlisted(monkeypatch):
    calls = []

    def read(symbol):
        calls.append(symbol)
        if symbol == "ABSENT":
            raise TickerNotFoundError()
        raise ConnectionError("coupure")

    monkeypatch.setattr(job, "_read_bars", read)
    monkeypatch.setattr(job, "PAUSE_SECONDS", 0)
    monkeypatch.setattr(job, "RETRY_SECONDS", 0)
    with pytest.raises(TickerNotFoundError):
        asyncio.run(job._yahoo_fetch("ABSENT"))
    with pytest.raises(ConnectionError):
        asyncio.run(job._yahoo_fetch("CLH27.NYM"))
    assert calls == ["ABSENT", "CLH27.NYM", "CLH27.NYM"]


# --- La route -------------------------------------------------------------------


def _loaded():
    factory = _factory()
    _run(factory)
    return factory


def _get(monkeypatch, factory, symbol="CL", **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(route, "today_utc", lambda: TODAY)
    app = FastAPI()
    app.include_router(route.router)
    with TestClient(app) as client:
        return client.get(f"/api/v1/markets/commodities/{symbol}/curve", params=params)


def test_the_curve_is_served_nearest_first_with_its_memory(monkeypatch):
    r = _get(monkeypatch, _loaded())
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "yfinance"
    data = body["data"]
    assert (data["commodity"], data["session_date"], data["kept_since"], data["sessions_kept"]) == (
        "CL=F", "2026-12-31", "2026-12-30", 2
    )
    assert (data["captured_on"], data["stale"]) == ("2027-01-02", False)
    # CLJ27 n'a pas de clôture le 31 : absente, jamais reprise du 30.
    assert data["points"] == [
        {"contract": "CLG27.NYM", "delivery_month": "2027-02", "close": 80.95},
        {"contract": "CLH27.NYM", "delivery_month": "2027-03", "close": 80.40},
    ]
    assert data["count"] == 2


def test_a_date_serves_the_last_kept_session_on_or_before_it(monkeypatch):
    data = _get(monkeypatch, _loaded(), date="2026-12-30").json()["data"]
    assert data["session_date"] == "2026-12-30" and data["count"] == 3
    assert data["requested_date"] == "2026-12-30"


def test_before_the_first_capture_nothing_is_guessed(monkeypatch):
    body = _get(monkeypatch, _loaded(), date="2026-06-01").json()
    assert body["data"] is None
    assert (body["unavailable_reason"], body["kept_since"]) == ("before_first_capture", "2026-12-30")


def test_unknown_symbol_is_404_and_empty_or_unreachable_stores_are_named(monkeypatch):
    assert _get(monkeypatch, _loaded(), symbol="XX").status_code == 404
    assert _get(monkeypatch, _loaded(), symbol="HE").json()["unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, _factory()).json()["unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None).json()["unavailable_reason"] == "store_unreachable"
    assert _get(monkeypatch, _loaded(), symbol="GC=F").json()["data"]["count"] == 1


def test_the_longest_curve_fits_well_under_the_mcp_ceiling(monkeypatch):
    # 26 échéances, la plus longue courbe sondée, au format SERVI (JSON compact).
    histories = {c.symbol: _bars(("2026-12-31", 12345.678)) for c in fc.contracts_for("CL=F", TODAY)}
    factory = _factory()
    _run(factory, _reader(histories))
    body = _get(monkeypatch, factory).json()
    assert body["data"]["count"] == 26
    assert len(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()) < 10 * 1024


# --- L'outil MCP ----------------------------------------------------------------


def test_the_mcp_tool_relays_to_the_route(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "yfinance", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("markets_commodity_curve", {"symbol": "CL=F"}))
    asyncio.run(server.call_tool("markets_commodity_curve", {"symbol": "TTF=F", "date": "2027-01-04"}))
    assert seen == [
        ("/api/v1/markets/commodities/CL/curve", {}),
        ("/api/v1/markets/commodities/TTF/curve", {"date": "2027-01-04"}),
    ]


@pytest.mark.parametrize("key", list(fc.COMMODITIES))
def test_every_commodity_has_a_contract_description(key):
    from app.services.commodity_detail import NO_CONTINUOUS, SERVED

    assert key in SERVED or key in NO_CONTINUOUS

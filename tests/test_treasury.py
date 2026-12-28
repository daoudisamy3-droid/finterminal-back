"""P25/R127 — Trésor américain, Fiscal Data : client, job, route, outil MCP.

Hors réseau. Les réponses sont de VRAIES réponses enregistrées le 2026-12-28
(`tests/fixtures/treasury/`, réduites : métadonnées de libellés retirées).
La base est un vrai moteur SQLite.
"""

import asyncio
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import config
from app.db import database as db_module
from app.db.database import Base
from app.db.models import TreasuryFiscalValue
from app.routes import treasury as route
from app.services import treasury as tsy
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_treasury as job

FIX = Path(__file__).parent / "fixtures" / "treasury"
TODAY = date(2026, 12, 28)


def _fix(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class _NoCache:
    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


class _NoLimit:
    async def acquire(self):
        return None


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _rows(factory) -> list[TreasuryFiscalValue]:
    async def read():
        async with factory() as session:
            return list((await session.execute(select(TreasuryFiscalValue))).scalars())

    return asyncio.run(read())


# --- Parseurs, sur le contenu réel -------------------------------------------


def test_amounts_are_strings_and_the_string_null_is_an_absence_never_zero():
    assert tsy.parse_amount("40833934536082.87") == Decimal("40833934536082.87")
    assert tsy.parse_amount("null") is None
    assert tsy.parse_amount(None) is None
    assert tsy.parse_amount("") is None
    assert tsy.parse_amount("-123.45") == Decimal("-123.45")


def test_debt_recent_rows_give_the_three_series_to_the_cent():
    values, absent = tsy.parse_debt_rows(_fix("debt_recent_2026-12.json")["data"])
    got = {(v.series_id, v.value_date): v.value for v in values}
    # Valeurs recopiées de la mesure (§2) et de la fixture.
    assert got[("debt_total", date(2026, 12, 23))] == Decimal("40833934536082.87")
    assert got[("debt_held_public", date(2026, 12, 23))] == Decimal("33053726903343.55")
    assert got[("debt_total", date(2026, 12, 22))] == Decimal("40865066749677.99")
    assert absent == {"debt_total": 0, "debt_held_public": 0, "debt_intragov": 0}
    assert {v.unit for v in values} == {"USD"}
    assert {v.frequency for v in values} == {tsy.FREQ_DAILY}


def test_debt_1993_publishes_only_the_total_and_the_parts_are_counted_absent():
    values, absent = tsy.parse_debt_rows(_fix("debt_first_1993-04.json")["data"])
    assert {v.series_id for v in values} == {"debt_total"}
    assert values[0].value == Decimal("4225873987843.44")
    assert absent["debt_held_public"] == absent["debt_intragov"] == 2


def test_interest_november_2026_one_series_per_published_line():
    rows = _fix("interest_2026-11.json")["data"]
    values, absent = tsy.parse_interest_rows(rows)
    assert len(values) == 38 and absent == {}
    by_id = {v.series_id: v.value for v in values}
    key = "interest_expense|INTEREST EXPENSE ON PUBLIC ISSUES|ACCRUED INTEREST EXPENSE|Treasury Notes"
    assert by_id[key] == Decimal("45006031484.36")
    # Le total N'EST PAS publié : la somme brute des 38 lignes, calcul maison.
    assert sum(by_id.values()) == Decimal("129743755154.42")


# --- Client : pagination réelle, tout ou rien -------------------------------


def _client(handler):
    return tsy.TreasuryFiscalClient(
        cache=_NoCache(), limiter=_NoLimit(), transport=httpx.MockTransport(handler)
    )


def test_the_client_walks_every_page_with_encoded_brackets():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        page = request.url.params["page[number]"]
        return httpx.Response(200, json=_fix(f"debt_1997_page{page}.json"))

    async def go():
        c = _client(handler)
        try:
            return await c.fetch_rows(tsy.DATASET_DEBT, since=date(1997, 9, 26))
        finally:
            await c.close()

    rows = asyncio.run(go())
    assert [r["record_date"] for r in rows] == [
        "1997-09-26", "1997-09-29", "1997-09-30", "1997-10-01",
    ]
    assert len(seen) == 2
    assert "page%5Bsize%5D=10000" in seen[0]
    assert "record_date%3Agte%3A1997-09-26" in seen[0]
    # La part publique est publiée le 30/09/1997 puis REDEVIENT "null" le 01/10.
    values, absent = tsy.parse_debt_rows(rows)
    public = {v.value_date for v in values if v.series_id == "debt_held_public"}
    assert public == {date(1997, 9, 30)} and absent["debt_held_public"] == 3


def test_one_missing_page_fails_the_whole_read():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["page[number]"] == "2":
            return httpx.Response(404, text="Not Found")
        return httpx.Response(200, json=_fix("debt_1997_page1.json"))

    async def go():
        c = _client(handler)
        try:
            return await c.fetch_rows(tsy.DATASET_DEBT)
        finally:
            await c.close()

    assert asyncio.run(go()) is None


# --- Job : premier chargement, complément idempotent, source muette ---------


def _fetch(debt_rows, interest_rows):
    calls = []

    async def fetch(dataset, since):
        calls.append((dataset, since))
        return {tsy.DATASET_DEBT: debt_rows, tsy.DATASET_INTEREST: interest_rows}[dataset]

    fetch.calls = calls
    return fetch


def _run(factory, fetch, today=TODAY, dry_run=False):
    return asyncio.run(job.run(session_factory=factory, fetch=fetch, today=today, dry_run=dry_run))


def test_first_load_writes_every_value_with_unit_frequency_source_and_capture_day():
    factory = _factory()
    debt = _fix("debt_first_1993-04.json")["data"] + _fix("debt_recent_2026-12.json")["data"]
    fetch = _fetch(debt, _fix("interest_2026-11.json")["data"])
    assert _run(factory, fetch) == job.EXIT_OK
    assert fetch.calls == [(tsy.DATASET_DEBT, None), (tsy.DATASET_INTEREST, None)]

    rows = _rows(factory)
    assert len(rows) == 2 + 3 * 3 + 38
    assert {r.source for r in rows} == {"treasury_fiscal_data"}
    assert {r.captured_on for r in rows} == {TODAY}
    assert all(r.published_on is None for r in rows)
    total = {r.value_date: r for r in rows if r.series_id == "debt_total"}
    assert Decimal(str(total[date(2026, 12, 23)].value)) == Decimal("40833934536082.87")
    assert total[date(1993, 4, 1)].frequency == tsy.FREQ_DAILY


def test_a_second_pass_reads_a_lookback_and_touches_nothing_unchanged():
    factory = _factory()
    debt = _fix("debt_recent_2026-12.json")["data"]
    interest = _fix("interest_2026-11.json")["data"]
    assert _run(factory, _fetch(debt, interest)) == job.EXIT_OK

    later = TODAY + timedelta(days=1)
    fetch = _fetch(debt, interest)
    assert _run(factory, fetch, today=later) == job.EXIT_OK
    assert fetch.calls == [
        (tsy.DATASET_DEBT, date(2026, 12, 23) - timedelta(days=14)),
        (tsy.DATASET_INTEREST, date(2026, 11, 30) - timedelta(days=93)),
    ]
    rows = _rows(factory)
    assert len(rows) == 9 + 38
    # Rien de neuf : `captured_on` ne bouge pas, l'âge mesure la source.
    assert {r.captured_on for r in rows} == {TODAY}


def test_a_revised_value_is_updated_in_place_and_redated_never_deleted():
    factory = _factory()
    debt = _fix("debt_recent_2026-12.json")["data"]
    assert _run(factory, _fetch(debt, _fix("interest_2026-11.json")["data"])) == job.EXIT_OK
    revised = [dict(r) for r in debt[:1]]
    revised[0]["tot_pub_debt_out_amt"] = "40833934536083.00"
    later = TODAY + timedelta(days=1)
    fetch = _fetch(revised, _fix("interest_2026-11.json")["data"])
    assert _run(factory, fetch, today=later) == job.EXIT_OK
    rows = _rows(factory)
    assert len(rows) == 9 + 38
    row = next(r for r in rows if r.series_id == "debt_total" and r.value_date == date(2026, 12, 23))
    assert Decimal(str(row.value)) == Decimal("40833934536083.00")
    assert row.captured_on == later


def test_a_silent_source_writes_nothing_and_exits_1():
    factory = _factory()
    assert _run(factory, _fetch(None, None)) == job.EXIT_FAILED
    assert _rows(factory) == []


def test_without_a_database_the_job_refuses_unless_dry_run():
    fetch = _fetch(_fix("debt_recent_2026-12.json")["data"], _fix("interest_2026-11.json")["data"])
    assert _run(None, fetch) == job.EXIT_NO_DATABASE
    assert _run(None, fetch, dry_run=True) == job.EXIT_OK


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["treasury_fiscal"]
    assert j.scheduled
    assert j.steps == (("scripts.refresh_treasury",),)
    assert _FRESHNESS_SOURCES[j.dataset] is TreasuryFiscalValue.captured_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is TreasuryFiscalValue.captured_on
    cadence = max_interval_between_runs(j.cron)
    assert cadence == timedelta(days=1)
    assert j.min_interval_days < cadence.days < config.FRESHNESS_MAX_AGE_DAYS[j.dataset]


def test_the_table_is_new_and_born_by_create_all():
    assert "treasury_fiscal_values" in Base.metadata.tables
    factory = _factory()

    async def count():
        async with factory() as session:
            return (await session.execute(select(func.count()).select_from(TreasuryFiscalValue))).scalar()

    assert asyncio.run(count()) == 0


# --- Route ------------------------------------------------------------------


def _loaded_factory():
    factory = _factory()
    debt = _fix("debt_1997_page1.json")["data"] + _fix("debt_1997_page2.json")["data"]
    debt += _fix("debt_recent_2026-12.json")["data"]
    assert _run(factory, _fetch(debt, _fix("interest_2026-11.json")["data"])) == job.EXIT_OK
    return factory


def _get(monkeypatch, factory, path, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(route, "today_utc", lambda: TODAY)
    app = FastAPI()
    app.include_router(route.router)
    with TestClient(app) as client:
        return client.get(path, params=params)


def test_debt_route_serves_values_with_source_unit_frequency_and_named_absences(monkeypatch):
    r = _get(monkeypatch, _loaded_factory(), "/api/v1/macro/us/treasury/debt", start="1997-01-01")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "treasury_fiscal_data"
    data = body["data"]
    assert data["last_value_date"] == "2026-12-23"
    assert data["last_value_age_days"] == 5 and data["stale"] is False
    series = {s["series_id"]: s for s in data["series"]}
    total = series["debt_total"]
    assert (total["unit"], total["frequency"], total["source"]) == (
        "USD", tsy.FREQ_DAILY, "treasury_fiscal_data",
    )
    assert {"date": "2026-12-23", "value": 40833934536082.87} in total["points"]
    public = {p["date"]: p for p in series["debt_held_public"]["points"]}
    assert public["1997-10-01"] == {
        "date": "1997-10-01", "value": None, "absent_reason": "published_null_by_source",
    }
    assert public["1997-09-30"]["value"] == 3789667546849.60
    assert series["debt_held_public"]["absent_points"] == 3


def test_interest_route_serves_a_total_it_says_is_computed_by_us(monkeypatch):
    r = _get(monkeypatch, _loaded_factory(), "/api/v1/macro/us/treasury/interest")
    data = r.json()["data"]
    assert len(data["series"]) == 38
    computed = data["computed_totals"]
    assert computed["computed_by"] == "finterminal"
    assert computed["published_by_source"] is False
    [nov] = computed["points"]
    assert nov["date"] == "2026-11-30"
    assert nov["value"] == 129743755154.42
    assert nov["lines_summed"] == 38
    assert set(nov["by_category"]) == {
        "INTEREST EXPENSE ON GOVT ACCOUNT SERIES", "INTEREST EXPENSE ON PUBLIC ISSUES",
    }


def test_empty_table_is_a_named_absence(monkeypatch):
    r = _get(monkeypatch, _factory(), "/api/v1/macro/us/treasury/debt")
    assert r.status_code == 200
    assert r.json() == {"source": "none", "data": None, "unavailable_reason": "no_rows"}


def test_no_store_is_a_named_absence(monkeypatch):
    r = _get(monkeypatch, None, "/api/v1/macro/us/treasury/interest")
    assert r.json()["unavailable_reason"] == "store_unreachable"


def test_unknown_dataset_and_future_start_are_422(monkeypatch):
    f = _factory()
    assert _get(monkeypatch, f, "/api/v1/macro/us/treasury/auctions").status_code == 422
    assert _get(monkeypatch, f, "/api/v1/macro/us/treasury/debt", start="2027-06-01").status_code == 422


def test_four_years_of_debt_fit_under_the_mcp_cap(monkeypatch):
    """~250 jours ouvrés par an, trois séries : la doc de l'outil annonce ~4 ans."""
    factory = _factory()
    start = date(2022, 12, 28)
    rows, d = [], start
    while d <= date(2026, 12, 23):
        if d.weekday() < 5:
            rows.append({
                "record_date": d.isoformat(),
                "tot_pub_debt_out_amt": "40833934536082.87",
                "debt_held_public_amt": "33053726903343.55",
                "intragov_hold_amt": "7780207632739.32",
            })
        d += timedelta(days=1)
    assert _run(factory, _fetch(rows, _fix("interest_2026-11.json")["data"])) == job.EXIT_OK
    r = _get(monkeypatch, factory, "/api/v1/macro/us/treasury/debt", start=start.isoformat())
    assert len(r.content) < 204_800, len(r.content)

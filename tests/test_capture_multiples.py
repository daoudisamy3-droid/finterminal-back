"""Capture quotidienne des multiples et de la volatilité implicite (P26, R132).

Fixture : `tests/fixtures/valuation_multiples/capture_2026-12-28.json`, produite
par un VRAI passage du 2026-12-28 (`get_quote_snapshot` et
`compute_implied_volatility`), réduite aux clés lues.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import config
from app.db.database import Base
from app.db.models import ValuationMultiplesCapture
from app.exceptions import TickerNotFoundError
from app.services import multiples_capture as mc
from app.services.scheduled_refresh import (
    JOBS,
    max_interval_between_runs,
    next_run_after,
)
from scripts import refresh_capture_multiples as job

FIXTURE = Path(__file__).parent / "fixtures" / "valuation_multiples" / "capture_2026-12-28.json"
DAY = date(2026, 12, 28)
AT = datetime(2026, 12, 28, 22, 40, tzinfo=UTC)


@pytest.fixture(scope="module")
def fx() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _by_field(rows: list[dict]) -> dict:
    return {(r["field"], r["expiration"]): r for r in rows}


# --- cotation (lecture de /ratios) ----------------------------------------


def test_quote_writes_one_row_per_field_with_the_measured_unit(fx):
    info = fx["quote"]["EOG"]
    rows = mc.rows_from_quote("EOG", "EOG", info, capture_date=DAY, fetched_at=AT)
    assert len(rows) == len(mc.QUOTE_FIELDS) == 19
    got = _by_field(rows)
    pe = got[("trailingPE", "")]
    assert pe["value"] == info["trailingPE"]
    assert pe["unit"] == "unitless" and pe["unavailable_reason"] is None
    assert got[("dividendYield", "")]["unit"] == "percent"
    assert got[("profitMargins", "")]["unit"] == "fraction"
    price = got[("regularMarketPrice", "")]
    assert price["value"] == info["regularMarketPrice"] and price["unit"] == "USD"
    assert pe["value_as_of"] == datetime.fromtimestamp(info["regularMarketTime"], tz=UTC)
    assert {r["source"] for r in rows} == {mc.SOURCE_QUOTE}
    assert {r["frequency"] for r in rows} == {"daily"}


def test_a_field_the_source_omits_is_null_with_its_reason_never_zero(fx):
    info = fx["quote"]["TTAN"]
    assert "trailingPE" not in info  # mesuré : TTAN n'a pas de P/E servi
    got = _by_field(mc.rows_from_quote("TTAN", "TTAN", info, capture_date=DAY, fetched_at=AT))
    pe = got[("trailingPE", "")]
    assert pe["value"] is None and pe["unavailable_reason"] == mc.REASON_ABSENT
    # Un 0.0 SERVI par la source reste un 0.0 : c'est sa valeur, pas un remplissage.
    assert info["dividendYield"] == 0.0
    assert got[("dividendYield", "")]["value"] == 0.0


def test_mixed_currency_ratios_are_withheld_like_the_route(fx):
    # Dérivé de la vraie réponse EOG, devise des comptes changée : c'est la
    # règle D13 qui est testée, pas la source.
    info = dict(fx["quote"]["EOG"], financialCurrency="DKK")
    got = _by_field(mc.rows_from_quote("EOG", "EOG", info, capture_date=DAY, fetched_at=AT))
    assert got[("trailingPE", "")]["value"] is None
    assert got[("trailingPE", "")]["unavailable_reason"] == "quote_and_financial_currency_differ"
    assert got[("returnOnEquity", "")]["value"] == info["returnOnEquity"]


def test_an_empty_info_is_an_unknown_symbol_not_a_silent_gap():
    rows = mc.rows_from_quote("ZZZZ", "ZZZZ", {}, capture_date=DAY, fetched_at=AT)
    assert len(rows) == 19
    assert {r["unavailable_reason"] for r in rows} == {mc.REASON_UNKNOWN_SYMBOL}


# --- volatilité implicite (lecture de /implied-volatility) -----------------


def test_iv_keeps_call_and_put_per_expiration_as_source_fractions(fx):
    payload = fx["implied_volatility"]["EOG"]
    rows = mc.rows_from_implied_volatility("EOG", payload, capture_date=DAY, fetched_at=AT)
    points = payload["term_structure"]["points"]
    assert len(rows) == 2 * len(points)
    first = points[0]
    got = _by_field(rows)
    call = got[("iv_atm_call", first["expiration"])]
    assert call["value"] == first["call_at_the_money"]["implied_volatility"]
    assert call["unit"] == "fraction_annualized"
    assert call["value_as_of"].isoformat().startswith(first["call_at_the_money"]["as_of"][:19])
    put = got[("iv_atm_put", first["expiration"])]
    assert put["value"] == first["put_at_the_money"]["implied_volatility"]


def test_a_quotation_without_listed_options_is_named(fx):
    payload = fx["implied_volatility"]["AIXA.DE"]
    assert payload["classification"] == "known_without_listed_options"
    rows = mc.rows_from_implied_volatility("AIXA.DE", payload, capture_date=DAY, fetched_at=AT)
    assert [(r["field"], r["expiration"], r["value"]) for r in rows] == [
        ("iv_atm_call", "", None),
        ("iv_atm_put", "", None),
    ]
    assert {r["unavailable_reason"] for r in rows} == {"no_listed_options_on_this_quotation"}


# --- le passage ------------------------------------------------------------


def _fetchers(fx):
    async def quote(s):
        if s == "BOOM":
            raise RuntimeError("panne")
        return fx["quote"][s]

    async def iv(s):
        if s == "BOOM":
            raise TickerNotFoundError()
        return fx["implied_volatility"][s]

    return quote, iv


def test_capture_counts_and_names_failures(fx):
    quote, iv = _fetchers(fx)
    rows, report = asyncio.run(
        job.capture(
            ["EOG", "AIXA.DE", "BOOM"], capture_day=DAY,
            quote_fetch=quote, iv_fetch=iv, clock=lambda: AT,
        )
    )
    assert report["symbols"] == 3
    assert report["quote_failed"] == ["BOOM"] and report["options_failed"] == ["BOOM"]
    assert report["without_any_value"] == ["BOOM"]
    boom = [r for r in rows if r["symbol"] == "BOOM"]
    assert boom and all(r["value"] is None and r["unavailable_reason"] for r in boom)
    assert report["rows"] == len(rows)
    # Aucune colonne de montant de portefeuille dans une ligne.
    assert set(rows[0]) == {c.name for c in ValuationMultiplesCapture.__table__.columns}


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def test_writing_twice_the_same_day_is_idempotent(fx):
    quote, iv = _fetchers(fx)
    rows, _ = asyncio.run(
        job.capture(["EOG", "TTAN"], capture_day=DAY, quote_fetch=quote, iv_fetch=iv, clock=lambda: AT)
    )
    factory = _factory()

    async def count() -> int:
        async with factory() as s:
            return (await s.execute(select(func.count()).select_from(ValuationMultiplesCapture))).scalar_one()

    asyncio.run(job.write_rows(rows, factory))
    first = asyncio.run(count())
    asyncio.run(job.write_rows(rows, factory))
    assert first == len(rows) == asyncio.run(count())


# --- planification et âge --------------------------------------------------


def test_the_job_is_planned_aged_and_watched():
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["valuation_multiples"]
    # Première, toujours : R171 ajoute la courbe des échéances en SECONDE, pour
    # qu'une panne de la courbe ne prive pas le dépôt de ses multiples.
    assert j.scheduled and j.steps[0] == ("scripts.refresh_capture_multiples",)
    assert _FRESHNESS_SOURCES[j.dataset] is ValuationMultiplesCapture.capture_date
    assert _SNAPSHOT_COLUMNS[j.dataset] is ValuationMultiplesCapture.capture_date
    cadence = max_interval_between_runs(j.cron)
    assert cadence == timedelta(days=3)
    assert j.min_interval_days < cadence.days < config.FRESHNESS_MAX_AGE_DAYS[j.dataset]
    assert len({x.lock_key for x in JOBS.values()}) == len(JOBS)


def test_no_other_scheduled_job_fires_at_the_same_minute():
    def fires(cron: str) -> set[datetime]:
        out, moment = set(), datetime(2026, 12, 28, tzinfo=UTC)
        end = moment + timedelta(days=366)
        while (moment := next_run_after(cron, moment)) is not None and moment <= end:
            out.add(moment)
        return out

    ours = fires(JOBS["valuation_multiples"].cron)
    for other in JOBS.values():
        if other.scheduled and other.name != "valuation_multiples":
            assert not ours & fires(other.cron), other.name


def test_the_table_is_born_by_create_all():
    assert "valuation_multiples_capture" in Base.metadata.tables

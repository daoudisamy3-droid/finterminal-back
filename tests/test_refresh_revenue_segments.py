"""R35-1a — le jeu reconstruit du chiffre d'affaires par segment et par zone.

Hors réseau : les lectures SEC sont remplacées par les gels de R35-0 et R35-0b
(même forme que `sec_read`), la base est un vrai moteur SQLite. Le rangement
est testé par `test_revenue_segments.py` ; ce qui se teste ici, c'est ce que le
JOB en fait.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import config
from app.db.database import Base
from app.db.models import RevenueSegments
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_revenue_segments as job

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
NOW = datetime(2026, 11, 30, 5, 0, tzinfo=timezone.utc)
TODAY = NOW.date()


@lru_cache(maxsize=None)
def _raw() -> dict:
    rows = {}
    for name in ("segments-revenus-brut.json", "segments-croises-brut.json"):
        rows.update(json.loads((PHASE0 / name).read_text(encoding="utf-8"))["symbols"])
    return rows


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class _Sec:
    """La SEC simulée par les gels. Compte les lectures complètes."""

    def __init__(self, *, failing=(), not_filers=("AIXA.DE",)):
        self.reads: list[str] = []
        self.failing = set(failing)
        self.not_filers = set(not_filers)

    def latest(self, symbol: str) -> str:
        if symbol in self.not_filers:
            raise job.NotAnSecFiler(symbol)
        if symbol in self.failing:
            raise ConnectionError("SEC muette")
        return _raw()[symbol]["accession_no"]

    def read(self, symbol: str) -> dict:
        self.reads.append(symbol)
        return _raw()[symbol]


def _run(factory, sec, symbols, *, today=TODAY, dry_run=False, force=False) -> int:
    return asyncio.run(job.run(
        session_factory=factory, symbols=symbols, latest=sec.latest, read=sec.read,
        today=today, dry_run=dry_run, force=force, now=NOW,
    ))


def _rows(factory) -> dict[str, RevenueSegments]:
    async def read():
        async with factory() as session:
            return {r.symbol: r for r in (await session.execute(select(RevenueSegments))).scalars()}

    return asyncio.run(read())


def test_writes_the_breakdown_and_names_the_filing():
    factory, sec = _factory(), _Sec()
    assert _run(factory, sec, ["NVO", "AIXA.DE"]) == job.EXIT_OK
    rows = _rows(factory)
    assert set(rows) == {"NVO"}  # AIXA.DE ne dépose pas à la SEC : passé, pas un échec
    nvo = rows["NVO"]
    assert nvo.form == "20-F" and nvo.accession_no == _raw()["NVO"]["accession_no"]
    assert nvo.covered is True
    assert nvo.checked_on == nvo.computed_on == TODAY
    assert str(nvo.period_of_report) == "2025-12-31"
    seg = json.loads(nvo.segments)
    assert [y["end"] for y in seg["fiscal_years"]] == ["2025-12-31", "2024-12-31", "2023-12-31"]
    assert sum(len(y["facts"]) for y in seg["fiscal_years"]) == 654  # le compte du vrai job, 2026-11-24
    assert seg["axes"]["ifrs-full:GeographicalAreasAxis"] == "zone"


def test_a_filing_without_breakdown_is_written_as_a_read_zero():
    """VOXR : le 40-F est lu et ne porte que le consolidé. La ligne existe,
    `covered` faux : la route dira « dépôt lu, aucun découpage », pas « non lu »."""
    factory = _factory()
    assert _run(factory, _Sec(), ["VOXR"]) == job.EXIT_OK
    row = _rows(factory)["VOXR"]
    assert row.covered is False
    assert json.loads(row.segments) == {"axes": {}, "fiscal_years": []}


def test_an_unchanged_latest_filing_is_NOT_reread_only_checked_on_moves():
    """Le 20-F de NVO s'est lu en 41 s au poste le 2026-11-24 : pour un dépôt
    neuf par an, la garde par numéro d'accès est ce qui rend la cadence tenable."""
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["NVO"])
    later = TODAY + timedelta(days=7)
    assert _run(factory, sec, ["NVO"], today=later) == job.EXIT_OK
    assert sec.reads == ["NVO"]
    row = _rows(factory)["NVO"]
    assert row.checked_on == later and row.computed_on == TODAY
    _run(factory, sec, ["NVO"], today=later, force=True)
    assert sec.reads == ["NVO", "NVO"]


def test_a_silent_SEC_keeps_the_old_row_and_exits_1():
    factory = _factory()
    _run(factory, _Sec(), ["EOG", "CRWD"])
    later = TODAY + timedelta(days=7)
    assert _run(factory, _Sec(failing={"EOG"}), ["EOG", "CRWD"], today=later) == job.EXIT_FAILED
    rows = _rows(factory)
    assert rows["EOG"].checked_on == TODAY
    assert rows["CRWD"].checked_on == later


def test_an_unreadable_filing_is_a_failure_and_writes_nothing():
    factory, sec = _factory(), _Sec()

    def broken(symbol):
        raise ValueError("dépôt sans XBRL")

    sec.read = broken
    assert _run(factory, sec, ["EOG"]) == job.EXIT_FAILED
    assert _rows(factory) == {}


def test_dry_run_writes_nothing():
    factory = _factory()
    assert _run(factory, _Sec(), ["EOG"], dry_run=True) == job.EXIT_OK
    assert _rows(factory) == {}


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    """La règle 3 du dépôt : planification, seuil d'âge dans `/health` ET le
    surveillant qui le lit (il lit `_freshness`)."""
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["revenue_segments"]
    assert j.scheduled
    assert j.steps == (("scripts.refresh_revenue_segments",),)
    assert _FRESHNESS_SOURCES[j.dataset] is RevenueSegments.checked_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is RevenueSegments.checked_on
    cadence = max_interval_between_runs(j.cron)
    assert cadence == timedelta(days=7)
    assert j.min_interval_days < cadence.days < config.FRESHNESS_MAX_AGE_DAYS[j.dataset]


def test_no_other_scheduled_job_fires_at_the_same_minute_over_two_years():
    from app.services.scheduled_refresh import next_run_after

    def fires(cron: str) -> set[datetime]:
        out, moment = set(), datetime(2026, 11, 24, tzinfo=timezone.utc)
        end = moment + timedelta(days=731)
        while (moment := next_run_after(cron, moment)) is not None and moment <= end:
            out.add(moment)
        return out

    ours = fires(JOBS["revenue_segments"].cron)
    assert len(ours) >= 104
    for other in JOBS.values():
        if other.scheduled and other.name != "revenue_segments":
            assert not ours & fires(other.cron), other.name


def test_the_lock_key_is_its_own():
    keys = [j.lock_key for j in JOBS.values()]
    assert keys.count(JOBS["revenue_segments"].lock_key) == 1


def test_no_identity_is_a_config_refusal(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert job.main(["--symbols", "EOG", "--dry-run"]) == job.EXIT_CONFIG


def test_the_table_is_born_by_create_all():
    assert "revenue_segments" in Base.metadata.tables

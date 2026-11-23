"""R34-1a — le jeu reconstruit des états tels que présentés : écrire, ne pas relire, ne rien inventer.

Hors réseau : les lectures SEC sont remplacées par le gel de R34-0
(`docs/phase0/etats-presentes-brut.json`), la base est un vrai moteur SQLite.
L'assemblage lui-même est testé par `test_presented_statements.py` ; ce qui se
teste ici, c'est ce que le JOB en fait.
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
from app.db.models import PresentedStatements
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_presented_statements as job

RAW = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "etats-presentes-brut.json"
NOW = datetime(2026, 11, 29, 3, 0, tzinfo=timezone.utc)
TODAY = NOW.date()


@lru_cache(maxsize=None)
def _raw() -> dict:
    return json.loads(RAW.read_text(encoding="utf-8"))


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class _Sec:
    """La SEC simulée par le gel. Compte les lectures complètes."""

    def __init__(self, *, failing=(), not_filers=("AIXA.DE",)):
        self.reads: list[str] = []
        self.failing = set(failing)
        self.not_filers = set(not_filers)

    def latest(self, symbol: str) -> str:
        if symbol in self.not_filers:
            raise job.NotAnSecFiler(symbol)
        if symbol in self.failing:
            raise ConnectionError("SEC muette")
        return _raw()["symbols"][symbol]["filings"][0]["accession_no"]

    def read(self, symbol: str) -> dict:
        self.reads.append(symbol)
        row = _raw()["symbols"][symbol]
        return {"form": row["form"], "filings": row["filings"]}


def _run(factory, sec, symbols, *, today=TODAY, dry_run=False, force=False) -> int:
    return asyncio.run(job.run(
        session_factory=factory, symbols=symbols, latest=sec.latest, read=sec.read,
        today=today, dry_run=dry_run, force=force, now=NOW,
    ))


def _rows(factory) -> dict[str, PresentedStatements]:
    async def read():
        async with factory() as session:
            return {r.symbol: r for r in (await session.execute(select(PresentedStatements))).scalars()}

    return asyncio.run(read())


def test_writes_the_assembled_statements_and_names_the_filings():
    factory, sec = _factory(), _Sec()
    assert _run(factory, sec, ["EOG", "AIXA.DE"]) == job.EXIT_OK
    rows = _rows(factory)
    assert set(rows) == {"EOG"}  # AIXA.DE ne dépose pas à la SEC : passé, pas un échec
    eog = rows["EOG"]
    assert eog.form == "10-K" and eog.latest_accession == "0000821189-26-000054"
    assert eog.checked_on == eog.computed_on == TODAY
    statements = json.loads(eog.statements)
    rev = next(r for r in statements["IncomeStatement"]["rows"]
               if r["concept"] == "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax")
    assert rev["values"][4] == 19_669_000_000
    assert len(json.loads(eog.filings)) == 5


def test_an_unchanged_latest_filing_is_NOT_reread_only_checked_on_moves():
    """La garde qui rend la cadence hebdomadaire tenable : cinq 20-F de RIO
    coûtent 135 s, pour un dépôt neuf par an."""
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["RIO"])
    later = TODAY + timedelta(days=7)
    assert _run(factory, sec, ["RIO"], today=later) == job.EXIT_OK
    assert sec.reads == ["RIO"]
    row = _rows(factory)["RIO"]
    assert row.checked_on == later and row.computed_on == TODAY
    # --force relit quand même.
    _run(factory, sec, ["RIO"], today=later, force=True)
    assert sec.reads == ["RIO", "RIO"]


def test_a_silent_SEC_keeps_the_old_row_and_exits_1():
    """Un titre que la SEC ne sert pas garde sa ligne d'avant, `checked_on`
    compris : son âge monte. Les autres titres sont écrits."""
    factory = _factory()
    _run(factory, _Sec(), ["EOG", "CRWD"])
    later = TODAY + timedelta(days=7)
    assert _run(factory, _Sec(failing={"EOG"}), ["EOG", "CRWD"], today=later) == job.EXIT_FAILED
    rows = _rows(factory)
    assert rows["EOG"].checked_on == TODAY
    assert rows["CRWD"].checked_on == later


def test_an_unreadable_latest_filing_is_a_failure_not_a_shorter_table():
    factory, sec = _factory(), _Sec()
    broken = {"form": "10-K", "filings": [{"accession_no": "x", "unreadable": True},
                                          *_raw()["symbols"]["EOG"]["filings"][1:]]}
    sec.read = lambda symbol: broken
    assert _run(factory, sec, ["EOG"]) == job.EXIT_FAILED
    assert _rows(factory) == {}


def test_dry_run_writes_nothing():
    factory = _factory()
    assert _run(factory, _Sec(), ["EOG"], dry_run=True) == job.EXIT_OK
    assert _rows(factory) == {}


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    """La règle 3 du dépôt : planification, seuil d'âge dans `/health` ET le
    surveillant qui le lit (il lit `_freshness`, donc entrer dans
    `_FRESHNESS_SOURCES` suffit à être surveillé)."""
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["presented_statements"]
    assert j.scheduled
    assert j.steps == (("scripts.refresh_presented_statements",),)
    assert _FRESHNESS_SOURCES[j.dataset] is PresentedStatements.checked_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is PresentedStatements.checked_on
    cadence = max_interval_between_runs(j.cron)
    assert cadence == timedelta(days=7)
    assert j.min_interval_days < cadence.days < config.FRESHNESS_MAX_AGE_DAYS[j.dataset]

def test_no_other_scheduled_job_fires_at_the_same_minute_over_two_years():
    """03:00 le dimanche aurait croisé `cvm_bresil` (`0 3 1 6,12 *`) les 1er
    juin et décembre tombant un dimanche : la propriété se vérifie, elle ne se
    lit pas dans les expressions."""
    from app.services.scheduled_refresh import next_run_after

    def fires(cron: str) -> set[datetime]:
        out, moment = set(), datetime(2026, 11, 23, tzinfo=timezone.utc)
        end = moment + timedelta(days=731)
        while (moment := next_run_after(cron, moment)) is not None and moment <= end:
            out.add(moment)
        return out

    ours = fires(JOBS["presented_statements"].cron)
    assert len(ours) >= 104
    for other in JOBS.values():
        if other.scheduled and other.name != "presented_statements":
            assert not ours & fires(other.cron), other.name


def test_no_identity_is_a_config_refusal(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert job.main(["--symbols", "EOG", "--dry-run"]) == job.EXIT_CONFIG


def test_the_table_is_born_by_create_all():
    assert "presented_statements" in Base.metadata.tables

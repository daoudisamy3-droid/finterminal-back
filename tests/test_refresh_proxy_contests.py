"""R42-1b — le jeu reconstruit des courses aux procurations : lister, lire l'en-tête, remplacer par titre.

Hors réseau : l'index et les en-têtes de la SEC sont rebâtis depuis le gel de
R42-0 (`docs/phase0/circulaire-gouvernance-brut.json`, lu le 2026-11-23 : les
numéros d'accès, déposants et sociétés visées réels de PSX, DIS, JNJ et des
titres suivis). Le gel ne porte pas les noms des déposants : ils sortent `None`,
jamais inventés. La base est un vrai moteur SQLite.
"""

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import config
from app.db.database import Base
from app.db.models import ProxyContestCheck, ProxyContestFiling
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_proxy_contests as job

RAW = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "circulaire-gouvernance-brut.json"
# Le premier passage attendu : jeudi 2026-11-26. Fenêtre : depuis le
# 2023-11-26, qui garde toute la saison 2024 de DIS (premier dépôt le 2023-11-30).
TODAY = date(2026, 11, 26)


@lru_cache(maxsize=None)
def _raw() -> dict:
    return json.loads(RAW.read_text(encoding="utf-8"))["symbols"]


class _Sec:
    """La SEC rebâtie depuis le gel : un index par titre, un en-tête par dépôt."""

    def __init__(self, *, extra: dict[str, list[dict]] | None = None,
                 silent_index: set[str] = frozenset(), silent_header: set[str] = frozenset()):
        self.rows = {s: dict(v) for s, v in _raw().items()}
        for sym, contests in (extra or {}).items():
            self.rows[sym]["contests"] = [*self.rows[sym]["contests"], *contests]
        self.silent_index = silent_index
        self.silent_header = silent_header
        self.headers: list[str] = []

    def listing(self, symbol: str, since: date) -> dict:
        if symbol not in self.rows:
            raise job.NotAnSecFiler(symbol)
        if symbol in self.silent_index:
            raise ConnectionError("SEC muette")
        row = self.rows[symbol]
        return {"cik": int(row["cik"]),
                "filings": [{k: c[k] for k in ("form", "filing_date", "accession_no")}
                            for c in row["contests"] if c["filing_date"] >= since.isoformat()]}

    def header(self, item: dict) -> dict:
        self.headers.append(item["accession_no"])
        if item["accession_no"] in self.silent_header:
            raise ConnectionError("en-tête muet")
        c = next(c for r in self.rows.values() for c in r["contests"]
                 if c["accession_no"] == item["accession_no"])
        return {"filers": [{"cik": int(x), "name": None} for x in c["filer_ciks"]],
                "subject_ciks": c["subject_ciks"]}


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _run(factory, sec, symbols, *, today=TODAY, dry_run=False, force=False) -> int:
    return asyncio.run(job.run(session_factory=factory, symbols=symbols, listing=sec.listing,
                               header=sec.header, today=today, dry_run=dry_run, force=force))


def _read(factory):
    async def read():
        async with factory() as session:
            checks = {c.symbol: c for c in (await session.execute(select(ProxyContestCheck))).scalars()}
            rows = list((await session.execute(select(ProxyContestFiling))).scalars())
            return checks, rows

    return asyncio.run(read())


def test_the_two_witnesses_keep_only_the_filings_that_target_them():
    factory, sec = _factory(), _Sec()
    assert _run(factory, sec, ["PSX", "DIS"]) == job.EXIT_OK
    checks, rows = _read(factory)
    psx = [r for r in rows if r.symbol == "PSX"]
    dis = [r for r in rows if r.symbol == "DIS"]
    # R42-0 C4 : PSX 51 dont 50 d'un autre déposant ; DIS 122 dont 120.
    assert (len(psx), sum(not r.by_issuer for r in psx)) == (51, 50)
    assert (len(dis), sum(not r.by_issuer for r in dis)) == (122, 120)
    assert {f["cik"] for r in dis if not r.by_issuer for f in json.loads(r.filers)} == {1345471, 1720183}
    assert checks["DIS"].window_start == date(2023, 11, 26)
    assert checks["DIS"].about_other_company == 0
    assert all(c.checked_on == TODAY and c.read_on == TODAY for c in checks.values())


def test_a_filing_the_issuer_makes_about_ANOTHER_company_is_counted_never_served():
    """R42-0 §5.1-2 : JNJ dépose 9 `DFAN14A` sur trois autres sociétés."""
    factory = _factory()
    assert _run(factory, _Sec(), ["JNJ"]) == job.EXIT_OK
    checks, rows = _read(factory)
    assert rows == []
    assert (checks["JNJ"].about_other_company, len(json.loads(checks["JNJ"].listed))) == (9, 9)


def test_a_tracked_title_without_contest_gets_a_line_the_CITED_zero():
    factory = _factory()
    assert _run(factory, _Sec(), ["EOG", "TMDX"]) == job.EXIT_OK
    checks, rows = _read(factory)
    assert rows == []
    assert set(checks) == {"EOG", "TMDX"}
    assert checks["EOG"].cik == 821189 and json.loads(checks["EOG"].listed) == []


def test_a_title_that_does_not_file_at_the_SEC_has_NO_line_and_is_not_a_failure():
    factory = _factory()
    assert _run(factory, _Sec(), ["AIXA.DE", "EOG"]) == job.EXIT_OK
    checks, _ = _read(factory)
    assert set(checks) == {"EOG"}  # pas de ligne = pas lu, jamais un zéro


def test_the_cik_is_compared_as_an_INTEGER():
    """R42-0 §5.1-1 : l'en-tête écrit `0001534701`, edgartools `1534701`."""
    factory = _factory()
    _run(factory, _Sec(), ["PSX"])
    _, rows = _read(factory)
    own = [r for r in rows if r.by_issuer]
    assert len(own) == 1 and json.loads(own[0].filers) == [{"cik": 1534701, "name": None}]


def test_the_same_index_reads_NO_header_only_checked_on_moves():
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["DIS"])
    assert len(sec.headers) == 122
    sec.headers.clear()
    later = TODAY + timedelta(days=3)  # le plus vieux dépôt (2023-11-30) est encore dans la fenêtre
    assert _run(factory, sec, ["DIS"], today=later) == job.EXIT_OK
    assert sec.headers == []
    checks, rows = _read(factory)
    assert (checks["DIS"].checked_on, checks["DIS"].read_on) == (later, TODAY)
    assert len(rows) == 122
    # --force relit quand même.
    _run(factory, sec, ["DIS"], today=later, force=True)
    assert len(sec.headers) == 122


def test_a_filing_that_ages_out_of_the_window_costs_NO_header():
    """Trouvé au test : en fenêtre glissante, le plus vieux dépôt de DIS sort
    une semaine après le premier passage ; tout relire coûterait 84 s (R42-0)."""
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["DIS", "JNJ"])
    sec.headers.clear()
    later = TODAY + timedelta(days=7)
    assert _run(factory, sec, ["DIS", "JNJ"], today=later) == job.EXIT_OK
    assert sec.headers == []
    checks, rows = _read(factory)
    dis = [r for r in rows if r.symbol == "DIS"]
    assert len(dis) == 121 and min(r.filing_date for r in dis) >= date(2023, 12, 3)
    assert (checks["DIS"].window_start, checks["DIS"].read_on) == (date(2023, 12, 3), TODAY)
    # Le classement d'un dépôt visant une autre société survit sans relecture.
    assert checks["JNJ"].about_other_company == len(json.loads(checks["JNJ"].listed))


def test_only_the_new_filing_costs_a_header():
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["PSX"])
    new = {"form": "DFAN14A", "filing_date": "2026-11-27", "accession_no": "0000000000-26-000002",
           "filer_ciks": ["0001791786"], "subject_ciks": ["0001534701"]}
    sec2 = _Sec(extra={"PSX": [new]})
    assert _run(factory, sec2, ["PSX"], today=TODAY + timedelta(days=2)) == job.EXIT_OK
    assert sec2.headers == ["0000000000-26-000002"]
    _, rows = _read(factory)
    assert sum(r.symbol == "PSX" for r in rows) == 52


def test_a_new_filing_rereads_the_title_and_replaces_it_whole():
    factory = _factory()
    _run(factory, _Sec(), ["EOG"])
    new = {"form": "PREC14A", "filing_date": "2026-11-30", "accession_no": "0000000000-26-000001",
           "filer_ciks": ["0001791786"], "subject_ciks": ["0000821189"]}
    later = TODAY + timedelta(days=7)
    assert _run(factory, _Sec(extra={"EOG": [new]}), ["EOG"], today=later) == job.EXIT_OK
    checks, rows = _read(factory)
    assert [(r.accession_no, r.form, r.filing_date, r.by_issuer) for r in rows] == [
        ("0000000000-26-000001", "PREC14A", date(2026, 11, 30), False)]
    assert checks["EOG"].read_on == later


@pytest.mark.parametrize("where", ["index", "header"])
def test_an_unreadable_title_keeps_its_old_lines_and_the_job_says_1(where):
    factory = _factory()
    _run(factory, _Sec(), ["PSX", "EOG"])
    later = TODAY + timedelta(days=7)
    psx = [c["accession_no"] for c in _raw()["PSX"]["contests"]]
    sec = (_Sec(silent_index={"PSX"}) if where == "index"
           else _Sec(silent_header={psx[7]}))
    assert _run(factory, sec, ["PSX", "EOG"], today=later, force=True) == job.EXIT_FAILED
    checks, rows = _read(factory)
    assert checks["PSX"].checked_on == TODAY  # l'âge monte
    assert checks["EOG"].checked_on == later  # les autres titres sont écrits
    assert sum(r.symbol == "PSX" for r in rows) == 51


def test_a_header_without_a_readable_filer_is_a_failure_not_a_guess():
    sec = _Sec()
    sec.header = lambda item: {"filers": [], "subject_ciks": []}
    factory = _factory()
    assert _run(factory, sec, ["PSX"]) == job.EXIT_FAILED
    assert _read(factory) == ({}, [])


def test_dry_run_writes_nothing():
    factory = _factory()
    assert _run(factory, _Sec(), ["PSX"], dry_run=True) == job.EXIT_OK
    assert _read(factory) == ({}, [])


def test_the_window_is_three_years_and_survives_a_leap_day():
    assert job.window_start(date(2026, 11, 26)) == date(2023, 11, 26)
    assert job.window_start(date(2028, 2, 29)) == date(2025, 2, 28)


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    """La règle 3 du dépôt : planification, seuil d'âge dans `/health` ET le
    surveillant qui le lit (il lit `_freshness`)."""
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["proxy_contests"]
    assert j.scheduled
    assert j.steps == (("scripts.refresh_proxy_contests",),)
    assert _FRESHNESS_SOURCES[j.dataset] is ProxyContestCheck.checked_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is ProxyContestCheck.checked_on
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

    ours = fires(JOBS["proxy_contests"].cron)
    assert len(ours) >= 104
    for other in JOBS.values():
        if other.scheduled and other.name != "proxy_contests":
            assert not ours & fires(other.cron), other.name


def test_no_identity_is_a_config_refusal(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert job.main(["--symbols", "EOG", "--dry-run"]) == job.EXIT_CONFIG


def test_the_tables_are_born_by_create_all():
    assert {"proxy_contest_checks", "proxy_contest_filings"} <= set(Base.metadata.tables)

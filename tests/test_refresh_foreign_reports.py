"""R45-1a — le jeu reconstruit des 6-K : lister, lire la page d'index, remplacer par titre.

Hors réseau : l'index et les pages d'index de la SEC sont rebâtis depuis le gel
de R45-0 (`docs/phase0/communiques-6k-brut.json`, lu le 2026-11-24 à 03:22 UTC :
les numéros d'accès et tableaux de documents réels). Seuls les 6-K dont la
page a été lue au gel sont listés (NVO : 60 sur 74 ; VOXR : 23 sur 27, les 4
autres en 404 ce jour-là). Le lecteur de page est jugé sur deux vraies pages
figées le 2026-11-24 (`tests/fixtures/foreign_reports/`). Base SQLite réelle.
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
from app.db.models import ForeignReport, ForeignReportCheck
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_foreign_reports as job

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "docs" / "phase0" / "communiques-6k-brut.json"
PAGES = ROOT / "tests" / "fixtures" / "foreign_reports"
# Le jour du gel : fenêtre depuis le 2025-11-24, celle de R45-0.
TODAY = date(2026, 11, 24)


@lru_cache(maxsize=None)
def _raw() -> dict:
    return json.loads(RAW.read_text(encoding="utf-8"))["symbols"]


class _Sec:
    """La SEC rebâtie depuis le gel : un index par titre, une page par 6-K."""

    def __init__(self, *, extra: dict[str, list[dict]] | None = None,
                 silent_index: set[str] = frozenset(), silent_page: set[str] = frozenset()):
        self.filings = {s: [f for f in v["filings"] if "documents" in f]
                        for s, v in _raw().items()}
        for sym, more in (extra or {}).items():
            self.filings[sym] = [*more, *self.filings[sym]]
        self.silent_index = silent_index
        self.silent_page = silent_page
        self.pages: list[str] = []

    def listing(self, symbol: str, since: date) -> dict:
        if symbol == "EOG":  # un émetteur américain : un CIK, aucun 6-K
            return {"cik": 821189, "read_from": since, "filings": []}
        if symbol not in self.filings:
            raise job.NotAnSecFiler(symbol)
        if symbol in self.silent_index:
            raise ConnectionError("SEC muette")
        keys = ("form", "filing_date", "accession_no", "primary_document", "primary_doc_description")
        return {"cik": _raw()[symbol]["cik"], "read_from": since,
                "filings": [{k: f[k] for k in keys} for f in self.filings[symbol]
                            if f["filing_date"] >= since.isoformat()]}

    def documents(self, cik: int, accession_no: str) -> dict:
        self.pages.append(accession_no)
        if accession_no in self.silent_page:
            raise ConnectionError("page muette")
        f = next(f for fs in self.filings.values() for f in fs if f["accession_no"] == accession_no)
        return job.split_graphics([{k: d[k] for k in ("seq", "description", "document", "type")}
                                   for d in f["documents"] if d["seq"]])


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _run(factory, sec, symbols, *, today=TODAY, dry_run=False, force=False) -> int:
    return asyncio.run(job.run(session_factory=factory, symbols=symbols, listing=sec.listing,
                               documents=sec.documents, today=today, dry_run=dry_run, force=force))


def _read(factory):
    async def read():
        async with factory() as session:
            checks = {c.symbol: c for c in (await session.execute(select(ForeignReportCheck))).scalars()}
            rows = list((await session.execute(select(ForeignReport))).scalars())
            return checks, rows

    return asyncio.run(read())


def _page(prefix: str) -> str:
    return next(PAGES.glob(f"{prefix}-*-index.htm")).read_text(encoding="utf-8", errors="replace")


# --- le lecteur de page, sur deux vraies pages ---------------------------------


def test_the_index_page_reader_keeps_every_issuer_row_and_drops_the_EDGAR_line():
    """RIO, 6-K du 2026-11-02 : 179 lignes numérotées, la 180e sans `Seq` est d'EDGAR."""
    rows = job.index_documents(_page("rio"))
    assert len(rows) == 179 and [r["seq"] for r in rows[:3]] == ["1", "2", "3"]
    assert rows[1] == {"seq": "2", "description": "EX-99.1", "document": "ex01d01voting26oct.htm",
                       "type": "EX-99.1"}
    assert all(r["seq"] for r in rows)
    # Identique au gel R45-0, lu par un autre analyseur (BeautifulSoup) une heure avant.
    frozen = next(f for f in _raw()["RIO"]["filings"] if f["accession_no"] == "0000863064-26-000043")
    assert [(r["seq"], r["type"], r["document"]) for r in rows] == [
        (d["seq"], d["type"], d["document"]) for d in frozen["documents"] if d["seq"]]


def test_images_are_counted_not_listed():
    split = job.split_graphics(job.index_documents(_page("rio")))
    assert (len(split["documents"]), split["graphics"]) == (14, 165)
    assert [d["type"] for d in split["documents"]][:2] == ["6-K", "EX-99.1"]
    nvo = job.split_graphics(job.index_documents(_page("nvo")))
    assert nvo == {"documents": [{"seq": "1", "description": "FORM 6-K", "document": "f6k_112326.htm",
                                  "type": "6-K"}], "graphics": 2}


def test_a_page_without_a_document_table_is_a_failure_not_an_empty_6K():
    with pytest.raises(ValueError):
        job.split_graphics(job.index_documents("<html><body>Too Many Requests</body></html>"))


# --- le job -----------------------------------------------------------------------


def test_the_four_followed_issuers_are_written_with_their_documents():
    factory, sec = _factory(), _Sec()
    assert _run(factory, sec, ["RIO", "NVO", "TTAM", "VOXR"]) == job.EXIT_OK
    checks, rows = _read(factory)
    by = {s: [r for r in rows if r.symbol == s] for s in checks}
    # R45-0 C1 : RIO 25, TTAM 14 ; NVO 60 et VOXR 23 lus au gel.
    assert {s: len(v) for s, v in by.items()} == {"RIO": 25, "NVO": 60, "TTAM": 14, "VOXR": 23}
    assert all(c.window_start == date(2025, 11, 24) and c.checked_on == c.read_on == TODAY
               for c in checks.values())
    rio = next(r for r in by["RIO"] if r.accession_no == "0000863064-26-000043")
    assert (rio.form, rio.filing_date, rio.primary_document) == ("6-K", date(2026, 11, 2), "form6k2026oct.htm")
    assert rio.primary_doc_description == "6-K"  # telle que publiée, jamais un sujet
    assert (len(json.loads(rio.documents)), rio.graphics) == (14, 165)
    assert len(sec.pages) == 122


def test_a_year_of_RIO_weighs_what_the_phase0_allowed():
    """C4 de R45-0 : 30 000 o au plus. Les images listées, RIO en pesait 193 828."""
    factory = _factory()
    _run(factory, _Sec(), ["RIO"])
    _, rows = _read(factory)
    size = len(json.dumps([json.loads(r.documents) for r in rows], separators=(",", ":")).encode())
    assert size < 30_000


def test_an_american_issuer_gets_a_line_and_no_6K_the_read_zero():
    factory = _factory()
    assert _run(factory, _Sec(), ["EOG"]) == job.EXIT_OK
    checks, rows = _read(factory)
    assert rows == [] and checks["EOG"].cik == 821189


def test_a_title_that_does_not_file_at_the_SEC_has_NO_line_and_is_not_a_failure():
    factory = _factory()
    assert _run(factory, _Sec(), ["AIXA.DE", "TTAM"]) == job.EXIT_OK
    checks, _ = _read(factory)
    assert set(checks) == {"TTAM"}  # pas de ligne = pas lu, jamais un zéro


def test_the_same_index_reads_NO_page_only_checked_on_moves():
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["NVO"])
    sec.pages.clear()
    later = TODAY + timedelta(days=1)  # le plus vieux 6-K lu de NVO reste dans la fenêtre
    assert _run(factory, sec, ["NVO"], today=later) == job.EXIT_OK
    assert sec.pages == []
    checks, rows = _read(factory)
    assert (checks["NVO"].checked_on, checks["NVO"].read_on) == (later, TODAY)
    assert len(rows) == 60
    _run(factory, sec, ["NVO"], today=later, force=True)
    assert len(sec.pages) == 60


def test_a_6K_that_ages_out_of_the_window_costs_NO_page():
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["RIO"])
    sec.pages.clear()
    later = TODAY + timedelta(days=21)
    since = later - timedelta(days=365)
    assert _run(factory, sec, ["RIO"], today=later) == job.EXIT_OK
    assert sec.pages == []
    checks, rows = _read(factory)
    expected = sum(f["filing_date"] >= since.isoformat() for f in _raw()["RIO"]["filings"])
    assert len(rows) == expected < 25
    assert (checks["RIO"].window_start, checks["RIO"].read_on) == (since, TODAY)


def test_only_the_new_6K_costs_a_page():
    factory = _factory()
    _run(factory, _Sec(), ["TTAM"])
    model = _raw()["TTAM"]["filings"][0]
    new = model | {"filing_date": "2026-11-27", "accession_no": "0000000000-26-000003"}
    sec2 = _Sec(extra={"TTAM": [new]})
    assert _run(factory, sec2, ["TTAM"], today=TODAY + timedelta(days=7)) == job.EXIT_OK
    assert sec2.pages == ["0000000000-26-000003"]
    checks, rows = _read(factory)
    assert len(rows) == 15 and checks["TTAM"].read_on == TODAY + timedelta(days=7)


@pytest.mark.parametrize("where", ["index", "page"])
def test_an_unreadable_title_keeps_its_old_lines_and_the_job_says_1(where):
    factory = _factory()
    _run(factory, _Sec(), ["VOXR", "TTAM"])
    later = TODAY + timedelta(days=7)
    voxr = [f["accession_no"] for f in _raw()["VOXR"]["filings"] if "documents" in f]
    sec = _Sec(silent_index={"VOXR"}) if where == "index" else _Sec(silent_page={voxr[5]})
    assert _run(factory, sec, ["VOXR", "TTAM"], today=later, force=True) == job.EXIT_FAILED
    checks, rows = _read(factory)
    assert checks["VOXR"].checked_on == TODAY  # l'âge monte
    assert checks["TTAM"].checked_on == later  # les autres titres sont écrits
    assert sum(r.symbol == "VOXR" for r in rows) == 23


def test_the_window_served_is_the_window_READ():
    """Un index qui s'arrête après le début de la fenêtre ne couvre que ce qu'il montre."""
    sec = _Sec()
    base = sec.listing
    sec.listing = lambda s, since: base(s, since) | {"read_from": date(2026, 3, 1)}
    factory = _factory()
    _run(factory, sec, ["RIO"])
    checks, _ = _read(factory)
    assert checks["RIO"].window_start == date(2026, 3, 1)


def test_dry_run_writes_nothing():
    factory = _factory()
    assert _run(factory, _Sec(), ["RIO"], dry_run=True) == job.EXIT_OK
    assert _read(factory) == ({}, [])


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    """La règle 3 du dépôt : planification, seuil d'âge dans `/health` ET le
    surveillant qui le lit (il lit `_freshness`)."""
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["foreign_reports"]
    assert j.scheduled
    assert j.steps == (("scripts.refresh_foreign_reports",),)
    assert _FRESHNESS_SOURCES[j.dataset] is ForeignReportCheck.checked_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is ForeignReportCheck.checked_on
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

    ours = fires(JOBS["foreign_reports"].cron)
    assert len(ours) >= 104
    for other in JOBS.values():
        if other.scheduled and other.name != "foreign_reports":
            assert not ours & fires(other.cron), other.name


def test_no_identity_is_a_config_refusal(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert job.main(["--symbols", "RIO", "--dry-run"]) == job.EXIT_CONFIG


def test_the_tables_are_born_by_create_all():
    assert {"foreign_report_checks", "foreign_reports"} <= set(Base.metadata.tables)

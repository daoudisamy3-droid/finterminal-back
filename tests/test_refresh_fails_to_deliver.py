"""R40-1a — le jeu reconstruit des défauts de livraison : lire, contrôler, remplacer entier.

Hors réseau : la page et les fichiers de la SEC sont rebâtis depuis le gel de
R40-0 (`docs/phase0/fails-to-deliver-brut.json`, les lignes réelles du panel),
la queue recalculée sur ces lignes ; la base est un vrai moteur SQLite.
"""

import asyncio
import io
import json
import zipfile
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import config
from app.db.database import Base
from app.db.models import FailsToDeliver, FailsToDeliverFile
from app.services import fails_to_deliver as ftd
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_fails_to_deliver as job

RAW = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "fails-to-deliver-brut.json"
TODAY = date(2026, 11, 25)
HEAD = "|".join(ftd.HEADER)


@lru_cache(maxsize=None)
def _raw() -> dict:
    return json.loads(RAW.read_text(encoding="utf-8"))


def _text(rows: list[list[str]], *, count: int | None = None, quantity: int | None = None) -> str:
    lines = [HEAD, *("|".join(r) for r in rows)]
    lines.append(f"Trailer record count {len(rows) if count is None else count}")
    lines.append(f"Trailer total quantity of shares "
                 f"{sum(int(r[3]) for r in rows) if quantity is None else quantity}")
    return "\n".join(lines) + "\n"


def _zip(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cnsfails.txt", text.encode("latin-1"))
    return buf.getvalue()


def _file_rows(f: dict) -> list[list[str]]:
    # Les lignes réelles du panel, et celles relevées par le nom hors champ
    # (AIIXY, TOK) : des symboles NON suivis, qui portent des dates à eux.
    return f["panel"] + f["out_of_scope_by_name"]


class _Sec:
    """La SEC rebâtie depuis le gel : une page aux adresses réelles, six fichiers."""

    def __init__(self, *, broken: dict[str, bytes] | None = None, silent: set[str] = frozenset()):
        files = _raw()["files"]
        self.urls = {f["period"]: f["url"] for f in files}
        # Une période plus ancienne, sous un autre préfixe : hors fenêtre.
        old = "/files/data/frequently-requested-foia-document-fails-deliver-data/cnsfails202607b.zip"
        links = [f'<a href="{old}">'] + [f'<a href="{u}">' for u in self.urls.values()]
        self.page = ("<html>" + "".join(links) + "</html>").encode()
        self.blobs = {f["url"]: _zip(_text(_file_rows(f))) for f in files}
        self.blobs.update(broken or {})
        self.silent = silent
        self.gets: list[str] = []

    def get(self, url: str) -> bytes:
        self.gets.append(url)
        if url in self.silent:
            raise ConnectionError("SEC muette")
        return self.page if url == ftd.PAGE else self.blobs[url]


@pytest.fixture(autouse=True)
def _six_files(monkeypatch):
    monkeypatch.setattr(job, "WINDOW", 6)


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _run(factory, sec, symbols, *, today=TODAY, dry_run=False, force=False) -> int:
    return asyncio.run(job.run(session_factory=factory, symbols=symbols, get=sec.get,
                               today=today, dry_run=dry_run, force=force))


def _read(factory):
    async def read():
        async with factory() as session:
            files = list((await session.execute(select(FailsToDeliverFile))).scalars())
            rows = list((await session.execute(select(FailsToDeliver))).scalars())
            return files, rows

    return asyncio.run(read())


def test_list_files_reads_the_page_and_never_builds_an_address():
    sec = _Sec()
    listed = ftd.list_files(sec.page.decode())
    assert list(listed)[0] == "202607b"
    assert listed["202607b"].startswith("https://www.sec.gov/files/data/frequently-requested-foia")
    assert listed["202610b"] == "https://www.sec.gov/files/data/fails-deliver-data/cnsfails202610b.zip"


def test_writes_one_year_for_the_tracked_symbols_and_the_covered_dates_of_the_WHOLE_file():
    factory, sec = _factory(), _Sec()
    assert _run(factory, sec, ["EOG", "NVO", "AIXA.DE"]) == job.EXIT_OK
    files, rows = _read(factory)
    assert sorted(f.period for f in files) == ["202608a", "202608b", "202609a", "202609b", "202610a", "202610b"]
    assert all(f.checked_on == TODAY and json.loads(f.symbols) == ["AIXA.DE", "EOG", "NVO"] for f in files)
    assert {r.symbol for r in rows} == {"EOG", "NVO"}  # AIXA.DE : aucune ligne, jamais rattachée par le nom
    expected = sum(1 for f in _raw()["files"] for r in f["panel"] if r[2] in ("EOG", "NVO"))
    assert len(rows) == expected
    first = next(r for r in rows if r.symbol == "NVO" and r.settlement_date == date(2026, 10, 1))
    assert (first.quantity, first.price, first.cusip) == (52, 37.91, "670100205")
    # Les dates couvertes sont celles de tout le fichier, symboles non suivis
    # compris : une date sans ligne d'EOG ni de NVO y est quand même.
    covered = {d for f in files for d in json.loads(f.settlement_dates)}
    ours = {r.settlement_date.isoformat() for r in rows}
    assert ours < covered


def test_the_whole_set_is_replaced_symbols_dropped_leave_with_it():
    factory = _factory()
    _run(factory, _Sec(), ["EOG", "NVO"])
    assert _run(factory, _Sec(), ["EOG"], today=TODAY + timedelta(days=7)) == job.EXIT_OK
    files, rows = _read(factory)
    assert {r.symbol for r in rows} == {"EOG"}
    assert all(json.loads(f.symbols) == ["EOG"] for f in files)


def test_nothing_new_nothing_downloaded_only_checked_on_moves():
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["EOG"])
    later = TODAY + timedelta(days=7)
    sec.gets.clear()
    assert _run(factory, sec, ["EOG"], today=later) == job.EXIT_OK
    assert sec.gets == [ftd.PAGE]
    files, _ = _read(factory)
    assert all(f.checked_on == later and f.read_on == TODAY for f in files)
    # --force relit quand même.
    _run(factory, sec, ["EOG"], today=later, force=True)
    assert len(sec.gets) == 1 + 1 + 6


@pytest.mark.parametrize("damage", ["count", "quantity", "header", "no_trailer"])
def test_a_file_that_does_not_check_out_writes_NOTHING_and_keeps_the_old_set(damage):
    f = _raw()["files"][-1]
    rows = _file_rows(f)
    text = {
        "count": _text(rows, count=len(rows) + 1),
        "quantity": _text(rows, quantity=1),
        "header": _text(rows).replace("QUANTITY (FAILS)", "QUANTITY"),
        "no_trailer": "\n".join([HEAD, *("|".join(r) for r in rows)]) + "\n",
    }[damage]
    factory = _factory()
    _run(factory, _Sec(), ["EOG"])
    later = TODAY + timedelta(days=7)
    assert _run(factory, _Sec(broken={f["url"]: _zip(text)}), ["EOG", "NVO"], today=later) == job.EXIT_FAILED
    files, rows_after = _read(factory)
    assert all(x.checked_on == TODAY for x in files)  # l'âge monte
    assert {r.symbol for r in rows_after} == {"EOG"}


def test_a_silent_file_writes_nothing():
    f = _raw()["files"][2]
    factory = _factory()
    assert _run(factory, _Sec(silent={f["url"]}), ["EOG"]) == job.EXIT_FAILED
    assert _read(factory) == ([], [])


def test_a_dot_price_is_null_never_zero():
    row = ["20261015", "26875P101", "EOG", "120", "EOG RESOURCES INC", "."]
    parsed = ftd.parse_file("202610b", _zip(_text([row])), {"EOG"})
    assert parsed.rows[0]["price"] is None


def test_two_cusips_for_one_symbol_on_one_day_are_two_rows():
    """Mesuré sur un an, tout le marché : 4 couples (symbole, date) en double
    (TTE, AZN, PSQH, HCWC). La clé porte le CUSIP, sinon le jeu entier tombe."""
    rows = [["20251208", "89151E109", "TTE", "100", "TOTALENERGIES SE ADR", "60.00"],
            ["20251208", "89151E208", "TTE", "50", "TOTALENERGIES SE", "60.10"]]
    sec = _Sec()
    sec.blobs[sec.urls["202610b"]] = _zip(_text(rows))
    factory = _factory()
    assert _run(factory, sec, ["TTE"]) == job.EXIT_OK
    _, stored = _read(factory)
    assert sorted(r.cusip for r in stored) == ["89151E109", "89151E208"]


def test_dry_run_writes_nothing():
    factory = _factory()
    assert _run(factory, _Sec(), ["EOG"], dry_run=True) == job.EXIT_OK
    assert _read(factory) == ([], [])


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    """La règle 3 du dépôt : planification, seuil d'âge dans `/health` ET le
    surveillant qui le lit (il lit `_freshness`)."""
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["fails_to_deliver"]
    assert j.scheduled
    # D151 : ce job porte aussi la recherche hebdomadaire d'un 13F neuf. Le
    # jeu FTD reste le SIEN (âge, santé, surveillant ci-dessous) ; le second pas
    # vient après, donc il ne peut pas l'empêcher d'être écrit.
    assert j.steps[0] == ("scripts.refresh_fails_to_deliver",)
    assert j.steps[1:] == (("scripts.refresh_13f", "--if-new"),)
    assert _FRESHNESS_SOURCES[j.dataset] is FailsToDeliverFile.checked_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is FailsToDeliverFile.checked_on
    cadence = max_interval_between_runs(j.cron)
    assert cadence == timedelta(days=7)
    assert j.min_interval_days < cadence.days < config.FRESHNESS_MAX_AGE_DAYS[j.dataset]


def test_no_other_scheduled_job_fires_at_the_same_minute_over_two_years():
    from app.services.scheduled_refresh import next_run_after

    def fires(cron: str) -> set[datetime]:
        out, moment = set(), datetime(2026, 11, 23, tzinfo=timezone.utc)
        end = moment + timedelta(days=731)
        while (moment := next_run_after(cron, moment)) is not None and moment <= end:
            out.add(moment)
        return out

    ours = fires(JOBS["fails_to_deliver"].cron)
    assert len(ours) >= 104
    for other in JOBS.values():
        if other.scheduled and other.name != "fails_to_deliver":
            assert not ours & fires(other.cron), other.name


def test_no_identity_is_a_config_refusal(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert job.main(["--symbols", "EOG", "--dry-run"]) == job.EXIT_CONFIG


def test_the_tables_are_born_by_create_all():
    assert {"fails_to_deliver", "fails_to_deliver_files"} <= set(Base.metadata.tables)

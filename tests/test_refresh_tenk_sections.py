"""R47-1a — le jeu reconstruit des sections du 10-K : lister, lire, ranger, remplacer par titre.

Hors réseau : l'index et les 10-K sont rebâtis depuis les deux gels de la Phase 0
(`docs/phase0/sections-10k-brut.json`, R47-0, lu le 2026-11-24 à 08:18 UTC ;
`docs/phase0/sections-10k-bornes-brut.json`, R47-0b, lu à 09:07 UTC) : numéros
d'accès, longueurs des items et débuts de l'Item 1A réels. Base SQLite réelle.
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
from app.db.models import TenKSection, TenKSectionCheck
from app.services import tenk_sections as ts
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import measure_sections_10k_bornes as bornes
from scripts import refresh_tenk_sections as job

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
GELS = (ROOT / "sections-10k-brut.json", ROOT / "sections-10k-bornes-brut.json")
TODAY = date(2026, 11, 28)  # le premier samedi après la déclaration


@lru_cache(maxsize=None)
def _raw() -> dict:
    out: dict = {}
    for path in GELS:
        out.update(json.loads(path.read_text(encoding="utf-8"))["symbols"])
    return out


def _filings(symbol: str) -> list[dict]:
    return _raw()[symbol]["filings"]


def _as_read(f: dict) -> dict:
    """Ce que `sec_read` rend, rebâti depuis le gel du même 10-K."""
    return {"chars": {it: c.get("chars") for it, c in f["items"].items()},
            "heads_1a": (f["items"]["1A"].get("heads") or [])[:ts.SUMMARY_PARAS],
            "seconds": round(f["download_seconds"] + f["parse_seconds"], 3)}


class _Sec:
    """La SEC rebâtie depuis les gels : un index par titre, un 10-K par numéro d'accès."""

    def __init__(self, *, extra: dict[str, list[dict]] | None = None,
                 silent_index: set[str] = frozenset(), unreadable: set[str] = frozenset()):
        self.filings = {s: list(v["filings"]) for s, v in _raw().items()}
        self.counts = {s: v["tenk_count"] for s, v in _raw().items()}
        for sym, more in (extra or {}).items():
            self.filings[sym] = [*more, *self.filings[sym]]
            self.counts[sym] += len(more)
        self.silent_index = silent_index
        self.unreadable = set(unreadable)
        self.reads: list[str] = []

    def listing(self, symbol: str) -> dict:
        if symbol == "RIO":  # un émetteur à 20-F : un CIK, aucun 10-K
            return {"cik": 863064, "tenk_count": 0, "filings": []}
        if symbol not in self.filings:
            raise job.NotAnSecFiler(symbol)
        if symbol in self.silent_index:
            raise ConnectionError("SEC muette")
        fs = self.filings[symbol][:job.N_FILINGS]
        return {"cik": fs[0]["cik"], "tenk_count": self.counts[symbol],
                "filings": [{"accession_no": f["accession_no"], "filing_date": f["filing_date"],
                             "period_of_report": f["period"], "primary_document": f["primary_document"]}
                            for f in fs]}

    def read(self, accession_no: str) -> dict:
        self.reads.append(accession_no)
        if accession_no in self.unreadable:
            raise AttributeError("'NoneType' object has no attribute 'download'")
        return _as_read(next(f for fs in self.filings.values() for f in fs
                             if f["accession_no"] == accession_no))


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _run(factory, sec, symbols, *, today=TODAY, dry_run=False, force=False) -> int:
    return asyncio.run(job.run(session_factory=factory, symbols=symbols, listing=sec.listing,
                               read=sec.read, today=today, dry_run=dry_run, force=force,
                               retry_pause=0))


def _read(factory):
    async def read():
        async with factory() as session:
            checks = {c.symbol: c for c in (await session.execute(select(TenKSectionCheck))).scalars()}
            rows = {(r.symbol, r.accession_no): r for r in (await session.execute(select(TenKSection))).scalars()}
            return checks, rows

    return asyncio.run(read())


# --- la règle de bornes, rejouée sur les deux gels -------------------------------


def test_the_rule_is_the_one_R47_0b_judged_on_all_59_filings():
    """B1 et B2 rejoués : NAVN 2026-04-02 refusé (1A et 1), aucun des 58 autres
    dépôts (29 du gel de R47-0 avec NAVN, qui n'a qu'un 10-K ; 30 du panel neuf)."""
    refused = {}
    for sym, row in _raw().items():
        for f in row["filings"]:
            items = ts.classify(_as_read(f)["chars"], _as_read(f)["heads_1a"])
            got = {it for it, c in items.items() if c["cause"] == "summary_only"}
            assert got == set(bornes.refusal(f)), (sym, f["filing_date"])
            if got:
                refused[f"{sym} {f['filing_date']}"] = got
    assert refused == {"NAVN 2026-04-02": {"1A", "1"}}
    assert sum(len(r["filings"]) for r in _raw().values()) == 59


def test_the_floor_spares_the_true_sections_that_open_on_a_summary():
    """MPWR (111 987) et AVGO (90 395) portent `summary` en tête, au-dessus de 30 000."""
    for sym in ("MPWR", "AVGO"):
        f = _filings(sym)[0]
        read = _as_read(f)
        assert any(ts.SUMMARY_WORD.search(h) for h in read["heads_1a"]), sym
        assert ts.classify(read["chars"], read["heads_1a"])["1A"] == {"chars": f["items"]["1A"]["chars"], "cause": None}


def test_a_short_item_is_a_cross_reference_not_a_section():
    """EOG renvoie son Item 7A ailleurs : 420 caractères, compté absent (§3)."""
    items = ts.classify(_as_read(_filings("EOG")[0])["chars"], [])
    assert items["7A"] == {"chars": None, "cause": "under_1000_chars"}
    assert items["1A"] == {"chars": 67666, "cause": None}
    assert ts.classify({"1A": 50_000}, [])["1C"] == {"chars": None, "cause": "not_found"}


# --- le job -----------------------------------------------------------------------


def test_the_followed_issuers_are_written_two_10K_each_navn_refused():
    factory, sec = _factory(), _Sec()
    followed = ["EOG", "TMDX", "TTAN", "CRWD", "NAVN", "RS", "MPWR", "KEX", "ARDX"]
    assert _run(factory, sec, followed) == job.EXIT_OK
    checks, rows = _read(factory)
    assert set(checks) == set(followed)
    assert {s: sum(k[0] == s for k in rows) for s in followed} == {s: (1 if s == "NAVN" else 2) for s in followed}
    eog = rows[("EOG", "0000821189-26-000054")]
    assert (eog.filing_date, eog.period_of_report, eog.primary_document) == (
        date(2026, 2, 24), date(2025, 12, 31), "eog-20251231.htm")
    assert eog.error is None and eog.read_on == TODAY
    assert json.loads(eog.items)["1A"] == {"chars": 67666, "cause": None}
    assert checks["EOG"].tenk_count == 27 and checks["EOG"].cik == 821189
    navn = json.loads(rows[("NAVN", "0001628280-26-023250")].items)
    assert navn["1A"] == navn["1"] == {"chars": None, "cause": "summary_only"}
    assert navn["7"] == {"chars": 73855, "cause": None}  # l'Item 7 n'est pas touché
    # Aucun texte gardé : la ligne la plus lourde tient en quelques centaines d'octets.
    assert max(len(r.items) for r in rows.values()) < 400


def test_a_20F_issuer_gets_a_line_and_no_10K_the_read_zero():
    factory = _factory()
    assert _run(factory, _Sec(), ["RIO"]) == job.EXIT_OK
    checks, rows = _read(factory)
    assert rows == {} and checks["RIO"].tenk_count == 0


def test_a_title_that_does_not_file_at_the_SEC_has_NO_line_and_is_not_a_failure():
    factory = _factory()
    assert _run(factory, _Sec(), ["AIXA.DE", "EOG"]) == job.EXIT_OK
    checks, _ = _read(factory)
    assert set(checks) == {"EOG"}  # pas de ligne = pas lu, jamais un zéro


def test_the_same_index_reads_NO_10K_only_checked_on_moves():
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["EOG", "RIO"])
    sec.reads.clear()
    later = TODAY + timedelta(days=7)
    assert _run(factory, sec, ["EOG", "RIO"], today=later) == job.EXIT_OK
    assert sec.reads == []
    checks, rows = _read(factory)
    assert checks["EOG"].checked_on == checks["RIO"].checked_on == later
    assert {r.read_on for r in rows.values()} == {TODAY}
    _run(factory, sec, ["EOG"], today=later, force=True)
    assert len(sec.reads) == 2


def test_a_new_10K_costs_one_read_and_the_oldest_leaves():
    factory = _factory()
    _run(factory, _Sec(), ["KEX"])
    old = [f["accession_no"] for f in _filings("KEX")]
    new = _filings("KEX")[0] | {"filing_date": "2027-02-25", "period": "2026-12-31",
                                "accession_no": "0000000000-27-000001"}
    sec = _Sec(extra={"KEX": [new]})
    later = TODAY + timedelta(days=91)
    assert _run(factory, sec, ["KEX"], today=later) == job.EXIT_OK
    assert sec.reads == ["0000000000-27-000001"]
    checks, rows = _read(factory)
    assert set(rows) == {("KEX", "0000000000-27-000001"), ("KEX", old[0])}
    assert checks["KEX"].tenk_count == _raw()["KEX"]["tenk_count"] + 1
    assert rows[("KEX", old[0])].read_on == TODAY


def test_an_unreadable_10K_is_a_named_line_reread_next_time_and_not_a_failure():
    """R47-0b : le 10-K 2025 de NUE illisible cinq minutes de suite, celui de 2026 lu."""
    factory = _factory()
    nue_2025 = _filings("NUE")[1]["accession_no"]
    sec = _Sec(unreadable={nue_2025})
    assert _run(factory, sec, ["NUE", "EOG"]) == job.EXIT_OK
    assert sec.reads.count(nue_2025) == 2  # relu une fois sur-le-champ
    checks, rows = _read(factory)
    bad = rows[("NUE", nue_2025)]
    assert bad.items is None and bad.error.startswith("AttributeError: 'NoneType'")
    assert bad.filing_date == date(2025, 2, 27)  # la ligne est nommée, pas effacée
    assert rows[("NUE", _filings("NUE")[0]["accession_no"])].error is None
    assert checks["NUE"].checked_on == TODAY

    sec.unreadable.clear()
    sec.reads.clear()
    later = TODAY + timedelta(days=7)
    assert _run(factory, sec, ["NUE", "EOG"], today=later) == job.EXIT_OK
    assert sec.reads == [nue_2025]  # seul l'illisible se relit
    _, rows = _read(factory)
    assert rows[("NUE", nue_2025)].error is None
    assert json.loads(rows[("NUE", nue_2025)].items)["1A"] == {"chars": 24279, "cause": None}


def test_a_forced_reread_that_fails_keeps_the_earlier_reading():
    factory = _factory()
    _run(factory, _Sec(), ["EOG"])
    acc = _filings("EOG")[0]["accession_no"]
    assert _run(factory, _Sec(unreadable={acc}), ["EOG"], today=TODAY + timedelta(days=7),
                force=True) == job.EXIT_OK
    _, rows = _read(factory)
    assert rows[("EOG", acc)].error is None and rows[("EOG", acc)].read_on == TODAY


def test_an_unreadable_index_keeps_the_old_lines_and_the_job_says_1():
    factory = _factory()
    _run(factory, _Sec(), ["EOG", "KEX"])
    later = TODAY + timedelta(days=7)
    assert _run(factory, _Sec(silent_index={"EOG"}), ["EOG", "KEX"], today=later) == job.EXIT_FAILED
    checks, rows = _read(factory)
    assert checks["EOG"].checked_on == TODAY  # l'âge monte
    assert checks["KEX"].checked_on == later  # les autres titres sont écrits
    assert sum(k[0] == "EOG" for k in rows) == 2


def test_dry_run_writes_nothing():
    factory = _factory()
    assert _run(factory, _Sec(), ["EOG"], dry_run=True) == job.EXIT_OK
    assert _read(factory) == ({}, {})


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    """La règle 3 du dépôt : planification, seuil d'âge dans `/health` ET le
    surveillant qui le lit (il lit `_freshness`)."""
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["tenk_sections"]
    assert j.scheduled
    assert j.steps == (("scripts.refresh_tenk_sections",),)
    assert _FRESHNESS_SOURCES[j.dataset] is TenKSectionCheck.checked_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is TenKSectionCheck.checked_on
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

    ours = fires(JOBS["tenk_sections"].cron)
    assert len(ours) >= 104
    for other in JOBS.values():
        if other.scheduled and other.name != "tenk_sections":
            assert not ours & fires(other.cron), other.name
    keys = [j.lock_key for j in JOBS.values()]
    assert keys.count(JOBS["tenk_sections"].lock_key) == 1


def test_no_identity_is_a_config_refusal(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert job.main(["--symbols", "EOG", "--dry-run"]) == job.EXIT_CONFIG


def test_the_tables_are_born_by_create_all():
    assert {"tenk_section_checks", "tenk_sections"} <= set(Base.metadata.tables)


@pytest.mark.parametrize("text,expected", [
    ("Short line\nThis paragraph is long enough to be kept as a paragraph.\n", 1),
    ("A\xa0paragraph   with   odd   spacing that is still over forty characters", 1),
    ("", 0),
])
def test_paragraphs_follow_the_phase0_cut(text, expected):
    assert len(ts.paragraphs(text)) == expected

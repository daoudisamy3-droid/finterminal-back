"""R72-2a — la part hors bourse vendue à découvert du S&P 500, calculée chaque soir.

Mesures : `docs/phase0/indice-achats-hors-bourse.md` — R72 (la formule du livre
blanc rend le chiffre publié, écart médian 0,04 point sur 250 séances) et R72-1
(503 titres sur 503 à chacune des dix séances du 14 au 28/12/2026).
"""

from __future__ import annotations

import asyncio
import json
from datetime import date

import pandas as pd
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import config
from app.db.models import OffExchangeShortShare
from app.routes.health import _FRESHNESS_SOURCES
from app.services import offexchange_short_share as oss
from app.services.scheduled_refresh import JOBS
from scripts import refresh_offexchange_short_share as ross
from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

_FILE = (
    "Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n"
    "20261228|AAA|60|5|100|B,Q,N\n"
    "20261228|BF/B|10.5|0|30|B,Q,N\n"
    "20261228|BF/B|9.5|0|10|B,Q,N\n"
    "20261228|ZZZ|1|0|2|B,Q,N\n"
)


def test_the_finra_file_sums_the_lines_of_a_symbol_and_ignores_exempt_volume():
    rows = oss.parse_finra(_FILE)
    assert rows["AAA"] == (60.0, 100.0)
    assert rows["BFB"] == (20.0, 40.0)  # deux lignes, une clé ; volumes fractionnaires


def test_three_spellings_of_a_class_share_have_one_key():
    assert oss.finra_key("BF.B") == oss.finra_key("BF-B") == oss.finra_key("BF/B") == "BFB"
    assert oss.yahoo_symbol("BRK.B") == "BRK-B"


def test_the_share_is_dollar_weighted_on_the_members_only():
    rows = oss.parse_finra(_FILE)
    out = oss.compute_session(rows, {"AAA": 10.0, "BF.B": 50.0}, {"AAA", "BF.B"})
    # (60×10 + 20×50) / (100×10 + 40×50) = 1600 / 3000 ; ZZZ n'est pas membre.
    assert out["value"] == pytest.approx(1600 / 3000)
    assert out["null_reason"] is None
    assert out["coverage"] == 1.0 and out["covered"] == 2 and out["members"] == 2
    assert out["short_dollar_volume"] == 1600 and out["total_dollar_volume"] == 3000


def test_below_98_percent_the_share_is_null_and_the_missing_are_NAMED_apart():
    """Le seuil de C2 : un chiffre sur une composition trouée n'a pas été mesuré."""
    members = {f"S{i}" for i in range(100)}
    rows = {oss.finra_key(s): (1.0, 2.0) for s in members if s not in {"S1", "S2"}}
    closes = {s: 10.0 for s in members if s != "S3"}
    out = oss.compute_session(rows, closes, members)
    assert out["covered"] == 97 and out["coverage"] == pytest.approx(0.97)
    assert out["value"] is None and out["null_reason"] == oss.NULL_LOW_COVERAGE
    assert out["missing_finra"] == ["S1", "S2"]
    assert out["missing_close"] == ["S3"]
    # À 98 % pile, le chiffre est servi.
    rows["S1"] = rows["S2"] = (1.0, 2.0)
    out = oss.compute_session(rows, closes, members)
    assert out["coverage"] == pytest.approx(0.99) and out["value"] == pytest.approx(0.5)


def test_a_null_share_always_carries_its_reason():
    out = oss.compute_session({"AAA": (0.0, 0.0)}, {"AAA": 10.0}, {"AAA"})
    assert out["value"] is None and out["null_reason"] == oss.NULL_NO_DOLLAR_VOLUME
    assert out["total_dollar_volume"] is None


def test_the_composition_of_a_session_undoes_later_changes_and_keeps_same_day_ones():
    """Mesuré au 21/12/2026 : `LNG` remplace `ARE`, les deux côtés couverts."""
    current = {"LNG", "AAA"}
    changes = [
        {"date": "2026-12-21", "added": "LNG", "removed": "ARE"},
        {"date": "2026-11-02", "added": "AAA", "removed": "OLD"},
    ]
    assert oss.members_on("2026-12-18", current, changes) == {"ARE", "AAA"}
    assert oss.members_on("2026-12-21", current, changes) == {"LNG", "AAA"}
    assert oss.members_on("2026-10-30", current, changes) == {"ARE", "OLD"}


def test_a_close_is_unadjusted_for_splits_AFTER_its_session():
    index = pd.to_datetime(["2026-12-21", "2026-12-22", "2026-12-23"])
    closes = pd.Series([50.0, 52.0, 100.0], index=index)
    splits = pd.Series([0.0, 0.0, 2.0], index=index)  # 2:1 le 23
    assert list(oss.unadjusted(closes, splits)) == [100.0, 104.0, 100.0]


def test_the_window_is_ten_weekdays_and_never_before_the_measured_one():
    days = oss.weekdays(date(2027, 1, 8))
    assert len(days) == 10 and days[0] == date(2026, 12, 28) and days[-1] == date(2027, 1, 8)
    assert all(d.weekday() < 5 for d in days)
    early = oss.weekdays(date(2026, 12, 16))
    assert early == [date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)]


# --- Le passage du soir ------------------------------------------------------

TODAY = date(2026, 12, 29)
MEMBERS = {f"S{i}" for i in range(100)}


def _factory():
    engine = create_async_engine("sqlite+aiosqlite://")

    async def create() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(OffExchangeShortShare.__table__.create)

    asyncio.run(create())
    return async_sessionmaker(engine)


async def _rows(factory) -> dict[date, OffExchangeShortShare]:
    async with factory() as session:
        result = await session.execute(select(OffExchangeShortShare))
        return {r.session_date: r for r in result.scalars()}


def _sources(*, holiday: date | None = None, no_close: dict[date, set[str]] | None = None):
    calls: dict[str, list] = {"finra": [], "closes": []}

    def composition():
        return set(MEMBERS), []

    def finra(day: date):
        calls["finra"].append(day)
        if day == holiday:
            return None
        return {oss.finra_key(s): (1.0, 4.0) for s in MEMBERS}

    def closes(symbols, start, end):
        calls["closes"].append((start, end))
        out: dict[str, dict[str, float]] = {}
        for s in symbols:
            out[s] = {
                d.isoformat(): 10.0
                for d in oss.weekdays(TODAY)
                if s not in (no_close or {}).get(d, set())
            }
        return out

    return composition, finra, closes, calls


def _run(factory, **sources):
    composition, finra, closes, calls = _sources(**sources)
    report = asyncio.run(ross.run(
        today=TODAY, dry_run=False, session_factory=factory,
        composition=composition, finra=finra, closes=closes,
    ))
    return report, calls


def test_a_first_pass_writes_every_session_and_a_holiday_writes_nothing():
    factory = _factory()
    report, _ = _run(factory, holiday=date(2026, 12, 25))
    rows = asyncio.run(_rows(factory))
    assert date(2026, 12, 25) not in rows
    assert report["sans_fichier"] == ["2026-12-25"]
    assert len(rows) == 9 and min(rows) == date(2026, 12, 16)
    one = rows[date(2026, 12, 28)]
    assert one.value == pytest.approx(0.25) and one.coverage == 1.0 and one.members == 100
    assert json.loads(one.missing_finra) == [] and json.loads(one.missing_close) == []


def test_a_held_session_is_never_rewritten_and_a_null_one_is_computed_again():
    factory = _factory()
    # Premier soir : la clôture du 29 manque pour trois titres → 97 %, null.
    _run(factory, no_close={TODAY: {"S1", "S2", "S3"}})
    first = asyncio.run(_rows(factory))
    assert first[TODAY].value is None
    assert first[TODAY].null_reason == oss.NULL_LOW_COVERAGE
    assert json.loads(first[TODAY].missing_close) == ["S1", "S2", "S3"]
    stamp = first[date(2026, 12, 28)].computed_at

    report, calls = _run(factory)
    second = asyncio.run(_rows(factory))
    assert calls["finra"] == [TODAY], "seule la séance restée null est relue"
    assert report["deja_tenues"] == 9
    assert second[TODAY].value == pytest.approx(0.25)
    assert second[date(2026, 12, 28)].computed_at == stamp


def test_nothing_to_compute_reads_no_source_at_all():
    factory = _factory()
    _run(factory)
    report, calls = _run(factory)
    assert calls == {"finra": [], "closes": []}
    assert report["ecrit"] is False


def test_no_close_at_all_fails_loudly_and_writes_nothing():
    factory = _factory()

    def empty(symbols, start, end):
        return {}

    composition, finra, _, _ = _sources()
    with pytest.raises(ross.IngestionError):
        asyncio.run(ross.run(
            today=TODAY, dry_run=False, session_factory=factory,
            composition=composition, finra=finra, closes=empty,
        ))
    assert asyncio.run(_rows(factory)) == {}


def test_closes_are_read_up_to_TOMORROW_so_later_splits_are_seen():
    factory = _factory()
    _, calls = _run(factory)
    assert calls["closes"] == [(date(2026, 12, 16), date(2026, 12, 30))]


def test_a_composition_outside_500_to_506_is_refused(monkeypatch):
    page = "<table><tr><th>Symbol</th></tr>" + "".join(
        f"<tr><td>S{i}</td></tr>" for i in range(400)
    ) + "</table>"
    changes = (
        "<table><tr><th>Date</th><th colspan=2>Added</th><th colspan=2>Removed</th></tr>"
        "<tr><th></th><th>Ticker</th><th>Security</th><th>Ticker</th><th>Security</th></tr>"
        "<tr><td>2026-12-21</td><td>LNG</td><td>x</td><td>ARE</td><td>y</td></tr></table>"
    )
    monkeypatch.setattr(
        ross, "_get", lambda url: (page if url == oss.COMPOSITION_URL else changes).encode()
    )
    with pytest.raises(ross.IngestionError, match="400 titres"):
        ross.read_composition()


def test_a_bad_date_argument_exits_two():
    assert ross.main(["--date", "29/12/2026", "--dry-run"]) == ross.EXIT_BAD_ARGUMENT


# --- Les trois ou rien : planification, seuil d'âge, surveillant --------------


def test_the_share_is_the_SECOND_step_of_an_existing_evening_job():
    """Aucun service Railway neuf sans go de Daoudi : la règle de la file."""
    job = JOBS["discovery_market"]
    assert job.steps[-1] == ("scripts.refresh_offexchange_short_share",)
    assert job.steps[0][0] == "scripts.refresh_discovery_metrics"
    assert job.scheduled and job.cron == "0 23 * * 1-5"
    assert all(j.dataset != "offexchange_short_share" for j in JOBS.values())


def test_its_age_is_read_by_health_and_by_the_scheduler_on_the_session_date():
    assert _FRESHNESS_SOURCES["offexchange_short_share"] is OffExchangeShortShare.session_date
    assert _SNAPSHOT_COLUMNS["offexchange_short_share"] is OffExchangeShortShare.session_date
    # Même seuil que la première étape du job : les deux âges se suivent.
    assert (
        config.FRESHNESS_MAX_AGE_DAYS["offexchange_short_share"]
        == config.FRESHNESS_MAX_AGE_DAYS["discovery_metrics_market"]
        == 4
    )

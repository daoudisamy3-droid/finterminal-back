"""Lot 26-2a : le surveillant laisse sa trace, et `/health` la sert.

`docs/phase0/saisie-fraicheur.md` §3 : le service du surveillant sortait en 1
chaque matin depuis au moins le 25/11, sans aucune trace — un surveillant mort
affichait le même rouge. Tout passe par un moteur SQLite réel : c'est la ligne
écrite puis relue qui est testée, pas seulement sa mise en forme.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

UTC = timezone.utc


async def _engine_with_tables():
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db.models import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


def _rows(engine) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from app.db.models import SchedulerRun

    async def read() -> list[dict[str, Any]]:
        async with engine.connect() as conn:
            result = await conn.execute(select(SchedulerRun))
            return [dict(r._mapping) for r in result]

    return asyncio.run(read())


def _run_watchdog(payload: dict[str, Any], monkeypatch) -> tuple[int, list[dict]]:
    """Lance le surveillant sur un bloc fourni, avec une vraie table derrière."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    import scripts.check_schedules as watchdog
    from app.db import database as db_module

    engine = asyncio.run(_engine_with_tables())

    async def fake_freshness() -> dict[str, Any]:
        return payload

    monkeypatch.setattr(watchdog, "_freshness", fake_freshness)
    monkeypatch.setattr(
        db_module, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False)
    )
    code = watchdog.main([])
    rows = _rows(engine)
    asyncio.run(engine.dispose())
    return code, rows


def _healthy() -> dict[str, Any]:
    return {
        "age_days": 0,
        "max_age_days": 4,
        "stale": False,
        "unavailable_reason": None,
        "schedule": {"mode": "scheduled", "expected_run_observed": True, "last_run": None},
    }


def test_a_QUIET_morning_leaves_a_line_too(monkeypatch):
    """Le point de la Phase 0 : la ligne s'écrit qu'il ait trouvé quelque chose
    ou non. Sinon un matin calme ressemblerait à un surveillant mort."""
    code, rows = _run_watchdog({"universe": _healthy()}, monkeypatch)
    assert code == 0
    assert len(rows) == 1
    row = rows[0]
    assert (row["job"], row["dataset"]) == ("watchdog", "watchdog")
    assert (row["outcome"], row["exit_code"]) == ("ok", 0)
    assert row["reason"].startswith("RIEN À SIGNALER | 0 à signaler")
    assert row["finished_at"] is not None


def test_an_ALERT_is_written_ok_with_its_code_and_its_count(monkeypatch):
    """Le cas de chaque matin depuis le 25/11 : le surveillant a fait son
    travail (`ok`), il a trouvé quelque chose (code 1), et la raison dit
    combien — ce que le rouge de Railway ne montrait pas."""
    stale = dict(_healthy(), stale=True, age_days=58, max_age_days=45)
    code, rows = _run_watchdog(
        {"universe": _healthy(), "universe_b3_listed": stale}, monkeypatch
    )
    assert code == 1
    assert [(r["outcome"], r["exit_code"]) for r in rows] == [("ok", 1)]
    assert rows[0]["reason"].startswith("ALERTE | 1 à signaler")
    assert "1 sain(s)" in rows[0]["reason"]


def test_a_DEAD_database_is_code_3_and_the_line_is_attempted_as_failed(monkeypatch):
    """Base illisible : code 3 inchangé ; la ligne est tentée en `failed`
    (une base revenue entre-temps garde la trace de la panne)."""
    unreachable = {"universe": {"unavailable_reason": "database_unreachable"}}
    code, rows = _run_watchdog(unreachable, monkeypatch)
    assert code == 3
    assert [(r["outcome"], r["exit_code"]) for r in rows] == [("failed", 3)]


def test_a_line_that_cannot_be_written_never_changes_the_exit_code(monkeypatch):
    """Un journal ne fait pas tomber ce qu'il observe : table absente ⇒ même
    code, aucune exception."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import scripts.check_schedules as watchdog
    from app.db import database as db_module

    bare = create_async_engine("sqlite+aiosqlite:///:memory:")  # aucune table

    async def fake_freshness() -> dict[str, Any]:
        return {"universe": _healthy()}

    monkeypatch.setattr(watchdog, "_freshness", fake_freshness)
    monkeypatch.setattr(db_module, "AsyncSessionLocal", async_sessionmaker(bare))
    assert watchdog.main([]) == 0
    asyncio.run(bare.dispose())


# ---------------------------------------------------------------------------
# Le bloc `watchdog` de `/health`
# ---------------------------------------------------------------------------


def _served(runs: list[datetime], now: datetime, *, other: datetime | None = None):
    """`_watchdog(now=…)` sur une table qui porte ces passages du surveillant
    (et, si donné, un passage d'un autre job, qui fixe le témoin global)."""
    from sqlalchemy import insert

    import app.routes.health as health_module
    from app.db.models import SchedulerRun

    async def scenario() -> dict[str, Any]:
        engine = await _engine_with_tables()
        async with engine.begin() as conn:
            if other is not None:
                await conn.execute(
                    insert(SchedulerRun).values(
                        job="estimates",
                        dataset="analyst_estimates_capture",
                        started_at=other,
                        outcome="ok",
                    )
                )
            for started in runs:
                await conn.execute(
                    insert(SchedulerRun).values(
                        job="watchdog",
                        dataset="watchdog",
                        started_at=started,
                        finished_at=started,
                        outcome="ok",
                        reason="ALERTE | 7 à signaler",
                        exit_code=1,
                    )
                )
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._watchdog(now=now)
        finally:
            health_module.engine = original
            await engine.dispose()

    return asyncio.run(scenario())


def test_the_morning_run_is_served_with_its_expected_hour():
    """Passé à 06:01 le 02/12 : attendu à 06:00, constaté, et sa ligne servie
    telle qu'écrite (code et décompte)."""
    now = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
    block = _served([datetime(2026, 12, 2, 6, 1, tzinfo=UTC)], now)
    assert block["cron"] == "0 6 * * *"
    assert block["job"] == "watchdog"
    assert block["last_expected_run_at"] == "2026-12-02T06:00:00+00:00"
    assert block["next_run_at"] == "2026-12-03T06:00:00+00:00"
    assert block["expected_run_observed"] is True
    assert block["last_run"]["exit_code"] == 1
    assert block["last_run"]["reason"] == "ALERTE | 7 à signaler"


def test_a_SILENT_watchdog_reads_false_the_next_morning():
    """Le trou que le lot ferme : le passage de ce matin manque, celui d'hier
    est là. `false`, et plus le même rouge qu'un surveillant qui a parlé."""
    now = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    block = _served([datetime(2026, 12, 2, 6, 1, tzinfo=UTC)], now)
    assert block["expected_run_observed"] is False
    assert block["last_run"]["started_at"].startswith("2026-12-02T06:01")


def test_the_DECLARATION_day_is_not_judged():
    """Aucune ligne n'existe avant ce lot, et le témoin global est ancien
    (2026-09) : sans `declared_on`, le premier matin sortirait `false`."""
    now = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)
    block = _served([], now, other=datetime(2026, 9, 19, 22, 0, tzinfo=UTC))
    assert block["declared_on"] == "2026-11-30"
    assert block["last_run"] is None
    assert block["expected_run_observed"] is None


def test_no_database_is_null_never_a_fabricated_false():
    import app.routes.health as health_module

    original = health_module.engine
    health_module.engine = None
    try:
        block = asyncio.run(
            health_module._watchdog(now=datetime(2026, 12, 3, 9, 0, tzinfo=UTC))
        )
    finally:
        health_module.engine = original
    assert block["last_run"] is None
    assert block["expected_run_observed"] is None


def test_the_watchdog_stays_OUT_of_freshness_and_out_of_the_grid():
    """Dans `freshness`, il se jugerait avant d'avoir écrit la ligne du
    passage en cours : « passage manqué » sur lui-même chaque matin. Dans
    `JOBS`, `scheduled_refresh` le lancerait comme un jeu à rebâtir."""
    from app import config
    from app.routes.health import _FRESHNESS_SOURCES
    from app.services.scheduled_refresh import JOBS, WATCHDOG

    assert WATCHDOG.dataset not in _FRESHNESS_SOURCES
    assert WATCHDOG.dataset not in config.FRESHNESS_MAX_AGE_DAYS
    assert WATCHDOG.name not in JOBS
    assert WATCHDOG.lock_key not in {job.lock_key for job in JOBS.values()}
    assert WATCHDOG.declared_on == date(2026, 11, 30)


def test_health_serves_the_block_without_a_key():
    """`/health` répond sans clé : le bloc n'y porte que des heures, un code
    et un décompte, aucun montant. Le VRAI routeur, monté seul."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes.health import router

    app = FastAPI()
    app.include_router(router)
    body = TestClient(app).get("/api/v1/health").json()
    assert set(body["watchdog"]) >= {
        "cron",
        "last_expected_run_at",
        "last_run",
        "expected_run_observed",
    }

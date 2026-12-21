"""Lot 26-2b : le second cron, qui rougit quand le surveillant s'est tu.

`docs/phase0/saisie-fraicheur.md` §3-4. Depuis 26-2a le silence du surveillant
se LIT (`/health`, bloc `watchdog`) ; rien ne le criait. Un témoin à une autre
heure lit ce bloc, laisse sa propre ligne, et le surveillant du matin la lit à
son tour. Tout passe par un moteur SQLite réel, comme à 26-2a.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Any

UTC = timezone.utc


async def _engine_with_tables(path: str):
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.db.models import Base

    # Un fichier et `NullPool` : chaque `asyncio.run` du test ouvre sa propre
    # connexion, sur la même base.
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


def _block(observed: bool | None, *, outcome: str | None = "ok") -> dict[str, Any]:
    """Le bloc que `/health` sert pour un veilleur. `outcome=None` : jamais vu."""
    last = None
    if outcome is not None:
        last = {
            "outcome": outcome,
            "exit_code": 3 if outcome == "failed" else 1,
            "reason": "ALERTE | 8 à signaler",
            "started_at": "2026-12-01T06:01:00+00:00",
        }
    return {
        "cron": "0 6 * * *",
        "last_expected_run_at": "2026-12-02T06:00:00+00:00",
        "last_run": last,
        "expected_run_observed": observed,
    }


def _run_witness(block: dict[str, Any], tmp_path, monkeypatch, *, up: bool = True):
    """Lance le témoin sur un bloc fourni, avec une vraie table derrière."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    import scripts.check_watchdog as witness
    from app.db import database as db_module
    from app.db.models import SchedulerRun

    engine = asyncio.run(_engine_with_tables(str(tmp_path / "witness.db")))

    async def fake_block(**_: Any) -> dict[str, Any]:
        return block

    async def fake_connected() -> bool:
        return up

    monkeypatch.setattr(witness, "_watchdog", fake_block)
    monkeypatch.setattr(witness, "_postgres_connected", fake_connected)
    monkeypatch.setattr(
        db_module, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False)
    )
    code = witness.main([])

    async def read() -> list[dict[str, Any]]:
        async with engine.connect() as conn:
            result = await conn.execute(select(SchedulerRun))
            return [dict(r._mapping) for r in result]

    return code, asyncio.run(read())


def test_a_watchdog_that_SPOKE_leaves_the_witness_green_even_with_alerts(
    tmp_path, monkeypatch
):
    """Le surveillant sort en 1 sur ses alertes : il a parlé. Le témoin ne
    juge que sa présence, sinon il doublerait le même rouge."""
    code, rows = _run_witness(_block(True), tmp_path, monkeypatch)
    assert code == 0
    assert [(r["job"], r["dataset"], r["outcome"], r["exit_code"]) for r in rows] == [
        ("watchdog_witness", "watchdog_witness", "ok", 0)
    ]


def test_a_SILENT_watchdog_turns_the_witness_red(tmp_path, monkeypatch):
    code, rows = _run_witness(_block(False), tmp_path, monkeypatch)
    assert code == 1
    assert [(r["outcome"], r["exit_code"]) for r in rows] == [("ok", 1)]
    assert "SURVEILLANT MUET" in rows[0]["reason"]


def test_a_watchdog_NEVER_seen_but_expected_is_silent_too(tmp_path, monkeypatch):
    code, rows = _run_witness(_block(False, outcome=None), tmp_path, monkeypatch)
    assert code == 1


def test_a_FAILED_watchdog_run_turns_the_witness_red(tmp_path, monkeypatch):
    code, rows = _run_witness(_block(True, outcome="failed"), tmp_path, monkeypatch)
    assert code == 1
    assert "EN ÉCHEC" in rows[0]["reason"]


def test_an_UNDECIDABLE_morning_is_green(tmp_path, monkeypatch):
    code, rows = _run_witness(_block(None, outcome=None), tmp_path, monkeypatch)
    assert code == 0
    assert "INDÉCIDABLE" in rows[0]["reason"]


def test_a_dead_database_is_code_3_never_a_green(tmp_path, monkeypatch):
    """`_watchdog` ne lève jamais et rend `null` sur une base morte : sans ce
    contrôle, la panne sortirait en 0."""
    code, rows = _run_witness(
        _block(None, outcome=None), tmp_path, monkeypatch, up=False
    )
    assert code == 3
    assert [(r["outcome"], r["exit_code"]) for r in rows] == [("failed", 3)]


# ---------------------------------------------------------------------------
# Le retour : le surveillant du matin lit le témoin
# ---------------------------------------------------------------------------


def _run_watchdog(witness_block: dict[str, Any], monkeypatch) -> tuple[int, str]:
    import scripts.check_schedules as watchdog

    written: dict[str, Any] = {}

    async def fake_freshness() -> dict[str, Any]:
        return {
            "universe": {
                "age_days": 0,
                "max_age_days": 4,
                "stale": False,
                "unavailable_reason": None,
                "schedule": {"mode": "scheduled", "expected_run_observed": True},
            }
        }

    async def fake_block(**_: Any) -> dict[str, Any]:
        return witness_block

    async def fake_record(**kwargs: Any) -> None:
        written.update(kwargs)

    async def fake_yahoo_lines() -> dict[str, Any]:
        """Bouchonné pour la MÊME raison que les deux autres entrées.

        Sans ce bouchon, ces tests lisaient le vrai bloc `/health`, donc la
        base ambiante : sans moteur il sort tout à `null`, le surveillant le
        compte indécidable, et le décompte que ces tests épinglent dépendait
        d'un état que la machine de CI n'a pas. Un test du TÉMOIN ne doit pas
        changer de verdict selon qu'une table existe ailleurs.

        L'état rendu est le régime de croisière — un passage écrit, rien de
        neuf qui disparaît — pour que ces tests ne jugent QUE le témoin.
        """
        return {
            "checked_on": "2026-12-21",
            "disappeared": [],
            "absent_everywhere": [],
            "not_judged": [],
        }

    monkeypatch.setattr(watchdog, "_freshness", fake_freshness)
    monkeypatch.setattr(watchdog, "_watchdog", fake_block)
    monkeypatch.setattr(watchdog, "_record", fake_record)
    monkeypatch.setattr(watchdog, "_yahoo_lines", fake_yahoo_lines)
    return watchdog.main([]), written["reason"]


def test_a_SILENT_witness_is_an_alert_of_the_watchdog(monkeypatch):
    code, reason = _run_watchdog(_block(False), monkeypatch)
    assert code == 1
    assert reason.startswith("ALERTE | 1 à signaler")


def test_a_FAILED_witness_is_an_alert_too(monkeypatch):
    code, _ = _run_watchdog(_block(True, outcome="failed"), monkeypatch)
    assert code == 1


def test_a_witness_NEVER_seen_is_not_an_alert(monkeypatch):
    """Son service Railway se crée à la main : crier avant qu'il existe
    ajouterait chaque matin une alerte que seul ce geste éteint. Compté en
    indécidable, donc lisible."""
    code, reason = _run_watchdog(_block(False, outcome=None), monkeypatch)
    assert code == 0
    assert "1 indécidable(s)" in reason


def test_a_witness_that_ran_counts_as_healthy(monkeypatch):
    code, reason = _run_watchdog(_block(True), monkeypatch)
    assert code == 0
    # TROIS et non deux : le surveillant veille sur une chose de plus depuis
    # D236-5, les lignes que Yahoo ne sert plus. Le décompte bouge parce que
    # le périmètre a grandi, pas parce que le témoin a changé.
    assert "3 sain(s)" in reason


# ---------------------------------------------------------------------------
# La déclaration, et `/health`
# ---------------------------------------------------------------------------


def test_the_witness_runs_at_ANOTHER_hour_and_stays_out_of_the_grid():
    from app.services.scheduled_refresh import JOBS, WATCHDOG, WITNESS

    assert WITNESS.cron == "0 12 * * *" != WATCHDOG.cron
    assert WITNESS.name not in JOBS
    assert WITNESS.lock_key != WATCHDOG.lock_key
    assert WITNESS.lock_key not in {job.lock_key for job in JOBS.values()}
    assert WITNESS.steps == (("scripts.check_watchdog",),)
    assert WITNESS.declared_on == date(2026, 11, 30)


def test_health_reads_the_witness_line_with_its_own_expected_hour(
    tmp_path, monkeypatch
):
    from sqlalchemy import insert

    import app.routes.health as health_module
    from app.db.models import SchedulerRun
    from app.services.scheduled_refresh import WITNESS

    engine = asyncio.run(_engine_with_tables(str(tmp_path / "health.db")))
    noon = datetime(2026, 12, 2, 12, 1, tzinfo=UTC)

    async def fill() -> None:
        async with engine.begin() as conn:
            for job, started in (("watchdog_witness", noon), ("watchdog", noon + timedelta(hours=18))):
                await conn.execute(
                    insert(SchedulerRun).values(
                        job=job, dataset=job, started_at=started, outcome="ok"
                    )
                )

    asyncio.run(fill())
    monkeypatch.setattr(health_module, "engine", engine)
    block = asyncio.run(
        health_module._watchdog(job=WITNESS, now=datetime(2026, 12, 3, 9, 0, tzinfo=UTC))
    )
    assert block["job"] == "watchdog_witness"
    assert block["last_expected_run_at"] == "2026-12-02T12:00:00+00:00"
    assert block["expected_run_observed"] is True
    assert block["last_run"]["job"] == "watchdog_witness"


def test_health_serves_the_witness_block():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes.health import router

    app = FastAPI()
    app.include_router(router)
    body = TestClient(app).get("/api/v1/health").json()
    assert body["watchdog_witness"]["cron"] == "0 12 * * *"
    assert body["watchdog"]["cron"] == "0 6 * * *"

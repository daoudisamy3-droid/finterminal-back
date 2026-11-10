"""Lot 10a-2 — le jeu reconstruit de l'axe stress : écrire, réécrire, et ne rien inventer.

Hors réseau : la série est simulée avec une graine fixe (deux régimes de
variance connus, comme `tests/test_macro_regime.py`), la base est un vrai
moteur SQLite. La règle elle-même est testée par `test_macro_regime.py` ; ce qui
se teste ici, c'est ce que le JOB en fait — et surtout ce qu'il n'écrit pas.
"""

import asyncio
import json
from datetime import date, datetime, timedelta, timezone

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import config
from app.db.database import Base
from app.db.models import MacroRegimeStress
from app.exceptions import SourceUnavailableError
from app.services.macro_regime import REASON_INSUFFICIENT
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_macro_regime as job

SEED = 20261110
NOW = datetime(2026, 11, 12, 5, 0, tzinfo=timezone.utc)
TODAY = NOW.date()


def _history(n: int = 400) -> list[tuple[date, float]]:
    """Une série hebdomadaire à deux régimes, le second (récent) dix fois plus agité."""
    rng = np.random.default_rng(SEED)
    values = np.concatenate(
        [rng.normal(0.0, 0.2, size=n // 2), rng.normal(0.0, 2.0, size=n - n // 2)]
    )
    start = date(2018, 1, 5)
    return [(start + timedelta(weeks=i), float(v)) for i, v in enumerate(values)]


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _fetch(history):
    async def fetch(series_id: str):
        assert series_id == "NFCI"
        return history

    return fetch


def _rows(factory) -> list[MacroRegimeStress]:
    async def read():
        async with factory() as session:
            return list((await session.execute(select(MacroRegimeStress))).scalars())

    return asyncio.run(read())


def _run(factory, fetch, *, today=TODAY, dry_run=False) -> int:
    return asyncio.run(
        job.run(session_factory=factory, fetch=fetch, today=today, dry_run=dry_run, now=NOW)
    )


def test_a_converged_fit_is_written_with_its_basis_and_its_whole_series():
    factory = _factory()
    history = _history()
    assert _run(factory, _fetch(history)) == job.EXIT_OK

    [row] = _rows(factory)
    assert row.series_id == "NFCI"
    assert row.computed_on == TODAY
    assert row.probability_basis == "filtered"
    assert row.converged is True
    assert row.unavailable_reason is None
    assert row.regime == "stressed"
    assert 0.5 < row.stress_probability <= 1.0
    # Les deux bornes de la DONNÉE sont gardées à côté du jour du calcul : c'est
    # `last_observation` qui dira l'âge de la série, `computed_on` celui du job.
    assert row.first_observation == history[0][0]
    assert row.last_observation == history[-1][0]
    assert row.observations == len(history)
    series = json.loads(row.series)
    assert len(series) == len(history)
    assert series[-1] == {
        "date": history[-1][0].isoformat(),
        "stress_probability": row.stress_probability,
    }
    assert len(json.loads(row.variances)) == 2


def test_a_second_run_the_SAME_day_rewrites_in_place_and_does_not_stack():
    """Un `--force` relancé le même jour remplace le calcul : deux lignes du même
    jour seraient deux avis, et `/health` les compterait pareil."""
    factory = _factory()
    assert _run(factory, _fetch(_history())) == job.EXIT_OK
    assert _run(factory, _fetch(_history(300))) == job.EXIT_OK
    [row] = _rows(factory)
    assert row.observations == 300
    # Un autre jour, une autre ligne : l'historique des calculs se garde.
    assert _run(factory, _fetch(_history()), today=TODAY + timedelta(days=7)) == 0
    assert len(_rows(factory)) == 2


def test_a_SILENT_source_writes_NOTHING_so_the_age_keeps_rising():
    """Écrire une ligne vide rajeunirait le jeu sur une absence."""
    factory = _factory()

    async def down(series_id: str):
        raise SourceUnavailableError("fred", "HTTP 503")

    assert _run(factory, down) == job.EXIT_FAILED
    assert _run(factory, _fetch(None)) == job.EXIT_FAILED
    assert _run(factory, _fetch([])) == job.EXIT_FAILED
    assert _rows(factory) == []


def test_a_fit_without_probability_IS_written_with_its_reason_and_exits_1():
    """« On a regardé et l'estimateur a renoncé » n'est pas « on n'a pas regardé ».

    Rien n'est inventé : la probabilité et le régime restent `null`.
    """
    factory = _factory()
    assert _run(factory, _fetch(_history(50))) == job.EXIT_FAILED
    [row] = _rows(factory)
    assert row.unavailable_reason == REASON_INSUFFICIENT
    assert row.stress_probability is None
    assert row.regime is None
    assert row.variances is None
    assert json.loads(row.series) == []


def test_dry_run_computes_and_writes_nothing():
    factory = _factory()
    assert _run(factory, _fetch(_history()), dry_run=True) == job.EXIT_OK
    assert _rows(factory) == []


def test_no_database_is_exit_3_and_not_a_silent_success():
    assert _run(None, _fetch(_history())) == job.EXIT_NO_DATABASE


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    """La règle 3 du dépôt : planification, seuil d'âge dans `/health` ET le
    surveillant qui le lit — les trois, ou rien. Le surveillant n'a pas de
    registre propre : il lit `_freshness`, donc entrer dans `_FRESHNESS_SOURCES`
    suffit à être surveillé."""
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["macro_regime_stress"]
    assert j.scheduled
    assert j.steps == (("scripts.refresh_macro_regime",),)
    assert _FRESHNESS_SOURCES[j.dataset] is MacroRegimeStress.computed_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is MacroRegimeStress.computed_on
    # L'ordre `min_interval_days < cadence < max_age_days`, chiffré.
    cadence = max_interval_between_runs(j.cron)
    assert cadence == timedelta(days=7)
    assert j.min_interval_days < cadence.days < config.FRESHNESS_MAX_AGE_DAYS[j.dataset]


def test_the_row_count_of_a_real_series_stays_reasonable():
    """La série entière est stockée en texte : 2 913 points en Phase 0, un par
    semaine depuis 1971. Borné ici pour qu'un changement de forme qui la
    gonflerait se voie."""
    factory = _factory()
    assert _run(factory, _fetch(_history(2913))) == job.EXIT_OK
    [row] = _rows(factory)
    assert len(row.series) < 200_000


def test_the_table_is_born_by_create_all_and_needs_no_manual_DDL():
    """Pas d'Alembic : une TABLE neuve naît au `create_all` du démarrage, seule
    une colonne ajoutée à une table peuplée exigerait un `ALTER TABLE`."""
    assert "macro_regime_stress" in Base.metadata.tables
    factory = _factory()

    async def count():
        async with factory() as session:
            return (await session.execute(select(func.count()).select_from(MacroRegimeStress))).scalar()

    assert asyncio.run(count()) == 0

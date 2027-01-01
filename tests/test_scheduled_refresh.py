"""Chantier « refresh planifiés » — la grille, la décision, le verrou, la vue.

Tout est HORS RÉSEAU et HORS BASE RÉELLE : l'horloge est injectée (un
`date`/`datetime` passé en argument, jamais `now()` lu dans le code testé), la
base est doublée (les deux lectures d'âge sont remplacées par des fonctions qui
rendent ce que le scénario veut), et le lanceur d'étapes est une doublure qui
enregistre ce qu'on lui a demandé au lieu de lancer un sous-processus.

C'est la seule façon de tester un planificateur : sinon on teste l'heure qu'il
est, ce qui donne une suite qui passe le mardi et tombe le samedi.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from app import config
from app.services.scheduled_refresh import (
    JOBS,
    NOT_SCHEDULED,
    Job,
    cron_fields,
    decide,
    job_for_dataset,
    next_run_after,
    previous_run_at_or_before,
    schedule_view,
)


def run(coro):
    return asyncio.run(coro)


UTC = timezone.utc


# ---------------------------------------------------------------------------
# 1. Le cron : ce qu'il sait faire, et ce qu'il REFUSE de faire
# ---------------------------------------------------------------------------


def test_next_run_walks_the_calendar_and_not_the_clock():
    """`0 23 * * 1-5` : chaque soir de séance, jamais le week-end."""
    # Vendredi 2026-09-18, 23:30 UTC — la fenêtre du jour est passée.
    friday_late = datetime(2026, 9, 18, 23, 30, tzinfo=UTC)
    assert next_run_after("0 23 * * 1-5", friday_late) == datetime(
        2026, 9, 21, 23, 0, tzinfo=UTC
    )  # lundi, pas samedi

    # Vendredi 2026-09-18, 22:00 : la fenêtre du jour n'est pas encore passée.
    friday_early = datetime(2026, 9, 18, 22, 0, tzinfo=UTC)
    assert next_run_after("0 23 * * 1-5", friday_early) == datetime(
        2026, 9, 18, 23, 0, tzinfo=UTC
    )


def test_the_previous_run_is_what_makes_a_delay_READABLE():
    """Un jeu plus vieux que le dernier déclenchement prévu est un jeu dont une
    exécution a été MANQUÉE ; plus jeune, il attend simplement son tour. Sans
    cette date, les deux se ressemblent trait pour trait."""
    sunday = datetime(2026, 9, 20, 12, 0, tzinfo=UTC)
    assert previous_run_at_or_before("0 23 * * 1-5", sunday) == datetime(
        2026, 9, 18, 23, 0, tzinfo=UTC
    )


def test_a_run_AT_the_boundary_belongs_to_the_past_not_the_future():
    """`next` est strictement après, `previous` est à ou avant : les deux se
    complètent sans trou ni recouvrement sur la minute exacte."""
    exact = datetime(2026, 9, 18, 23, 0, tzinfo=UTC)
    assert previous_run_at_or_before("0 23 * * 1-5", exact) == exact
    assert next_run_after("0 23 * * 1-5", exact) > exact


def test_quarterly_expressions_land_on_the_months_they_name():
    got = []
    moment = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    for _ in range(4):
        moment = next_run_after("0 2 12 3,6,9,12 *", moment)
        got.append(moment)
    assert [m.month for m in got] == [3, 6, 9, 12]
    assert all(m.day == 12 and m.hour == 2 for m in got)


def test_the_parser_REFUSES_what_it_cannot_do_instead_of_guessing():
    """Un `next_run_at` faux serait pire que pas de `next_run_at` : il se lit
    comme une mesure."""
    with pytest.raises(ValueError):
        cron_fields("0 23 * *")  # 4 champs
    with pytest.raises(ValueError):
        cron_fields("0 23 * JAN *")  # nom de mois
    with pytest.raises(ValueError):
        cron_fields("0 23 * * 7")  # 7 n'est pas un jour cron (0 = dimanche)
    with pytest.raises(ValueError):
        cron_fields("0 99 * * *")  # heure hors bornes


def test_restricting_BOTH_day_of_month_and_day_of_week_is_refused():
    """Le cron standard les combine en OU, pas en ET : `0 3 1 * 1` tombe le 1er
    du mois ET tous les lundis. Personne n'écrit ça volontairement, donc on
    interdit d'y tomber plutôt que d'implémenter le piège."""
    with pytest.raises(ValueError, match="OU"):
        cron_fields("0 3 1 * 1")


# ---------------------------------------------------------------------------
# 2. La décision : un job frais ne travaille pas, un job périmé travaille
# ---------------------------------------------------------------------------


def _job(**overrides: Any) -> Job:
    base = dict(
        name="test",
        dataset="universe",
        steps=(("scripts.noop",),),
        min_interval_days=1,
        where="railway",
        cron="0 23 * * *",
        lock_key=1,
        purpose="test",
    )
    base.update(overrides)
    return Job(**base)  # type: ignore[arg-type]


def test_a_FRESH_dataset_does_not_work():
    today = date(2026, 9, 18)
    decision = decide(
        _job(min_interval_days=1), snapshot_date=today, today=today
    )
    assert decision.should_run is False
    assert decision.age_days == 0
    assert "frais" in decision.reason


def test_a_STALE_dataset_works():
    today = date(2026, 9, 18)
    decision = decide(
        _job(min_interval_days=60), snapshot_date=date(2026, 6, 1), today=today
    )
    assert decision.should_run is True
    assert decision.age_days == 109
    assert "périmé" in decision.reason


def test_the_age_guard_makes_a_MISSED_run_self_healing():
    """C'est la propriété qui remplace une file de rattrapage : un cron manqué
    ne se rattrape pas parce qu'on le relance, mais parce que le jeu est encore
    vieux au tour suivant."""
    job = _job(min_interval_days=1)
    # Trois soirs de suite ; les deux premiers échouent (rien n'est écrit).
    for offset in (1, 2, 3):
        decision = decide(
            job, snapshot_date=date(2026, 9, 15), today=date(2026, 9, 15 + offset)
        )
        assert decision.should_run is True, "un jeu resté vieux doit retravailler"


def test_a_DOUBLE_run_costs_one_query_and_says_why():
    job = _job(min_interval_days=1)
    today = date(2026, 9, 18)
    first = decide(job, snapshot_date=date(2026, 9, 17), today=today)
    assert first.should_run is True
    # Le job a travaillé : le jeu porte maintenant la date du jour.
    second = decide(job, snapshot_date=today, today=today)
    assert second.should_run is False
    assert second.reason == "frais : 0 j < 1 j"


def test_an_ABSENT_dataset_always_works_whatever_the_cadence_says():
    """Une table vide n'est pas un jeu frais. Refuser de la remplir sur un
    argument de cadence serait le pire comportement possible."""
    decision = decide(
        _job(min_interval_days=9999), snapshot_date=None, today=date(2026, 9, 18)
    )
    assert decision.should_run is True
    assert "absent" in decision.reason


def test_force_overrides_the_guard_because_a_HUMAN_decided():
    decision = decide(
        _job(min_interval_days=60),
        snapshot_date=date(2026, 9, 18),
        today=date(2026, 9, 18),
        force=True,
    )
    assert decision.should_run is True


# ---------------------------------------------------------------------------
# 3. La règle de publication 13F — ne pas planifier une date sans publication
# ---------------------------------------------------------------------------


def test_13F_does_not_work_when_the_SEC_has_published_NOTHING_new():
    """Le 13F n'est pas un jeu qu'on rafraîchit, c'est un jeu que la SEC publie,
    70 jours après la clôture. Déclenché entre deux publications, le job
    retéléchargerait 180 Mo pour réécrire les mêmes lignes."""
    job = JOBS["thirteenf"]
    decision = decide(
        job,
        snapshot_date=date(2026, 6, 20),  # ingéré il y a 90 jours
        today=date(2026, 9, 18),
        latest_published=date(2026, 6, 30),
        already_published_through=date(2026, 6, 30),  # déjà ingéré
    )
    assert decision.should_run is False
    assert "rien de neuf publié" in decision.reason


def test_13F_works_as_soon_as_a_NEW_quarter_is_published():
    job = JOBS["thirteenf"]
    decision = decide(
        job,
        snapshot_date=date(2026, 6, 20),
        today=date(2026, 9, 18),
        latest_published=date(2026, 6, 30),
        already_published_through=date(2026, 3, 31),  # un trimestre de retard
    )
    assert decision.should_run is True


def test_the_13F_cron_fires_only_AFTER_the_70_day_publication_lag():
    """La cadence est calée sur la règle déjà documentée dans
    `app/services/thirteenf.py`, pas devinée."""
    from app.services.thirteenf import (
        DATASET_PUBLICATION_LAG_DAYS,
        latest_available_quarter,
        quarter_end,
    )

    cron = JOBS["thirteenf"].cron
    assert cron is not None
    moment = datetime(2026, 1, 1, tzinfo=UTC)
    for _ in range(8):
        moment = next_run_after(cron, moment)
        year, quarter = latest_available_quarter(moment.date())
        published_at = quarter_end(year, quarter) + timedelta(
            days=DATASET_PUBLICATION_LAG_DAYS
        )
        assert published_at <= moment.date(), (
            f"le cron tombe le {moment.date()}, où le jeu {year}-Q{quarter} "
            f"n'est publié que le {published_at}"
        )


# ---------------------------------------------------------------------------
# 4. L'invariant des trois seuils — l'inversion ne casse rien de visible
# ---------------------------------------------------------------------------


def _cron_gaps(expression: str, start: datetime, count: int = 12) -> list[float]:
    moments = []
    moment = start
    for _ in range(count):
        moment = next_run_after(expression, moment)
        moments.append(moment)
    return [
        (b - a).total_seconds() / 86400 for a, b in zip(moments, moments[1:])
    ]


@pytest.mark.parametrize("name", [n for n, j in JOBS.items() if j.scheduled])
def test_min_interval_is_BELOW_the_cadence_and_the_alert_threshold_is_ABOVE(name):
    """L'ordre `min_interval_days < cadence < max_age_days` n'est visible nulle
    part à l'exécution : une inversion rend le job inerte (il refuse toujours de
    travailler) ou l'alerte bruyante (elle crie entre deux exécutions normales),
    et aucun des deux ne casse quoi que ce soit."""
    job = JOBS[name]
    assert job.cron is not None
    gaps = _cron_gaps(job.cron, datetime(2026, 1, 1, tzinfo=UTC))
    smallest, largest = min(gaps), max(gaps)

    assert job.min_interval_days <= smallest, (
        f"{name} : le job refuserait de travailler à sa propre cadence "
        f"({job.min_interval_days} j de garde pour un cron de {smallest} j)"
    )
    threshold = config.FRESHNESS_MAX_AGE_DAYS[job.dataset]
    assert largest < threshold, (
        f"{name} : l'alerte crierait entre deux exécutions normales "
        f"({largest} j d'écart pour un seuil de {threshold} j)"
    )


def test_every_scheduled_job_has_a_readable_age():
    """**La règle du chantier, appliquée à lui-même** : un job qui a une cadence
    et dont l'âge n'est lisible nulle part est un job dont personne ne saura
    qu'il est mort."""
    from app.routes.health import _FRESHNESS_SOURCES

    for job in JOBS.values():
        assert job.dataset in config.FRESHNESS_MAX_AGE_DAYS, job.name
        assert job.dataset in _FRESHNESS_SOURCES, job.name


def test_lock_keys_are_distinct_or_two_jobs_would_block_each_other():
    keys = [job.lock_key for job in JOBS.values()]
    assert len(keys) == len(set(keys))


def test_what_is_NOT_scheduled_is_NAMED_and_not_merely_absent():
    """Une absence non expliquée se lit comme un oubli, et quelqu'un finit par
    « réparer » ce qui était une décision."""
    assert set(NOT_SCHEDULED) == {"set_halal_status", "transactions_backup"}
    for name in NOT_SCHEDULED:
        assert job_for_dataset(name) is None
    assert "HUMAINE" in NOT_SCHEDULED["set_halal_status"]
    assert "non reconstructible" in NOT_SCHEDULED["transactions_backup"]


def test_the_quarterly_bulk_downloads_the_archive_ONCE_for_three_stages():
    """1,4 Go par étape feraient 4,2 Go pour le même résultat.

    D29-1 : les étapes de découverte passent dans UN process avec l'archive,
    pour ne retrouver qu'une fois l'entité qui dépose de XOM, DMRC et XPRO
    (un parse du périmètre et 946 appels à l'index SEC). D57 : `insiders` en
    est sorti, il a son job hebdomadaire sans archive — mesuré sur `2026q3`,
    0 acheteur des deux côtés pour les trois (`docs/phase0/inities-planifies.md`).
    """
    job = JOBS["quarterly_bulk"]
    assert job.steps[0] == ("scripts.refresh_bulk_facts", "--keep-zip")
    assert len(job.steps) == 2
    discovery = job.steps[1]
    assert discovery[0] == "scripts.refresh_discovery_metrics"
    assert [discovery[i + 1] for i, a in enumerate(discovery) if a == "--stage"] == [
        "bulk", "classification"]
    assert discovery[-2:] == ("--archive", "companyfacts.zip")
    assert job.where == "workstation"
    assert job.cron is None


def test_the_daily_market_stage_runs_WITHOUT_the_archive():
    """C'est ce qui le rend éligible à Railway : pas un octet sur le disque."""
    job = JOBS["discovery_market"]
    # R72-2a y ajoute une SECONDE étape, la part hors bourse vendue à
    # découvert du S&P 500, lue en mémoire elle aussi. Les cours d'abord :
    # `run_steps` s'arrête au premier échec, donc cet ordre est ce qui
    # garantit qu'une panne FINRA ou Wikipédia ne prive pas le soir de ses cours.
    assert job.steps == (
        ("scripts.refresh_discovery_metrics", "--stage", "market"),
        ("scripts.refresh_offexchange_short_share",),
    )
    assert all("--archive" not in step for step in job.steps)
    assert job.where == "railway"


# ---------------------------------------------------------------------------
# 5. Le point d'entrée : verrou, code de sortie, une ligne de journal
# ---------------------------------------------------------------------------


class _FakeLock:
    """Doublure du verrou consultatif. `granted` dit s'il se laisse prendre."""

    held: set[int] = set()

    def __init__(self, key: int) -> None:
        self.key = key

    async def __aenter__(self) -> bool:
        if self.key in _FakeLock.held:
            return False
        _FakeLock.held.add(self.key)
        return True

    async def __aexit__(self, *_exc: object) -> None:
        _FakeLock.held.discard(self.key)


class _Recorder:
    """Lanceur d'étapes doublé : enregistre, ne lance rien, rend le code voulu."""

    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, step: tuple[str, ...]) -> int:
        self.calls.append(step)
        return self.code


def _patched(monkeypatch, *, snapshot_date, lock=_FakeLock):
    import scripts.scheduled_refresh as sr

    async def fake_snapshot(dataset: str):
        return snapshot_date

    async def fake_published():
        return None

    async def fake_record(*_a: Any, **kw: Any) -> None:
        sr.RECORDED.append(kw)

    sr.RECORDED = []  # type: ignore[attr-defined]
    monkeypatch.setattr(sr, "read_snapshot_date", fake_snapshot)
    monkeypatch.setattr(sr, "read_thirteenf_published_through", fake_published)
    monkeypatch.setattr(sr, "record_run", fake_record)
    monkeypatch.setattr(sr, "AdvisoryLock", lock)
    return sr


def test_a_fresh_job_does_NOT_launch_a_single_step(monkeypatch):
    sr = _patched(monkeypatch, snapshot_date=date(2026, 9, 18))
    runner = _Recorder()
    code = run(
        sr.execute(
            JOBS["discovery_market"],
            today=date(2026, 9, 18),
            force=False,
            dry_run=False,
            runner=runner,
        )
    )
    assert code == 0
    assert runner.calls == []
    assert sr.RECORDED[-1]["outcome"] == "skipped"


def test_a_stale_job_launches_its_steps_and_exits_zero(monkeypatch):
    sr = _patched(monkeypatch, snapshot_date=date(2026, 9, 14))
    runner = _Recorder()
    code = run(
        sr.execute(
            JOBS["discovery_market"],
            today=date(2026, 9, 18),
            force=False,
            dry_run=False,
            runner=runner,
        )
    )
    assert code == 0
    assert runner.calls == list(JOBS["discovery_market"].steps)
    assert sr.RECORDED[-1]["outcome"] == "ok"


def test_a_FAILED_step_exits_NON_ZERO_and_is_recorded_as_such(monkeypatch):
    """Sans ça, un cron qui échoue tous les jours ressemble à un cron qui
    marche : le jeu vieillit, l'alerte s'allume des semaines plus tard, et rien
    ne dit que la cause est une exécution qui a essayé et raté."""
    sr = _patched(monkeypatch, snapshot_date=date(2026, 9, 14))
    runner = _Recorder(code=1)
    code = run(
        sr.execute(
            JOBS["discovery_market"],
            today=date(2026, 9, 18),
            force=False,
            dry_run=False,
            runner=runner,
        )
    )
    assert code == 1
    assert sr.RECORDED[-1]["outcome"] == "failed"
    assert sr.RECORDED[-1]["exit_code"] == 1


def test_the_exit_code_of_the_step_is_RELAYED_not_flattened_to_one(monkeypatch):
    """Les scripts d'ingestion distinguent 2 (refus de configuration) de 1 (le
    reste) ; aplatir effacerait la seule information utile au bout du cron."""
    sr = _patched(monkeypatch, snapshot_date=date(2026, 9, 14))
    code = run(
        sr.execute(
            JOBS["discovery_market"],
            today=date(2026, 9, 18),
            force=False,
            dry_run=False,
            runner=_Recorder(code=2),
        )
    )
    assert code == 2


def test_a_failing_step_STOPS_the_chain_instead_of_reading_a_truncated_archive(
    monkeypatch,
):
    sr = _patched(monkeypatch, snapshot_date=date(2026, 1, 1))
    runner = _Recorder(code=1)
    code = run(
        sr.execute(
            JOBS["quarterly_bulk"],
            today=date(2026, 9, 18),
            force=False,
            dry_run=False,
            runner=runner,
        )
    )
    assert code == 1
    assert len(runner.calls) == 1, "les 3 étapes suivantes lisent l'archive ratée"


def test_two_runs_do_NOT_step_on_each_other(monkeypatch):
    """La seconde exécution voit le verrou tenu, ne lance rien, et sort en 0 —
    ce n'est pas une panne, c'est du travail déjà en cours."""
    sr = _patched(monkeypatch, snapshot_date=date(2026, 9, 14))
    job = JOBS["discovery_market"]
    first = _Recorder()
    second = _Recorder()

    async def scenario() -> tuple[int, int]:
        outer = _FakeLock(job.lock_key)
        assert await outer.__aenter__() is True  # un premier run tient le verrou
        try:
            concurrent = await sr.execute(
                job,
                today=date(2026, 9, 18),
                force=False,
                dry_run=False,
                runner=second,
            )
        finally:
            await outer.__aexit__()
        alone = await sr.execute(
            job, today=date(2026, 9, 18), force=False, dry_run=False, runner=first
        )
        return concurrent, alone

    concurrent, alone = run(scenario())
    assert concurrent == 0
    assert second.calls == [], "une exécution concurrente ne doit rien lancer"
    assert sr.RECORDED[0]["outcome"] == "locked"
    assert alone == 0
    assert first.calls == list(job.steps), "le verrou relâché, le travail se fait"


def test_dry_run_decides_and_says_so_without_launching_anything(monkeypatch):
    sr = _patched(monkeypatch, snapshot_date=date(2026, 9, 14))
    runner = _Recorder()
    code = run(
        sr.execute(
            JOBS["discovery_market"],
            today=date(2026, 9, 18),
            force=False,
            dry_run=True,
            runner=runner,
        )
    )
    assert code == 0
    assert runner.calls == []


def test_an_unknown_job_exits_two_and_names_the_ones_that_exist():
    import scripts.scheduled_refresh as sr

    assert sr.main(["--job", "refresh_everything"]) == 2


def test_list_prints_the_grid_without_touching_anything():
    import scripts.scheduled_refresh as sr

    assert sr.main(["--list"]) == 0
    rendered = sr.render_list()
    for name in JOBS:
        assert name in rendered
    for name in NOT_SCHEDULED:
        assert name in rendered


# ---------------------------------------------------------------------------
# 6. Ce que `/api/v1/health` montre de l'automatisation
# ---------------------------------------------------------------------------


def test_health_serves_the_NEXT_run_next_to_the_age(monkeypatch):
    """Un seuil sans planification visible ne dit pas si le retard est normal."""
    now = datetime(2026, 9, 18, 12, 0, tzinfo=UTC)
    view = schedule_view("discovery_metrics_market", now)
    assert view["mode"] == "scheduled"
    assert view["cron"] == "0 23 * * 1-5"
    assert view["timezone"] == "UTC"
    assert view["next_run_at"] == "2026-09-18T23:00:00+00:00"
    assert view["last_expected_run_at"] == "2026-09-17T23:00:00+00:00"


def test_health_says_MANUAL_rather_than_inventing_a_schedule():
    """`financial_metrics` est alimenté par un job qui télécharge 1,4 Go : le
    dire est plus honnête qu'annoncer une planification qui n'existe pas."""
    view = schedule_view("financial_metrics", datetime(2026, 9, 18, tzinfo=UTC))
    assert view["mode"] == "manual"
    assert view["cron"] is None
    assert view["next_run_at"] is None
    assert view["manual_interval_days"] == JOBS["quarterly_bulk"].min_interval_days


def test_a_dataset_no_job_covers_is_UNMANAGED_and_not_silently_scheduled():
    view = schedule_view("transactions", datetime(2026, 9, 18, tzinfo=UTC))
    assert view["mode"] == "unmanaged"
    assert view["job"] is None


def test_the_schedule_block_rides_on_every_freshness_line():
    import app.routes.health as health_module

    original = health_module.engine
    health_module.engine = None
    try:
        payload = run(health_module._freshness())
    finally:
        health_module.engine = original

    for name, entry in payload.items():
        assert "schedule" in entry, name
        assert entry["schedule"]["timezone"] == "UTC"
        # Base injoignable : on ne sait rien de la dernière exécution, et on ne
        # l'invente pas.
        assert entry["schedule"]["last_run"] is None


def test_health_reads_the_LAST_scheduler_run_from_a_REAL_engine():
    """Sur un moteur réel (SQLite en mémoire) : c'est la requête elle-même qui
    est testée, pas seulement la mise en forme. Elle vit sur l'endpoint qui doit
    répondre quand tout le reste est cassé."""
    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base, SchedulerRun

    async def scenario() -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for offset, outcome in ((3, "ok"), (1, "failed")):
                await conn.execute(
                    insert(SchedulerRun).values(
                        job="discovery_market",
                        dataset="discovery_metrics_market",
                        started_at=datetime(2026, 9, 18, tzinfo=UTC)
                        - timedelta(days=offset),
                        finished_at=datetime(2026, 9, 18, tzinfo=UTC)
                        - timedelta(days=offset),
                        outcome=outcome,
                        reason="test",
                        exit_code=0 if outcome == "ok" else 1,
                        age_days_before=1,
                    )
                )
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness()
        finally:
            health_module.engine = original
            await engine.dispose()

    payload = run(scenario())
    last = payload["discovery_metrics_market"]["schedule"]["last_run"]
    # La PLUS RÉCENTE, et c'est un échec : un jeu qui vieillit pendant qu'une
    # exécution échoue tous les soirs est le cas que ce bloc existe pour dire.
    assert last["outcome"] == "failed"
    assert last["exit_code"] == 1
    assert last["job"] == "discovery_market"
    # Les autres jeux n'ont aucune exécution enregistrée : `null`, pas un faux.
    assert payload["universe"]["schedule"]["last_run"] is None


def test_a_MISSING_scheduler_runs_table_does_not_take_the_block_down():
    """C'est l'état normal tant que ce chantier n'est pas déployé : une
    observabilité qui fait tomber `/health` le jour de sa mise en service serait
    une contribution négative."""
    from sqlalchemy import Table
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base

    async def scenario() -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        tables = [
            t
            for name, t in Base.metadata.tables.items()
            if name != "scheduler_runs"
        ]
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=tables)
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness()
        finally:
            health_module.engine = original
            await engine.dispose()

    payload = run(scenario())
    assert set(payload) == set(config.FRESHNESS_MAX_AGE_DAYS)
    for entry in payload.values():
        assert entry["schedule"]["last_run"] is None
        # L'âge, lui, reste lisible : les deux lectures sont indépendantes.
        assert entry["unavailable_reason"] == "no_rows"


def _freshness_with_runs(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """`/health` sur un moteur reel, peuple des lignes de `scheduler_runs`."""
    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base, SchedulerRun

    async def scenario() -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for row in rows:
                await conn.execute(insert(SchedulerRun).values(**row))
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness()
        finally:
            health_module.engine = original
            await engine.dispose()

    return run(scenario())


def _run_row(started: datetime, outcome: str = "ok") -> dict[str, Any]:
    return {
        "job": "discovery_market",
        "dataset": "discovery_metrics_market",
        "started_at": started,
        "finished_at": started,
        "outcome": outcome,
        "reason": "test",
        "exit_code": 0 if outcome == "ok" else 1,
        "age_days_before": 1,
    }


def test_a_run_AFTER_the_expected_hour_is_observed():
    """Le cas normal, et il doit valoir `true` meme quand l'issue est un echec :
    la question posee est « quelque chose a-t-il tourne », pas « ca s'est bien
    passe ». Les deux sont servies separement, et les confondre rendrait un cron
    qui tourne et echoue indiscernable d'un cron mort."""
    now = datetime.now(UTC)
    payload = _freshness_with_runs(
        [
            _run_row(now - timedelta(days=40)),
            # `now` et PAS `now - 5 min`, et c'est une correction mesurée, pas un
            # détail de style : `discovery_market` porte le cron `0 23 * * 1-5`,
            # donc entre 23:00 et 23:05 UTC un jour ouvré, une ligne datée de
            # cinq minutes plus tôt tombe AVANT l'heure attendue et le verdict
            # juste devient `false`. La suite était alors rouge **cinq minutes
            # par soir**, sans qu'aucune ligne de code ait bougé — constaté sur
            # la CI du 2026-11-09 à 23:08 UTC, verte vingt minutes plus tôt sur
            # le même commit. Une ligne datée de `now` est postérieure à l'heure
            # attendue **par construction**, puisque celle-ci est la dernière
            # occurrence passée : le test dit la même chose et ne dépend plus de
            # la minute à laquelle il tourne.
            _run_row(now, outcome="failed"),
        ]
    )
    schedule = payload["discovery_metrics_market"]["schedule"]
    assert schedule["expected_run_observed"] is True
    assert schedule["last_run"]["outcome"] == "failed"


def test_a_MISSED_run_is_named_false_when_the_log_covered_that_hour():
    """L'incident du 2026-09-18 : le service Railway echouait avant meme que
    Python demarre, donc AUCUNE ligne n'etait ecrite — l'age seul disait « pas
    encore perime » et le cron etait mort. La journalisation couvre l'heure
    attendue (une ligne vieille de 40 jours le prouve), donc l'absence est une
    mesure et non une ignorance."""
    now = datetime.now(UTC)
    payload = _freshness_with_runs([_run_row(now - timedelta(days=40))])
    schedule = payload["discovery_metrics_market"]["schedule"]
    assert schedule["expected_run_observed"] is False
    # Le dernier passage connu est bien servi : `false` n'efface pas l'historique.
    assert schedule["last_run"] is not None


def test_a_RARE_job_keeps_its_last_run_behind_hundreds_of_lines_of_others():
    """Dette D11 (`docs/phase0/watchdog-temoin.md` §10). La lecture repliait les
    200 dernières lignes de la table, tous jeux confondus : un cron trimestriel
    dont la ligne en était sortie était servi `last_run: null`, lu comme « aucune
    exécution », donc `false` et `PASSAGE MANQUÉ` sur un cron qui avait tourné.
    À ~23 lignes par semaine, la ligne d'`universe` du 2026-10-11 en sortait vers
    la mi-décembre 2026. Ici, 250 lignes d'un jeu quotidien la recouvrent."""
    now = datetime.now(UTC)
    universe_run = now - timedelta(days=60)
    rows = [
        {
            **_run_row(universe_run),
            "job": "universe",
            "dataset": "universe",
            "reason": "trimestriel",
        }
    ]
    rows += [_run_row(now - timedelta(hours=h)) for h in range(250)]
    payload = _freshness_with_runs(rows)
    last = payload["universe"]["schedule"]["last_run"]
    assert last is not None
    assert last["job"] == "universe"
    assert last["reason"] == "trimestriel"
    assert last["started_at"].startswith(universe_run.isoformat()[:19])
    # Le jeu bavard garde sa plus récente, pas une des 250.
    recent = payload["discovery_metrics_market"]["schedule"]["last_run"]
    assert recent["started_at"].startswith(now.isoformat()[:19])


def test_two_runs_at_the_SAME_instant_serve_ONE_last_run_the_latest_written():
    """La lecture par jeu joint sur `max(started_at)` : deux lignes du même jeu
    au même instant (un passage forcé collé au cron) rendraient deux candidats.
    On en sert un, le dernier écrit (l'`id` le plus haut), et pas au hasard de
    l'ordre que la base rend pour deux clés de tri égales."""
    now = datetime.now(UTC)
    payload = _freshness_with_runs(
        [_run_row(now, outcome="ok"), _run_row(now, outcome="failed")]
    )
    last = payload["discovery_metrics_market"]["schedule"]["last_run"]
    assert last["outcome"] == "failed"


# --- D4-a : la date de déclaration, troisième entrée de la règle -----------
# Mesures : `docs/phase0/watchdog-temoin.md`. Le 2026-11-11, `/health` servait
# `macro_regime_stress` en `false` pour un passage attendu le 2026-11-06,
# QUATRE jours avant que le job existe (déclaré le 2026-11-10) : le témoin
# global (2026-09-19) couvrait l'heure, la règle n'avait aucun moyen de savoir
# que le cron n'existait pas encore.

# La date du commit qui ajoute chaque `Job` à `main`, lue dans l'historique git
# (`git log --reverse -S '"<nom>": Job(' -- app/services/scheduled_refresh.py`).
# Épinglée ici pour qu'une date déplacée à la main se voie.
_DECLARED_ON_MEASURED = {
    "estimates": date(2026, 9, 18),
    "discovery_market": date(2026, 9, 18),
    "universe": date(2026, 9, 18),
    "thirteenf": date(2026, 9, 18),
    "cvm_bresil": date(2026, 9, 19),
    "b3_market_cap": date(2026, 9, 23),
    "b3_universe": date(2026, 10, 3),
    "fund_valuation": date(2026, 10, 31),
    "exclusions": date(2026, 11, 1),
    "macro_regime_stress": date(2026, 11, 10),
    # Le jour du commit qui ajoute le `Job` (R34-1a). Son premier passage
    # attendu est le dimanche 2026-11-29, après toute fusion de la semaine.
    "presented_statements": date(2026, 11, 23),
    # Le jour du commit qui ajoute le `Job` (R40-1a). Premier passage attendu
    # le mercredi 2026-11-25 à 05:00 UTC.
    "fails_to_deliver": date(2026, 11, 23),
    # Le jour du commit qui ajoute le `Job` (R42-1b). Premier passage attendu
    # le jeudi 2026-11-26 à 05:00 UTC.
    "proxy_contests": date(2026, 11, 24),
    # Le jour du commit qui ajoute le `Job` (R45-1a). Premier passage attendu
    # le mardi 2026-12-01 à 05:00 UTC.
    "foreign_reports": date(2026, 11, 24),
    # Le jour du commit qui ajoute le `Job` (R35-1a). Premier passage attendu
    # le lundi 2026-11-30 à 05:00 UTC.
    "revenue_segments": date(2026, 11, 24),
    # Le jour du commit qui ajoute le `Job` (R47-1a). Premier passage attendu
    # le samedi 2026-11-28 à 05:00 UTC.
    "tenk_sections": date(2026, 11, 24),
    # Le jour UTC du commit qui ajoute le `Job` (D57, 2026-11-27 vers 23:15
    # UTC ; le 28 en heure de Paris, refusé par la CI comme une date future).
    # Premier passage attendu le dimanche 2026-11-29 à 05:00 UTC.
    "discovery_insiders": date(2026, 11, 27),
    # Le jour du commit qui ajoute le `Job` (P26, R132). Premier passage
    # attendu le lundi 2026-12-28 a 22:40 UTC si le service existe.
    "valuation_multiples": date(2026, 12, 28),
    # Le jour du commit qui ajoute le `Job` (P24 / R130). Premier passage
    # attendu le 2026-12-29 à 10:30 UTC.
    "eurostat": date(2026, 12, 28),
    # Le jour du commit qui ajoute le `Job` (P25/R127). Premier passage
    # attendu le lendemain de sa fusion, à 10:30 UTC.
    "treasury_fiscal": date(2026, 12, 28),
    # R129, la BRI : le jour du commit qui ajoute le `Job`.
    "bis": date(2026, 12, 28),
    # Le jour UTC du commit qui ajoute le `Job` (R131, lot P24). Premier
    # passage attendu le mercredi 2026-12-30 à 04:30 UTC.
    "worldbank_wdi": date(2026, 12, 28),
    # Le jour UTC du commit qui ajoute le `Job` (R149-1, lot P25). Premier
    # passage attendu le mardi qui suit sa fusion, à 04:30 UTC.
    "imf_fiscal": date(2027, 1, 1),
    # Le jour du commit qui ajoute le `Job` (R128, noyau OFR). Premier passage
    # attendu le lundi 2026-12-28 à 16:00 UTC, jugé à partir du lendemain.
    "ofr": date(2026, 12, 28),
    # Le jour du commit qui ajoute le `Job` (P30 étape 2, secteurs France).
    # Premier passage attendu le lendemain de sa fusion, à 18:15 UTC.
    "sector_markets": date(2026, 12, 28),
    # Le jour du commit qui ajoute le `Job` (D299-2a). Premier passage attendu
    # le dimanche 2027-01-03 à 05:30 UTC si le service existe.
    "insider_lines": date(2026, 12, 29),
}


@pytest.mark.parametrize("name", [n for n, j in JOBS.items() if j.scheduled])
def test_every_scheduled_job_DECLARES_the_day_its_cron_was_declared(name):
    """Une déclaration humaine peut être oubliée : c'est le prix nommé en Phase
    0, et ce test en est la parade, comme celui qui exige
    `min_interval_days < cadence < max_age_days`. Un cron ajouté sans sa date
    fait rougir la suite, pas la production — où il crierait `PASSAGE MANQUÉ`
    le jour de sa mise en service."""
    job = JOBS[name]
    assert job.declared_on is not None, (
        f"{name} : un job planifié doit porter `declared_on` (le jour où son "
        f"`Job` arrive sur `main`), sinon le surveillant juge des passages "
        f"antérieurs à son existence"
    )
    assert job.declared_on <= date.today(), name


def test_the_declared_dates_are_the_ones_MEASURED_in_git():
    declared = {n: j.declared_on for n, j in JOBS.items() if j.scheduled}
    assert declared == _DECLARED_ON_MEASURED


def test_health_SERVES_the_declared_date_next_to_the_cron():
    """Le §2 de la Phase 0 : sans la date de déclaration, un lecteur humain
    tire la même conclusion fausse qu'une machine (« un cron muet depuis cinq
    mois »). Elle est donc servie, pas seulement lue."""
    view = schedule_view("macro_regime_stress", datetime(2026, 11, 11, 3, tzinfo=UTC))
    assert view["declared_on"] == "2026-11-10"
    assert schedule_view("financial_metrics", datetime(2026, 11, 11, tzinfo=UTC)).get(
        "declared_on"
    ) is None


def _observed(expected: str, declared_on: str | None, started: str | None):
    from app.routes.health import _expected_run_observed

    return _expected_run_observed(
        {"last_expected_run_at": expected, "declared_on": declared_on},
        {"started_at": started} if started else None,
        datetime(2026, 9, 19, 0, 27, 10, tzinfo=UTC),  # le témoin servi
    )


def test_a_run_expected_BEFORE_the_declaration_is_NULL_not_false():
    """Le symptôme du 2026-11-11, rejoué avec les valeurs servies : vendredi
    2026-11-06 05:00, job déclaré le 2026-11-10, aucune exécution, témoin du
    2026-09-19. Servi `false` avant ce correctif."""
    assert _observed("2026-11-06T05:00:00+00:00", "2026-11-10", None) is None


def test_a_run_expected_ON_the_declaration_day_is_NULL():
    """La date n'a pas d'heure : le jour même, rien ne dit si le passage
    précède ou suit l'arrivée du `Job` sur `main`. Indécidable, donc `null` —
    et le lendemain la règle redevient tranchante."""
    assert _observed("2026-11-10T05:00:00+00:00", "2026-11-10", None) is None
    assert _observed("2026-11-11T05:00:00+00:00", "2026-11-10", None) is False


def test_a_run_expected_AFTER_the_declaration_and_missing_is_still_FALSE():
    """Le cas qu'il ne faut pas éteindre : vendredi 2026-11-13, `cron-regime`
    n'existe toujours pas dans Railway, et le surveillant doit le dire."""
    assert _observed("2026-11-13T05:00:00+00:00", "2026-11-10", None) is False


def test_the_declaration_does_not_hide_an_OBSERVED_run():
    assert (
        _observed("2026-11-13T05:00:00+00:00", "2026-11-10", "2026-11-13T05:00:02+00:00")
        is True
    )


def test_without_a_declared_date_the_rule_is_unchanged():
    """Un appelant qui ne sert pas encore la date (un instantané figé dans
    `docs/phase0/`) garde l'ancienne règle, témoin seul."""
    assert _observed("2026-11-06T05:00:00+00:00", None, None) is False


def test_a_LOG_started_after_the_expected_hour_says_NULL_and_not_false():
    """Le faux positif a ne pas livrer. Le premier jour, la table ne contient
    que des lignes posterieures a l'heure attendue : `false` accuserait un cron
    qui allait parfaitement bien la veille, et une alerte qui crie le jour de son
    installation est une alerte qu'on apprend a ignorer."""
    now = datetime.now(UTC)
    payload = _freshness_with_runs([_run_row(now - timedelta(seconds=30))])
    universe = payload["universe"]["schedule"]
    # `universe` n'a aucune ligne, et la journalisation commence il y a 30 s :
    # son dernier passage attendu (un 1er de trimestre) precede la table.
    assert universe["last_run"] is None
    assert universe["expected_run_observed"] is None


def test_an_EMPTY_scheduler_runs_table_says_NULL_on_every_line():
    """Table presente et vide : elle n'est temoin de rien. C'est `null` partout,
    pas `false` partout."""
    payload = _freshness_with_runs([])
    for name, entry in payload.items():
        assert entry["schedule"]["expected_run_observed"] is None, name


def test_a_dataset_without_a_cron_cannot_have_a_missed_run():
    """`financial_metrics` est en mode manuel : il n'a aucune heure attendue,
    donc la question ne se pose pas. `false` y serait un reproche adresse a une
    planification qui n'existe pas et que la doc assume."""
    now = datetime.now(UTC)
    payload = _freshness_with_runs([_run_row(now - timedelta(days=40))])
    manual = payload["financial_metrics"]["schedule"]
    assert manual["mode"] == "manual"
    assert manual["last_expected_run_at"] is None
    assert manual["expected_run_observed"] is None


def test_a_table_added_to_the_grid_must_declare_a_snapshot_column():
    """Le point d'entrée et `/health` lisent la même chose dans deux tables de
    correspondance distinctes (l'un connaît SQLAlchemy, l'autre doit rester
    testable sans base) : rien ne garantit qu'elles restent en phase, sauf ce
    test."""
    import scripts.scheduled_refresh as sr
    from app.routes.health import _FRESHNESS_SOURCES

    # `transactions_entry` (lot 26-1) est saisi à la main : aucun job ne le
    # reconstruit, donc le point d'entrée n'a pas à savoir le dater — et ne
    # doit rien connaître de `transactions`. `source_call_hours` (D310-2a)
    # non plus : le service API l'écrit lui-même, aucun job ne le date.
    assert set(sr._SNAPSHOT_COLUMNS) == set(_FRESHNESS_SOURCES) - {
        "transactions_entry",
        "source_call_hours",
    }
# ---------------------------------------------------------------------------
# Le surveillant : `python -m scripts.check_schedules`
# ---------------------------------------------------------------------------


def _watchdog_payload(**entries: Any) -> dict[str, Any]:
    """Un bloc `freshness` minimal, une entrée par jeu nommé."""
    return dict(entries)


def _entry(
    *,
    observed: bool | None = True,
    stale: bool = False,
    age: int = 1,
    cap: int = 4,
    mode: str = "scheduled",
    started: str | None = "2026-09-19T00:00:00+00:00",
    reason: str | None = None,
    cron: str | None = None,
    declared_on: str | None = None,
    expected: str = "2026-09-18T23:00:00+00:00",
) -> dict[str, Any]:
    """`started=None` est l'état « aucune ligne dans `scheduler_runs` ».

    `cron` et `declared_on` sont servis par `/health` pour tout job planifié
    (un test l'exige côté `scheduled_refresh`) ; ils restent à `None` par
    défaut ici pour que les payloads des tests antérieurs ne changent pas d'un
    mot.
    """
    return {
        "age_days": age,
        "max_age_days": cap,
        "stale": stale,
        "unavailable_reason": reason,
        "schedule": {
            "mode": mode,
            "expected_run_observed": observed,
            "last_expected_run_at": expected,
            "declared_on": declared_on,
            "cron": cron,
            "last_run": {"started_at": started} if started else None,
        },
    }


def _run_watchdog(payload: dict[str, Any], argv: list[str] | None = None) -> int:
    """Lance le surveillant sur un bloc `freshness` fourni."""
    import scripts.check_schedules as watchdog

    async def fake_freshness() -> dict[str, Any]:
        return payload

    original = watchdog._freshness
    watchdog._freshness = fake_freshness
    try:
        return watchdog.main(argv or [])
    finally:
        watchdog._freshness = original


def test_a_MISSED_run_wakes_the_watchdog_even_when_the_data_is_still_FRESH():
    """L'incident du 2026-09-18, exactement. Le cron échouait, `stale` valait
    `false` et l'âge disait 1 jour sous un seuil de 4 : la donnée n'était pas
    encore vieille, et c'est PRÉCISÉMENT pourquoi personne n'a rien vu. Un
    surveillant qui n'écouterait que la péremption arriverait trois jours trop
    tard."""
    code = _run_watchdog(
        _watchdog_payload(
            discovery_metrics_market=_entry(observed=False, stale=False, age=1, started=None)
        )
    )
    assert code == 1


def test_a_STALE_dataset_wakes_it_too_even_when_the_cron_did_run():
    """L'autre moitié des pannes : le cron s'exécute et la donnée vieillit quand
    même (source muette, job manuel oublié). Ne garder que le passage manqué
    laisserait celle-là passer."""
    code = _run_watchdog(
        _watchdog_payload(
            financial_metrics=_entry(observed=True, stale=True, age=130, cap=120)
        )
    )
    assert code == 1


def test_an_UNDECIDABLE_state_does_NOT_wake_it():
    """`null` veut dire « la journalisation a commencé après l'heure attendue » :
    l'état normal du premier jour de service. Sortir en non nul là-dessus
    apprendrait à ignorer ce script, ce qui coûterait la panne suivante — la
    même raison qui fait sortir « rien à faire » en 0 côté planificateur."""
    code = _run_watchdog(
        _watchdog_payload(
            analyst_estimates_capture=_entry(observed=None, started=None)
        )
    )
    assert code == 0


def test_a_manual_dataset_is_never_reproached_for_having_no_cron():
    """`financial_metrics` est en mode manuel et l'assume (1,4 Go téléchargés).
    Lui reprocher un passage manqué serait accuser une planification qui
    n'existe pas et que la doctrine nomme."""
    code = _run_watchdog(
        _watchdog_payload(
            financial_metrics=_entry(observed=None, mode="manual", age=1, cap=120)
        )
    )
    assert code == 0


def test_an_unreachable_database_is_NOT_reported_as_a_missed_run():
    """Deux pannes différentes, deux codes différents : 3 pour l'infrastructure,
    1 pour un cron. Les confondre enverrait chercher la panne au mauvais
    endroit — et `_freshness` ne lève jamais, donc rien d'autre ne distingue les
    deux."""
    dead = {
        name: {
            "age_days": None,
            "max_age_days": None,
            "stale": None,
            "unavailable_reason": "database_unreachable",
            "schedule": {"mode": "scheduled", "expected_run_observed": None},
        }
        for name in ("universe", "thirteenf_breadth")
    }
    assert _run_watchdog(dead) == 3


def test_the_watchdog_reads_the_SAME_function_that_health_serves():
    """Le lien qui garantit qu'il n'y aura jamais deux avis sur le même état.
    Si quelqu'un réimplémente la lecture dans le script, ce test tombe."""
    import app.routes.health as health_module
    import scripts.check_schedules as watchdog

    assert watchdog._freshness is health_module._freshness


# ---------------------------------------------------------------------------
# Dette D2-b : « jamais écrit » n'est pas « sain »
#
# Mesuré le 2026-11-08 (`docs/phase0/fund-valuation-no-rows.md`) : un jeu
# `no_rows` dont le passage attendu est constaté sortait SAIN sur 10 jeux sur
# 10, avec la ligne `âge None j < seuil`. `stale` reste `null` indéfiniment sur
# un jeu jamais écrit : il n'y a aucune date à vieillir, donc aucune alerte de
# péremption ne pouvait jamais venir prendre le relais.
# ---------------------------------------------------------------------------


def _never_written(*, observed: bool | None = True, expected: dict | None = None) -> dict:
    entry = _entry(observed=observed, stale=False, reason="no_rows")
    entry.update({"age_days": None, "stale": None})
    if expected is not None:
        entry["rows_expected"] = expected
    return entry


def test_a_dataset_NEVER_written_after_its_run_was_observed_wakes_the_watchdog():
    """Les neuf jeux sans attendu servi : en production, une table vide après
    un passage constaté n'est jamais légitime."""
    code = _run_watchdog(_watchdog_payload(exclusions=_never_written()))
    assert code == 1


def test_an_EMPTY_fund_book_is_a_legitimate_no_rows_and_says_so():
    """L'état de production du 2026-11-08 : 0 proposition, 0 ligne entrée.
    Crier là-dessus apprendrait à ignorer le script — c'est déjà la dette D4."""
    import scripts.check_schedules as watchdog

    payload = {
        "fund_valuation": _never_written(expected={"count": 0, "criterion": "c"})
    }
    assert _run_watchdog(payload) == 0
    alerts, undecided, healthy, _ = watchdog._verdict(payload)
    assert (alerts, undecided) == ([], [])
    # La phrase fausse du 2026-11-08 ne doit plus sortir.
    assert "None" not in healthy[0]
    assert "aucune ligne" in healthy[0]


def test_an_ENTERED_line_never_valued_wakes_the_watchdog():
    """Le trou que la Phase 0 nomme : une proposition enregistrée, le job tourne,
    rien n'est écrit. Une séance non valorisée est un trou DÉFINITIF dans la
    série qui porte l'alpha."""
    payload = {
        "fund_valuation": _never_written(expected={"count": 2, "criterion": "c"})
    }
    assert _run_watchdog(payload) == 1


def test_an_UNREADABLE_expectation_is_undecided_never_healthy_nor_alarming():
    """Compte illisible ⇒ on ne sait pas. Ni un `0` fabriqué, ni une alerte."""
    import scripts.check_schedules as watchdog

    payload = {
        "fund_valuation": _never_written(expected={"count": None, "criterion": "c"})
    }
    assert _run_watchdog(payload) == 0
    alerts, undecided, healthy, _ = watchdog._verdict(payload)
    assert (alerts, healthy) == ([], [])
    assert len(undecided) == 1


def test_a_never_written_dataset_whose_run_is_NOT_yet_observable_stays_undecided():
    """Le premier jour de service : le job n'a peut-être pas encore tourné."""
    import scripts.check_schedules as watchdog

    payload = {"exclusions": _never_written(observed=None)}
    assert _run_watchdog(payload) == 0
    alerts, undecided, healthy, _ = watchdog._verdict(payload)
    assert (alerts, healthy) == ([], [])


def test_an_unreadable_table_is_never_printed_healthy():
    """`table_unreadable` sortait lui aussi dans la branche « sain », avec
    `âge None j`. Ce n'est pas une alerte de cron, mais ce n'est pas sain."""
    import scripts.check_schedules as watchdog

    entry = _entry(reason="table_unreadable")
    entry.update({"age_days": None, "stale": None})
    alerts, undecided, healthy, _ = watchdog._verdict({"universe": entry})
    assert healthy == []
    assert len(undecided) == 1


# ---------------------------------------------------------------------------
# Dette D1 : un `min` que AUCUN rafraîchissement ne peut rajeunir
#
# Mesuré le 2026-11-09 en production (`docs/phase0/universe-min-tranche-retiree.md`) :
# `universe` sert `age_days: 99` sur un seuil de 100, donc `stale` passe à `true`
# le 2026-11-10. Les 2 785 lignes qui portent ce `min` sont dans 46 places et
# **TOUTES** portent `upstream_confirmed_at IS NULL` : l'amont ne les publie
# plus. Sur les seules lignes confirmées, le `min` serait au 2026-10-06, soit
# 34 jours. Crier « JEU PÉRIMÉ » chaque jour sur un retard qu'aucun refresh ne
# répare est l'alerte que la doctrine de `health.py` nomme elle-même comme
# destructrice : « une alerte qu'on apprend à ignorer détruit celle qui marche ».
# ---------------------------------------------------------------------------


def _universe_stale(*, over: int, withdrawn_over: int) -> dict[str, Any]:
    """`universe` périmé, avec le poids des lignes au-delà du seuil et la part
    de ces lignes que l'amont ne publie plus."""
    entry = _entry(stale=True, age=100, cap=100)
    entry["slices"] = {
        "provenance": "financedatabase",
        "rows_total": 128297,
        "oldest": {"snapshot_date": "2026-08-02", "age_days": 100, "rows": 2785},
        "newest": {"snapshot_date": "2026-11-08", "age_days": 1, "rows": 86081},
        "rows_over_threshold": over,
    }
    entry["withdrawn_slices"] = {
        "subset_of": "slices",
        "rows": 6697,
        "rows_over_threshold": withdrawn_over,
        "rows_never_confirmed": 5596,
        "oldest_confirmed_snapshot_date": "2026-10-06",
        "oldest_confirmed_lag_days": 33,
        "reference_age_days": 1,
        "max_age_days": 100,
        "unavailable_reason": None,
    }
    return entry


def test_a_min_held_by_WITHDRAWN_rows_is_not_a_late_refresh():
    """L'état de production attendu le 2026-11-10 : les 2 785 lignes au-delà du
    seuil sont exactement celles que l'amont ne publie plus."""
    import scripts.check_schedules as watchdog

    payload = {"universe": _universe_stale(over=2785, withdrawn_over=2785)}
    alerts, undecided, healthy, arriere = watchdog._verdict(payload)
    assert alerts == [] and undecided == [] and healthy == []
    assert len(arriere) == 1
    ligne = arriere[0]
    assert "ARRIÉRÉ AMONT" in ligne
    # Les deux nombres qui fondent le verdict sont DANS la ligne : le poids des
    # lignes retirées, et l'âge de la plus vieille ligne encore publiée.
    assert "2785" in ligne and "34" in ligne
    # **Le service ne rougit pas** : un code non nul chaque jour sur un état
    # que nul refresh n'éteint est l'alarme que la doctrine proscrit. La ligne
    # sort quand même, en WARNING, et `/health` sert toujours `stale: true`.
    assert _run_watchdog(payload) == 0


def test_a_REAL_refresh_delay_still_cries_even_with_withdrawn_rows():
    """Le garde-fou qui empêche cette branche de tout avaler : dès qu'UNE ligne
    au-delà du seuil est encore publiée en amont, un refresh la répare, donc
    l'alerte reste."""
    payload = {"universe": _universe_stale(over=2786, withdrawn_over=2785)}
    assert _run_watchdog(payload) == 1

    import scripts.check_schedules as watchdog

    alerts, _, _, arriere = watchdog._verdict(payload)
    assert arriere == [] and len(alerts) == 1
    assert "JEU PÉRIMÉ" in alerts[0]


def test_a_dataset_without_slices_is_judged_exactly_as_before():
    """Neuf jeux sur dix ne servent aucun bloc de tranches : leur verdict ne
    doit pas bouger d'un mot."""
    import scripts.check_schedules as watchdog

    payload = {"exclusions": _entry(stale=True, age=11, cap=10)}
    alerts, undecided, healthy, arriere = watchdog._verdict(payload)
    assert arriere == [] and len(alerts) == 1
    assert "JEU PÉRIMÉ" in alerts[0]
    assert _run_watchdog(payload) == 1


def test_a_missed_run_wins_over_the_upstream_backlog():
    """Un cron mort se répare, un arriéré amont non : le signal réparable passe
    devant, sinon il serait masqué par un état perpétuel."""
    import scripts.check_schedules as watchdog

    entry = _universe_stale(over=2785, withdrawn_over=2785)
    entry["schedule"]["expected_run_observed"] = False
    alerts, _, _, arriere = watchdog._verdict({"universe": entry})
    assert arriere == [] and len(alerts) == 1
    assert "PASSAGE MANQUÉ" in alerts[0]


def test_the_backlog_stays_QUIET_only_while_the_published_rows_are_FRESH():
    """Le garde-fou : le jour où l'ingestion s'arrête, les lignes encore
    publiées vieillissent à leur tour et le verdict redevient une alerte. Sans
    lui, un jeu réellement mort passerait pour un arriéré, muet."""
    import scripts.check_schedules as watchdog

    entry = _universe_stale(over=2785, withdrawn_over=2785)
    # La plus vieille ligne encore publiée dépasse le seuil : 101 + 1 > 100.
    entry["withdrawn_slices"]["oldest_confirmed_lag_days"] = 101
    alerts, _, _, arriere = watchdog._verdict({"universe": entry})
    assert arriere == [] and len(alerts) == 1
    assert "JEU PÉRIMÉ" in alerts[0]
    assert _run_watchdog({"universe": entry}) == 1


# ---------------------------------------------------------------------------
# Dette D9 : un passage CONSTATÉ peut être un passage RATÉ
#
# Mesuré le 2026-11-11 au lot 11c-2b2 (`docs/phase0/comite-job-soir.md` §3) :
# servi un `fund_valuation` dont `last_run.outcome` vaut `failed`, le
# surveillant rendait 0 alerte et le classait sain. Il lisait l'âge et le
# passage constaté, jamais l'issue — pour toute la grille. Le même jour, en
# production, aucun des onze jeux ne servait de `failed` : la règle n'ajoute
# aucune alerte à l'état présent.
# ---------------------------------------------------------------------------


def _failed(entry: dict[str, Any], *, code: int = 1) -> dict[str, Any]:
    entry["schedule"]["last_run"] = {
        "started_at": "2026-09-19T00:00:00+00:00",
        "outcome": "failed",
        "exit_code": code,
        "reason": "périmé ; étape 2/2 en échec (code 1) : scripts.resolve_claims",
    }
    return entry


def test_a_FAILED_run_wakes_the_watchdog_even_when_the_data_is_still_FRESH():
    import scripts.check_schedules as watchdog

    payload = {"exclusions": _failed(_entry(stale=False, age=1, cap=10))}
    alerts, undecided, healthy, arriere = watchdog._verdict(payload)
    assert healthy == [] and undecided == [] and arriere == []
    assert len(alerts) == 1
    ligne = alerts[0]
    assert "PASSAGE EN ÉCHEC" in ligne
    # Le code relayé et l'étape nommée sont DANS la ligne : c'est ce qui dit où
    # chercher, sans ouvrir Railway.
    assert "code 1" in ligne and "scripts.resolve_claims" in ligne
    assert _run_watchdog(payload) == 1


def test_the_D9_case_an_empty_fund_book_with_a_failed_pass_is_no_longer_healthy():
    """Le cas exact de la Phase 0 : livre vide (`rows_expected.count == 0`,
    donc un vide légitime) mais passage du comité en échec."""
    import scripts.check_schedules as watchdog

    entry = _failed(_entry(reason="no_rows"))
    entry["stale"] = None
    entry["rows_expected"] = {"count": 0, "criterion": "c"}
    alerts, _, healthy, _ = watchdog._verdict({"fund_valuation": entry})
    assert healthy == [] and len(alerts) == 1
    assert "PASSAGE EN ÉCHEC" in alerts[0]


def test_a_failed_run_wins_over_the_upstream_backlog():
    """Un arriéré amont sort en 0 ; un échec, lui, se répare en relançant. Le
    signal réparable passe devant, comme pour le passage manqué."""
    import scripts.check_schedules as watchdog

    entry = _failed(_universe_stale(over=2785, withdrawn_over=2785))
    alerts, _, _, arriere = watchdog._verdict({"universe": entry})
    assert arriere == [] and len(alerts) == 1
    assert "PASSAGE EN ÉCHEC" in alerts[0]
    assert _run_watchdog({"universe": entry}) == 1


def test_the_relayed_exit_code_is_printed_as_is_never_flattened():
    import scripts.check_schedules as watchdog

    payload = {"exclusions": _failed(_entry(), code=3)}
    alerts, _, _, _ = watchdog._verdict(payload)
    assert "code 3" in alerts[0]


def test_ok_skipped_and_locked_runs_are_judged_exactly_as_before():
    import scripts.check_schedules as watchdog

    for outcome in ("ok", "skipped", "locked"):
        entry = _entry()
        entry["schedule"]["last_run"]["outcome"] = outcome
        alerts, _, healthy, _ = watchdog._verdict({"exclusions": entry})
        assert alerts == [] and len(healthy) == 1, outcome


def test_a_missed_run_is_said_once_even_if_the_older_run_failed():
    """`expected_run_observed: false` : le `last_run` est ANTÉRIEUR à l'heure
    attendue. Son échec est de l'histoire ; le manque est le fait du jour."""
    import scripts.check_schedules as watchdog

    entry = _failed(_entry(observed=False))
    alerts, _, _, _ = watchdog._verdict({"exclusions": entry})
    assert len(alerts) == 1 and "PASSAGE MANQUÉ" in alerts[0]


def test_a_failed_MANUAL_run_is_not_read_and_that_is_the_named_limit():
    """Un job manuel n'a pas d'heure attendue (`expected_run_observed: null`) :
    son échec a été vu par l'humain qui l'a lancé, et l'alerter tous les jours
    jusqu'à la relance serait l'alarme perpétuelle que `health.py` proscrit.
    Limite écrite dans le module ; ce test la rend visible si elle change."""
    import scripts.check_schedules as watchdog

    entry = _failed(_entry(observed=None, mode="manual"))
    alerts, _, healthy, _ = watchdog._verdict({"financial_metrics": entry})
    assert alerts == [] and len(healthy) == 1


# ---------------------------------------------------------------------------
# Un job qui n'a JAMAIS tourné n'est pas un passage manqué
#
# Mesuré deux fois en production, le 2026-11-26 sur six jobs puis le 2026-12-02
# sur deux de plus : un job peut être enregistré avec sa cadence, son script
# fusionné, et n'avoir AUCUN service Railway qui le lance. Le surveillant le
# disait déjà — `PASSAGE MANQUÉ | … | dernier aucune exécution enregistrée` —
# mais dans les mêmes mots qu'un cron vivant qui rate une occurrence, et noyé
# dans quatre alertes quotidiennes. C'est le motif qui manquait, pas
# l'information.
# ---------------------------------------------------------------------------


def test_a_job_that_NEVER_ran_is_named_JAMAIS_LANCE_not_a_missed_run():
    import scripts.check_schedules as watchdog

    alerts, _, _, _ = watchdog._verdict(
        {
            "discovery_metrics_insiders": _entry(
                stale=True,
                observed=False,
                started=None,
                cron="0 5 * * 0",
                declared_on="2026-11-27",
                expected="2026-11-29T05:00:00+00:00",
            )
        }
    )
    assert len(alerts) == 1
    assert "JAMAIS LANCÉ" in alerts[0]
    assert "déclaré le 2026-11-27" in alerts[0]
    assert "PASSAGE MANQUÉ" not in alerts[0]


def test_a_job_that_ran_ONCE_keeps_PASSAGE_MANQUE():
    """Un service supprimé APRÈS avoir tourné est un vrai passage manqué, et
    doit garder son verdict : la différence mesurable entre les deux pannes et
    un raté ordinaire est « ce job a-t-il jamais tourné »."""
    import scripts.check_schedules as watchdog

    alerts, _, _, _ = watchdog._verdict(
        {
            "estimates": _entry(
                observed=False,
                started="2026-11-30T22:03:49+00:00",
                cron="0 22 * * *",
                declared_on="2026-09-18",
            )
        }
    )
    assert len(alerts) == 1
    assert "PASSAGE MANQUÉ" in alerts[0]
    assert "JAMAIS LANCÉ" not in alerts[0]


def test_ONE_elapsed_hour_says_suspicion_and_names_who_settles_it():
    """`proxy_contests` AVAIT un service depuis le 2026-11-26 à 23:25 UTC et
    n'avait jamais tourné, parce qu'il a été créé après son heure du jeudi. Le
    verdict ne doit donc pas affirmer « aucun service » : la base ne le sait
    pas. Il compte les heures écoulées et nomme qui tranche."""
    import scripts.check_schedules as watchdog

    alerts, _, _, _ = watchdog._verdict(
        {
            "proxy_contests": _entry(
                observed=False,
                started=None,
                cron="0 5 * * 4",
                declared_on="2026-11-24",
                expected="2026-11-26T05:00:00+00:00",
            )
        }
    )
    assert len(alerts) == 1
    assert "JAMAIS LANCÉ" in alerts[0]
    assert "aucun service" not in alerts[0].lower()
    assert "check_services" in alerts[0]
    assert "1 heure attendue écoulée" in alerts[0]


def test_a_job_whose_DECLARATION_DATE_is_not_served_keeps_the_old_verdict():
    """Le verdict nomme la date de déclaration et compte depuis elle : sans
    `declared_on` il n'a rien à dire, et la ligne retombe sur `PASSAGE MANQUÉ`
    au lieu d'inventer un décompte."""
    import scripts.check_schedules as watchdog

    alerts, _, _, _ = watchdog._verdict(
        {"discovery_metrics_market": _entry(observed=False, started=None)}
    )
    assert len(alerts) == 1
    assert "PASSAGE MANQUÉ" in alerts[0]


def test_the_NEVER_ran_verdict_still_wakes_the_service():
    """Même code de sortie que `PASSAGE MANQUÉ` : c'est une alerte, elle change
    seulement de nom."""
    payload = _watchdog_payload(
        discovery_metrics_insiders=_entry(
            stale=True,
            observed=False,
            started=None,
            cron="0 5 * * 0",
            declared_on="2026-11-27",
            expected="2026-11-29T05:00:00+00:00",
        )
    )
    assert _run_watchdog(payload) == 1

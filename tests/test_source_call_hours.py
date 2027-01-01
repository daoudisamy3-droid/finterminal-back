"""D310-2a — les compteurs de D310-1 gardés fenêtre par fenêtre, et leur âge lu.

Phase 0 : `docs/phase0/d310-echecs-sources.md` (C4 : la mémoire repart de zéro
à chaque fusion, fenêtre médiane de 0,79 h à 06:00 UTC). Ce lot écrit, à
chaque heure pleine, ce que le compteur en mémoire a vu depuis l'écriture
précédente, pour les 24 modules comptés ; `/health` en sert l'âge et le
surveillant le lit comme tout autre jeu. Le taux d'échec jugé par le
surveillant n'est PAS ici : son seuil se fixe sur une semaine de ces lignes
(D310-2b).
"""

import asyncio
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base, SourceCallHour
from app.services import source_call_hours as sch
from app.services import source_calls as sc

T0 = datetime(2027, 1, 1, 5, 20, 0, tzinfo=timezone.utc)


def _appel(reg: sc.SourceCalls, module: str, status: int | None) -> None:
    """Un appel compté par le vrai transport de D310-1 (`None` = exception)."""

    def handler(request):
        if status is None:
            raise httpx.ConnectError("refusé", request=request)
        return httpx.Response(status)

    client = sc.count_calls(
        httpx.AsyncClient(transport=httpx.MockTransport(handler)), module, registry=reg
    )

    async def run():
        async with client:
            try:
                await client.get("https://example.test/x?apikey=secret")
            except httpx.ConnectError:
                pass

    asyncio.run(run())


def _base():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def creer():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(creer())
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def _lignes(engine) -> list[SourceCallHour]:
    async def lire():
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            return list(
                (await s.execute(select(SourceCallHour).order_by(SourceCallHour.id)))
                .scalars()
                .all()
            )

    return asyncio.run(lire())


# --- le découpage des fenêtres ----------------------------------------------


def test_la_prochaine_ecriture_tombe_a_l_heure_pleine_suivante():
    assert sch.next_hour(T0) == datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
    pile = datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
    # Pile sur l'heure : la suivante, jamais la même (sinon deux écritures).
    assert sch.next_hour(pile) == datetime(2027, 1, 1, 7, 0, tzinfo=timezone.utc)


def test_la_difference_ne_porte_que_ce_qui_s_est_passe_dans_la_fenetre():
    reg = sc.SourceCalls()
    _appel(reg, "fmp", 200)
    _appel(reg, "fmp", 503)
    avant = reg.snapshot()["counted"]
    _appel(reg, "fmp", 200)
    _appel(reg, "fmp", 429)
    _appel(reg, "ecb", None)
    apres = reg.snapshot()["counted"]

    d = sch.window_delta(avant, apres)
    assert set(d) == set(sc.COUNTED_MODULES)
    assert d["fmp"] == {
        "calls": 2,
        "failures": 0,
        "rate_limited": 1,
        "last_failure_at": None,
        "last_failure_kind": None,
    }
    assert d["ecb"]["calls"] == 1 and d["ecb"]["failures"] == 1
    assert d["ecb"]["last_failure_kind"] == "ConnectError"
    assert d["ecb"]["last_failure_at"] is not None
    # Un module que rien n'a appelé : 0 MESURÉ (le compteur tournait), pas null.
    assert d["fred"] == {
        "calls": 0,
        "failures": 0,
        "rate_limited": 0,
        "last_failure_at": None,
        "last_failure_kind": None,
    }


def test_un_echec_ancien_n_est_pas_recopie_dans_une_fenetre_sans_echec():
    reg = sc.SourceCalls()
    _appel(reg, "fmp", 503)
    avant = reg.snapshot()["counted"]
    _appel(reg, "fmp", 200)
    d = sch.window_delta(avant, reg.snapshot()["counted"])
    assert d["fmp"]["failures"] == 0
    assert d["fmp"]["last_failure_at"] is None
    assert d["fmp"]["last_failure_kind"] is None


# --- l'écriture ---------------------------------------------------------------


def test_une_fenetre_ecrit_une_ligne_par_module_compte():
    engine, factory = _base()
    reg = sc.SourceCalls()
    p = sch.HourlyPersister(reg, started_at=T0)
    _appel(reg, "fmp", 200)
    _appel(reg, "fmp", 503)
    fin = T0 + timedelta(minutes=40)

    assert asyncio.run(p.flush(fin, factory)) is True
    lignes = _lignes(engine)
    assert sorted(l.module for l in lignes) == sorted(sc.COUNTED_MODULES)
    fmp = next(l for l in lignes if l.module == "fmp")
    assert (fmp.calls, fmp.failures, fmp.rate_limited) == (2, 1, 0)
    assert fmp.last_failure_kind == "http_503"
    for l in lignes:
        assert l.window_start.replace(tzinfo=timezone.utc) == T0
        assert l.window_end.replace(tzinfo=timezone.utc) == fin
        assert l.recorded_on == date(2027, 1, 1)
        assert l.process_since.replace(tzinfo=timezone.utc) == datetime.fromisoformat(
            reg.since
        )
    # Ni l'URL ni la clé : seul le nom de l'échec est gardé.
    assert all("secret" not in repr(vars(l)) for l in lignes)
    asyncio.run(engine.dispose())


def test_deux_fenetres_se_suivent_sans_recompter():
    engine, factory = _base()
    reg = sc.SourceCalls()
    p = sch.HourlyPersister(reg, started_at=T0)
    _appel(reg, "fmp", 200)
    h6 = datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
    assert asyncio.run(p.flush(h6, factory))
    _appel(reg, "fmp", 200)
    _appel(reg, "fmp", 200)
    h7 = datetime(2027, 1, 1, 7, 0, tzinfo=timezone.utc)
    assert asyncio.run(p.flush(h7, factory))

    fmp = [l for l in _lignes(engine) if l.module == "fmp"]
    assert [l.calls for l in fmp] == [1, 2]
    assert fmp[1].window_start.replace(tzinfo=timezone.utc) == h6
    asyncio.run(engine.dispose())


def test_une_ecriture_refusee_ne_perd_rien_la_fenetre_s_allonge():
    engine, factory = _base()
    reg = sc.SourceCalls()
    p = sch.HourlyPersister(reg, started_at=T0)
    _appel(reg, "fmp", 503)

    def en_panne():
        raise OSError("base injoignable")

    h6 = datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
    assert asyncio.run(p.flush(h6, en_panne)) is False
    _appel(reg, "fmp", 200)
    h7 = datetime(2027, 1, 1, 7, 0, tzinfo=timezone.utc)
    assert asyncio.run(p.flush(h7, factory)) is True

    fmp = [l for l in _lignes(engine) if l.module == "fmp"]
    assert len(fmp) == 1
    assert (fmp[0].calls, fmp[0].failures) == (2, 1)
    # La fenêtre dit vrai : elle couvre les DEUX heures, pas la dernière.
    assert fmp[0].window_start.replace(tzinfo=timezone.utc) == T0
    assert fmp[0].window_end.replace(tzinfo=timezone.utc) == h7
    asyncio.run(engine.dispose())


def test_sans_base_rien_ne_s_ecrit_et_rien_ne_leve():
    reg = sc.SourceCalls()
    p = sch.HourlyPersister(reg, started_at=T0)
    assert asyncio.run(p.flush(T0 + timedelta(hours=1), None)) is False


# --- la boucle -----------------------------------------------------------------


def test_la_boucle_ecrit_a_chaque_heure_pleine_puis_sort_a_l_annulation():
    engine, factory = _base()
    reg = sc.SourceCalls()
    p = sch.HourlyPersister(reg, started_at=T0)
    horloge = [T0]
    attentes: list[float] = []

    async def dormir(secondes: float) -> None:
        attentes.append(secondes)
        if len(attentes) > 2:
            raise asyncio.CancelledError
        horloge[0] = horloge[0] + timedelta(seconds=secondes)

    async def scenario():
        with pytest.raises(asyncio.CancelledError):
            await sch.persist_loop(
                p, lambda: factory, now=lambda: horloge[0], sleep=dormir
            )

    asyncio.run(scenario())
    # 05:20 -> 06:00 (2 400 s), puis une heure pleine (3 600 s).
    assert attentes[:2] == [2400.0, 3600.0]
    fins = sorted({l.window_end.replace(tzinfo=timezone.utc) for l in _lignes(engine)})
    assert fins == [
        datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc),
        datetime(2027, 1, 1, 7, 0, tzinfo=timezone.utc),
    ]
    asyncio.run(engine.dispose())


def test_la_boucle_survit_a_une_ecriture_qui_leve():
    reg = sc.SourceCalls()
    p = sch.HourlyPersister(reg, started_at=T0)
    horloge = [T0]
    tours = []

    async def dormir(secondes: float) -> None:
        tours.append(secondes)
        if len(tours) > 2:
            raise asyncio.CancelledError
        horloge[0] = horloge[0] + timedelta(seconds=secondes)

    def fabrique_qui_leve():
        raise RuntimeError("fabrique cassée")

    async def scenario():
        with pytest.raises(asyncio.CancelledError):
            await sch.persist_loop(
                p, fabrique_qui_leve, now=lambda: horloge[0], sleep=dormir
            )

    asyncio.run(scenario())
    assert len(tours) == 3


def test_l_arret_du_vrai_service_ecrit_la_derniere_fenetre(monkeypatch):
    # Une fusion redémarre le service : sans cette écriture, l'heure entamée
    # serait perdue à chaque déploiement.
    from fastapi.testclient import TestClient

    from app import main
    from app.db import database as db_module

    engine, factory = _base()
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    with TestClient(main.app):
        pass
    lignes = _lignes(engine)
    assert sorted(l.module for l in lignes) == sorted(sc.COUNTED_MODULES)
    assert len({l.window_end for l in lignes}) == 1
    asyncio.run(engine.dispose())


def test_sans_base_le_service_ne_lance_pas_la_boucle(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from app.db import database as db_module

    lances, ecrits = [], []

    async def boucle(*a, **k):
        lances.append(1)

    async def derniere(*a, **k):
        ecrits.append(1)
        return False

    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    monkeypatch.setattr(main.source_call_hours, "persist_loop", boucle)
    monkeypatch.setattr(main.source_call_hours, "shutdown_flush", derniere)
    with TestClient(main.app):
        pass
    assert lances == [] and ecrits == []


def test_le_mode_in_process_nomme_bien_ce_jeu():
    from app.services import scheduled_refresh as sr

    assert sr._IN_PROCESS_DATASETS == {sch.DATASET}


# --- le bloc de fraîcheur -------------------------------------------------------


def test_le_jeu_entre_dans_freshness_avec_son_seuil_et_son_mode():
    from app import config
    from app.routes.health import _FRESHNESS_SOURCES
    from app.services.scheduled_refresh import schedule_view

    assert _FRESHNESS_SOURCES[sch.DATASET] is SourceCallHour.recorded_on
    assert config.FRESHNESS_MAX_AGE_DAYS[sch.DATASET] == 1
    vue = schedule_view(sch.DATASET, T0)
    # Écrit par le service API lui-même : ni cron, ni « personne ne s'en
    # occupe » (`unmanaged`).
    assert vue["mode"] == "in_process"
    assert vue["cron"] is None


def test_le_surveillant_crie_quand_le_jeu_vieillit():
    from scripts.check_schedules import _verdict

    entry = {
        "snapshot_date": "2026-12-30",
        "age_days": 2,
        "max_age_days": 1,
        "stale": True,
        "unavailable_reason": None,
        "schedule": {"mode": "in_process", "expected_run_observed": None},
    }
    alerts, _, healthy, _ = _verdict({sch.DATASET: entry})
    assert alerts == [f"{sch.DATASET} | JEU PÉRIMÉ | âge 2 j >= seuil 1 j"]
    entry.update(age_days=0, stale=False, snapshot_date="2027-01-01")
    alerts, _, healthy, _ = _verdict({sch.DATASET: entry})
    assert alerts == [] and healthy == [f"{sch.DATASET} | ok | âge 0 j < seuil 1 j"]


def test_freshness_date_le_jeu_par_sa_derniere_fenetre():
    import app.routes.health as health_module

    engine, factory = _base()
    reg = sc.SourceCalls()
    p = sch.HourlyPersister(reg, started_at=T0 - timedelta(days=3))
    assert asyncio.run(p.flush(T0 - timedelta(days=2), factory))

    original = health_module.engine
    health_module.engine = engine
    try:
        payload = asyncio.run(health_module._freshness(now=T0))
    finally:
        health_module.engine = original
    ligne = payload[sch.DATASET]
    assert ligne["snapshot_date"] == "2026-12-30"
    assert ligne["age_days"] == 2
    assert ligne["stale"] is True
    asyncio.run(engine.dispose())

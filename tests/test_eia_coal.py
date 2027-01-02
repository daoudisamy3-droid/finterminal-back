"""R149-5b : réserves de charbon des États (EIA, fichier complet `INTL`).

Les lignes de `tests/fixtures/eia_coal/intl_extrait.txt` sont RÉELLES, tirées du
fichier de l'EIA le 2027-01-01 par `python -m scripts.extract_eia_coal_fixture` :
États-Unis (palier 2022), Canada (inchangé depuis 2008), Arabie saoudite (0
publié), monde (`WORL`), Martinique (0 publié jusqu'en 2016, puis des marqueurs), et une ligne de
production de charbon qui ne doit pas être lue. La base est un vrai SQLite en
mémoire ; aucun réseau.
"""

import asyncio
import io
import zipfile
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.database import Base
from app.db.models import EiaCoalSeries, EiaCoalValue
from app.routes import eia_coal as route
from app.services import eia_coal
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_eia_coal as job

TODAY = date(2027, 1, 1)
FIX = Path(__file__).parent / "fixtures" / "eia_coal" / "intl_extrait.txt"


def _lines() -> list[str]:
    return FIX.read_text(encoding="utf-8").splitlines()


def _zip(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("INTL.txt", "\n".join(lines) + "\n")
    return buf.getvalue()


def _series() -> list[eia_coal.CoalSeries]:
    return eia_coal.parse_zip(_zip(_lines()))


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _reader(result=None):
    async def read():
        if isinstance(result, Exception):
            raise result
        return result if result is not None else _series()

    return read


def _run(factory, read=None, today=TODAY) -> int:
    return asyncio.run(job.run(session_factory=factory, read=read or _reader(), today=today, dry_run=False))


@pytest.fixture(autouse=True)
def _small_floor(monkeypatch):
    # L'extrait porte 5 séries : le plancher de production (200) est testé à part.
    monkeypatch.setattr(job, "MIN_SERIES", 5)


# --- Le lecteur ----------------------------------------------------------------


def test_only_coal_reserves_are_read_not_coal_production():
    by = {s.entity: s for s in _series()}
    assert set(by) == {"USA", "CAN", "SAU", "WORL", "MTQ"}
    assert {s.units for s in by.values()} == {eia_coal.UNIT}


def test_the_value_that_stopped_moving_is_dated_by_its_first_year():
    by = {s.entity: s for s in _series()}
    assert eia_coal.unchanged_since(by["USA"].values) == 2022
    assert by["USA"].values[2025] == 273243.90973
    # Canada : la même réserve depuis la première année du fichier.
    assert eia_coal.unchanged_since(by["CAN"].values) == 2008
    assert by["USA"].source_updated.date() == date(2026, 11, 19)


def test_zero_is_a_published_value_and_a_marker_is_never_one():
    by = {s.entity: s for s in _series()}
    assert by["SAU"].values[2025] == 0.0
    # Martinique : 0 publié de 2008 à 2016, puis `ie` (2017-2021) et `NA`
    # (2022-2023) — des marqueurs, jamais des valeurs, et pas un changement.
    assert sorted(by["MTQ"].values) == list(range(2008, 2017)) and set(by["MTQ"].values.values()) == {0.0}
    assert by["MTQ"].markers == {2017: "ie", 2018: "ie", 2019: "ie", 2020: "ie", 2021: "ie",
                                 2022: "NA", 2023: "NA"}
    assert eia_coal.unchanged_since(by["MTQ"].values) == 2008


def test_a_year_without_value_does_not_break_the_unchanged_run():
    assert eia_coal.unchanged_since({2018: 5.0, 2020: 7.0, 2022: 7.0}) == 2020
    assert eia_coal.unchanged_since({2018: 7.0, 2022: 7.0}) == 2018


def test_world_and_historical_entities_are_not_countries():
    assert eia_coal.is_country("USA")
    assert not any(eia_coal.is_country(c) for c in ("WORL", "DEUW", "NLDA", "USIQ", "HITZ"))


def test_an_unknown_unit_or_a_broken_zip_is_refused_not_guessed():
    line = _lines()[2].replace('"million short tons"', '"million metric tons"')
    with pytest.raises(eia_coal.EiaCoalFormatError):
        eia_coal.parse_zip(_zip([line]))
    with pytest.raises(eia_coal.EiaCoalFormatError):
        eia_coal.parse_zip(b"pas un zip")


def test_a_refusal_is_raised_not_swallowed():
    def handler(request):
        return httpx.Response(403, text="Access Denied")

    async def go():
        client = eia_coal.EiaCoalClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        await client.read()

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(go())


def test_the_client_downloads_the_bulk_file_once():
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, content=_zip(_lines()))

    async def go():
        client = eia_coal.EiaCoalClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        return await client.read()

    assert len(asyncio.run(go())) == 5 and seen == [eia_coal.BULK_URL]


# --- Le job ---------------------------------------------------------------------


def test_the_job_writes_then_a_rerun_rewrites_nothing():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK

    async def read():
        async with factory() as s:
            series = {r.entity: r for r in (await s.execute(select(EiaCoalSeries))).scalars()}
            values = (await s.execute(select(EiaCoalValue))).scalars().all()
            return series, values

    series, values = asyncio.run(read())
    assert series["CAN"].unchanged_since == 2008 and series["CAN"].checked_on == TODAY
    assert series["WORL"].is_country is False and series["USA"].is_country is True
    # La dernière année servie est la dernière NUMÉRIQUE : 2016, pas 2023.
    assert (series["MTQ"].first_year, series["MTQ"].last_year) == (2008, 2016)
    assert not [v for v in values if v.entity == "MTQ" and v.year > 2016]
    assert [v.value for v in values if v.entity == "SAU" and v.year == 2025] == [0.0]
    assert _run(factory, today=date(2027, 1, 6)) == job.EXIT_OK
    series, values2 = asyncio.run(read())
    assert len(values2) == len(values) and {v.captured_on for v in values2} == {TODAY}
    assert series["USA"].checked_on == date(2027, 1, 6)


def test_a_revised_value_is_updated_and_dated_never_deleted():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    revised = _series()
    usa = next(s for s in revised if s.entity == "USA")
    usa.values[2025] = 250000.0
    del usa.values[2008]
    assert _run(factory, _reader(revised), today=date(2027, 1, 6)) == job.EXIT_OK

    async def read():
        async with factory() as s:
            rows = (await s.execute(select(EiaCoalValue).where(EiaCoalValue.entity == "USA"))).scalars().all()
            head = (await s.execute(select(EiaCoalSeries).where(EiaCoalSeries.entity == "USA"))).scalar_one()
            return {r.year: r for r in rows}, head

    rows, head = asyncio.run(read())
    assert rows[2025].value == 250000.0 and rows[2025].captured_on == date(2027, 1, 6)
    assert 2008 in rows and head.unchanged_since == 2025


def test_a_refused_or_truncated_file_writes_nothing_and_exits_1(monkeypatch):
    factory = _factory()
    refused = httpx.HTTPStatusError("403", request=httpx.Request("GET", eia_coal.BULK_URL),
                                    response=httpx.Response(403))
    assert _run(factory, _reader(refused)) == job.EXIT_FAILED
    monkeypatch.setattr(job, "MIN_SERIES", 200)
    assert _run(factory) == job.EXIT_FAILED

    async def count():
        async with factory() as s:
            return len((await s.execute(select(EiaCoalSeries))).scalars().all())

    assert asyncio.run(count()) == 0


def test_no_database_is_exit_3():
    assert asyncio.run(job.run(session_factory=None, read=_reader(), today=TODAY, dry_run=False)) == 3


def test_it_is_the_second_step_of_the_weekly_world_bank_job():
    j = JOBS["worldbank_wdi"]
    # Seconde, toujours : R162 ajoute les métaux de l'USGS en TROISIÈME, après
    # le charbon, pour qu'un catalogue lent ne prive pas le charbon d'un passage.
    assert j.steps[:2] == (("scripts.refresh_worldbank",), ("scripts.refresh_eia_coal",))
    widest = max_interval_between_runs(j.cron).days
    assert j.min_interval_days < widest < FRESHNESS_MAX_AGE_DAYS["eia_coal"]


# --- La route -------------------------------------------------------------------


def _loaded():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    return factory


def _get(monkeypatch, factory, path, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(route, "today_utc", lambda: TODAY)
    app = FastAPI()
    app.include_router(route.router)
    with TestClient(app) as client:
        return client.get(path, params=params)


def test_an_entity_says_since_when_its_reserve_has_not_moved(monkeypatch):
    r = _get(monkeypatch, _loaded(), "/api/v1/macro/states/coal/usa")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "eia"
    data = body["data"]
    assert (data["entity"], data["unit"], data["stale"]) == ("USA", "million short tons", False)
    assert (data["last_year"], data["unchanged_since"], data["repeated_years"]) == (2025, 2022, 3)
    assert data["points"][-1] == {"year": 2025, "value": 273243.90973}
    assert data["attribution"].startswith("Source : EIA")


def test_compare_sorts_countries_and_names_those_without_value(monkeypatch):
    data = _get(monkeypatch, _loaded(), "/api/v1/macro/states/coal").json()["data"]
    entities = [e["entity"] for e in data["entities"]]
    assert entities == ["USA", "CAN", "MTQ", "SAU"]  # WORL n'est pas un pays
    rows = {e["entity"]: e for e in data["entities"]}
    assert rows["SAU"]["value"] == 0.0 and "absent_reason" not in rows["SAU"]
    # Chaque ligne porte SA dernière année : un 0 de 2016 n'est pas un 0 de 2025.
    assert (rows["MTQ"]["value"], rows["MTQ"]["last_year"]) == (0.0, 2016)
    assert data["entities_with_value"] == 4
    # Une série sans aucune valeur numérique est nommée, jamais mise à 0 :
    # la Martinique réelle, privée de ses 0, n'a plus que ses marqueurs.
    only_markers = _series()
    next(s for s in only_markers if s.entity == "MTQ").values.clear()
    factory = _factory()
    assert _run(factory, _reader(only_markers)) == job.EXIT_OK
    rows = {e["entity"]: e for e in _get(monkeypatch, factory, "/api/v1/macro/states/coal").json()["data"]["entities"]}
    assert rows["MTQ"]["value"] is None and rows["MTQ"]["absent_reason"] == "no_numeric_value_at_source"
    assert rows["MTQ"]["unchanged_since"] is None and rows["MTQ"]["repeated_years"] is None
    world = _get(monkeypatch, _loaded(), "/api/v1/macro/states/coal", countries_only="false").json()["data"]
    assert world["entities"][0]["entity"] == "WORL"


def test_unknown_entity_is_404_and_empty_or_unreachable_stores_are_named(monkeypatch):
    assert _get(monkeypatch, _loaded(), "/api/v1/macro/states/coal/FRA").status_code == 404
    assert _get(monkeypatch, _factory(), "/api/v1/macro/states/coal/USA").json()[
        "unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None, "/api/v1/macro/states/coal").json()[
        "unavailable_reason"] == "store_unreachable"


# --- L'outil MCP ----------------------------------------------------------------


def test_the_mcp_tool_relays_to_one_route_or_the_other(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "eia", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("macro_states_coal", {"entity": "USA"}))
    asyncio.run(server.call_tool("macro_states_coal", {}))
    assert seen == [
        ("/api/v1/macro/states/coal/USA", None),
        ("/api/v1/macro/states/coal", {"countries_only": True}),
    ]

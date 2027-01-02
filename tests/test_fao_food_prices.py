"""R152 : l'indice des prix alimentaires de la FAO, servi avec son âge et ses millésimes.

`tests/fixtures/fao_food_prices/food_price_indices_data.csv` est le fichier
RÉEL de la FAO, entier, téléchargé le 2027-01-01 depuis le lien de la page
`https://www.fao.org/worldfoodsituation/foodpricesindex/en/` (48 318 octets,
443 mois, 1990-01 → 2026-11). La base est un vrai SQLite en mémoire ; aucun
réseau.
"""

import asyncio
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
from app.db.models import FaoFoodPrice, FaoFoodPriceSeries
from app.routes import fao_food_prices as route
from app.services import fao_food_prices as fao
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_fao_food_prices as job

TODAY = date(2027, 1, 1)
CSV = Path(__file__).parent / "fixtures" / "fao_food_prices" / "food_price_indices_data.csv"
CSV_URL = "https://www.fao.org/media/docs/worldfoodsituationlibraries/wfs-library/food_price_indices_data.csv?sfvrsn=523ebd2a_86&download=true"
PAGE = (
    '<p>Release date: 04/12/2026</p><a class="x" '
    'href="https://www.fao.org/media/docs/worldfoodsituationlibraries/wfs-library/ffpi-data-2026-12.xlsx?sfvrsn=63809b16_135">xlsx</a>'
    '<a href="https://www.fao.org/media/docs/worldfoodsituationlibraries/wfs-library/'
    'food_price_indices_data.csv?sfvrsn=523ebd2a_86&amp;download=true">CSV</a>'
)


def _text() -> str:
    return CSV.read_text(encoding="utf-8")


def _obs() -> list[fao.Observation]:
    return fao.parse_csv(_text())


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _reader(result=None):
    async def read():
        return result if result is not None else fao.Download(CSV_URL, _obs())

    return read


def _run(factory, read=None, today=TODAY) -> int:
    return asyncio.run(job.run(session_factory=factory, read=read or _reader(), today=today, dry_run=False))


# --- Le lecteur ----------------------------------------------------------------


def test_the_real_file_is_read_whole_six_series_443_months_each():
    obs = _obs()
    by = {}
    for o in obs:
        by.setdefault(o.series, []).append(o)
    assert list(by) == list(fao.SERIES) == ["food", "meat", "dairy", "cereals", "oils", "sugar"]
    assert {k: len(v) for k, v in by.items()} == {k: 443 for k in fao.SERIES}
    assert (by["food"][0].month, by["food"][0].value) == ("1990-01", 64.4)
    assert [(o.month, o.value) for o in obs if o.month == "2026-11"] == [
        ("2026-11", 132.0), ("2026-11", 124.8), ("2026-11", 119.7),
        ("2026-11", 113.6), ("2026-11", 198.3), ("2026-11", 109.5)]
    # Les huiles ont deux décimales dans le fichier : gardées telles quelles.
    assert by["oils"][0].value == 44.59


def test_the_unnamed_columns_of_the_file_are_never_served():
    # Mesuré le 2027-01-01 : 298 valeurs hors des sept colonnes nommées (297 en
    # colonne 66 de 1999-11 à 2024-07, une en colonne 37 en 2021-11), sans
    # en-tête. Aucune n'est servie, et aucune ne passe pour une série.
    values = {o.value for o in _obs()}
    assert 65.45251348 not in values and 18.2225 not in values
    assert len(_obs()) == 6 * 443


def _rows(*lines: str) -> str:
    return "\n".join(lines) + "\n"


HEAD = ("FAO Food Price Index,,", "2014-2016=100,,", "Date,Food Price Index,Meat,Dairy,Cereals,Oils,Sugar,,", ",,,,")


def test_a_changed_file_is_refused_not_guessed():
    bad = [
        "",
        _rows("Date,Food Price Index,Meat,Dairy,Cereals,Oils,Sugar", "1990-01,1,2,3,4,5,6"),
        _rows(HEAD[0], "2002-2004=100,,", *HEAD[2:], "1990-01,1,2,3,4,5,6"),
        _rows(*HEAD[:2], "Date,Food Price Index,Meat,Dairy,Cereals,Sugar,Oils", HEAD[3], "1990-01,1,2,3,4,5,6"),
        _rows(*HEAD[:3], "1990-01,1,2,3,4,5,6"),
        _rows(*HEAD, "1990-13,1,2,3,4,5,6"),
        _rows(*HEAD, "1990-01,1,2,3,4,5,n/a"),
        _rows(*HEAD, "1990-02,1,2,3,4,5,6", "1990-01,1,2,3,4,5,6"),
        _rows(*HEAD, "1990-01,1,2,3,4,5,6", "1990-01,1,2,3,4,5,6"),
        _rows(*HEAD),
    ]
    for text in bad:
        with pytest.raises(fao.FaoFormatError):
            fao.parse_csv(text)


def test_an_empty_cell_is_an_absent_month_never_a_zero():
    obs = fao.parse_csv(_rows(*HEAD, "1990-01,1,2,3,4,5,6", "1990-02,1.5,,3,4,5,0"))
    feb = {o.series: o.value for o in obs if o.month == "1990-02"}
    assert "meat" not in feb and feb["sugar"] == 0.0 and feb["food"] == 1.5


def test_the_csv_link_is_read_on_the_page_not_written_in_the_code():
    assert fao.csv_link(PAGE) == CSV_URL
    with pytest.raises(fao.FaoFormatError):
        fao.csv_link("<a href='https://www.fao.org/x/ffpi-data-2026-12.xlsx'>xlsx</a>")


def test_the_client_reads_the_page_then_the_linked_file_through_its_own_limiter():
    seen = []

    class Compteur:
        attentes = 0

        async def acquire(self) -> None:
            Compteur.attentes += 1

    def handler(request):
        seen.append(str(request.url))
        if "foodpricesindex" in str(request.url):
            return httpx.Response(200, text=PAGE)
        return httpx.Response(200, text=_text())

    async def go():
        client = fao.FaoClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)), limiter=Compteur())
        return await client.read()

    got = asyncio.run(go())
    assert len(got.observations) == 6 * 443 and got.url == CSV_URL
    assert seen == [fao.PAGE_URL, CSV_URL.replace("&amp;", "&")]
    assert Compteur.attentes == 2
    # Par défaut, le limiteur PROPRE à la FAO — jamais celui de la NOAA ni de la BRI.
    from app.services.bis import BIS_LIMITER
    from app.services.climat_oni import NOAA_LIMITER

    defaut = fao.FaoClient(httpx.AsyncClient()).limiter
    assert defaut is fao.FAO_LIMITER and defaut is not NOAA_LIMITER and defaut is not BIS_LIMITER


def test_a_refusal_is_raised_not_swallowed():
    async def go():
        client = fao.FaoClient(httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(403, text="Forbidden"))))
        await client.read()

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(go())


# --- Le job ---------------------------------------------------------------------


def _stored(factory):
    async def read():
        async with factory() as s:
            heads = {r.series: r for r in (await s.execute(select(FaoFoodPriceSeries))).scalars()}
            values = (await s.execute(select(FaoFoodPrice))).scalars().all()
            return heads, values

    return asyncio.run(read())


def test_the_job_writes_the_six_series_then_a_rerun_writes_no_vintage():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    heads, values = _stored(factory)
    assert set(heads) == set(fao.SERIES) and len(values) == 6 * 443
    food = heads["food"]
    assert (food.first_month, food.last_month, food.months, food.checked_on, food.url) == (
        "1990-01", "2026-11", 443, TODAY, CSV_URL)
    assert _run(factory, today=date(2027, 1, 2)) == job.EXIT_OK
    heads, again = _stored(factory)
    assert len(again) == len(values) and {v.captured_on for v in again} == {TODAY}
    assert heads["sugar"].checked_on == date(2027, 1, 2)


def test_a_revision_adds_a_vintage_and_keeps_the_old_value():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    revised = [fao.Observation(o.series, o.month, 131.5) if (o.series, o.month) == ("food", "2026-11") else o
               for o in _obs()]
    revised.append(fao.Observation("food", "2026-12", 130.0))
    assert _run(factory, _reader(fao.Download(CSV_URL, revised)), today=date(2027, 1, 8)) == job.EXIT_OK
    _, values = _stored(factory)
    nov = sorted((v.captured_on, v.value) for v in values if (v.series, v.month) == ("food", "2026-11"))
    assert nov == [(TODAY, 132.0), (date(2027, 1, 8), 131.5)]
    assert len(values) == 6 * 443 + 2


def test_a_refused_or_truncated_file_writes_nothing_and_exits_1():
    factory = _factory()
    refused = httpx.HTTPStatusError("403", request=httpx.Request("GET", fao.PAGE_URL),
                                    response=httpx.Response(403))
    assert _run(factory, _reader(refused)) == job.EXIT_FAILED
    assert _stored(factory) == ({}, [])
    short = [o for o in _obs() if o.month >= "2020-01"]
    assert _run(factory, _reader(fao.Download(CSV_URL, short))) == job.EXIT_FAILED
    assert _stored(factory) == ({}, [])


def test_no_database_is_exit_3():
    assert asyncio.run(job.run(session_factory=None, read=_reader(), today=TODAY, dry_run=False)) == 3


def test_it_is_the_third_step_of_the_daily_bis_job_after_the_noaa():
    j = JOBS["bis"]
    # R154 a ajouté FAOSTAT APRÈS elle : la FAO reste la troisième étape.
    assert j.steps[:3] == (("scripts.refresh_bis",), ("scripts.refresh_climat_oni",),
                           ("scripts.refresh_fao_food_prices",))
    widest = max_interval_between_runs(j.cron).days
    assert j.min_interval_days <= widest < FRESHNESS_MAX_AGE_DAYS["fao_food_prices"]


# --- La route -------------------------------------------------------------------


def _loaded():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    return factory


def _get(monkeypatch, factory, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(route, "today_utc", lambda: TODAY)
    app = FastAPI()
    app.include_router(route.router)
    with TestClient(app) as client:
        return client.get("/api/v1/macro/commodities/fao-food-prices", params=params)


def test_the_six_series_are_served_with_their_age_and_base(monkeypatch):
    r = _get(monkeypatch, _loaded())
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "fao"
    data = body["data"]
    assert (data["base"], data["stale"], data["checked_on"], data["as_of"]) == ("2014-2016=100", False, "2027-01-01", None)
    assert data["source_url"] == CSV_URL and data["page_url"] == fao.PAGE_URL
    assert list(data["series"]) == list(fao.SERIES)
    food = data["series"]["food"]
    assert food["latest"] == {"month": "2026-11", "value": 132.0, "months_since": 2}
    assert (food["first_month"], food["observations"], food["revised_months"]) == ("1990-01", 443, 0)
    assert food["points"][0] == ["1990-01", 64.4] and data["points_format"] == ["month", "value"]


def test_series_and_since_shorten_the_answer(monkeypatch):
    data = _get(monkeypatch, _loaded(), series="cereals,sugar", since="2026-09").json()["data"]
    assert list(data["series"]) == ["cereals", "sugar"]
    assert data["series"]["sugar"]["points"] == [["2026-09", 113.7], ["2026-10", 121.3], ["2026-11", 109.5]]
    # `since` ne raccourcit que les points : le compte et le dernier mois restent ceux de la série.
    assert data["series"]["sugar"]["observations"] == 443


def test_as_of_reads_the_series_as_it_was_known(monkeypatch):
    factory = _loaded()
    revised = [fao.Observation(o.series, o.month, 131.5) if (o.series, o.month) == ("food", "2026-11") else o
               for o in _obs()]
    revised.append(fao.Observation("food", "2026-12", 130.0))
    assert _run(factory, _reader(fao.Download(CSV_URL, revised)), today=date(2027, 1, 8)) == job.EXIT_OK
    now = _get(monkeypatch, factory, series="food", since="2026-11").json()["data"]["series"]["food"]
    assert now["points"] == [["2026-11", 131.5], ["2026-12", 130.0]] and now["revised_months"] == 1
    then = _get(monkeypatch, factory, series="food", since="2026-11", as_of="2027-01-05").json()["data"]
    assert then["as_of"] == "2027-01-05"
    assert then["series"]["food"]["points"] == [["2026-11", 132.0]]
    assert then["series"]["food"]["latest"]["month"] == "2026-11"
    before = _get(monkeypatch, factory, as_of="2026-12-31").json()
    assert before["unavailable_reason"] == "no_rows_as_of"


def test_empty_unreachable_and_bad_parameters_are_named(monkeypatch):
    assert _get(monkeypatch, _factory()).json()["unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None).json()["unavailable_reason"] == "store_unreachable"
    assert _get(monkeypatch, _loaded(), series="rice").status_code == 422
    assert _get(monkeypatch, _loaded(), since="2026-13").status_code == 422
    assert _get(monkeypatch, _loaded(), as_of="demain").status_code == 422


# --- L'outil MCP ----------------------------------------------------------------


def test_the_mcp_tool_relays_to_the_route(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "fao", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("commodities_fao_food_prices", {}))
    asyncio.run(server.call_tool("commodities_fao_food_prices",
                                 {"series": "food,oils", "since": "2020-01", "as_of": "2027-01-05"}))
    assert seen == [
        ("/api/v1/macro/commodities/fao-food-prices", {}),
        ("/api/v1/macro/commodities/fao-food-prices",
         {"series": "food,oils", "since": "2020-01", "as_of": "2027-01-05"}),
    ]

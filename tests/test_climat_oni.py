"""R151 : l'indice El Niño de la NOAA, RONI (officiel) et ONI, servi avec son âge.

Les deux fichiers de `tests/fixtures/climat_oni/` sont les fichiers RÉELS de la
NOAA, entiers, téléchargés le 2027-01-01 depuis les liens de la page
`https://www.cpc.ncep.noaa.gov/data/indices/` (922 saisons chacun, DJF 1950 →
SON 2026). La base est un vrai SQLite en mémoire ; aucun réseau.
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
from app.db.models import ClimatOni, ClimatOniSeries
from app.routes import climat_oni as route
from app.services import climat_oni
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_climat_oni as job

TODAY = date(2027, 1, 1)
FIX = Path(__file__).parent / "fixtures" / "climat_oni"
FILES = {"roni": "RONI.ascii.txt", "oni": "oni.ascii.txt"}


def _text(key: str) -> str:
    return (FIX / FILES[key]).read_text(encoding="utf-8")


def _rows(key: str) -> list[climat_oni.Season]:
    return climat_oni.parse_text(_text(key))


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _reader(result=None):
    async def read():
        return result if result is not None else {k: _rows(k) for k in FILES}

    return read


def _run(factory, read=None, today=TODAY) -> int:
    return asyncio.run(job.run(session_factory=factory, read=read or _reader(), today=today, dry_run=False))


# --- Le lecteur ----------------------------------------------------------------


def test_both_real_files_are_read_whole_and_in_order():
    roni, oni = _rows("roni"), _rows("oni")
    assert len(roni) == len(oni) == 922
    assert (roni[0].season, roni[0].year, roni[0].anomaly) == ("DJF", 1950, -1.19)
    assert (roni[-1].season, roni[-1].year, roni[-1].anomaly) == ("SON", 2026, 2.15)
    # Le même mois, deux indices, deux valeurs : jamais l'un pour l'autre.
    assert (oni[-1].anomaly, oni[-1].total) == (2.73, 29.44)
    assert {r.total for r in roni} == {None}


def test_a_changed_file_is_refused_not_guessed():
    for bad in ("", "YEAR MON ANOM\n", " SEAS  YR   ANOM\n  XYZ 1950 -1.19\n",
                " SEAS  YR   ANOM\n  DJF 1950 -1.19\n  DJF 1950 -1.19\n",
                " SEAS  YR   ANOM\n  DJF 1950 n/a\n", " SEAS  YR   ANOM\n  DJF 1950\n"):
        with pytest.raises(climat_oni.ClimatOniFormatError):
            climat_oni.parse_text(bad)


def test_the_threshold_is_read_on_the_noaa_rounding():
    # La demie vers le haut, comme le tableau ONI v6 (−0,45 y est écrit −0,4).
    assert (climat_oni.tenth(-0.45), climat_oni.tenth(0.45), climat_oni.tenth(0.44)) == (-0.4, 0.5, 0.4)
    assert [climat_oni.side(v) for v in (0.45, 0.44, -0.45, -0.46, -0.5)] == [
        "warm", "neutral", "neutral", "cold", "cold"]


def test_episodes_follow_the_published_table_not_the_raw_value():
    episodes = climat_oni.episodes(_rows("oni"))
    # 1954 : le tableau de la NOAA colore dès AMJ (−0,48 arrondi à −0,5) ;
    # la valeur brute n'aurait ouvert l'épisode qu'en JJA.
    nina_1954 = next(e for e in episodes if e["start"]["year"] == 1954)
    assert nina_1954["phase"] == "la_nina" and nina_1954["start"]["season"] == "AMJ"
    # 2026 : El Niño depuis MAM, en cours, pic à la dernière saison publiée.
    last = episodes[-1]
    assert (last["phase"], last["start"], last["ongoing"]) == (
        "el_nino", {"year": 2026, "season": "MAM"}, True)
    assert last["peak"] == {"year": 2026, "season": "SON", "value": 2.73}
    assert all(e["seasons"] >= 5 for e in episodes) and not any(e["ongoing"] for e in episodes[:-1])


def test_a_gap_cuts_a_run_and_nothing_is_interpolated():
    rows = [r for r in _rows("oni") if not (r.year == 2026 and r.season == "JJA")]
    after = climat_oni.episodes(rows)[-1]
    # MAM → MJJ (3 saisons) puis JAS → SON (3 saisons) : aucun des deux n'est un épisode.
    assert after["start"]["year"] < 2026
    assert climat_oni.current_run(rows) == {
        "side": "warm", "seasons": 3, "since": {"year": 2026, "season": "JAS"},
        "meets_episode_length": False}


def test_the_last_month_covered_by_a_season():
    def season(s, y):
        return climat_oni.Season(y, s, 0.0)

    assert climat_oni.last_month(season("SON", 2026)) == (2026, 11)
    assert climat_oni.last_month(season("NDJ", 2025)) == (2026, 1)
    assert climat_oni.last_month(season("DJF", 1950)) == (1950, 2)


def test_a_refusal_is_raised_not_swallowed():
    async def go():
        client = climat_oni.ClimatOniClient(httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(403, text="Forbidden"))))
        await client.read("roni")

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(go())


def test_the_client_reads_the_url_of_the_asked_index():
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, text=_text("roni"))

    async def go():
        client = climat_oni.ClimatOniClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        return await client.read("roni")

    assert len(asyncio.run(go())) == 922
    assert seen == ["https://www.cpc.ncep.noaa.gov/data/indices/RONI.ascii.txt"]


# --- Le job ---------------------------------------------------------------------


def _stored(factory):
    async def read():
        async with factory() as s:
            heads = {r.index_name: r for r in (await s.execute(select(ClimatOniSeries))).scalars()}
            values = (await s.execute(select(ClimatOni))).scalars().all()
            return heads, values

    return asyncio.run(read())


def test_the_job_writes_both_then_a_rerun_rewrites_nothing():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    heads, values = _stored(factory)
    assert set(heads) == {"roni", "oni"} and len(values) == 2 * 922
    assert (heads["roni"].last_season, heads["roni"].last_year, heads["roni"].checked_on) == ("SON", 2026, TODAY)
    assert _run(factory, today=date(2027, 1, 2)) == job.EXIT_OK
    heads, again = _stored(factory)
    assert len(again) == len(values) and {v.captured_on for v in again} == {TODAY}
    assert heads["oni"].checked_on == date(2027, 1, 2)


def test_a_revised_season_is_updated_and_dated_never_deleted():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    revised = {k: _rows(k) for k in FILES}
    last = revised["roni"][-1]
    revised["roni"][-1] = climat_oni.Season(last.year, last.season, 2.2)
    del revised["roni"][0]
    assert _run(factory, _reader(revised), today=date(2027, 1, 6)) == job.EXIT_OK
    _, values = _stored(factory)
    roni = {(v.year, v.season): v for v in values if v.index_name == "roni"}
    assert (roni[(2026, "SON")].anomaly, roni[(2026, "SON")].captured_on) == (2.2, date(2027, 1, 6))
    assert (1950, "DJF") in roni


def test_one_refused_file_keeps_the_other_and_exits_1(monkeypatch):
    factory = _factory()
    refused = httpx.HTTPStatusError("403", request=httpx.Request("GET", climat_oni.INDICES["roni"].url),
                                    response=httpx.Response(403))
    assert _run(factory, _reader({"roni": refused, "oni": _rows("oni")})) == job.EXIT_FAILED
    heads, _ = _stored(factory)
    assert set(heads) == {"oni"}
    # Tronqué sous le plancher : rien d'écrit pour cet indice non plus.
    truncated = _factory()
    assert _run(truncated, _reader({"roni": _rows("roni")[:100], "oni": _rows("oni")})) == job.EXIT_FAILED
    assert set(_stored(truncated)[0]) == {"oni"}


def test_no_database_is_exit_3():
    assert asyncio.run(job.run(session_factory=None, read=_reader(), today=TODAY, dry_run=False)) == 3


def test_it_is_the_second_step_of_the_daily_bis_job():
    j = JOBS["bis"]
    # R152 a ajouté la FAO APRÈS elle : la NOAA reste la seconde étape.
    assert j.steps[1] == ("scripts.refresh_climat_oni",) and j.steps[0] == ("scripts.refresh_bis",)
    widest = max_interval_between_runs(j.cron).days
    assert j.min_interval_days <= widest < FRESHNESS_MAX_AGE_DAYS["climat_oni"]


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
        return client.get("/api/v1/macro/climate/oni", params=params)


def test_the_official_index_is_served_by_default_with_its_age(monkeypatch):
    r = _get(monkeypatch, _loaded())
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "noaa_cpc"
    data = body["data"]
    assert (data["index"], data["official"], data["other_index"], data["stale"]) == ("roni", True, "oni", False)
    # SON 2026 couvre jusqu'à novembre ; au 1er janvier, deux mois d'écart.
    assert data["latest"] == {"year": 2026, "season": "SON", "value": 2.15, "side": "warm",
                              "last_month_covered": "2026-11", "months_since_last_month": 2}
    assert data["points_format"] == ["year", "season", "anomaly"] and data["points"][0] == [1950, "DJF", -1.19]
    assert data["threshold"] == 0.5 and "26-05" in data["rule"]
    assert [c["url"] for c in data["citations"]] == [climat_oni.PIS_URL, climat_oni.TABLE_URL]


def test_since_shortens_the_points_never_the_episodes(monkeypatch):
    full = _get(monkeypatch, _loaded(), index="oni").json()["data"]
    short = _get(monkeypatch, _loaded(), index="oni", since=2026).json()["data"]
    assert [p[:2] for p in short["points"]] == [[2026, s] for s in climat_oni.SEASONS[:10]]
    assert short["points"][-1] == [2026, "SON", 2.73, 29.44]
    assert short["episodes"] == full["episodes"] and short["official"] is False


def test_empty_unreachable_and_unknown_index_are_named(monkeypatch):
    assert _get(monkeypatch, _factory()).json()["unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None).json()["unavailable_reason"] == "store_unreachable"
    assert _get(monkeypatch, _loaded(), index="nino34").status_code == 422


# --- L'outil MCP ----------------------------------------------------------------


def test_the_mcp_tool_relays_to_the_route(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "noaa_cpc", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("macro_climate_oni", {}))
    asyncio.run(server.call_tool("macro_climate_oni", {"index": "oni", "since": 2000}))
    assert seen == [
        ("/api/v1/macro/climate/oni", {"index": "roni"}),
        ("/api/v1/macro/climate/oni", {"index": "oni", "since": 2000}),
    ]

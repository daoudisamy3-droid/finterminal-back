"""R162 : production et réserves des métaux par pays (USGS, « Mineral Commodity Summaries »).

Les lignes de `tests/fixtures/usgs_minerals/extrait.csv` sont RÉELLES, tirées du
fichier de l'édition 2026 le 2027-01-02 par `python -m scripts.extract_usgs_fixture` :
lithium (`W` des États-Unis, tirets), nickel (réserves en borne basse
`>9,100,000`), zinc (`NA` de la Bolivie), cuivre de la mine (tirets du Japon),
et deux lignes « Salient Statistics » qui ne doivent pas être lues. La base est
un vrai SQLite en mémoire ; aucun réseau.
"""

import asyncio
import hashlib
import json
from dataclasses import replace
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
from app.db.models import UsgsMcsEdition, UsgsMcsValue
from app.routes import usgs_minerals as route
from app.services import usgs_minerals as usgs
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_usgs_minerals as job

TODAY = date(2027, 1, 2)
FIX = Path(__file__).parent / "fixtures" / "usgs_minerals" / "extrait.csv"
RIGHTS = ("This work is marked with the Creative Commons Zero v1.0 Universal (CC0-1.0) "
          "public domain dedication; https://creativecommons.org/publicdomain/zero/1.0/.")
FILE_URL = "https://www.sciencebase.gov/catalog/file/get/696a75d5d4be0228872d3bf8?name=MCS2026_Commodities_Data.csv"


def _edition(**kw) -> usgs.Edition:
    base = usgs.Edition(2026, "696a75d5d4be0228872d3bf8", "doi:10.5066/P1WKQ63T", date(2026, 2, 6),
                        RIGHTS, "MCS2026_Commodities_Data.csv", FILE_URL)
    return replace(base, **kw)


def _download(rows=None, **kw) -> usgs.Download:
    content = FIX.read_bytes()
    return usgs.Download(_edition(**kw), rows if rows is not None else usgs.parse_csv(content),
                         hashlib.sha256(content).hexdigest(), len(content))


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
        return result if result is not None else _download()

    return read


def _run(factory, read=None, today=TODAY) -> int:
    return asyncio.run(job.run(session_factory=factory, read=read or _reader(), today=today, dry_run=False))


@pytest.fixture(autouse=True)
def _no_floor(monkeypatch):
    # L'extrait ne porte que quatre produits : le plancher (20 lignes pour
    # CHACUN des neuf) est testé à part.
    monkeypatch.setattr(job, "MIN_ROWS_PER_COMMODITY", 0)


# --- Le lecteur ----------------------------------------------------------------


def _rows():
    return usgs.parse_csv(FIX.read_bytes())


def _cell(rows, commodity, country, statistic, year, detail=None):
    found = [r for r in rows if (r.commodity, r.country, r.statistic, r.year) == (commodity, country, statistic, year)
             and (detail is None or r.detail == detail)]
    assert len(found) == 1, found
    return found[0]


def test_only_world_rows_of_the_panel_are_read_never_the_us_salient_statistics():
    rows = _rows()
    assert len(rows) == 159  # 161 lignes dans l'extrait, dont 2 « Salient »
    assert {r.commodity for r in rows} == {"cuivre", "lithium", "nickel", "zinc"}
    us = _cell(rows, "cuivre", "United States", "Production", 2025)
    assert (us.cell.value, us.unit, us.notes) == (1000.0, "thousand metric tons", "Estimated.")


def test_a_withheld_cell_is_never_zero():
    us = _cell(_rows(), "lithium", "United States", "Production", 2025)
    assert us.raw == "W" and us.cell == usgs.Cell(None, usgs.WITHHELD)


def test_a_dash_and_na_are_named_never_zero():
    rows = _rows()
    assert _cell(rows, "cuivre", "Japan", "Production", 2025).cell == usgs.Cell(None, usgs.NONE_REPORTED)
    assert _cell(rows, "zinc", "Bolivia", "Reserves", 2025).cell == usgs.Cell(None, usgs.NOT_AVAILABLE)


def test_a_lower_bound_is_kept_apart_from_the_value():
    # Le nickel : « >140,000,000 » pour le total mondial des réserves.
    world = _cell(_rows(), "nickel", "World total", "Reserves", 2025)
    assert world.raw == ">140,000,000"
    assert world.cell == usgs.Cell(None, usgs.LOWER_BOUND, 140_000_000.0)
    assert world.is_aggregate


def test_aggregates_are_marked_and_countries_are_not():
    rows = _rows()
    assert {r.country for r in rows if r.is_aggregate} == {"World total", "Other countries"}
    assert not _cell(rows, "nickel", "New Caledonia", "Production", 2025).is_aggregate


def test_the_classifier_refuses_to_guess():
    assert usgs.classify("") == usgs.Cell(None, usgs.BLANK)
    assert usgs.classify("about 10") == usgs.Cell(None, usgs.TEXT)
    assert usgs.classify("> abc") == usgs.Cell(None, usgs.TEXT)
    assert usgs.classify("0") == usgs.Cell(0.0, None)


def test_a_missing_column_or_an_unreadable_year_is_refused():
    content = FIX.read_bytes()
    with pytest.raises(usgs.UsgsFormatError):
        usgs.parse_csv(content.replace(b"Statistics_detail", b"Detail", 1))
    header, first, *_ = content.decode("cp1252").splitlines(keepends=True)
    world = next(l for l in content.decode("cp1252").splitlines(keepends=True)[1:] if ",World " in l)
    with pytest.raises(usgs.UsgsFormatError):
        usgs.parse_csv((header + world.replace(",2024,", ",2024e,", 1)).encode("cp1252"))


def test_the_latest_edition_is_picked_from_the_catalogue():
    items = [{"title": "Mineral Commodity Summaries 2025 Data Release", "id": "a"},
             {"title": "Mineral Commodity Summaries 2026 Data Release", "id": "b"},
             {"title": "Mineral Commodity Summaries 2026 — Something else", "id": "c"}]
    assert usgs.pick_edition(items) == (2026, "b")
    with pytest.raises(usgs.UsgsFormatError):
        usgs.pick_edition([{"title": "Other", "id": "x"}])


def _catalogue_handler(seen, *, file_status=200):
    def handler(request):
        seen.append(request.url.path)
        if request.url.path.endswith("/catalog/items"):
            return httpx.Response(200, json={"items": [
                {"title": "Mineral Commodity Summaries 2026 Data Release", "id": "696a75d5d4be0228872d3bf8"}]})
        if "/catalog/item/" in request.url.path:
            return httpx.Response(200, json={
                "title": "Mineral Commodity Summaries 2026 Data Release",
                "rights": RIGHTS,
                "dates": [{"type": "Publication", "dateString": "2026-02-06"}],
                "identifiers": [{"type": "DOI", "key": "doi:10.5066/P1WKQ63T"}],
                "files": [{"name": "MCS2026_Commodities_Data.csv", "url": FILE_URL}],
            })
        return httpx.Response(file_status, content=FIX.read_bytes())
    return handler


def test_the_client_reads_the_catalogue_then_the_file():
    seen = []

    async def go():
        client = usgs.UsgsMineralsClient(httpx.AsyncClient(transport=httpx.MockTransport(_catalogue_handler(seen))))
        return await client.read()

    d = asyncio.run(go())
    assert (d.edition.edition, d.edition.published_on, d.edition.doi) == (2026, date(2026, 2, 6), "doi:10.5066/P1WKQ63T")
    assert d.edition.file_url == FILE_URL and len(d.rows) == 159
    assert d.sha256 == hashlib.sha256(FIX.read_bytes()).hexdigest()
    assert len(seen) == 3


def test_a_refusal_is_raised_not_swallowed():
    async def go():
        client = usgs.UsgsMineralsClient(httpx.AsyncClient(
            transport=httpx.MockTransport(_catalogue_handler([], file_status=403))))
        await client.read()

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(go())


# --- Le job ---------------------------------------------------------------------


async def _all(factory):
    async with factory() as s:
        head = (await s.execute(select(UsgsMcsEdition))).scalars().all()
        values = (await s.execute(select(UsgsMcsValue))).scalars().all()
        return head, values


def test_the_job_writes_then_a_rerun_rewrites_nothing():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    head, values = asyncio.run(_all(factory))
    assert len(head) == 1 and head[0].checked_on == TODAY and head[0].rows_read == 159
    assert len(values) == 159
    withheld = [v for v in values if v.raw == "W"]
    assert withheld and all(v.value is None and v.absent_reason == usgs.WITHHELD for v in withheld)
    assert not [v for v in values if v.value == 0]
    assert _run(factory, today=date(2027, 1, 6)) == job.EXIT_OK
    head, values2 = asyncio.run(_all(factory))
    assert len(values2) == 159 and {v.captured_on for v in values2} == {TODAY}
    assert head[0].checked_on == date(2027, 1, 6) and head[0].loaded_on == TODAY


def test_a_new_edition_sits_beside_the_old_one_never_over_it():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    assert _run(factory, _reader(_download(edition=2027, item_id="new")), today=date(2028, 2, 10)) == job.EXIT_OK
    head, values = asyncio.run(_all(factory))
    assert sorted(h.edition for h in head) == [2026, 2027]
    assert len(values) == 2 * 159


def test_a_revised_cell_in_the_same_edition_is_updated_and_dated():
    factory = _factory()
    assert _run(factory) == job.EXIT_OK
    rows = _rows()
    i = rows.index(_cell(rows, "lithium", "Chile", "Production", 2025))
    rows[i] = replace(rows[i], raw="57,000", cell=usgs.Cell(57000.0, None))
    assert _run(factory, _reader(_download(rows)), today=date(2027, 1, 6)) == job.EXIT_OK
    _, values = asyncio.run(_all(factory))
    chile = next(v for v in values if (v.commodity, v.country, v.statistic, v.year) == ("lithium", "Chile", "Production", 2025))
    assert (chile.value, chile.captured_on) == (57000.0, date(2027, 1, 6))


def test_a_refused_file_writes_nothing_and_exits_1(monkeypatch):
    factory = _factory()
    refused = httpx.HTTPStatusError("403", request=httpx.Request("GET", FILE_URL), response=httpx.Response(403))
    assert _run(factory, _reader(refused)) == job.EXIT_FAILED
    # Une fiche qui ne dit plus domaine public : refusée, pas devinée.
    assert _run(factory, _reader(_download(rights="All rights reserved"))) == job.EXIT_FAILED
    # Le plancher : chacun des NEUF produits, et l'extrait n'en porte que quatre.
    monkeypatch.setattr(job, "MIN_ROWS_PER_COMMODITY", 20)
    assert _run(factory) == job.EXIT_FAILED
    head, values = asyncio.run(_all(factory))
    assert head == [] and values == []


def test_a_duplicated_cell_is_refused():
    rows = _rows()
    assert "double" in job.check(_download(rows + rows[:1]))


def test_no_database_is_exit_3():
    assert asyncio.run(job.run(session_factory=None, read=_reader(), today=TODAY, dry_run=False)) == 3


def test_it_is_the_third_step_of_the_weekly_world_bank_job():
    j = JOBS["worldbank_wdi"]
    assert j.steps[-1] == ("scripts.refresh_usgs_minerals",) and len(j.steps) == 3
    widest = max_interval_between_runs(j.cron).days
    assert j.min_interval_days < widest < FRESHNESS_MAX_AGE_DAYS["usgs_minerals"]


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
        return client.get("/api/v1/macro/commodities/usgs-minerals", params=params)


def _series(data, commodity, statistic, detail, year):
    found = [s for s in data["commodities"][commodity]["series"]
             if (s["statistic"], s["detail"], s["year"]) == (statistic, detail, year)]
    assert len(found) == 1
    return found[0]


def test_the_response_is_dated_by_its_edition_and_its_check(monkeypatch):
    r = _get(monkeypatch, _loaded())
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "usgs"
    data = body["data"]
    assert (data["edition"], data["published_on"], data["snapshot"]) == (2026, "2026-02-06", True)
    assert (data["checked_on"], data["stale"]) == ("2027-01-02", False)
    assert "CC0" in data["rights"] and data["attribution"].startswith("Source : USGS")
    assert set(data["commodities"]) == {"cuivre", "lithium", "nickel", "zinc"}


def test_countries_are_ranked_and_the_rounded_world_total_joins_its_series(monkeypatch):
    data = _get(monkeypatch, _loaded(), commodity="nickel").json()["data"]
    prod = _series(data, "nickel", "Production", "Mine production", 2025)
    assert prod["unit"] == "metric tons"
    assert [c["country"] for c in prod["countries"][:3]] == ["Indonesia", "Philippines", "Russia"]
    assert prod["countries"][0]["value"] == 2_600_000.0
    world = next(a for a in prod["aggregates"] if a["country"] == "World total")
    assert (world["value"], world["rounded"]) == (3_900_000.0, True)
    # Aucune série « : rounded » ne reste à part.
    assert not [s for s in data["commodities"]["nickel"]["series"] if "rounded" in s["detail"]]


def test_a_cell_without_value_says_why_and_keeps_what_was_published(monkeypatch):
    data = _get(monkeypatch, _loaded()).json()["data"]
    li = _series(data, "lithium", "Production", "Mine production", 2025)
    us = next(c for c in li["countries"] if c["country"] == "United States")
    assert us == {"country": "United States", "value": None, "absent_reason": "withheld_by_usgs", "raw": "W"}
    assert li["countries"][-1]["country"] == "United States"  # sans valeur : en dernier, jamais à 0
    res = _series(data, "nickel", "Reserves", "Reserves", 2025)
    world = next(a for a in res["aggregates"] if a["country"] == "World total")
    assert (world["value"], world["lower_bound"], world["raw"]) == (None, 140_000_000.0, ">140,000,000")
    assert set(data["absent_reasons"]) >= {"withheld_by_usgs", "not_available", "none_reported", "lower_bound_only"}


def test_unknown_commodity_is_422_and_empty_or_unreachable_stores_are_named(monkeypatch):
    assert _get(monkeypatch, _loaded(), commodity="platine").status_code == 422
    assert _get(monkeypatch, _factory()).json()["unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None).json()["unavailable_reason"] == "store_unreachable"
    # Un produit du panel absent de l'édition stockée : rien d'inventé.
    assert _get(monkeypatch, _loaded(), commodity="or").json()["unavailable_reason"] == "no_rows"


def test_the_route_serves_the_latest_edition_only(monkeypatch):
    factory = _loaded()
    rows = [r for r in _rows() if r.commodity == "zinc"]
    assert _run(factory, _reader(_download(rows, edition=2027, item_id="new")), today=date(2028, 2, 10)) == job.EXIT_OK
    monkeypatch.setattr(route, "today_utc", lambda: date(2028, 2, 10))
    data = _get(monkeypatch, factory).json()["data"]
    assert data["edition"] == 2027 and set(data["commodities"]) == {"zinc"}


def test_the_whole_panel_fits_well_under_the_mcp_ceiling(monkeypatch):
    # Format SERVI (JSON compact) ; la mesure sur le fichier entier est dans
    # docs/phase0/p22-usgs.md (section R162).
    body = _get(monkeypatch, _loaded()).json()
    assert len(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()) < 200 * 1024


# --- L'outil MCP ----------------------------------------------------------------


def test_the_mcp_tool_relays_to_the_route(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "usgs", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("commodities_usgs_minerals", {"commodity": "cuivre,lithium"}))
    asyncio.run(server.call_tool("commodities_usgs_minerals", {}))
    assert seen == [
        ("/api/v1/macro/commodities/usgs-minerals", {"commodity": "cuivre,lithium"}),
        ("/api/v1/macro/commodities/usgs-minerals", {}),
    ]

"""R131 / lot P24 — Banque mondiale, API Indicators v2 (WDI).

Fixtures RÉELLES capturées le 2026-12-28 (`tests/fixtures/worldbank_wdi/`,
réduites à neuf entités et 2015-2025, méta intacte). Hors réseau : le client
est joué sur un transport httpx qui rend ces fichiers, le script et les routes
sur un vrai moteur SQLite.
"""

import asyncio
import json
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp.server.fastmcp import FastMCP
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import Base
from app.db.models import WorldBankIndicatorValue
from app.routes.macro import router
from app.services import wdi
from app.services.worldbank import WorldBankClient
from scripts import refresh_worldbank as rw

FIX = Path(__file__).parent / "fixtures" / "worldbank_wdi"
GDP, CPI, POP = "NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG", "SP.POP.TOTL"
RXG, RMO = "FI.RES.XGLD.CD", "FI.RES.TOTL.MO"
# R149-4b : la dette détaillée, trimestrielle, sources 20 (QPSD) et 22 (QEDS).
QGROSS, QNONRES, QFX, QSHORT = (
    "DP.DOD.DECT.CR.GG.Z1",
    "DP.DOD.DECX.CR.GG.Z1",
    "DP.DOD.DECF.CR.GG.Z1",
    "DP.DOD.DSTC.CR.GG.Z1",
)
QEXT = "DT.DOD.DECT.CD.GG.AR.US"
QUARTERLY = [QGROSS, QNONRES, QFX, QSHORT, QEXT]
# R149-5a : terres, rentes et eau, annuelles, source 2.
ARABLE, RENTS, OIL, WATER, STRESS = (
    "AG.LND.ARBL.ZS",
    "NY.GDP.TOTL.RT.ZS",
    "NY.GDP.PETR.RT.ZS",
    "ER.H2O.INTR.PC",
    "ER.H2O.FWST.ZS",
)
RESOURCES = [ARABLE, RENTS, OIL, WATER, STRESS]
ALL = [GDP, CPI, POP, RXG, RMO, *QUARTERLY, *RESOURCES]
#: 99 lignes par indicateur annuel ; 84 par série QPSD (6 pays × 14
#: trimestres) ; 84 pour le QEDS (98 servies, dont 14 de `EMU`, absent de la
#: liste réduite des entités, donc ignorées et nommées).
LOADED_ROWS = 10 * 99 + 4 * 84 + 84


def _load(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def entities():
    parsed, reason = wdi.parse_countries(_load("country.json"))
    assert reason is None
    return parsed


# --- Logique pure, sur la vraie réponse ---------------------------------------


def test_countries_are_keyed_by_ISO2_and_aggregates_read_on_the_region(entities):
    assert len(entities) == 9
    assert entities["FR"] == {
        "code": "FRA",
        "name": "France",
        "kind": "country",
        "region": "Europe & Central Asia",
        "income_level": "High income",
    }
    # « High income » : un des cinq agrégats dont `countryiso3code` est vide.
    assert entities["XD"]["code"] == "HIC"
    assert entities["XD"]["kind"] == "aggregate"
    assert entities["1W"]["code"] == "WLD"
    assert {e["kind"] for e in entities.values()} == {"country", "aggregate"}


def test_real_values_are_read_to_the_last_digit(entities):
    gdp, reason = wdi.parse_indicator(_load(f"indicator_{GDP}.json"), GDP, entities)
    assert reason is None
    assert gdp["last_updated"] == date(2026, 12, 16)
    assert len(gdp["rows"]) == 99
    assert gdp["unknown_entities"] == []
    fra = next(r for r in gdp["rows"] if r["entity_code"] == "FRA" and r["period"] == "2025")
    assert fra["value"] == 0.804517938987416
    assert fra["value_date"] == date(2025, 12, 31)
    assert fra["unit"] == "percent" and fra["frequency"] == "annual"
    assert fra["source"] == "world_bank_wdi"

    cpi, _ = wdi.parse_indicator(_load(f"indicator_{CPI}.json"), CPI, entities)
    sau = next(r for r in cpi["rows"] if r["entity_code"] == "SAU" and r["period"] == "2025")
    assert sau["value"] == 2.03559944812264

    pop, _ = wdi.parse_indicator(_load(f"indicator_{POP}.json"), POP, entities)
    mys = next(r for r in pop["rows"] if r["entity_code"] == "MYS" and r["period"] == "2025")
    assert mys["value"] == 35977838.0
    assert mys["unit"] == "persons"


def test_the_aggregate_with_an_EMPTY_iso3_is_kept_through_its_iso2(entities):
    raw = _load(f"indicator_{GDP}.json")
    assert any(r["countryiso3code"] == "" and r["country"]["id"] == "XD" for r in raw[1])
    gdp, _ = wdi.parse_indicator(raw, GDP, entities)
    hic = [r for r in gdp["rows"] if r["entity_code"] == "HIC"]
    assert len(hic) == 11
    assert {r["entity_kind"] for r in hic} == {"aggregate"}


def test_a_NULL_of_the_source_is_kept_with_its_reason_never_zero(entities):
    cpi, _ = wdi.parse_indicator(_load(f"indicator_{CPI}.json"), CPI, entities)
    usa = next(r for r in cpi["rows"] if r["entity_code"] == "USA" and r["period"] == "2025")
    assert usa["value"] is None
    assert usa["unavailable_reason"] == "null_in_source"


def test_a_200_with_an_ERROR_body_is_a_named_failure(entities):
    parsed, reason = wdi.parse_indicator(_load("invalid_indicator.json"), GDP, entities)
    assert parsed is None
    assert reason == "api_error:120 Invalid value"
    assert wdi.parse_countries(_load("invalid_indicator.json"))[1] == "api_error:120 Invalid value"


def test_a_paginated_or_foreign_response_is_refused(entities):
    raw = _load(f"indicator_{GDP}.json")
    paged = [{**raw[0], "pages": 2}, raw[1]]
    assert wdi.parse_indicator(paged, GDP, entities) == (None, "paginated_response")
    assert wdi.parse_indicator(raw, CPI, entities) == (None, "indicator_mismatch")
    assert wdi.parse_indicator(raw, "GC.DOD.TOTL.GD.ZS", entities) == (
        None,
        "indicator_out_of_scope",
    )
    assert wdi.parse_indicator([raw[0], None], GDP, entities) == (None, "no_rows")


def test_reserves_are_read_to_the_last_digit_with_their_own_units(entities):
    """R149-2b, fixtures capturées le 2027-01-01 (base WDI du 2026-12-16)."""
    xg, reason = wdi.parse_indicator(_load(f"indicator_{RXG}.json"), RXG, entities)
    assert reason is None and len(xg["rows"]) == 99
    fra = next(r for r in xg["rows"] if r["entity_code"] == "FRA" and r["period"] == "2025")
    assert fra["value"] == 85982507915.7262
    assert fra["unit"] == "usd"

    mo, _ = wdi.parse_indicator(_load(f"indicator_{RMO}.json"), RMO, entities)
    fra = next(r for r in mo["rows"] if r["entity_code"] == "FRA" and r["period"] == "2025")
    assert fra["value"] == 3.41994528988313
    assert fra["unit"] == "months"
    assert wdi.resolve_indicator("reserves_ex_gold") == RXG
    assert wdi.resolve_indicator("reserves_import_months") == RMO


def test_reserves_ex_gold_have_NO_aggregate_at_the_source_and_stay_null(entities):
    """Monde, UE et revenu élevé : `null` sur 2015-2025. Jamais sommés ici."""
    xg, _ = wdi.parse_indicator(_load(f"indicator_{RXG}.json"), RXG, entities)
    aggregates = [r for r in xg["rows"] if r["entity_kind"] == "aggregate"]
    assert len(aggregates) == 33
    assert all(r["value"] is None and r["unavailable_reason"] == "null_in_source" for r in aggregates)
    # Les mois d'importations, eux, ont leurs agrégats.
    mo, _ = wdi.parse_indicator(_load(f"indicator_{RMO}.json"), RMO, entities)
    assert all(r["value"] is not None for r in mo["rows"] if r["entity_kind"] == "aggregate")


def test_quarterly_debt_is_read_to_the_last_digit_with_its_OWN_source(entities):
    """R149-4b, fixtures capturées le 2027-01-01 (QPSD du 2026-11-13)."""
    gross, reason = wdi.parse_indicator(_load(f"indicator_{QGROSS}.json"), QGROSS, entities)
    assert reason is None and len(gross["rows"]) == 84
    assert gross["last_updated"] == date(2026, 11, 13)
    fra = next(r for r in gross["rows"] if r["entity_code"] == "FRA" and r["period"] == "2026Q2")
    assert fra["value"] == 127.549079266486
    assert fra["value_date"] == date(2026, 6, 30)
    assert fra["frequency"] == "quarterly" and fra["unit"] == "percent_of_gdp"
    # Un autre jeu que le WDI : il ne se dit pas « WDI ».
    assert fra["source"] == "world_bank_qpsd"
    q1 = next(r for r in gross["rows"] if r["entity_code"] == "FRA" and r["period"] == "2026Q1")
    assert q1["value_date"] == date(2026, 3, 31)

    short, _ = wdi.parse_indicator(_load(f"indicator_{QSHORT}.json"), QSHORT, entities)
    jpn = next(r for r in short["rows"] if r["entity_code"] == "JPN" and r["period"] == "2026Q2")
    assert jpn["value"] == 25.9031711343689
    # La France ne publie pas la part des non-résidents : `null`, jamais 0.
    nonres, _ = wdi.parse_indicator(_load(f"indicator_{QNONRES}.json"), QNONRES, entities)
    fra = next(r for r in nonres["rows"] if r["entity_code"] == "FRA" and r["period"] == "2026Q2")
    assert fra["value"] is None and fra["unavailable_reason"] == "null_in_source"
    assert wdi.resolve_indicator("gov_debt_foreign_currency_qpsd") == QFX


def test_the_QEDS_carries_a_THREE_letter_code_and_is_still_attached(entities):
    """Mesuré le 2027-01-01 : `countryiso3code` VIDE, et `country.id` porte le
    code à trois lettres (`FRA`), pas l'ISO2 (`FR`) comme ailleurs."""
    raw = _load(f"indicator_{QEXT}.json")
    assert {r["countryiso3code"] for r in raw[1]} == {""}
    assert any(r["country"]["id"] == "FRA" for r in raw[1])
    ext, reason = wdi.parse_indicator(raw, QEXT, entities)
    assert reason is None
    fra = next(r for r in ext["rows"] if r["entity_code"] == "FRA" and r["period"] == "2026Q2")
    assert fra["value"] == 2150813959905.6
    assert fra["unit"] == "usd" and fra["source"] == "world_bank_qeds"
    # La zone euro (`EMU`) n'est pas dans la liste réduite : nommée, pas tue.
    assert ext["unknown_entities"] == ["EMU"]
    assert len(ext["rows"]) == 84


def test_a_quarterly_period_of_the_wrong_form_is_refused(entities):
    raw = _load(f"indicator_{QGROSS}.json")
    bad = [raw[0], [{**raw[1][0], "date": "2026"}]]
    assert wdi.parse_indicator(bad, QGROSS, entities) == (None, "unexpected_period")
    gdp = _load(f"indicator_{GDP}.json")
    bad = [gdp[0], [{**gdp[1][0], "date": "2025Q1"}]]
    assert wdi.parse_indicator(bad, GDP, entities) == (None, "unexpected_period")


def test_the_complement_window_of_a_quarterly_series_is_written_in_QUARTERS():
    """Mesuré : les sources 20 et 22 ignorent `date=2017:2027` EN SILENCE
    (13 482 lignes au lieu de 4 066) ; `2017Q1:2027Q4` rend la fenêtre."""
    assert wdi.window_param(QGROSS, (2017, 2027)) == "2017Q1:2027Q4"
    assert wdi.window_param(QEXT, (2017, 2027)) == "2017Q1:2027Q4"
    assert wdi.window_param(GDP, (2017, 2027)) == "2017:2027"
    assert wdi.source_id(QGROSS) == "20" and wdi.source_id(QEXT) == "22"
    assert wdi.source_id(GDP) == "2"


def test_resources_are_read_to_the_last_digit_and_the_source_stops_where_it_stops(entities):
    """R149-5a, fixtures capturées le 2027-01-01 (base WDI du 2026-12-16)."""
    expected = {
        ARABLE: ("2024", 2.00028841367825, "percent_of_land_area"),
        RENTS: ("2021", 25.5652418188141, "percent_of_gdp"),
        OIL: ("2021", 23.6862940574499, "percent_of_gdp"),
        WATER: ("2022", 74.5915552911147, "cubic_meters_per_person"),
        # Au-dessus de 100 % : publié tel quel, jamais borné ici.
        STRESS: ("2022", 974.1666667, "percent"),
    }
    for code, (period, value, unit) in expected.items():
        parsed, reason = wdi.parse_indicator(_load(f"indicator_{code}.json"), code, entities)
        assert reason is None and len(parsed["rows"]) == 99
        sau = sorted(
            (r for r in parsed["rows"] if r["entity_code"] == "SAU" and r["value"] is not None),
            key=lambda r: r["period"],
        )
        assert (sau[-1]["period"], sau[-1]["value"], sau[-1]["unit"]) == (period, value, unit)
        # Les années après l'arrêt de la source sont des cases vides, gardées.
        after = [r for r in parsed["rows"] if r["entity_code"] == "SAU" and r["period"] > period]
        assert all(r["value"] is None and r["unavailable_reason"] == "null_in_source" for r in after)
    assert wdi.resolve_indicator("oil_rents") == OIL
    assert wdi.resolve_indicator("water_stress") == STRESS


def test_water_stress_has_NO_aggregate_at_the_source(entities):
    parsed, _ = wdi.parse_indicator(_load(f"indicator_{STRESS}.json"), STRESS, entities)
    aggregates = [r for r in parsed["rows"] if r["entity_kind"] == "aggregate"]
    assert aggregates and all(r["value"] is None for r in aggregates)


class _AgeRow:
    def __init__(self, year, value=1.0, published=date(2026, 12, 16)):
        self.period = str(year)
        self.value_date = date(year, 12, 31)
        self.value = value
        self.unavailable_reason = None if value is not None else "null_in_source"
        self.unit = "percent_of_gdp"
        self.frequency = "annual"
        self.source = "world_bank_wdi"
        self.source_last_updated = published
        self.captured_on = date(2027, 1, 6)


@pytest.mark.parametrize(
    "last_year, lag, frozen",
    [(2025, 1, False), (2024, 2, False), (2023, 3, True), (2021, 5, True)],
)
def test_the_age_of_the_last_value_is_SERVED_and_frozen_from_three_years(last_year, lag, frozen):
    """Seuil mesuré (`etats-ressources-bm.md`, C4) : 1 à 2 ans sur les séries
    à jour, 4 (eau) et 5 (rentes) sur les figées, pour les 40 pays."""
    entity = {"code": "SAU", "name": "Saudi Arabia", "kind": "country"}
    rows = [_AgeRow(y) for y in range(2015, last_year + 1)]
    rows += [_AgeRow(y, None) for y in range(last_year + 1, 2026)]
    series = wdi.serve_series(RENTS, entity, rows)
    assert series["latest"]["period"] == str(last_year)
    assert series["latest_lag_years"] == lag
    assert series["frozen_at_source"] is frozen


def test_no_last_value_or_no_publication_date_is_an_UNKNOWN_age_never_fresh():
    entity = {"code": "WLD", "name": "World", "kind": "aggregate"}
    empty = wdi.serve_series(STRESS, entity, [_AgeRow(2022, None)])
    assert empty["latest_lag_years"] is None and empty["frozen_at_source"] is None
    undated = wdi.serve_series(STRESS, entity, [_AgeRow(2022, 5.0, published=None)])
    assert undated["latest_lag_years"] is None and undated["frozen_at_source"] is None


def test_public_debt_is_EXCLUDED_and_named():
    assert "GC.DOD.TOTL.GD.ZS" not in wdi.INDICATORS
    assert "13" in wdi.EXCLUDED_INDICATORS["GC.DOD.TOTL.GD.ZS"]
    assert wdi.resolve_indicator("inflation") == CPI
    assert wdi.resolve_indicator("sp.pop.totl") == POP
    assert wdi.resolve_indicator("GC.DOD.TOTL.GD.ZS") is None


# --- Le client, sur un transport qui rend les fixtures -----------------------


class _MemCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value


class _NoLimit:
    async def acquire(self):
        return None


def _client(handler) -> WorldBankClient:
    client = WorldBankClient(cache=_MemCache(), limiter=_NoLimit())
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def _fixture_handler(calls: list):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        path = request.url.path
        if path == "/v2/country":
            return httpx.Response(200, json=_load("country.json"))
        code = path.rsplit("/", 1)[-1]
        name = f"indicator_{code}.json"
        if (FIX / name).exists():
            return httpx.Response(200, json=_load(name))
        return httpx.Response(200, json=_load("invalid_indicator.json"))

    return handler


def test_the_client_reads_one_indicator_for_ALL_entities_in_one_call():
    calls: list = []
    client = _client(_fixture_handler(calls))
    parsed, reason = asyncio.run(client.get_wdi_indicator(GDP, years=(2016, 2026)))
    assert reason is None
    assert len(parsed["rows"]) == 99
    assert calls[0].path == "/v2/country"
    assert calls[1].path == f"/v2/country/all/indicator/{GDP}"
    assert calls[1].params["date"] == "2016:2026"
    assert calls[1].params["per_page"] == "20000"
    # La liste des entités est cachée : un second indicateur ne la relit pas.
    asyncio.run(client.get_wdi_indicator(POP))
    assert [c.path for c in calls].count("/v2/country") == 1
    assert "date" not in calls[2].params
    # Le WDI ne porte pas `source` ; le QPSD et le QEDS, oui, avec une
    # fenêtre écrite en trimestres.
    assert "source" not in calls[1].params
    parsed, reason = asyncio.run(client.get_wdi_indicator(QGROSS, years=(2016, 2026)))
    assert reason is None and len(parsed["rows"]) == 84
    assert calls[3].params["source"] == "20"
    assert calls[3].params["date"] == "2016Q1:2026Q4"
    asyncio.run(client.get_wdi_indicator(QEXT))
    assert calls[4].params["source"] == "22" and "date" not in calls[4].params


def test_the_client_never_raises_and_names_the_cause():
    def down(request):
        raise httpx.ConnectError("boom")

    assert asyncio.run(_client(down).get_wdi_indicator(GDP)) == (
        None,
        "countries_unavailable:network_error",
    )

    def http_500(request):
        return httpx.Response(500)

    assert asyncio.run(_client(http_500).get_wdi_countries()) == (None, "http_500")
    assert asyncio.run(_client(http_500).get_wdi_indicator("XX.FAKE")) == (
        None,
        "indicator_out_of_scope",
    )


# --- Le script : premier chargement, complément, idempotence ------------------


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return factory


def _fake_fetch(entities, calls: list, fail: set | None = None):
    async def fetch(indicator, years):
        calls.append((indicator, years))
        if fail and indicator in fail:
            return None, "http_503"
        return wdi.parse_indicator(_load(f"indicator_{indicator}.json"), indicator, entities)

    return fetch


async def _count(factory) -> int:
    async with factory() as s:
        return (await s.execute(select(func.count()).select_from(WorldBankIndicatorValue))).scalar_one()


def test_first_run_loads_ALL_history_then_the_complement_reads_a_window(entities):
    factory = _factory()
    calls: list = []
    code = asyncio.run(
        rw.run(
            session_factory=factory,
            fetch=_fake_fetch(entities, calls),
            today=date(2026, 12, 28),
            full=False,
            dry_run=False,
        )
    )
    assert code == rw.EXIT_OK
    assert calls == [(c, None) for c in ALL]
    assert asyncio.run(_count(factory)) == LOADED_ROWS

    calls.clear()
    code = asyncio.run(
        rw.run(
            session_factory=factory,
            fetch=_fake_fetch(entities, calls),
            today=date(2026, 12, 30),
            full=False,
            dry_run=False,
        )
    )
    assert code == rw.EXIT_OK
    assert calls == [(c, (2016, 2026)) for c in ALL]
    # Idempotent : mêmes lignes, aucune en double, la capture avance.
    assert asyncio.run(_count(factory)) == LOADED_ROWS

    async def captured():
        async with factory() as s:
            return (await s.execute(select(func.min(WorldBankIndicatorValue.captured_on)))).scalar_one()

    assert asyncio.run(captured()) == date(2026, 12, 30)


def test_a_revised_value_is_UPDATED_in_place_never_deleted(entities):
    factory = _factory()
    asyncio.run(
        rw.run(session_factory=factory, fetch=_fake_fetch(entities, []), today=date(2026, 12, 28), full=True, dry_run=False)
    )

    async def revised_fetch(indicator, years):
        parsed, _ = wdi.parse_indicator(_load(f"indicator_{indicator}.json"), indicator, entities)
        # La source ne renvoie plus que la France, avec une valeur révisée.
        rows = [dict(r) for r in parsed["rows"] if r["entity_code"] == "FRA"]
        for r in rows:
            if r["period"] == "2025" and r["value"] is not None:
                r["value"] = 0.9
        return {**parsed, "rows": rows}, None

    asyncio.run(
        rw.run(session_factory=factory, fetch=revised_fetch, today=date(2026, 12, 29), full=True, dry_run=False)
    )
    assert asyncio.run(_count(factory)) == LOADED_ROWS  # rien de supprimé

    async def fra():
        async with factory() as s:
            return (
                await s.execute(
                    select(WorldBankIndicatorValue).where(
                        WorldBankIndicatorValue.indicator_code == GDP,
                        WorldBankIndicatorValue.entity_code == "FRA",
                        WorldBankIndicatorValue.period == "2025",
                    )
                )
            ).scalar_one()

    row = asyncio.run(fra())
    assert row.value == 0.9 and row.captured_on == date(2026, 12, 29)


def test_a_mute_indicator_exits_1_and_the_others_are_STILL_written(entities):
    factory = _factory()
    code = asyncio.run(
        rw.run(
            session_factory=factory,
            fetch=_fake_fetch(entities, [], fail={CPI}),
            today=date(2026, 12, 28),
            full=False,
            dry_run=False,
        )
    )
    assert code == rw.EXIT_FAILED
    assert asyncio.run(_count(factory)) == LOADED_ROWS - 99


def test_dry_run_reads_without_writing_and_a_missing_database_writes_nothing(entities):
    calls: list = []
    assert asyncio.run(
        rw.run(session_factory=None, fetch=_fake_fetch(entities, calls), today=date(2026, 12, 28), full=False, dry_run=True)
    ) == rw.EXIT_OK
    assert calls == [(c, None) for c in ALL]
    calls.clear()
    assert asyncio.run(
        rw.run(session_factory=None, fetch=_fake_fetch(entities, calls), today=date(2026, 12, 28), full=False, dry_run=False)
    ) == rw.EXIT_NO_DATABASE
    assert calls == []


# --- Les routes LISENT la table ----------------------------------------------


@pytest.fixture(scope="module")
def loaded(entities):
    factory = _factory()
    asyncio.run(
        rw.run(session_factory=factory, fetch=_fake_fetch(entities, []), today=date(2026, 12, 28), full=True, dry_run=False)
    )
    return factory


def _get(monkeypatch, factory, path, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        return client.get(path, params=params)


def test_country_route_serves_each_value_with_source_date_unit_frequency(monkeypatch, loaded):
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/country/fra")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "world_bank_wdi"
    data = body["data"]
    assert data["entity"] == {"code": "FRA", "name": "France", "kind": "country"}
    # Sans `indicators`, les trois de R131 seulement : le front lit ce défaut
    # et écrirait le code brut des réserves (R149-2b, `wdi.DEFAULT_INDICATORS`).
    assert [s["key"] for s in data["series"]] == ["gdp_growth", "inflation", "population"]
    assert data["missing_indicators"] == {}
    gdp = data["series"][0]
    assert gdp["latest"] == {
        "period": "2025",
        "date": "2025-12-31",
        "value": 0.804517938987416,
        "unit": "percent",
        "frequency": "annual",
        "source": "world_bank_wdi",
        "published_on": "2026-12-16",
        "captured_on": "2026-12-28",
    }
    assert "CC BY 4.0" in data["attribution"]["citation"]
    assert "GC.DOD.TOTL.GD.ZS" in data["excluded_indicators"]


def test_reserves_are_served_when_NAMED(monkeypatch, loaded):
    r = _get(
        monkeypatch,
        loaded,
        "/api/v1/macro/world-bank/country/SAU",
        indicators="reserves_ex_gold,FI.RES.TOTL.MO",
    )
    data = r.json()["data"]
    assert [s["key"] for s in data["series"]] == ["reserves_ex_gold", "reserves_import_months"]
    assert data["series"][0]["latest"]["value"] == 459795912195.195
    assert data["series"][0]["latest"]["unit"] == "usd"
    assert data["series"][1]["latest"]["value"] == 15.5945460088131
    assert data["attribution"]["original_producers"][RMO] == "FMI, International Financial Statistics"
    # Un agrégat : la série existe, toutes ses cases sont vides à la source.
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/country/WLD", indicators="reserves_ex_gold")
    series = r.json()["data"]["series"][0]
    assert series["observations_with_value"] == 0
    assert series["latest"] is None and series["latest_unavailable_reason"] == "no_value_in_window"


def test_resources_are_served_when_NAMED_with_their_age(monkeypatch, loaded):
    r = _get(
        monkeypatch,
        loaded,
        "/api/v1/macro/world-bank/country/SAU",
        indicators="arable_land,resource_rents,oil_rents,freshwater_per_capita,water_stress",
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "world_bank_wdi"
    by_key = {s["key"]: s for s in body["data"]["series"]}
    assert list(by_key) == ["arable_land", "resource_rents", "oil_rents", "freshwater_per_capita", "water_stress"]
    # Les terres arables sont à jour (2024, publiée fin 2026) ; les rentes et
    # l'eau sont figées à la source et le DISENT.
    assert (by_key["arable_land"]["latest_lag_years"], by_key["arable_land"]["frozen_at_source"]) == (2, False)
    assert (by_key["resource_rents"]["latest"]["period"], by_key["resource_rents"]["latest_lag_years"]) == ("2021", 5)
    assert by_key["resource_rents"]["frozen_at_source"] is True
    assert by_key["oil_rents"]["frozen_at_source"] is True
    assert (by_key["water_stress"]["latest"]["value"], by_key["water_stress"]["frozen_at_source"]) == (974.1666667, True)
    assert body["data"]["attribution"]["original_producers"][STRESS] == "FAO, AQUASTAT"
    # Le défaut de la route ne bouge pas : le front écrirait le code brut.
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/country/SAU")
    assert [s["key"] for s in r.json()["data"]["series"]] == ["gdp_growth", "inflation", "population"]
    assert all(s["frozen_at_source"] is False for s in r.json()["data"]["series"])


def test_quarterly_debt_is_served_when_NAMED_with_its_own_citation(monkeypatch, loaded):
    r = _get(
        monkeypatch,
        loaded,
        "/api/v1/macro/world-bank/country/FRA",
        indicators="gov_debt_gross_qpsd,gov_debt_nonresident_qpsd,gov_external_debt_usd_qeds",
    )
    assert r.status_code == 200
    body = r.json()
    # Deux jeux ont répondu ; aucun n'est le WDI.
    assert body["source"] == "world_bank_qeds+world_bank_qpsd"
    data = body["data"]
    gross = data["series"][0]
    assert gross["frequency"] == "quarterly" and gross["source"] == "world_bank_qpsd"
    assert gross["latest"]["period"] == "2026Q2"
    assert gross["latest"]["date"] == "2026-06-30"
    assert gross["latest"]["value"] == 127.549079266486
    # Les trimestres dans l'ordre : l'ordre des chaînes est le bon.
    periods = [p["period"] for p in gross["points"]]
    assert periods == sorted(periods) and periods[0] == "2023Q1"
    # La part des non-résidents : la série existe, aucune valeur pour la France.
    nonres = data["series"][1]
    assert nonres["observations_with_value"] == 0 and nonres["latest"] is None
    assert data["series"][2]["latest"]["value"] == 2150813959905.6
    citations = data["attribution"]["citations"]
    assert "QPSD" in citations[QGROSS] and "QEDS" in citations[QEXT]
    assert all("CC BY 4.0" in c for c in citations.values())
    # `from_year` filtre aussi les trimestres.
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/country/FRA", indicators="gov_debt_gross_qpsd", from_year=2026)
    assert [p["period"] for p in r.json()["data"]["series"][0]["points"]] == ["2026Q1", "2026Q2"]


def test_annual_and_quarterly_are_NEVER_asked_in_the_same_call(monkeypatch, loaded):
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/country/FRA", indicators="inflation,gov_debt_gross_qpsd")
    assert r.status_code == 422 and "trimestriels" in r.json()["detail"]


def test_compare_of_a_quarterly_series_is_capped_at_SIX(monkeypatch, loaded):
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/compare", indicator="gov_debt_short_term_qpsd", countries="FRA,USA,JPN,DEU")
    body = r.json()
    assert body["source"] == "world_bank_qpsd"
    assert body["data"]["frequency"] == "quarterly"
    assert [s["latest"]["value"] for s in body["data"]["series"]][:3] == [
        20.2068842528912,
        21.3433120700698,
        25.9031711343689,
    ]
    assert "QPSD" in body["data"]["attribution"]["citation"]
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/compare", indicator=QGROSS, countries="FRA,USA,JPN,DEU,SAU,MYS,WLD")
    assert r.status_code == 422 and "6 au plus" in r.json()["detail"]


def test_a_null_is_served_null_with_its_reason(monkeypatch, loaded):
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/country/USA", indicators="inflation")
    series = r.json()["data"]["series"][0]
    last = series["points"][-1]
    assert last["period"] == "2025" and last["value"] is None
    assert last["unavailable_reason"] == "null_in_source"
    assert series["latest"]["period"] == "2024"


def test_compare_serves_several_entities_and_names_the_unknown(monkeypatch, loaded):
    r = _get(
        monkeypatch,
        loaded,
        "/api/v1/macro/world-bank/compare",
        indicator="population",
        countries="FRA;USA,HIC,XXX",
        from_year=2020,
    )
    data = r.json()["data"]
    assert [s["entity_code"] for s in data["series"]] == ["FRA", "USA", "HIC"]
    assert data["series"][2]["entity_kind"] == "aggregate"
    assert data["unknown_entities"] == ["XXX"]
    assert data["series"][0]["points"][0]["period"] == "2020"
    assert data["series"][0]["latest"]["value"] == 68997455.0


def test_empty_table_unknown_entity_and_out_of_scope(monkeypatch, loaded):
    empty = _factory()
    r = _get(monkeypatch, empty, "/api/v1/macro/world-bank/country/FRA")
    assert r.json() == {"source": "none", "data": None, "unavailable_reason": "no_rows"}
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/country/ZZZ")
    assert r.json()["unavailable_reason"] == "unknown_entity"
    r = _get(monkeypatch, loaded, "/api/v1/macro/world-bank/compare", indicator="GC.DOD.TOTL.GD.ZS", countries="FRA")
    assert r.status_code == 422 and "écarté" in r.json()["detail"]
    r = _get(
        monkeypatch, loaded, "/api/v1/macro/world-bank/compare", indicator="inflation", countries=",".join(f"A{i:02d}" for i in range(11))
    )
    assert r.status_code == 422


def test_ten_entities_over_66_years_fit_under_the_MCP_ceiling():
    """Pire cas servi : 10 entités × 66 ans, un point COMPLET par valeur."""
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    class Row:
        def __init__(self, year):
            self.period = str(year)
            self.value_date = date(year, 12, 31)
            self.value = 35977838.123456789 if year % 7 else None
            self.unavailable_reason = None if year % 7 else "null_in_source"
            self.unit = "persons"
            self.frequency = "annual"
            self.source = "world_bank_wdi"
            self.source_last_updated = date(2026, 12, 16)
            self.captured_on = date(2026, 12, 28)

    rows = [Row(y) for y in range(1960, 2026 + 10)]  # dix ans de marge
    series = [
        wdi.serve_series(POP, {"code": f"C{i:02d}", "name": "Nom de pays assez long, test", "kind": "country"}, rows)
        for i in range(wdi.MAX_COMPARE_ENTITIES)
    ]
    body = {"source": "world_bank_wdi", "data": {"series": series, "attribution": wdi.attribution(POP)}}
    size = len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
    assert size < PAYLOAD_LIMIT_BYTES, size


def _quarter_rows(unit: str, source: str, quarters: int):
    class Row:
        def __init__(self, i):
            year, q = 1995 + i // 4, i % 4 + 1
            self.period = f"{year}Q{q}"
            self.value_date = wdi.period_date(self.period)
            self.value = 2150813959905.612345 if i % 7 else None
            self.unavailable_reason = None if i % 7 else "null_in_source"
            self.unit = unit
            self.frequency = "quarterly"
            self.source = source
            self.source_last_updated = date(2026, 11, 13)
            self.captured_on = date(2027, 1, 6)

    return [Row(i) for i in range(quarters)]


def test_SIX_entities_of_a_quarterly_series_fit_under_the_MCP_ceiling():
    """126 trimestres mesurés (1995Q1 → 2026Q2), plus quatre ans de marge."""
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    rows = _quarter_rows("percent_of_gdp", "world_bank_qpsd", 126 + 16)
    series = [
        wdi.serve_series(QGROSS, {"code": f"C{i:02d}", "name": "Nom de pays assez long, test", "kind": "country"}, rows)
        for i in range(wdi.max_compare_entities(QGROSS))
    ]
    body = {"source": "world_bank_qpsd", "data": {"series": series, "attribution": wdi.attribution(QGROSS)}}
    size = len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
    assert size < PAYLOAD_LIMIT_BYTES, size


def test_one_entity_with_ALL_quarterly_series_fits_under_the_MCP_ceiling():
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    entity = {"code": "C00", "name": "Nom de pays assez long, test", "kind": "country"}
    series = [
        wdi.serve_series(code, entity, _quarter_rows(wdi.INDICATORS[code]["unit"], "world_bank_qpsd", 126 + 16))
        for code in QUARTERLY
    ]
    body = {"source": "world_bank_qeds+world_bank_qpsd", "data": {"entity": entity, "series": series}}
    size = len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
    assert size < PAYLOAD_LIMIT_BYTES, size


def test_one_entity_with_ALL_indicators_fits_under_the_MCP_ceiling():
    """Les dix ANNUELS demandés d'un coup sur un pays : pire cas, 76 ans
    chacun. Les trimestriels ne se demandent pas avec eux (422)."""
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    class Row:
        def __init__(self, year, unit):
            self.period = str(year)
            self.value_date = date(year, 12, 31)
            self.value = 3598207915.123456789 if year % 7 else None
            self.unavailable_reason = None if year % 7 else "null_in_source"
            self.unit = unit
            self.frequency = "annual"
            self.source = "world_bank_wdi"
            self.source_last_updated = date(2026, 12, 16)
            self.captured_on = date(2026, 12, 28)

    entity = {"code": "C00", "name": "Nom de pays assez long, test", "kind": "country"}
    series = [
        wdi.serve_series(code, entity, [Row(y, spec["unit"]) for y in range(1960, 2036)])
        for code, spec in wdi.INDICATORS.items()
        if wdi.frequency(code) == "annual"
    ]
    body = {"source": "world_bank_wdi", "data": {"entity": entity, "series": series}}
    size = len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
    assert size < PAYLOAD_LIMIT_BYTES, size


def test_the_tools_relay_the_routes(monkeypatch):
    import app.mcp_tools_data as module

    calls: list = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-wdi")
    module.register_discovery(server)
    asyncio.run(server.call_tool("macro_world_bank_country", {"code": "FRA"}))
    asyncio.run(
        server.call_tool(
            "macro_world_bank_compare",
            {"indicator": "inflation", "countries": "FRA,SAU", "from_year": 2000},
        )
    )
    assert calls[0] == ("/api/v1/macro/world-bank/country/FRA", None)
    assert calls[1] == (
        "/api/v1/macro/world-bank/compare",
        {"indicator": "inflation", "countries": "FRA,SAU", "from_year": 2000},
    )


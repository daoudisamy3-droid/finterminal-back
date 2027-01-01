"""R149-1, R149-2 et R149-3 / P25 — FMI, budget, dette, réserves, or et
dépenses par fonction des États.

Hors réseau. Les réponses sont de VRAIES réponses du FMI enregistrées le
2027-01-01, réduites par la clé de la requête (WEO : France, Inde, Bangladesh ;
GDD : France, Japon ; IL : États-Unis, Allemagne, Israël, Iran ; COFOG :
France, Afrique du Sud, Inde) —
`tests/fixtures/imf_fiscal/`. La base est un vrai
moteur SQLite.
"""

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.database import Base
from app.db.models import ImfFiscalBreak, ImfFiscalFlag, ImfFiscalSeries, ImfFiscalValue
from app.routes import imf_fiscal as route
from app.services import imf_fiscal as imf
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_imf_fiscal as job

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "imf_fiscal"
TODAY = date(2027, 1, 1)


FIXTURES = {
    imf.DATASET_WEO: "weo_FRA_IND_BGD.xml",
    imf.DATASET_GDD: "gdd_FRA_JPN.xml",
    imf.DATASET_IL: "il_USA_DEU_ISR_IRN.xml",
    imf.DATASET_COFOG: "cofog_FRA_ZAF_IND.xml",
}
IL_SERIES = 16  # 4 clés × 4 pays
COFOG_SERIES = 22  # 11 codes × France et Afrique du Sud ; l'Inde est servie VIDE


def _parse(name: str, dataset: str):
    return imf.parse((FIX / name).read_bytes(), dataset)


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _reader(overrides: dict | None = None):
    async def read(dataset: str) -> imf.ImfRead:
        if overrides and dataset in overrides:
            value = overrides[dataset]
            if isinstance(value, Exception):
                raise value
            return value
        name = FIXTURES[dataset]
        edition, series = _parse(name, dataset)
        return imf.ImfRead(dataset=dataset, url=imf.flow_url(dataset), edition=edition, series=series)

    return read


def _run(factory, read, today=TODAY, monkeypatch=None) -> int:
    return asyncio.run(job.run(session_factory=factory, read=read, today=today, dry_run=False))


@pytest.fixture(autouse=True)
def _small_floors(monkeypatch):
    # Les fixtures portent 3, 2, 4 et 3 pays : les planchers de production
    # (200, 55, 140, 270) sont testés à part, sur leur propre refus.
    monkeypatch.setattr(job, "MIN_SERIES", {imf.DATASET_WEO: 10, imf.DATASET_GDD: 3, imf.DATASET_IL: 12,
                                            imf.DATASET_COFOG: 20})


# --- La frontière observé / estimation ---------------------------------------


def test_a_calendar_year_frontier_splits_published_from_estimate():
    assert imf.estimate_status(2025, "2025") == (False, None)
    assert imf.estimate_status(2026, "2025") == (True, None)
    assert imf.estimate_status(1980, "2025") == (False, None)


def test_a_fiscal_year_frontier_decides_only_outside_its_two_years():
    """Bangladesh FY(t-1/t) = CY(t), Iran FY(t/t+1) = CY(t) : seules les bornes
    hors de l'exercice sont vraies pour les deux conventions."""
    assert imf.estimate_status(2023, "FY2024/25") == (False, None)
    assert imf.estimate_status(2024, "FY2024/25") == (None, imf.REASON_FY_STRADDLES)
    assert imf.estimate_status(2025, "FY2024/25") == (None, imf.REASON_FY_STRADDLES)
    assert imf.estimate_status(2026, "FY2024/25") == (True, None)
    assert imf.estimate_status(2000, "FY1999/00") == (None, imf.REASON_FY_STRADDLES)
    assert imf.estimate_status(2001, "FY1999/00") == (True, None)


def test_no_frontier_is_never_read_as_published():
    assert imf.estimate_status(2024, None) == (None, imf.REASON_NOT_MARKED)
    assert imf.estimate_status(2024, "vers 2025") == (None, imf.REASON_UNREADABLE)


# --- Le lecteur, sur les réponses réelles ------------------------------------


def test_the_frontier_is_read_from_the_GROUP_not_the_series():
    """R149 ne lisait que les séries et l'a crue absente : elle est dans `Group`."""
    edition, series = _parse("weo_FRA_IND_BGD.xml", imf.DATASET_WEO)
    assert edition.date() == date(2026, 10, 13)
    by = {(s.country, s.indicator): s for s in series}
    assert len(series) == 16  # 6 grandeurs × 3 pays, sans dette nette en Inde ni au Bangladesh
    assert by[("FRA", "GGXWDG_NGDP")].latest_actual == "2025"
    assert by[("IND", "GGXWDG_NGDP")].latest_actual == "FY2024/25"
    assert by[("BGD", "GGXWDG_NGDP")].latest_actual == "FY2025/26"
    assert by[("IND", "GGX_NGDP")].reporting_year == "April/March"
    # Valeur connue (R113, R149) : dette brute de la France en 1980.
    assert by[("FRA", "GGXWDG_NGDP")].values[1980] == 21.300088
    assert by[("FRA", "GGXWDG_NGDP")].values[2025] == 115.534073
    assert max(by[("FRA", "GGXWDG_NGDP")].values) == 2031


def test_the_gdd_carries_no_frontier_and_stops_at_the_last_year_received():
    edition, series = _parse("gdd_FRA_JPN.xml", imf.DATASET_GDD)
    assert edition.date() == date(2025, 9, 17)
    assert {s.latest_actual for s in series} == {None}
    by = {(s.country, s.indicator): s for s in series}
    assert min(by[("FRA", "FL_S1311MIXED_POGDP_PT")].values) == 1950
    assert by[("JPN", "FL_S13_POGDP_PT")].values[2024] == 236.659529
    assert max(by[("JPN", "FL_S13_POGDP_PT")].values) == 2024


def test_a_broken_answer_is_refused_not_guessed():
    with pytest.raises(imf.ImfFormatError):
        imf.parse(b"<pas du xml", imf.DATASET_WEO)


def test_the_panel_is_the_one_fixed_by_the_rule_of_r149():
    gel = json.loads((ROOT / "docs" / "phase0" / "etats-budget-dette.json").read_text(encoding="utf-8"))
    assert imf.PANEL == tuple(p["iso3"] for p in gel["panel"]["pays"])


def test_one_request_per_flow_with_the_whole_panel_in_the_key():
    url = imf.flow_url(imf.DATASET_WEO)
    assert url.count("api.imf.org") == 1
    assert "+".join(imf.PANEL) in url
    assert url.endswith(".GGR_NGDP+GGX_NGDP+GGXCNL_NGDP+GGXONLB_NGDP+GGXWDG_NGDP+GGXWDN_NGDP.A")


# --- Le job -------------------------------------------------------------------


def _count(factory, model) -> int:
    async def read():
        async with factory() as session:
            return len(list((await session.execute(select(model))).scalars()))

    return asyncio.run(read())


def test_the_job_writes_series_and_values_then_a_rerun_rewrites_nothing():
    factory = _factory()
    assert _run(factory, _reader()) == job.EXIT_OK
    assert _count(factory, ImfFiscalSeries) == 20 + IL_SERIES + COFOG_SERIES
    first = _count(factory, ImfFiscalValue)
    assert first == sum(len(s.values) for d, n in FIXTURES.items() for s in _parse(n, d)[1])
    assert _run(factory, _reader(), today=date(2027, 1, 8)) == job.EXIT_OK
    assert _count(factory, ImfFiscalValue) == first

    async def read():
        async with factory() as session:
            s = (await session.execute(select(ImfFiscalSeries).where(
                ImfFiscalSeries.country == "FRA", ImfFiscalSeries.indicator == "GGXWDG_NGDP"))).scalar_one()
            v = (await session.execute(select(ImfFiscalValue).where(
                ImfFiscalValue.country == "FRA", ImfFiscalValue.indicator == "GGXWDG_NGDP",
                ImfFiscalValue.year == 2025))).scalar_one()
            return s, v

    s, v = asyncio.run(read())
    assert s.checked_on == date(2027, 1, 8)  # la vérification avance
    assert v.captured_on == TODAY  # la valeur inchangée, non


def test_a_revised_value_is_updated_and_dated_never_deleted():
    factory = _factory()
    assert _run(factory, _reader()) == job.EXIT_OK
    edition, series = _parse("weo_FRA_IND_BGD.xml", imf.DATASET_WEO)
    fra = next(s for s in series if (s.country, s.indicator) == ("FRA", "GGXWDG_NGDP"))
    fra.values[2025] = 116.0
    del fra.values[1980]  # absente de l'édition suivante : reste en base
    revised = imf.ImfRead("weo", imf.flow_url("weo"), edition, series)
    assert _run(factory, _reader({"weo": revised}), today=date(2027, 4, 20)) == job.EXIT_OK

    async def read(year):
        async with factory() as session:
            return (await session.execute(select(ImfFiscalValue).where(
                ImfFiscalValue.country == "FRA", ImfFiscalValue.indicator == "GGXWDG_NGDP",
                ImfFiscalValue.year == year))).scalar_one()

    v2025 = asyncio.run(read(2025))
    assert (v2025.value, v2025.captured_on) == (116.0, date(2027, 4, 20))
    assert asyncio.run(read(1980)).value == 21.300088


def test_a_dead_or_truncated_flow_writes_nothing_for_it_and_exits_1(monkeypatch):
    factory = _factory()
    import httpx

    code = _run(factory, _reader({"weo": httpx.ConnectError("refusé")}))
    assert code == job.EXIT_FAILED
    assert _count(factory, ImfFiscalSeries) == 4 + IL_SERIES + COFOG_SERIES  # tout sauf le WEO
    monkeypatch.setattr(job, "MIN_SERIES", {imf.DATASET_WEO: 200, imf.DATASET_GDD: 55, imf.DATASET_IL: 140,
                                            imf.DATASET_COFOG: 270})
    factory = _factory()
    assert _run(factory, _reader()) == job.EXIT_FAILED
    assert _count(factory, ImfFiscalSeries) == 0


def test_no_database_is_exit_3():
    assert asyncio.run(job.run(session_factory=None, read=_reader(), today=TODAY, dry_run=False)) == 3


def test_the_job_is_weekly_between_its_two_thresholds():
    j = JOBS["imf_fiscal"]
    assert j.steps == (("scripts.refresh_imf_fiscal",),)
    widest = max_interval_between_runs(j.cron).days
    assert j.min_interval_days < widest < FRESHNESS_MAX_AGE_DAYS["imf_fiscal"]


# --- La route -----------------------------------------------------------------


def _loaded():
    factory = _factory()
    assert _run(factory, _reader()) == job.EXIT_OK
    return factory


def _get(monkeypatch, factory, path, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(route, "today_utc", lambda: TODAY)
    app = FastAPI()
    app.include_router(route.router)
    with TestClient(app) as client:
        return client.get(path, params=params)


def test_a_country_says_which_years_are_imf_estimates(monkeypatch):
    r = _get(monkeypatch, _loaded(), "/api/v1/macro/states/fiscal/fra")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "imf"
    data = body["data"]
    assert data["country"] == "FRA" and data["stale"] is False and data["checked_on"] == "2027-01-01"
    series = {s["indicator"]: s for s in data["series"]}
    debt = series["GGXWDG_NGDP"]
    assert (debt["unit"], debt["latest_actual"], debt["edition"][:10]) == ("percent_of_gdp", "2025", "2026-10-13")
    points = {p["year"]: p for p in debt["points"]}
    assert points[2025] == {"year": 2025, "value": 115.534073, "estimate": False}
    assert points[2026] == {"year": 2026, "value": 118.458123, "estimate": True}
    gdd = {p["year"]: p for p in series["FL_S13_POGDP_PT"]["points"]}
    assert gdd[2024] == {"year": 2024, "value": 113.107982, "estimate": None,
                         "estimate_reason": "not_marked_by_source"}
    assert data["missing_indicators"] == []
    assert len(r.content) < 204_800


def test_a_fiscal_year_country_keeps_its_two_straddled_years_undecided(monkeypatch):
    data = _get(monkeypatch, _loaded(), "/api/v1/macro/states/fiscal/IND").json()["data"]
    series = {s["indicator"]: s for s in data["series"]}
    points = {p["year"]: p for p in series["GGXWDG_NGDP"]["points"]}
    assert points[2023]["estimate"] is False
    assert points[2024]["estimate"] is None and points[2024]["estimate_reason"] == "fiscal_year_straddles"
    assert points[2026]["estimate"] is True
    missing = {m["indicator"] for m in data["missing_indicators"]}
    # L'Inde n'a ni dette nette au WEO, ni série GDD dans la fixture.
    assert missing == {"GGXWDN_NGDP", "FL_S13_POGDP_PT", "FL_S1311MIXED_POGDP_PT"}


def test_compare_defaults_to_the_most_common_frontier_and_names_absences(monkeypatch):
    data = _get(monkeypatch, _loaded(), "/api/v1/macro/states/fiscal",
                indicator="GGXWDG_NGDP").json()["data"]
    assert data["year"] == 2025 and data["year_rule"]
    rows = {c["country"]: c for c in data["countries"]}
    assert len(rows) == 40 and data["countries_with_value"] == 3
    assert rows["FRA"]["value"] == 115.534073 and rows["FRA"]["estimate"] is False
    assert rows["IND"]["estimate"] is None  # 2025 est à cheval sur FY2024/25
    assert rows["BGD"]["estimate"] is None  # et sur FY2025/26
    assert rows["USA"] == {"country": "USA", "latest_actual": None, "year": 2025, "value": None,
                           "estimate": None, "absent_reason": "not_published_by_source"}


def test_compare_on_the_gdd_defaults_to_its_last_year(monkeypatch):
    data = _get(monkeypatch, _loaded(), "/api/v1/macro/states/fiscal",
                indicator="FL_S13_POGDP_PT").json()["data"]
    assert data["year"] == 2024 and data["countries_with_value"] == 2


def test_a_country_outside_the_panel_is_404_and_names_the_panel(monkeypatch):
    r = _get(monkeypatch, _loaded(), "/api/v1/macro/states/fiscal/PRT")
    assert r.status_code == 404 and "FRA" in r.json()["detail"]


def test_empty_and_unreachable_stores_are_named(monkeypatch):
    assert _get(monkeypatch, _factory(), "/api/v1/macro/states/fiscal/FRA").json()[
        "unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None, "/api/v1/macro/states/fiscal",
                indicator="GGR_NGDP").json()["unavailable_reason"] == "store_unreachable"


def test_an_unknown_indicator_is_422(monkeypatch):
    r = _get(monkeypatch, _factory(), "/api/v1/macro/states/fiscal", indicator="NGDP")
    assert r.status_code == 422


# --- L'outil MCP --------------------------------------------------------------


def test_the_mcp_tool_relays_to_one_route_or_the_other(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "imf", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("macro_states_fiscal", {"country": "FRA"}))
    asyncio.run(server.call_tool("macro_states_fiscal", {"indicator": "GGR_NGDP", "year": 2024}))
    assert seen == [
        ("/api/v1/macro/states/fiscal/FRA", None),
        ("/api/v1/macro/states/fiscal", {"indicator": "GGR_NGDP", "year": 2024}),
    ]


# --- R149-2 : réserves et or (flux IL) ---------------------------------------


def test_il_is_one_request_with_every_unit_left_open():
    url = imf.flow_url(imf.DATASET_IL)
    assert "IMF.STA,IL" in url and "+".join(imf.PANEL) in url
    # Dimension d'unité vide : la valeur de l'or n'existe qu'en DTS, les
    # réserves totales en DTS ET en dollars (mesuré le 2027-01-01).
    assert url.endswith(".RGV_REVS+RGOLDMV_REVS+TRGMV_REVS..A")


def test_il_keeps_each_unit_apart_and_reads_the_series_breaks():
    edition, series = _parse("il_USA_DEU_ISR_IRN.xml", imf.DATASET_IL)
    assert edition.date() == date(2026, 12, 31)
    by = {(s.country, s.indicator): s for s in series}
    assert len(series) == IL_SERIES
    assert {k for _, k in by} == set(imf.RESERVE_INDICATORS)
    # L'or est servi EN ONCES malgré SCALE=6 : 261 498 926 onces, 8 133,5 t.
    assert by[("USA", "RGV_REVS.FTO")].values[2025] == 261498926.26
    # Ruptures publiées (STATUS="B") : l'Allemagne en 1959 et à l'euro.
    assert by[("DEU", "TRGMV_REVS.XDR")].breaks == [1959, 1999]
    assert by[("ISR", "TRGMV_REVS.USD")].breaks == [1997]
    assert by[("USA", "TRGMV_REVS.XDR")].breaks == []
    # Aucune frontière d'estimation dans IL.
    assert {s.latest_actual for s in series} == {None}


def test_the_gold_concords_with_a_served_price_at_the_imfs_own_rate():
    """Test S23 : l'or en tonnes et en valeur concorde avec un cours servi.

    Cours de référence : Pink Sheet de la Banque mondiale, moyenne de
    décembre 2025, 4 309 $ l'once (MCP `commodities_pink_sheet_series`,
    figé dans `docs/phase0/etats-reserves-or.json`). Tolérance fixée avant la
    mesure : 5 %."""
    _, series = _parse("il_USA_DEU_ISR_IRN.xml", imf.DATASET_IL)
    by = {(s.country, s.indicator): s for s in series}
    usa = imf.reserves_year({k: by[("USA", k)].values.get(2025) for k in imf.RESERVE_INDICATORS})
    assert usa["gold_tonnes"] == pytest.approx(8133.5, abs=0.1)
    assert usa["implied_gold_price_xdr_per_ounce"] == 3189.33
    assert usa["usd_per_xdr"] == pytest.approx(1.369503, abs=1e-6)
    gel = json.loads((ROOT / "docs" / "phase0" / "etats-reserves-or.json").read_text(encoding="utf-8"))
    reference = gel["cours_reference"]["usd_par_once"]
    assert reference == 4309.0
    assert abs(usa["implied_gold_price_usd_per_ounce"] / reference - 1) <= 0.05
    assert usa["gold_share_of_reserves"] == pytest.approx(0.8244, abs=1e-4)


def test_a_zero_denominator_is_null_never_zero():
    """Israël 1952 : or 0, réserves 0 — une part indéfinie, pas 0 %."""
    point = imf.reserves_year({"RGV_REVS.FTO": 0.0, "RGOLDMV_REVS.XDR": 0.0,
                               "TRGMV_REVS.XDR": 0.0, "TRGMV_REVS.USD": 0.0})
    assert point["gold_tonnes"] == 0.0  # 0 est une mesure
    assert point["gold_share_of_reserves"] is None
    assert point["usd_per_xdr"] is None and point["implied_gold_price_usd_per_ounce"] is None
    assert imf.reserves_year({})["gold_tonnes"] is None


def test_the_job_writes_the_breaks_and_rewrites_them_on_each_read():
    factory = _loaded()
    assert _count(factory, ImfFiscalBreak) == 6  # DEU 1959 et 1999, ISR 1997, en DTS et en USD
    assert _run(factory, _reader(), today=date(2027, 1, 8)) == job.EXIT_OK
    assert _count(factory, ImfFiscalBreak) == 6


def test_the_fiscal_country_route_does_not_leak_the_reserves(monkeypatch):
    # Les États-Unis n'ont que des séries IL dans les fixtures : sans le filtre
    # sur le jeu, la route budgétaire les aurait trouvées et servies à vide.
    body = _get(monkeypatch, _loaded(), "/api/v1/macro/states/fiscal/USA").json()
    assert body["unavailable_reason"] == "no_rows"
    fra = _get(monkeypatch, _loaded(), "/api/v1/macro/states/fiscal/FRA").json()["data"]
    assert {s["dataset"] for s in fra["series"]} == {"weo", "gdd"}


def test_a_country_serves_its_reserves_year_by_year(monkeypatch):
    r = _get(monkeypatch, _loaded(), "/api/v1/macro/states/reserves/deu")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "imf"
    data = body["data"]
    assert data["country"] == "DEU" and data["stale"] is False
    assert data["estimate"] is None and data["estimate_reason"] == "not_marked_by_source"
    assert data["attribution"] == imf.ATTRIBUTION_RESERVES
    points = {p["year"]: p for p in data["points"]}
    assert points[1950]["year"] == 1950 and points[2025]["gold_tonnes"] == pytest.approx(3350.3, abs=0.1)
    assert points[1999]["series_break"] == ["TRGMV_REVS.USD", "TRGMV_REVS.XDR"]
    assert "series_break" not in points[2000]
    assert [i["unit"] for i in data["indicators"]] == ["troy_ounces", "xdr", "xdr", "usd"]
    assert len(r.content) < 60_000  # critère C6


def test_a_country_whose_gold_stopped_keeps_nulls_not_zeros(monkeypatch):
    data = _get(monkeypatch, _loaded(), "/api/v1/macro/states/reserves/ISR").json()["data"]
    points = {p["year"]: p for p in data["points"]}
    assert points[2025]["gold_tonnes"] is None and points[2025]["gold_share_of_reserves"] is None
    assert points[2025]["total_reserves_usd"] == pytest.approx(229486904238.8851)
    assert points[1952]["gold_share_of_reserves"] is None  # 0 / 0


def test_compare_defaults_to_the_most_common_last_year_and_names_absences(monkeypatch):
    data = _get(monkeypatch, _loaded(), "/api/v1/macro/states/reserves").json()["data"]
    assert data["year"] == 2025 and data["year_rule"]
    rows = {c["country"]: c for c in data["countries"]}
    assert len(rows) == 40 and data["countries_with_value"] == 3
    assert rows["USA"]["implied_gold_price_usd_per_ounce"] == 4367.8
    assert rows["IRN"]["absent_reason"] == "not_published_by_source"
    assert rows["IRN"]["last_year_published"] == 1982
    assert rows["FRA"]["last_year_published"] is None  # hors fixture
    past = _get(monkeypatch, _loaded(), "/api/v1/macro/states/reserves", year=1999).json()["data"]
    assert past["year_rule"] is None
    assert {c["country"]: c for c in past["countries"]}["DEU"]["series_break"] == [
        "TRGMV_REVS.USD", "TRGMV_REVS.XDR"]


def test_reserves_empty_unreachable_and_outside_the_panel(monkeypatch):
    assert _get(monkeypatch, _factory(), "/api/v1/macro/states/reserves/FRA").json()[
        "unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None, "/api/v1/macro/states/reserves").json()[
        "unavailable_reason"] == "store_unreachable"
    assert _get(monkeypatch, _factory(), "/api/v1/macro/states/reserves/PRT").status_code == 404


def test_the_reserves_mcp_tool_relays_to_one_route_or_the_other(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "imf", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("macro_states_reserves", {"country": "CHN"}))
    asyncio.run(server.call_tool("macro_states_reserves", {"year": 2020}))
    asyncio.run(server.call_tool("macro_states_reserves", {}))
    assert seen == [
        ("/api/v1/macro/states/reserves/CHN", None),
        ("/api/v1/macro/states/reserves", {"year": 2020}),
        ("/api/v1/macro/states/reserves", None),
    ]


# --- R149-3 : dépenses par fonction (flux GFS COFOG) --------------------------


def test_cofog_is_one_request_for_ten_functions_and_their_total():
    url = imf.flow_url(imf.DATASET_COFOG)
    assert "IMF.STA,GFS_COFOG" in url and "+".join(imf.PANEL) in url
    # Six dimensions : une clé de cinq rend un jeu VIDE en 200 (mesuré).
    assert url.endswith(".S13.G2MF.GF01_T+GF02_T+GF03_T+GF04_T+GF05_T+GF06_T+GF07_T+GF08_T"
                        "+GF09_T+GF10_T+TOTOUT_T.POGDP_PT.A")


def test_cofog_reads_values_and_the_published_marking_of_each_year():
    edition, series = _parse("cofog_FRA_ZAF_IND.xml", imf.DATASET_COFOG)
    assert edition.date() == date(2027, 1, 1)
    assert len(series) == COFOG_SERIES
    # L'Inde est servie, mais sans une seule valeur : aucune série n'est gardée.
    assert {s.country for s in series} == {"FRA", "ZAF"}
    by = {(s.country, s.indicator): s for s in series}
    assert by[("FRA", "GF10_T")].values[2023] == pytest.approx(23.2468, abs=1e-4)
    # Marquage tel que publié : « P » sur toute la France, « A » puis « P » en Afrique du Sud.
    assert {f for s in series if s.country == "FRA" for f in s.flags.values()} == {("P", "AC")}
    assert by[("ZAF", "TOTOUT_T")].flags[2022] == ("A", "AC")
    assert by[("ZAF", "TOTOUT_T")].flags[2023] == ("P", "AC")
    assert {s.latest_actual for s in series} == {None}  # aucune frontière


def test_the_sum_of_ten_functions_is_served_only_when_all_ten_are():
    """Afrique du Sud 2006 : la défense manque. Une somme de neuf passerait pour un total."""
    _, series = _parse("cofog_FRA_ZAF_IND.xml", imf.DATASET_COFOG)
    by = {(s.country, s.indicator): s for s in series}

    def year(country, y):
        return imf.spending_year({k: by[(country, k)].values.get(y) for k in imf.SPENDING_INDICATORS
                                  if by[(country, k)].values.get(y) is not None})

    zaf_2006 = year("ZAF", 2006)
    assert zaf_2006["functions"]["GF02_T"] is None
    assert zaf_2006["sum_of_functions"] is None and zaf_2006["gap_sum_minus_total"] is None
    assert zaf_2006["sum_matches_total"] is None
    assert zaf_2006["total_outlays"] == pytest.approx(30.5657, abs=1e-4)
    # La somme recompose le total du même flux, à l'arrondi près…
    fra = year("FRA", 2023)
    assert fra["sum_matches_total"] is True and fra["gap_sum_minus_total"] == 0.0
    assert str(fra["gap_sum_minus_total"]) == "0.0"  # jamais « -0.0 »
    # … sauf quand elle ne le recompose pas : l'écart est servi, jamais corrigé.
    zaf_1996 = year("ZAF", 1996)
    assert zaf_1996["gap_sum_minus_total"] == pytest.approx(-2.9253, abs=1e-4)
    assert zaf_1996["sum_matches_total"] is False
    assert zaf_1996["total_outlays"] == pytest.approx(33.2061, abs=1e-4)


def test_the_job_writes_the_marking_and_rewrites_it_on_each_read():
    factory = _loaded()
    flags = _count(factory, ImfFiscalFlag)
    assert flags == sum(len(s.values) for s in _parse("cofog_FRA_ZAF_IND.xml", imf.DATASET_COFOG)[1]) == 628
    assert _run(factory, _reader(), today=date(2027, 1, 8)) == job.EXIT_OK
    assert _count(factory, ImfFiscalFlag) == flags


def test_a_country_serves_its_spending_year_by_year(monkeypatch):
    r = _get(monkeypatch, _loaded(), "/api/v1/macro/states/spending/zaf")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "imf"
    data = body["data"]
    assert data["country"] == "ZAF" and data["stale"] is False and data["unit"] == "percent_of_gdp"
    assert data["estimate"] is None and data["estimate_reason"] == "not_marked_by_source"
    assert data["attribution"] == imf.ATTRIBUTION_SPENDING
    assert data["labels"]["GF07_T"] == "Santé"
    points = {p["year"]: p for p in data["points"]}
    assert min(points) == 1996 and max(points) == 2024
    assert points[2022]["nature_of_data"] == "A" and points[2023]["nature_of_data"] == "P"
    assert points[2022]["recording_basis"] == "AC"
    assert points[2022]["sum_matches_total"] is True
    assert points[2006]["sum_of_functions"] is None
    assert points[1996]["sum_matches_total"] is False
    assert len(r.content) < 60_000  # critère C5


def test_a_country_without_a_single_value_names_each_absence(monkeypatch):
    data = _get(monkeypatch, _loaded(), "/api/v1/macro/states/spending/IND").json()["data"]
    assert data["points"] == []
    assert {i["absent_reason"] for i in data["indicators"]} == {"not_published_by_source"}
    assert len(data["indicators"]) == 11


def test_spending_compare_defaults_to_the_most_common_last_year(monkeypatch):
    data = _get(monkeypatch, _loaded(), "/api/v1/macro/states/spending").json()["data"]
    # France 2023, Afrique du Sud 2024 : égalité, la plus récente l'emporte.
    assert data["year"] == 2024 and data["year_rule"]
    assert {c["country"]: c for c in data["countries"]}["FRA"]["last_year_published"] == 2023
    past = _get(monkeypatch, _loaded(), "/api/v1/macro/states/spending", year=2022).json()["data"]
    assert past["year_rule"] is None and past["countries_with_value"] == 2
    rows = {c["country"]: c for c in past["countries"]}
    assert len(rows) == 40
    assert rows["FRA"]["functions"]["GF10_T"] == pytest.approx(23.8143, abs=1e-4)
    assert rows["FRA"]["nature_of_data"] == "P"
    assert rows["IND"]["absent_reason"] == "not_published_by_source"
    assert rows["IND"]["total_outlays"] is None and rows["IND"]["sum_of_functions"] is None
    assert rows["IND"]["last_year_published"] is None


def test_spending_empty_unreachable_and_outside_the_panel(monkeypatch):
    assert _get(monkeypatch, _factory(), "/api/v1/macro/states/spending/FRA").json()[
        "unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None, "/api/v1/macro/states/spending").json()[
        "unavailable_reason"] == "store_unreachable"
    assert _get(monkeypatch, _factory(), "/api/v1/macro/states/spending/PRT").status_code == 404


def test_the_fiscal_routes_do_not_leak_the_spending(monkeypatch):
    fra = _get(monkeypatch, _loaded(), "/api/v1/macro/states/fiscal/FRA").json()["data"]
    assert {s["dataset"] for s in fra["series"]} == {"weo", "gdd"}
    # L'Afrique du Sud n'a que des séries COFOG dans les fixtures.
    assert _get(monkeypatch, _loaded(), "/api/v1/macro/states/reserves/ZAF").json()[
        "unavailable_reason"] == "no_rows"


def test_the_spending_mcp_tool_relays_to_one_route_or_the_other(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "imf", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("macro_states_spending", {"country": "ZAF"}))
    asyncio.run(server.call_tool("macro_states_spending", {"year": 2022}))
    asyncio.run(server.call_tool("macro_states_spending", {}))
    assert seen == [
        ("/api/v1/macro/states/spending/ZAF", None),
        ("/api/v1/macro/states/spending", {"year": 2022}),
        ("/api/v1/macro/states/spending", None),
    ]

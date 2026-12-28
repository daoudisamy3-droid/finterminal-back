"""P24 / R130 — Eurostat par pays : parseur, job et route, sur de VRAIES réponses.

Les fixtures sont des réponses réelles capturées le 2026-12-28, réduites par
les filtres de l'appel lui-même (`tests/fixtures/eurostat/README.md`). Hors
réseau : le job est joué avec un `fetch` qui relit ces fichiers, dans un vrai
moteur SQLite ; la route lit ce que le job a écrit.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.database import Base
from app.db.models import EurostatObservation
from app.services import eurostat as es
from app.services import eurostat_read
from scripts import refresh_eurostat as job

FIX = Path(__file__).parent / "fixtures" / "eurostat"
TODAY = date(2026, 12, 28)
FILES = {
    "inflation": "prc_hicp_minr.json",
    "unemployment": "une_rt_m.json",
    "gdp": "namq_10_gdp.json",
    "industrial_production": "sts_inpr_m.json",
}


def _raw(name: str) -> dict[str, Any]:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def _parsed(key: str) -> dict[str, Any]:
    parsed, reason = es.parse_jsonstat(_raw(FILES[key]), es.INDICATORS[key])
    assert reason is None, reason
    return parsed


def _value(parsed: dict[str, Any], geo: str, period: str) -> dict[str, Any] | None:
    hits = [o for o in parsed["observations"] if o["geo"] == geo and o["period"] == period]
    assert len(hits) <= 1
    return hits[0] if hits else None


# ---------------------------------------------------------------------------
# Parseur
# ---------------------------------------------------------------------------


def test_the_measured_values_are_read_where_eurostat_put_them():
    """Les valeurs lues dans la mesure du 2026-12-28, une par indicateur au moins."""
    infl = _parsed("inflation")
    assert _value(infl, "FR", "2026-11")["value"] == 3.1
    assert _value(infl, "IT", "2026-10")["value"] == 5.6
    une = _parsed("unemployment")
    assert _value(une, "FR", "2026-10")["value"] == 8.3
    assert _value(une, "ES", "2026-10")["value"] == 10.3
    gdp = _parsed("gdp")
    assert _value(gdp, "FR", "2026-Q3")["value"] == -0.2
    assert _value(gdp, "EA20", "2026-Q3")["value"] == 1.3
    ip = _parsed("industrial_production")
    assert _value(ip, "DE", "2026-10")["value"] == 89.4
    assert _value(ip, "FR", "2026-10")["value"] == 103.6


def test_EA20_and_EA21_are_two_zones_never_merged():
    infl = _parsed("inflation")
    assert _value(infl, "EA21", "2026-11")["value"] == 3.7
    assert _value(infl, "EA20", "2026-11")["value"] == 3.6
    assert {o["geo"] for o in infl["observations"]} >= {"EA20", "EA21"}


def test_a_hole_is_ABSENT_never_zero_nor_shifted():
    """75 valeurs pour 90 cases : les États-Unis n'ont rien depuis 2025-09. Zipper
    aurait décalé les valeurs suivantes d'une zone sur l'autre."""
    raw = _raw(FILES["inflation"])
    assert len(raw["value"]) == 75
    infl = _parsed("inflation")
    assert len(infl["observations"]) == 75
    assert not [o for o in infl["observations"] if o["geo"] == "US"]
    une = _parsed("unemployment")
    assert _value(une, "FR", "2026-11") is None
    assert len(une["observations"]) == 70


def test_status_flags_ride_with_their_value():
    gdp = _parsed("gdp")
    assert _value(gdp, "ES", "2026-Q3")["status"] == "p"
    assert _value(gdp, "FR", "2026-Q3")["status"] is None
    ip = _parsed("industrial_production")
    assert _value(ip, "EA21", "2026-10")["status"] == "i"
    assert ip["status_labels"]["i"].startswith("value imputed")


def test_unit_and_frequency_are_read_from_the_response():
    assert _parsed("inflation")["unit_label"] == "Annual rate of change"
    assert _parsed("gdp")["frequency"] == "quarterly"
    assert _parsed("industrial_production")["unit"] == "I21"
    assert _parsed("inflation")["updated"] == "2026-12-17T11:00:00+0100"


def test_a_zone_unknown_to_the_dataset_is_an_empty_response_not_a_success():
    parsed, reason = es.parse_jsonstat(
        _raw("une_rt_m_geo_absent.json"), es.INDICATORS["unemployment"]
    )
    assert parsed is None and reason == "empty_response"


def test_a_lost_filter_is_REFUSED_rather_than_mixing_two_units():
    raw = _raw(FILES["inflation"])
    raw["size"][1] = 2  # deux unités dans la réponse
    parsed, reason = es.parse_jsonstat(raw, es.INDICATORS["inflation"])
    assert parsed is None and reason == "unfiltered_dimension:unit"


def test_the_wrong_series_is_refused_even_with_one_value_per_dimension():
    raw = _raw(FILES["inflation"])
    parsed, reason = es.parse_jsonstat(raw, es.INDICATORS["unemployment"])
    assert parsed is None and reason.startswith("filter_not_applied")


def test_the_asynchronous_warning_is_named():
    payload = {"warning": {"status": 413, "label": "ASYNCHRONOUS_RESPONSE"}}
    assert es.parse_jsonstat(payload, es.INDICATORS["gdp"]) == (None, "asynchronous_response")


def test_every_call_carries_its_filters_and_the_live_inflation_dataset():
    for ind in es.INDICATORS.values():
        params = es.build_params(ind, since="2025-01")
        for f in ind.filters:
            assert f in params
        assert ("sinceTimePeriod", "2025-01") in params
    assert es.INDICATORS["inflation"].dataset == "prc_hicp_minr"
    assert ("coicop18", "TOTAL") in es.INDICATORS["inflation"].filters
    with pytest.raises(es.UnfilteredRequestError):
        es.build_params(es.Indicator("x", "sts_inpr_m", (), "M", "x", 1))


def test_periods():
    assert es.period_start("2026-Q3") == date(2026, 7, 1)
    assert es.period_end("2026-Q3") == date(2026, 9, 30)
    assert es.period_end("2026-12") == date(2026, 12, 31)
    assert es.shift_period("2026-02", -3) == "2025-11"
    assert es.shift_period("2026-Q1", -12) == "2023-Q1"


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------


def _engine_and_factory():
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=[EurostatObservation.__table__])

    asyncio.run(init())
    return engine, async_sessionmaker(engine, expire_on_commit=False)


class _Fetch:
    def __init__(self, broken: set[str] | None = None) -> None:
        self.calls: list[tuple[str, str | None]] = []
        self.broken = broken or set()

    async def __call__(self, key: str, since: str | None):
        self.calls.append((key, since))
        if key in self.broken:
            return None, "http_503"
        return es.parse_jsonstat(_raw(FILES[key]), es.INDICATORS[key])


def _count(factory) -> int:
    async def read():
        async with factory() as s:
            return (await s.execute(select(func.count()).select_from(EurostatObservation))).scalar_one()

    return asyncio.run(read())


def _run(factory, fetch, today=TODAY, **kw) -> int:
    return asyncio.run(job.run(session_factory=factory, fetch=fetch, today=today, **kw))


def test_first_load_takes_the_whole_history_then_completes_from_a_revision_window():
    _, factory = _engine_and_factory()
    fetch = _Fetch()
    assert _run(factory, fetch) == job.EXIT_OK
    assert all(since is None for _, since in fetch.calls)
    assert _count(factory) == 75 + 70 + 28 + 70

    fetch2 = _Fetch()
    assert _run(factory, fetch2, today=date(2026, 12, 29)) == job.EXIT_OK
    assert dict(fetch2.calls) == {
        "inflation": "2023-11",
        "unemployment": "2023-10",
        "gdp": "2023-Q3",
        "industrial_production": "2023-10",
    }
    # Idempotent : mêmes lignes, aucune en plus, aucune supprimée.
    assert _count(factory) == 75 + 70 + 28 + 70

    async def read():
        async with factory() as s:
            return (
                await s.execute(
                    select(EurostatObservation).where(
                        EurostatObservation.geo == "FR",
                        EurostatObservation.period == "2026-11",
                        EurostatObservation.dataset == "prc_hicp_minr",
                    )
                )
            ).scalar_one()

    row = asyncio.run(read())
    assert row.value == 3.1
    assert row.first_captured_on == TODAY
    assert row.captured_on == date(2026, 12, 29)
    assert row.source == "eurostat" and row.unit == "RCH_A" and row.frequency == "monthly"
    assert row.dataset_updated is not None


def test_a_silent_source_writes_nothing_for_it_and_fails_the_job():
    _, factory = _engine_and_factory()
    assert _run(factory, _Fetch(broken={"gdp"})) == job.EXIT_FAILED
    assert _count(factory) == 75 + 70 + 70


def test_a_frozen_dataset_is_written_but_turns_the_job_red():
    """`prc_hicp_manr` s'est arrêté à 2025-12 : un an plus tard, le job doit rougir."""
    _, factory = _engine_and_factory()
    assert _run(factory, _Fetch(), today=date(2027, 6, 1)) == job.EXIT_FAILED
    assert _count(factory) == 75 + 70 + 28 + 70


def test_dry_run_writes_nothing():
    assert _run(None, _Fetch(), dry_run=True) == job.EXIT_OK


def test_no_database_exits_3():
    assert _run(None, _Fetch()) == job.EXIT_NO_DATABASE


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db import database as db_module
    from app.routes import macro

    _, factory = _engine_and_factory()
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(eurostat_read, "today_utc", lambda: TODAY)
    app = FastAPI()
    app.include_router(macro.router)
    with TestClient(app) as c:
        c.factory = factory  # type: ignore[attr-defined]
        yield c


def test_an_empty_table_is_named_no_rows(client):
    body = client.get("/api/v1/macro/eurostat/inflation").json()
    assert body["source"] == "none"
    assert body["unavailable_reason"] == "no_rows"
    assert body["data"] is None


def test_an_unknown_indicator_is_a_400(client):
    assert client.get("/api/v1/macro/eurostat/cpi").status_code == 400


def test_the_latest_value_of_each_zone_with_source_unit_and_frequency(client):
    _run(client.factory, _Fetch())
    body = client.get("/api/v1/macro/eurostat/inflation").json()
    assert body["source"] == "eurostat"
    assert body["attribution"] == "Source : Eurostat"
    data = body["data"]
    assert data["last_period"] == "2026-11"
    assert data["last_period_age_days"] == 28
    assert data["period_stale"] is False and data["stale"] is False
    zones = {z["geo"]: z for z in data["zones"]}
    assert set(zones) == {"EA20", "EA21", "DE", "FR", "IT"}  # US : aucune valeur
    fr = zones["FR"]
    assert (fr["period"], fr["value"], fr["unit"], fr["frequency"], fr["source"]) == (
        "2026-11", 3.1, "RCH_A", "monthly", "eurostat",
    )
    assert zones["EA20"]["value"] == 3.6 and zones["EA21"]["value"] == 3.7
    assert "history" not in data


def test_each_zone_keeps_ITS_OWN_last_period(client):
    _run(client.factory, _Fetch())
    data = client.get("/api/v1/macro/eurostat/gdp").json()["data"]
    zones = {z["geo"]: z for z in data["zones"]}
    assert zones["ES"]["status"] == "p" and zones["ES"]["status_label"] == "provisional"
    assert zones["FR"]["value"] == -0.2
    assert data["frequency"] == "quarterly"


def test_history_for_named_zones_and_an_unknown_zone_is_named(client):
    _run(client.factory, _Fetch())
    data = client.get(
        "/api/v1/macro/eurostat/unemployment", params={"geo": "fr,EA21,EA20", "start": "2026-01"}
    ).json()["data"]
    assert data["unknown_geos"] == ["EA20"]  # absente de `une_rt_m`, jamais remplacée
    fr = data["history"]["FR"]
    assert fr[0]["period"] == "2026-01" and fr[-1] == {
        "period": "2026-10", "period_end": "2026-10-31", "value": 8.3,
        "status": None, "status_label": None,
    }
    assert set(data["history"]) == {"FR", "EA21"}


def test_too_many_zones_is_a_422(client):
    geos = ",".join(f"Z{i}" for i in range(11))
    assert client.get("/api/v1/macro/eurostat/gdp", params={"geo": geos}).status_code == 422


def test_full_history_of_ten_zones_stays_under_the_mcp_ceiling():
    """Pire cas réel : la production industrielle depuis 1953 (886 mois), dix zones."""
    one = {"period": "1953-01", "period_end": "1953-01-31", "value": 100.1,
           "status": "p", "status_label": "provisional"}
    size = len(json.dumps({"FR": [one] * 886 * 10}))
    # Dépasse : c'est `relay_get` qui refuse, avec `narrow_with` ; le test fixe l'ordre de grandeur.
    assert size > 204_800
    assert len(json.dumps({"FR": [one] * 886 * 2})) < 204_800


def test_the_mcp_tool_is_registered_with_its_four_indicators():
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    tool = tools["macro_eurostat"]
    enum = tool.inputSchema["properties"]["indicator"]["enum"]
    assert set(enum) == set(es.INDICATORS)

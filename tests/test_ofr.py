"""R128 — noyau OFR : client, parseurs, job de chargement, route et outil MCP.

Fixtures : VRAIES réponses capturées le 2026-12-28 (`tests/fixtures/ofr/`),
réduites (premières et dernières observations de chaque série) :

- `fsi_2026-12-28.csv` : en-tête + 3 premières + 5 dernières lignes de `fsi.csv` ;
- `multifull_v1_2026-12-28.json` : `/v1/series/multifull` des 7 séries retenues ;
- `multifull_hf_2026-12-28.json` : `/hf/v1/series/multifull` des 2 séries Form PF ;
- `multifull_nulls_2026-12-28.json` : `REPO-DVP_AR_OO-P` (non retenue), gardée
  pour son trou réel du 2018-05-07, listé dans `disclosure_edits`.

Hors réseau, sur un vrai moteur SQLite.
"""

import asyncio
import gzip
import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp.server.fastmcp import FastMCP
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import Base
from app.db.models import OfrObservation
from app.routes.macro import router
from app.services import ofr
from scripts import refresh_ofr

FIX = Path(__file__).parent / "fixtures" / "ofr"
PATH = "/api/v1/macro/ofr/series"
TODAY = date(2026, 12, 28)
NOW = datetime(2026, 12, 28, 16, 0, tzinfo=UTC)


def _fsi_text() -> str:
    return (FIX / "fsi_2026-12-28.csv").read_text(encoding="utf-8")


def _json(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def _all_observations() -> list[dict]:
    rows = ofr.parse_fsi_csv(_fsi_text())
    for name in ("multifull_v1_2026-12-28.json", "multifull_hf_2026-12-28.json"):
        parsed, absent = ofr.parse_multifull(_json(name))
        assert absent == []
        rows += parsed
    return rows


def _by(rows: list[dict], sid: str, day: str) -> dict:
    return next(r for r in rows if r["series_id"] == sid and r["obs_date"] == date.fromisoformat(day))


# --- Parseurs, sur les réponses réelles --------------------------------------


def test_the_fsi_csv_gives_the_index_its_5_categories_and_3_regions():
    rows = ofr.parse_fsi_csv(_fsi_text())
    assert {r["series_id"] for r in rows} == set(ofr.FSI_COLUMNS.values())
    assert len(rows) == 9 * 8
    assert _by(rows, "OFR_FSI", "2026-12-23")["value"] == -2.255
    assert _by(rows, "OFR_FSI", "2000-01-03")["value"] == 2.14
    assert _by(rows, "OFR_FSI_CREDIT", "2026-12-23")["value"] == -0.781


def test_the_contributions_SUM_to_the_index_in_the_real_file():
    """Propriété publiée de l'indice, vérifiée sur le fichier : c'est ce qui
    autorise à servir les colonnes comme des contributions."""
    rows = ofr.parse_fsi_csv(_fsi_text())
    day = "2026-12-23"
    total = _by(rows, "OFR_FSI", day)["value"]
    cats = ["CREDIT", "EQUITY_VALUATION", "SAFE_ASSETS", "FUNDING", "VOLATILITY"]
    regions = ["UNITED_STATES", "OTHER_ADVANCED", "EMERGING"]
    assert sum(_by(rows, f"OFR_FSI_{c}", day)["value"] for c in cats) == pytest.approx(total, abs=0.005)
    assert sum(_by(rows, f"OFR_FSI_{r}", day)["value"] for r in regions) == pytest.approx(total, abs=0.005)


def test_a_csv_without_its_columns_is_REFUSED_not_read_as_empty():
    with pytest.raises(ValueError):
        ofr.parse_fsi_csv("Date,Something\n2026-12-23,1\n")


def test_the_api_series_carry_value_unit_frequency_and_source():
    rows = _all_observations()
    tri = _by(rows, "REPO-TRI_TV_TOT-P", "2026-12-22")
    assert tri["value"] == 2409394599229.89
    assert (tri["unit"], tri["frequency"], tri["source"], tri["dataset"]) == ("USD", "daily", "ofr", "repo")
    assert _by(rows, "REPO-DVP_AR_TOT-P", "2026-12-23")["value"] == 4.21
    assert _by(rows, "MMF-MMF_RP_TOT-M", "2026-11-30")["value"] == 2861853437348.11
    lev = _by(rows, "FPF-ALLQHF_GAVN10_LEVERAGERATIO_AVERAGE", "2026-09-30")
    assert (lev["value"], lev["frequency"], lev["unit"]) == (15.329, "quarterly", "ratio")
    assert all(r["published_on"] is None for r in rows)


def test_the_registry_units_match_what_the_source_declares():
    """Unité du registre = unité déclarée dans la métadonnée de la réponse."""
    declared = {"Percent": "%", "USD": "USD", "U.S. dollars": "USD", "Equal-weighted average ratio": "ratio"}
    for name in ("multifull_v1_2026-12-28.json", "multifull_hf_2026-12-28.json"):
        for sid, block in _json(name).items():
            assert ofr.SERIES[sid].unit == declared[block["metadata"]["unit"]["name"]], sid
            freq = block["metadata"]["schedule"]["observation_frequency"].lower()
            assert ofr.SERIES[sid].frequency == freq, sid


def test_a_masked_value_stays_NULL_with_its_reason_never_zero():
    payload = _json("multifull_nulls_2026-12-28.json")
    # Série hors registre : ignorée...
    assert ofr.parse_multifull(payload) == ([], [])
    # ... donc on la lit sous un registre de test, sur la vraie réponse.
    spec = ofr.OfrSeries("REPO-DVP_AR_OO-P", "v1", "repo", "test", "%", "daily", True)
    original = dict(ofr.SERIES)
    ofr.SERIES["REPO-DVP_AR_OO-P"] = spec
    try:
        rows, _ = ofr.parse_multifull(payload)
    finally:
        ofr.SERIES.clear()
        ofr.SERIES.update(original)
    first = _by(rows, "REPO-DVP_AR_OO-P", "2018-05-07")
    assert first["value"] is None
    assert first["missing_reason"] == ofr.MISSING_DISCLOSURE_EDIT
    second = _by(rows, "REPO-DVP_AR_OO-P", "2018-05-08")
    assert (second["value"], second["missing_reason"]) == (1.69, None)


def test_eighteen_series_and_no_source_set_aside_by_the_measure():
    assert len(ofr.SERIES) == 18
    assert not any(s.split("-")[0] in {"NYPD", "TYLD", "TFF", "FNYR"} for s in ofr.SERIES)
    assert all(s.preliminary for s in ofr.SERIES.values() if s.dataset == "repo")


# --- Le client : gzip, pannes, jamais d'exception ---------------------------


def _client(handler) -> ofr.OfrClient:
    from app.cache import Cache
    from app.services.rate_limiter import RateLimiter

    client = ofr.OfrClient(cache=Cache(), limiter=RateLimiter(1000, capacity=1000))
    client.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def test_a_GZIP_body_sent_without_being_asked_is_read():
    """Le piège mesuré : `/series/*` répond en gzip même sans Accept-Encoding."""
    raw = (FIX / "multifull_v1_2026-12-28.json").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/series/multifull"
        return httpx.Response(
            200, content=gzip.compress(raw), headers={"Content-Encoding": "gzip", "Content-Type": "application/json"}
        )

    async def go():
        c = _client(handler)
        try:
            return await c.fetch_multifull("v1", ofr.api_mnemonics("v1"))
        finally:
            await c.close()

    payload = asyncio.run(go())
    assert set(payload) == set(ofr.api_mnemonics("v1"))


@pytest.mark.parametrize("status", [500, 403, 404])
def test_a_failing_source_returns_NONE_and_never_raises(status):
    async def go():
        c = _client(lambda r: httpx.Response(status, text="x"))
        try:
            return await c.fetch_fsi_csv(), await c.fetch_multifull("hf/v1", ["FPF-ALLQHF_GAV_SUM"])
        finally:
            await c.close()

    assert asyncio.run(go()) == (None, None)


def test_a_csv_that_is_not_the_fsi_is_refused():
    async def go():
        c = _client(lambda r: httpx.Response(200, text="<html>maintenance</html>"))
        try:
            return await c.fetch_fsi_csv()
        finally:
            await c.close()

    assert asyncio.run(go()) is None


# --- Le job ------------------------------------------------------------------


def _engine_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return factory


def _fetch_ok(observations=None, failures=None):
    async def fetch():
        return (observations if observations is not None else _all_observations()), (failures or [])

    return fetch


def _rows(factory) -> list[OfrObservation]:
    async def go():
        async with factory() as s:
            return list((await s.execute(select(OfrObservation))).scalars())

    return asyncio.run(go())


def test_the_first_load_writes_everything_and_a_rerun_writes_nothing_new():
    factory = _engine_factory()
    code = asyncio.run(refresh_ofr.run(session_factory=factory, fetch=_fetch_ok(), today=TODAY, dry_run=False, now=NOW))
    assert code == 0
    first = _rows(factory)
    assert len(first) == len(_all_observations())
    # Relancé le lendemain : idempotent, rien d'ajouté, `checked_on` avance.
    code = asyncio.run(
        refresh_ofr.run(session_factory=factory, fetch=_fetch_ok(), today=date(2026, 12, 29), dry_run=False, now=NOW)
    )
    assert code == 0
    second = _rows(factory)
    assert len(second) == len(first)
    assert max(r.checked_on for r in second) == date(2026, 12, 29)


def test_a_REVISED_preliminary_is_updated_in_place_never_duplicated():
    factory = _engine_factory()
    asyncio.run(refresh_ofr.run(session_factory=factory, fetch=_fetch_ok(), today=TODAY, dry_run=False, now=NOW))
    revised = _all_observations()
    target = _by(revised, "REPO-DVP_AR_TOT-P", "2026-12-23")
    target["value"] = 4.22
    later = datetime(2026, 12, 29, 16, tzinfo=UTC)
    asyncio.run(
        refresh_ofr.run(session_factory=factory, fetch=_fetch_ok(revised), today=date(2026, 12, 29), dry_run=False, now=later)
    )
    rows = [r for r in _rows(factory) if r.series_id == "REPO-DVP_AR_TOT-P" and r.obs_date == date(2026, 12, 23)]
    assert len(rows) == 1
    assert rows[0].value == 4.22
    assert rows[0].captured_at.replace(tzinfo=UTC) == later
    assert rows[0].first_captured_at.replace(tzinfo=UTC) == NOW


def test_the_complement_only_rereads_the_window_and_deletes_nothing():
    obs = _all_observations()
    stored = {"OFR_FSI": date(2026, 12, 23)}
    window = refresh_ofr.select_window(obs, stored, full=False)
    fsi = [o for o in window if o["series_id"] == "OFR_FSI"]
    # Les lignes de 2000 sont hors fenêtre ; les 5 de décembre 2026 y sont.
    assert {o["obs_date"].year for o in fsi} == {2026}
    # Une série jamais stockée est chargée entière.
    assert len([o for o in window if o["series_id"] == "OFR_FSI_CREDIT"]) == 8
    assert refresh_ofr.select_window(obs, stored, full=True) == obs


def test_a_MUTE_access_writes_the_rest_and_exits_one():
    factory = _engine_factory()
    only_fsi = ofr.parse_fsi_csv(_fsi_text())
    code = asyncio.run(
        refresh_ofr.run(
            session_factory=factory, fetch=_fetch_ok(only_fsi, ["v1", "hf/v1"]), today=TODAY, dry_run=False, now=NOW
        )
    )
    assert code == 1
    assert len(_rows(factory)) == len(only_fsi)


def test_nothing_read_writes_nothing_and_exits_one():
    factory = _engine_factory()
    code = asyncio.run(
        refresh_ofr.run(session_factory=factory, fetch=_fetch_ok([], ["fsi", "v1", "hf/v1"]), today=TODAY, dry_run=False)
    )
    assert code == 1
    assert _rows(factory) == []


def test_no_database_exits_three_and_dry_run_writes_nothing():
    assert asyncio.run(refresh_ofr.run(session_factory=None, fetch=_fetch_ok(), today=TODAY, dry_run=False)) == 3
    assert asyncio.run(refresh_ofr.run(session_factory=None, fetch=_fetch_ok(), today=TODAY, dry_run=True)) == 0


# --- La route et l'outil -----------------------------------------------------


def _loaded_factory():
    factory = _engine_factory()
    asyncio.run(refresh_ofr.run(session_factory=factory, fetch=_fetch_ok(), today=TODAY, dry_run=False, now=NOW))
    return factory


def _get(monkeypatch, factory, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        return client.get(PATH, params=params)


def test_the_route_serves_each_value_with_source_date_unit_frequency(monkeypatch):
    resp = _get(monkeypatch, _loaded_factory())
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "ofr" and body["served_from"] == "database"
    assert "Office of Financial Research" in body["attribution"]
    blocks = {b["series_id"]: b for b in body["data"]["series"]}
    assert len(blocks) == 18
    fsi = blocks["OFR_FSI"]
    assert fsi["latest"] == {
        "date": "2026-12-23", "value": -2.255, "missing_reason": None,
        "unit": ofr.SERIES["OFR_FSI"].unit, "frequency": "daily", "source": "ofr",
    }
    assert fsi["points_total"] == 8 and fsi["first_date"] == "2000-01-03"
    assert fsi["checked_on"] == TODAY.isoformat()
    assert blocks["REPO-TRI_TV_TOT-P"]["latest"]["value"] == 2409394599229.89
    assert blocks["FPF-ALLQHF_GAVN10_LEVERAGERATIO_AVERAGE"]["latest"]["value"] == 15.329
    assert blocks["REPO-GCF_AR_TOT-P"]["preliminary"] is True


def test_points_and_series_narrow_the_answer_and_unknown_ids_are_NAMED(monkeypatch):
    body = _get(monkeypatch, _loaded_factory(), series="OFR_FSI,NOPE", points=2).json()
    (block,) = body["data"]["series"]
    assert block["points"] == [["2026-12-22", -2.145], ["2026-12-23", -2.255]]
    assert block["points_served"] == 2
    assert body["data"]["unknown_series"] == ["NOPE"]


def test_only_unknown_ids_is_a_422(monkeypatch):
    assert _get(monkeypatch, _loaded_factory(), series="NOPE").status_code == 422


def test_an_empty_table_is_NAMED_no_rows(monkeypatch):
    body = _get(monkeypatch, _engine_factory()).json()
    assert (body["source"], body["data"], body["unavailable_reason"]) == ("none", None, "no_rows")


def test_no_database_is_NAMED_store_unreachable(monkeypatch):
    body = _get(monkeypatch, None).json()
    assert (body["source"], body["unavailable_reason"]) == ("none", "store_unreachable")


def test_a_null_value_is_served_null_with_its_reason(monkeypatch):
    factory = _engine_factory()
    obs = ofr.parse_fsi_csv(_fsi_text())
    _by(obs, "OFR_FSI_FUNDING", "2026-12-23").update(value=None, missing_reason=ofr.MISSING_NOT_PUBLISHED)
    asyncio.run(refresh_ofr.run(session_factory=factory, fetch=_fetch_ok(obs), today=TODAY, dry_run=False, now=NOW))
    block = _get(monkeypatch, factory, series="OFR_FSI_FUNDING").json()["data"]["series"][0]
    assert block["latest"]["value"] is None
    assert block["missing"] == {"2026-12-23": "no_value_published"}
    assert block["latest_non_null"]["date"] == "2026-12-22"


def test_the_default_answer_fits_under_the_MCP_ceiling_with_a_year_of_daily_points():
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    point = ["2026-12-23", 2409394599229.89]
    # 18 séries × 60 points par défaut, avec la marge des métadonnées.
    approx = 18 * (60 * len(json.dumps(point)) + 1500)
    assert approx < PAYLOAD_LIMIT_BYTES


def test_the_tool_forwards_only_the_params_given(monkeypatch):
    import app.mcp_tools_data as module

    calls = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-ofr")
    module.register(server)
    asyncio.run(server.call_tool("macro_ofr_series", {}))
    asyncio.run(server.call_tool("macro_ofr_series", {"series": ["OFR_FSI", "OFR_FSI_FUNDING"], "points": 250}))
    assert calls[0] == (PATH, None)
    assert calls[1] == (PATH, {"series": "OFR_FSI,OFR_FSI_FUNDING", "points": 250})

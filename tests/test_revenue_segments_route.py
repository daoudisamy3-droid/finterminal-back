"""R35-1b — la route `/revenue-segments` sert le jeu tel qu'écrit, liste par défaut
les faits à deux dimensions au plus, compte le reste, et nomme chaque absence.

Hors réseau : le jeu est écrit par le VRAI job (`scripts.refresh_revenue_segments.run`)
à partir des gels de R35-0 et R35-0b, dans un vrai moteur SQLite ; la SEC n'est
appelée que pour la table `company_tickers`, simulée ici.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.routes import revenue_segments as route
from app.services.revenue_segments import assemble
from scripts import refresh_revenue_segments as job

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
NOW = datetime(2026, 11, 30, 5, 0, tzinfo=timezone.utc)
CHECKED = NOW.date()
URL = "/api/v1/ticker/{}/revenue-segments"


@lru_cache(maxsize=None)
def _raw() -> dict:
    rows = {}
    for name in ("segments-revenus-brut.json", "segments-croises-brut.json"):
        rows.update(json.loads((PHASE0 / name).read_text(encoding="utf-8"))["symbols"])
    return rows


class _Edgar:
    """La table `company_tickers` simulée. Compte les lectures."""

    def __init__(self, *, known=("AAPL", "MSFT"), broken=False):
        self.known = set(known)
        self.broken = broken
        self.calls: list[str] = []

    async def get_cik(self, symbol: str) -> str:
        self.calls.append(symbol)
        if self.broken:
            raise SourceUnavailableError("edgar", "table illisible")
        if symbol not in self.known:
            raise TickerNotFoundError()
        return "0000320193"


def _app(edgar: _Edgar):
    from fastapi import FastAPI

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler

    app = FastAPI()
    app.include_router(route.router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = None
    app.state.edgar = edgar
    app.state.yfinance = None
    return app


@pytest.fixture()
def served(monkeypatch: pytest.MonkeyPatch):
    """Un client sur une base où le job a écrit NVO, XOM, PG, JNJ et VOXR depuis les gels."""
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool

    from app.db import database as db_module
    from app.db.models import Base, RevenueSegments

    edgar = _Edgar()
    holder: dict[str, Any] = {"today": CHECKED}
    monkeypatch.setattr(route, "today_utc", lambda: holder["today"])

    async def _setup() -> None:
        engine = create_async_engine(
            "sqlite+aiosqlite://", poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
        holder["engine"] = engine
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=[RevenueSegments.__table__])
        factory = async_sessionmaker(engine, expire_on_commit=False)
        code = await job.run(
            session_factory=factory, symbols=["NVO", "XOM", "PG", "JNJ", "VOXR"],
            latest=lambda s: _raw()[s]["accession_no"], read=lambda s: _raw()[s],
            today=CHECKED, dry_run=False, force=False, now=NOW,
        )
        assert code == job.EXIT_OK
        monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)

    with TestClient(_app(edgar)) as client:
        client.portal.call(_setup)
        yield client, edgar, holder
        client.portal.call(holder["engine"].dispose)


def test_the_latest_fiscal_year_is_served_by_default_with_two_dimensions_at_most(served):
    client, edgar, _ = served
    body = client.get(URL.format("nvo")).json()

    assert body["source"] == route.SOURCE
    assert body["symbol"] == "NVO" and body["family"] == "revenue_segments"
    data = body["data"]
    assert data["form"] == "20-F" and data["covered"] is True
    assert data["accession_no"] == _raw()["NVO"]["accession_no"]
    assert data["period_of_report"] == "2025-12-31"
    year = data["fiscal_year"]
    assert year["end"] == "2025-12-31"
    # §6.6 : 168 faits à trois dimensions par exercice, comptés et non listés.
    assert year["by_dimensions"] == {"1": 8, "2": 42, "3": 168}
    assert year["max_dimensions"] == 2
    assert year["listed"] == 50 and year["not_listed"] == 168
    assert len(year["facts"]) == 50
    assert all(len(f["dimensions"]) <= 2 for f in year["facts"])
    # Un titre présent ne coûte aucune lecture SEC.
    assert edgar.calls == []


def test_every_fiscal_year_is_named_with_its_counts(served):
    client, _, _ = served
    data = client.get(URL.format("NVO")).json()["data"]

    assert [y["end"] for y in data["fiscal_years_available"]] == [
        "2025-12-31", "2024-12-31", "2023-12-31",
    ]
    assert all("facts" not in y for y in data["fiscal_years_available"])
    assert data["fiscal_years_available"][0]["by_dimensions"] == {"1": 8, "2": 42, "3": 168}


def test_an_older_fiscal_year_and_every_dimension_are_served_on_demand(served):
    client, _, _ = served
    year = client.get(
        URL.format("NVO"), params={"fiscal_year_end": "2024-12-31", "max_dimensions": 3},
    ).json()["data"]["fiscal_year"]

    assert year["end"] == "2024-12-31" and year["max_dimensions"] == 3
    assert year["not_listed"] == 0
    assert year["listed"] == sum(year["by_dimensions"].values()) == len(year["facts"])


def test_an_unknown_fiscal_year_is_refused_by_name_with_the_years_held(served):
    client, _, _ = served
    resp = client.get(URL.format("NVO"), params={"fiscal_year_end": "2019-12-31"})

    assert resp.status_code == 422
    assert "2019-12-31" in resp.json()["detail"]
    assert "2025-12-31" in resp.json()["detail"]


def test_each_axis_has_our_class_and_each_dimension_its_technical_names(served):
    """K5 : PLD nomme son axe géographique « Europe [Member] », XOM libelle
    `country:US` « Pension Benefits - U.S. » — la classe vient de NOTRE tableau,
    servie une fois par axe dans `axes` (par dimension, NVO passerait 100 Ko)."""
    client, _, _ = served
    data = client.get(URL.format("XOM"), params={"max_dimensions": 3}).json()["data"]

    dims = [d for f in data["fiscal_year"]["facts"] for d in f["dimensions"]]
    assert dims and all({"axis", "member", "member_label"} == set(d) for d in dims)
    assert {d["axis"] for d in dims} <= set(data["axes"])
    assert data["axes"]["srt:StatementGeographicalAxis"] == "zone"
    assert set(data["axes"].values()) <= {"segment", "zone", "produit", "propre"}


def test_a_title_cut_only_across_two_axes_still_lists_its_facts_by_default(served):
    """PG n'a que des faits croisés (K2) : une borne à UNE dimension n'en
    listerait aucun ; à deux, les sept sont listés."""
    client, _, _ = served
    year = client.get(URL.format("PG")).json()["data"]["fiscal_year"]

    assert year["by_dimensions"] == {"2": 7}
    assert year["listed"] == 7 and year["not_listed"] == 0


def test_values_are_served_as_filed_never_summed(served):
    client, _, _ = served
    year = client.get(URL.format("NVO")).json()["data"]["fiscal_year"]
    stored = assemble(_raw()["NVO"])["fiscal_years"][0]["facts"]

    assert [f["value"] for f in year["facts"]] == [
        f["value"] for f in stored if len(f["dimensions"]) <= 2
    ]
    assert not {"total", "share", "sum"} & set(year)


def test_a_filing_read_without_breakdown_says_so(served):
    client, _, _ = served
    body = client.get(URL.format("VOXR")).json()

    data = body["data"]
    assert body["source"] == route.SOURCE
    assert data["covered"] is False and data["form"] == "40-F"
    assert data["fiscal_years_available"] == [] and data["fiscal_year"] is None
    assert "aucun découpage" in data["detail"]


def test_the_ages_and_staleness_are_served(served):
    client, _, holder = served
    threshold = FRESHNESS_MAX_AGE_DAYS["revenue_segments"]
    holder["today"] = CHECKED + timedelta(days=threshold)
    data = client.get(URL.format("NVO")).json()["data"]
    assert data["stale"] is False and data["checked_age_days"] == threshold
    assert data["checked_on"] == data["computed_on"] == "2026-11-30"
    assert data["stale_after_days"] == threshold

    holder["today"] = CHECKED + timedelta(days=threshold + 1)
    data = client.get(URL.format("NVO")).json()["data"]
    assert data["stale"] is True
    assert data["fiscal_year"]["facts"], "périmé ne veut pas dire vide"


def test_a_sec_filer_absent_from_the_dataset_is_not_read_zero(served):
    client, edgar, _ = served
    resp = client.get(URL.format("aapl"))

    assert resp.status_code == 200
    body = resp.json()
    assert body["data"] is None and body["source"] == "none"
    assert body["unavailable_reason"] == "not_in_dataset"
    assert body["sec_listed"] is True
    assert "watchlist" in body["detail"] and "lundi" in body["detail"]
    assert edgar.calls == ["AAPL"]


def test_a_symbol_without_sec_filing_is_out_of_coverage_without_asking_the_sec(served):
    client, edgar, _ = served
    resp = client.get(URL.format("AIXA.DE"))

    assert resp.status_code == 404
    assert resp.json()["error"] == "out_of_coverage"
    assert edgar.calls == []


def test_a_us_symbol_outside_the_sec_table_is_out_of_coverage(served):
    client, edgar, _ = served
    resp = client.get(URL.format("ZZZZ"))

    assert resp.status_code == 404
    assert "company_tickers" in resp.json()["detail"]
    assert edgar.calls == ["ZZZZ"]


def test_an_unreadable_sec_table_still_says_absent_and_does_not_guess(served):
    client, edgar, _ = served
    edgar.broken = True
    body = client.get(URL.format("ZZZZ")).json()

    assert body["unavailable_reason"] == "not_in_dataset"
    assert body["sec_listed"] is None


def test_a_missing_database_is_store_unreachable(monkeypatch):
    from fastapi.testclient import TestClient

    from app.db import database as db_module

    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    edgar = _Edgar()
    body = TestClient(_app(edgar)).get(URL.format("NVO")).json()

    assert body == {
        "source": "none", "data": None, "unavailable_reason": "store_unreachable",
        "symbol": "NVO", "family": "revenue_segments",
    }
    assert edgar.calls == []


def test_the_default_listing_of_every_frozen_title_fits_under_17_000_bytes():
    """§6.6 : à deux dimensions au plus, tout titre des deux gels tient sous
    17 000 octets au format servi (NVO, le pire, 16 679 avec ses libellés lus
    par le vrai job ; les gels n'ont pas les libellés complets)."""
    worst = 0
    for symbol, row in _raw().items():
        if "facts" not in row:
            continue
        stored = assemble(row)
        if not stored["fiscal_years"]:
            continue
        year = route.shape_year(stored["fiscal_years"][0], max_dimensions=route.DEFAULT_MAX_DIMENSIONS)
        worst = max(worst, len(json.dumps(year, separators=(",", ":"), ensure_ascii=False).encode()))
    assert 0 < worst < 17_000


def test_every_dimension_on_demand_stays_under_the_mcp_ceiling():
    """Le pire exercice tout compris : NVO 93 397 octets avec libellés (§6.6),
    JNJ 83 376 — sous 100 000, donc `max_dimensions` n'a pas de plafond à lui."""
    worst = 0
    for row in _raw().values():
        for y in assemble(row).get("fiscal_years", []) if "facts" in row else []:
            shaped = route.shape_year(y, max_dimensions=route.MAX_DIMENSIONS)
            worst = max(worst, len(json.dumps(shaped, separators=(",", ":"), ensure_ascii=False).encode()))
    assert 80_000 < worst < 100_000


def test_the_route_is_mounted_on_the_real_application():
    from app.main import app

    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/api/v1/ticker/{symbol}/revenue-segments" in paths


def test_the_mcp_tool_relays_the_route_and_its_two_parameters(monkeypatch):
    import asyncio

    from app import mcp_tools_ticker
    from app.mcp_server import build_server

    seen: list[tuple] = []

    async def fake_relay(path, params=None):
        seen.append((path, params))
        return {"source": route.SOURCE}

    monkeypatch.setattr(mcp_tools_ticker, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("ticker_revenue_segments", {"symbol": "NVO"}))
    asyncio.run(server.call_tool(
        "ticker_revenue_segments",
        {"symbol": "NVO", "fiscal_year_end": "2024-12-31", "max_dimensions": 3},
    ))

    assert seen == [
        ("/api/v1/ticker/NVO/revenue-segments", None),
        ("/api/v1/ticker/NVO/revenue-segments", {"fiscal_year_end": "2024-12-31", "max_dimensions": 3}),
    ]


def test_today_is_utc_like_the_job():
    assert route.today_utc() == datetime.now(timezone.utc).date()
    assert isinstance(route.today_utc(), date)

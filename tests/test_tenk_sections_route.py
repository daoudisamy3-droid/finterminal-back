"""R47-1b — la route `/tenk-sections` sert le volume des sections du 10-K, N contre
N−1, tel qu'écrit par le job, et nomme chaque section refusée et chaque absence.

Hors réseau : le jeu est écrit par le VRAI job (`scripts.refresh_tenk_sections.run`)
à partir des deux gels de R47-0 et R47-0b (la SEC rebâtie par `_Sec`, celle des
tests du job), dans un vrai moteur SQLite ; la SEC n'est appelée que pour la table
`company_tickers`, simulée ici.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.routes import tenk_sections as route
from scripts import refresh_tenk_sections as job
from tests.test_refresh_tenk_sections import _Sec, _raw

CHECKED = date(2026, 11, 28)  # le premier samedi du job
URL = "/api/v1/ticker/{}/tenk-sections"
#: Le 10-K 2025 de NUE, illisible quatre fois de suite à R47-0b.
NUE_2025 = "0001193125-26-071575"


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
    """Un client sur une base où le job a écrit EOG, NAVN, RIO, NUE (2025 illisible) et ARDX."""
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool

    from app.db import database as db_module
    from app.db.models import Base, TenKSection, TenKSectionCheck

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
            await conn.run_sync(Base.metadata.create_all,
                                tables=[TenKSectionCheck.__table__, TenKSection.__table__])
        factory = async_sessionmaker(engine, expire_on_commit=False)
        sec = _Sec(unreadable={NUE_2025})
        code = await job.run(
            session_factory=factory, symbols=["EOG", "NAVN", "RIO", "NUE", "ARDX"],
            listing=sec.listing, read=sec.read, today=CHECKED, dry_run=False,
            force=False, retry_pause=0,
        )
        assert code == job.EXIT_OK
        monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)

    with TestClient(_app(edgar)) as client:
        client.portal.call(_setup)
        yield client, edgar, holder
        client.portal.call(holder["engine"].dispose)


def _filing(symbol: str, i: int) -> dict:
    return _raw()[symbol]["filings"][i]


def _section(data: dict, item: str) -> dict:
    return next(s for s in data["sections"] if s["item"] == item)


def test_the_two_latest_10k_are_compared_section_by_section_in_volume(served):
    client, edgar, _ = served
    body = client.get(URL.format("eog")).json()

    assert body["source"] == route.SOURCE
    assert body["symbol"] == "EOG" and body["family"] == "tenk_sections"
    data = body["data"]
    assert data["basis"] == "volume_only" and data["titles_available"] is False
    assert data["tenk_count"] == 27
    assert data["latest"]["accession_no"] == _filing("EOG", 0)["accession_no"]
    assert data["latest"]["period_of_report"] == "2025-12-31"
    assert data["previous"]["accession_no"] == _filing("EOG", 1)["accession_no"]
    # R47-0 §5 : EOG −4,1 % sur l'Item 1A, rejoué au caractère.
    risk = _section(data, "1A")
    assert (risk["latest_chars"], risk["previous_chars"]) == (67_666, 70_595)
    assert risk["change_chars"] == -2_929 and risk["change_pct"] == -4.1
    assert risk["label"] == "Facteurs de risque"
    assert [s["item"] for s in data["sections"]] == ["1", "1A", "1C", "7", "7A"]
    # Un titre présent ne coûte aucune lecture SEC.
    assert edgar.calls == []


def test_each_10k_links_to_its_document_on_the_sec(served):
    client, _, _ = served
    data = client.get(URL.format("EOG")).json()["data"]

    assert data["latest"]["document_url"] == (
        "https://www.sec.gov/Archives/edgar/data/821189/000082118926000054/eog-20251231.htm"
    )
    assert data["previous"]["document_url"].endswith("/000082118925000011/eog-20241231.htm")


def test_a_refused_section_serves_null_and_its_cause_never_a_length(served):
    """L'Item 7A d'EOG est un renvoi de 420 caractères (R47-1a) : refusé des deux côtés."""
    client, _, _ = served
    data = client.get(URL.format("EOG")).json()["data"]

    market = _section(data, "7A")
    assert market["latest_chars"] is None and market["previous_chars"] is None
    assert market["latest_cause"] == market["previous_cause"] == "under_1000_chars"
    assert market["change_chars"] is None and market["change_pct"] is None
    assert market["change_reason"] == "latest_refused"
    assert "420" not in json.dumps(data)


def test_a_summary_only_risk_section_is_refused_with_the_business_section(served):
    """NAVN (R47-0b) : le résumé servi comme Item 1A, la vraie section dans l'Item 1 —
    les deux refusés ; un seul 10-K déposé, donc aucun N−1, nommé."""
    client, _, _ = served
    data = client.get(URL.format("NAVN")).json()["data"]

    assert data["tenk_count"] == 1
    assert data["previous"] is None
    assert data["previous_reason"] == "single_10k_filed"
    for item in ("1", "1A"):
        s = _section(data, item)
        assert s["latest_chars"] is None and s["latest_cause"] == "summary_only"
    mdna = _section(data, "7")
    assert mdna["latest_chars"] == 73_855
    assert mdna["previous_chars"] is None and mdna["change_chars"] is None
    assert mdna["change_reason"] == "no_previous_10k"
    blob = json.dumps(data)
    assert "6812" not in blob and "302390" not in blob


def test_a_20f_filer_has_no_10k_filed_which_is_a_read_zero(served):
    client, edgar, _ = served
    body = client.get(URL.format("RIO")).json()

    assert body["source"] == route.SOURCE
    data = body["data"]
    assert data["tenk_count"] == 0
    assert data["latest"] is None and data["previous"] is None and data["sections"] == []
    assert data["latest_reason"] == "no_10k_filed"
    assert "aucun 10-K" in data["detail"]
    assert edgar.calls == []


def test_an_unreadable_10k_says_not_read_and_compares_nothing(served):
    """NUE 2025 illisible : le 10-K est nommé « non lu », aucune section n'est
    servie de lui, et aucun écart n'est calculé contre 2024."""
    client, _, _ = served
    data = client.get(URL.format("NUE")).json()["data"]

    latest = data["latest"]
    assert latest["accession_no"] == NUE_2025
    assert latest["status"] == "unreadable" and latest["unread_reason"] == "AttributeError"
    assert latest["items"] is None
    assert data["previous"]["status"] == "read"
    for s in data["sections"]:
        assert s["latest_chars"] is None and s["latest_cause"] is None
        assert s["change_chars"] is None and s["change_reason"] == "latest_unread"
    assert _section(data, "1A")["previous_chars"] == 24_279


def test_volumes_are_the_frozen_lengths_and_nothing_else(served):
    """ARDX, le plus gros écart de R47-0 (+10,5 % en 1A) : aucun texte, aucun
    compte de paragraphes, aucune couleur ni verdict."""
    client, _, _ = served
    data = client.get(URL.format("ARDX")).json()["data"]

    risk = _section(data, "1A")
    assert (risk["latest_chars"], risk["previous_chars"]) == (197_817, 179_051)
    assert risk["change_pct"] == 10.5
    keys = {k for s in data["sections"] for k in s}
    assert keys == {"item", "label", "latest_chars", "previous_chars", "latest_cause",
                    "previous_cause", "change_chars", "change_pct", "change_reason"}


def test_the_ages_and_staleness_are_served(served):
    client, _, holder = served
    threshold = FRESHNESS_MAX_AGE_DAYS["tenk_sections"]
    holder["today"] = CHECKED + timedelta(days=threshold)
    data = client.get(URL.format("EOG")).json()["data"]
    assert data["stale"] is False and data["checked_age_days"] == threshold
    assert data["checked_on"] == "2026-11-28" and data["stale_after_days"] == threshold

    holder["today"] = CHECKED + timedelta(days=threshold + 1)
    data = client.get(URL.format("EOG")).json()["data"]
    assert data["stale"] is True
    assert _section(data, "1A")["latest_chars"], "périmé ne veut pas dire vide"


def test_a_sec_filer_absent_from_the_dataset_is_not_read_zero(served):
    client, edgar, _ = served
    resp = client.get(URL.format("aapl"))

    assert resp.status_code == 200
    body = resp.json()
    assert body["data"] is None and body["source"] == "none"
    assert body["unavailable_reason"] == "not_in_dataset"
    assert body["sec_listed"] is True
    assert "watchlist" in body["detail"] and "samedi" in body["detail"]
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
    body = TestClient(_app(edgar)).get(URL.format("EOG")).json()

    assert body == {
        "source": "none", "data": None, "unavailable_reason": "store_unreachable",
        "symbol": "EOG", "family": "tenk_sections",
    }
    assert edgar.calls == []


def test_every_frozen_title_fits_in_a_small_payload():
    """C2 de R47-0 : 869 octets au pire pour les volumes seuls. Servi avec les
    deux liens, les dates et les causes : 1 813 (NAVN) à 2 293 octets (JPM) sur
    les 30 titres des deux gels (`python -m scripts.measure_sections_10k_payload`).
    Et jamais un `-0.0` : un écart nul n'a pas de signe."""
    from app.services.tenk_sections import classify

    worst = 0
    for symbol, row in _raw().items():
        rows = []
        for f in row["filings"][:job.N_FILINGS]:
            items = classify({it: c.get("chars") for it, c in f["items"].items()},
                             (f["items"]["1A"].get("heads") or []))
            rows.append({"accession_no": f["accession_no"], "filing_date": date.fromisoformat(f["filing_date"]),
                         "period_of_report": date.fromisoformat(f["period"]),
                         "primary_document": f["primary_document"], "read_on": CHECKED,
                         "items": json.dumps(items), "error": None})
        data = route.build_payload(cik=f["cik"], checked_on=CHECKED, tenk_count=row["tenk_count"],
                                   rows=rows, today=CHECKED)
        blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
        assert "-0.0" not in blob, symbol
        worst = max(worst, len(blob.encode()))
    assert 0 < worst < 2_500


def test_the_route_is_mounted_on_the_real_application():
    from app.main import app

    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/api/v1/ticker/{symbol}/tenk-sections" in paths


def test_the_mcp_tool_relays_the_route(monkeypatch):
    import asyncio

    from app import mcp_tools_ticker
    from app.mcp_server import build_server

    seen: list[tuple] = []

    async def fake_relay(path, params=None):
        seen.append((path, params))
        return {"source": route.SOURCE}

    monkeypatch.setattr(mcp_tools_ticker, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("ticker_tenk_sections", {"symbol": "EOG"}))

    assert seen == [("/api/v1/ticker/EOG/tenk-sections", None)]


def test_today_is_utc_like_the_job():
    assert route.today_utc() == datetime.now(timezone.utc).date()
    assert isinstance(route.today_utc(), date)

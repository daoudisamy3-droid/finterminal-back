"""R45-1b — `/earnings-documents` sert les 6-K du jeu, et distingue le zéro lu de l'absence.

Hors réseau : le jeu est écrit par le VRAI job (`scripts.refresh_foreign_reports.run`)
depuis la SEC rebâtie sur le gel de R45-0 (`tests/test_refresh_foreign_reports._Sec` :
RIO 25, NVO 60 lus sur 74, TTAM 14, VOXR 23 sur 27, EOG zéro), dans un vrai
moteur SQLite. La route ne touche jamais la SEC pour ce bloc ; le reste du
payload (les rapports appariés) est un bouchon, ce lot n'y change rien.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.routes import ticker as ticker_route
from app.services import foreign_reports
from tests.test_refresh_foreign_reports import TODAY, _factory, _raw, _run, _Sec

URL = "/api/v1/ticker/{}/earnings-documents"


class _Edgar:
    """Un EDGARService qui ne sert que ce que la route lui demande avant le jeu."""


def _client(monkeypatch, factory, *, today: date = TODAY):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler

    async def stub_route(symbol: str, family: str, **_: Any) -> dict[str, Any]:
        # Le payload des rapports est celui d'un cache : le MÊME dict à chaque appel.
        return stub_route.payload

    stub_route.payload = {"source": "edgar", "symbol": "X", "family": "earnings_documents",
                          "data": {"profile": "foreign", "reports": []}}
    monkeypatch.setattr(ticker_route, "_route", stub_route)
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(foreign_reports, "today_utc", lambda: today)

    app = FastAPI()
    app.include_router(ticker_route.router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.dependency_overrides[ticker_route.get_services] = lambda: (None, _Edgar(), None)
    return TestClient(app), stub_route


@pytest.fixture()
def served(monkeypatch):
    """Le jeu écrit le mardi 2026-11-24 ; AIXA.DE ne dépose pas à la SEC."""
    factory = _factory()
    _run(factory, _Sec(), ["RIO", "NVO", "TTAM", "VOXR", "EOG", "AIXA.DE"])
    client, stub = _client(monkeypatch, factory)
    return client, stub, factory


def _size(block: dict) -> int:
    return len(json.dumps(block, separators=(",", ":"), ensure_ascii=False).encode())


def test_a_foreign_filer_gets_its_newest_6K_and_the_counts_of_ALL(served):
    client, _, _ = served
    body = client.get(URL.format("nvo")).json()
    block = body["foreign_reports"]
    assert body["foreign_reports_unavailable_reason"] is None
    assert body["data"] == {"profile": "foreign", "reports": []}  # les rapports, intouchés
    assert (block["total"], len(block["reports"]), block["truncated"]) == (60, 20, True)
    assert sum(block["by_form"].values()) == 60
    dates = [r["filing_date"] for r in block["reports"]]
    assert dates == sorted(dates, reverse=True)
    assert block["window_start"] == "2025-11-24" and block["checked_on"] == TODAY.isoformat()
    assert "zero_meaning" not in block


def test_each_6K_links_its_index_page_and_its_documents_as_published(served):
    """RIO, 6-K du 2026-11-02 : 14 pièces listées, 165 images comptées (R45-1a)."""
    client, _, _ = served
    block = client.get(URL.format("RIO")).json()["foreign_reports"]
    rio = next(r for r in block["reports"] if r["accession_no"] == "0000863064-26-000043")
    base = "https://www.sec.gov/Archives/edgar/data/863064/000086306426000043/"
    assert rio["index_url"] == base + "0000863064-26-000043-index.htm"
    assert rio["documents_base_url"] == base
    assert (rio["form"], rio["filing_date"], rio["primary_document"]) == ("6-K", "2026-11-02", "form6k2026oct.htm")
    assert rio["primary_doc_description"] == "6-K"
    assert (len(rio["documents"]), rio["graphics"]) == (14, 165)
    assert rio["documents"][1] == {"seq": "2", "description": "EX-99.1",
                                   "document": "ex01d01voting26oct.htm", "type": "EX-99.1"}


def test_the_subject_is_NULL_with_its_reason_on_every_6K(served):
    """R45-0c : 17 justes sur 30 au mieux — le sujet n'est jamais deviné."""
    client, _, _ = served
    for symbol in ("RIO", "NVO", "TTAM", "VOXR"):
        block = client.get(URL.format(symbol) + "?foreign_limit=200").json()["foreign_reports"]
        assert all(r["subject"] is None for r in block["reports"])
        assert {r["subject_unavailable_reason"] for r in block["reports"]} == {"subject_not_extracted"}
        assert "R45-0c" in block["subject_detail"]


def test_foreign_limit_serves_more_and_the_count_does_not_move(served):
    client, _, _ = served
    block = client.get(URL.format("NVO") + "?foreign_limit=200").json()["foreign_reports"]
    assert (block["total"], len(block["reports"]), block["truncated"], block["limit"]) == (60, 60, False, 200)
    expected = {f["accession_no"] for f in _raw()["NVO"]["filings"] if "documents" in f}
    assert {r["accession_no"] for r in block["reports"]} == expected


@pytest.mark.parametrize("query", ["foreign_limit=0", "foreign_limit=201",
                                   "foreign_limit=5&accession=x&document=release"])
def test_a_wrong_foreign_limit_is_422(served, query):
    client, _, _ = served
    assert client.get(URL.format("RIO") + "?" + query).status_code == 422


def test_a_document_request_carries_no_6K_block(served):
    client, stub, _ = served
    stub.payload = {"source": "edgar", "data": {"text": "t"}}
    body = client.get(URL.format("RIO") + "?accession=a&document=release").json()
    assert "foreign_reports" not in body


def test_an_american_issuer_checked_without_6K_is_a_READ_zero(served):
    client, _, _ = served
    body = client.get(URL.format("EOG")).json()
    block = body["foreign_reports"]
    assert block["total"] == 0 and block["reports"] == [] and block["by_form"] == {}
    assert block["checked_on"] == TODAY.isoformat() and block["window_start"] == "2025-11-24"
    assert "zero_meaning" in block
    assert body["foreign_reports_unavailable_reason"] is None


def test_a_us_title_the_job_never_read_is_NULL_with_its_reason_never_zero(served):
    client, _, _ = served
    body = client.get(URL.format("NVDA")).json()
    assert body["foreign_reports"] is None
    assert body["foreign_reports_unavailable_reason"] == "not_in_dataset"
    assert "Aucun 6-K" in body["foreign_reports_detail"]


def test_a_non_us_title_is_still_refused_before_any_read(served):
    client, _, _ = served
    assert client.get(URL.format("AIXA.DE")).status_code == 404


def test_an_unreachable_store_costs_the_block_not_the_reports(monkeypatch):
    client, _ = _client(monkeypatch, None)
    body = client.get(URL.format("RIO")).json()
    assert body["data"] == {"profile": "foreign", "reports": []}
    assert body["foreign_reports"] is None
    assert body["foreign_reports_unavailable_reason"] == "store_unreachable"


def test_an_old_dataset_is_served_flagged_stale(monkeypatch):
    factory = _factory()
    _run(factory, _Sec(), ["TTAM"])
    late = TODAY + timedelta(days=FRESHNESS_MAX_AGE_DAYS["foreign_reports"] + 1)
    client, _ = _client(monkeypatch, factory, today=late)
    block = client.get(URL.format("TTAM")).json()["foreign_reports"]
    assert (block["stale"], block["stale_after_days"], block["checked_age_days"]) == (True, 10, 11)
    assert block["total"] == 14  # servi, jamais retiré : un jeu vieux reste daté


def test_the_cached_payload_is_not_mutated(served):
    client, stub, _ = served
    client.get(URL.format("RIO"))
    assert "foreign_reports" not in stub.payload


def test_the_block_follows_the_dataset_not_the_cache(served):
    """Un 6-K relu le mardi s'y lit tout de suite : le jeu est lu à chaque requête."""
    client, _, factory = served
    assert client.get(URL.format("TTAM")).json()["foreign_reports"]["total"] == 14
    model = _raw()["TTAM"]["filings"][0]
    new = model | {"filing_date": "2026-11-27", "accession_no": "0000000000-26-000003"}
    _run(factory, _Sec(extra={"TTAM": [new]}), ["TTAM"], today=TODAY + timedelta(days=7))
    block = client.get(URL.format("TTAM")).json()["foreign_reports"]
    assert block["total"] == 15 and block["reports"][0]["accession_no"] == "0000000000-26-000003"


def test_the_tool_relays_foreign_limit_only_when_given(monkeypatch):
    import asyncio

    from app import mcp_tools_ticker
    from app.mcp_server import build_server

    calls = []

    async def fake_relay(path, params=None, **kw):
        calls.append((path, params))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(mcp_tools_ticker, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("ticker_earnings_documents", {"symbol": "NVO"}))
    asyncio.run(server.call_tool("ticker_earnings_documents", {"symbol": "NVO", "foreign_limit": 74}))
    assert calls == [("/api/v1/ticker/NVO/earnings-documents", None),
                     ("/api/v1/ticker/NVO/earnings-documents", {"foreign_limit": 74})]


def test_the_default_block_stays_under_the_phase0_bound(served):
    """C4 de R45-0 : 30 000 o. Sans borne, NVO pesait 38 Ko et RIO 32 Ko (gel rejoué)."""
    client, _, _ = served
    sizes = {s: _size(client.get(URL.format(s)).json()["foreign_reports"])
             for s in ("RIO", "NVO", "TTAM", "VOXR")}
    assert max(sizes.values()) < 30_000, sizes
    assert sizes["RIO"] == max(sizes.values())  # le plus lourd : quatorze pièces par 6-K

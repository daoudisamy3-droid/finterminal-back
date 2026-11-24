"""R42-1c — `/governance` sert les courses aux procurations du jeu, et distingue le zéro cité de l'absence.

Hors réseau : le jeu est écrit par le VRAI job (`scripts.refresh_proxy_contests.run`)
depuis la SEC rebâtie sur le gel de R42-0 (`tests/test_refresh_proxy_contests._Sec`),
dans un vrai moteur SQLite. La route ne touche jamais la SEC pour ce bloc ; le
reste du payload (le proxy) est un bouchon, ce lot n'y change rien.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.routes import ticker as ticker_route
from app.services import proxy_contests
from tests.test_refresh_proxy_contests import TODAY, _factory, _run, _Sec

URL = "/api/v1/ticker/{}/governance"


class _Edgar:
    """Un EDGARService qui ne sert que ce que la route lui demande avant le jeu."""


def _client(monkeypatch, factory, *, today: date = TODAY):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler

    async def stub_route(symbol: str, family: str, **_: Any) -> dict[str, Any]:
        # Le payload du proxy est celui d'un cache : le MÊME dict à chaque appel.
        return stub_route.payload

    stub_route.payload = {"source": "edgar", "data": {"proxy": None}, "symbol": "X",
                          "family": "governance"}
    monkeypatch.setattr(ticker_route, "_route", stub_route)
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(proxy_contests, "today_utc", lambda: today)

    app = FastAPI()
    app.include_router(ticker_route.router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.dependency_overrides[ticker_route.get_services] = lambda: (None, _Edgar(), None)
    return TestClient(app), stub_route


@pytest.fixture()
def served(monkeypatch):
    """Le jeu écrit pour PSX, DIS, JNJ, EOG (jeudi 2026-11-26) ; AIXA.DE ne dépose pas."""
    factory = _factory()
    _run(factory, _Sec(), ["PSX", "DIS", "JNJ", "EOG", "AIXA.DE"])
    client, stub = _client(monkeypatch, factory)
    return client, stub, factory


def test_a_title_with_filings_gets_the_newest_ones_and_the_counts_of_ALL(served):
    client, _, _ = served
    body = client.get(URL.format("dis")).json()
    block = body["proxy_contests"]
    assert body["proxy_contests_unavailable_reason"] is None
    # R42-0 C4 : DIS 122 dépôts visant l'émetteur, dont 120 d'un autre déposant.
    assert block["total"] == 122
    assert sum(block["by_form"].values()) == 122
    assert len(block["filings"]) == proxy_contests.MAX_FILINGS_SERVED and block["truncated"] is True
    dates = [f["filing_date"] for f in block["filings"]]
    assert dates == sorted(dates, reverse=True)
    assert {"accession_no", "form", "filing_date", "filers", "by_issuer"} == set(block["filings"][0])
    assert "zero_meaning" not in block


def test_psx_total_counts_all_51_even_though_only_25_are_served(served):
    client, _, _ = served
    block = client.get(URL.format("PSX")).json()["proxy_contests"]
    assert (block["total"], len(block["filings"]), block["truncated"]) == (51, 25, True)
    assert block["window_start"] == "2023-11-26"


def test_a_checked_title_without_filing_is_a_CITED_zero(served):
    client, _, _ = served
    body = client.get(URL.format("EOG")).json()
    block = body["proxy_contests"]
    assert block["total"] == 0 and block["filings"] == [] and block["by_form"] == {}
    assert block["checked_on"] == TODAY.isoformat() and block["window_start"] == "2023-11-26"
    assert "zero_meaning" in block
    assert body["proxy_contests_unavailable_reason"] is None


def test_filings_the_issuer_makes_about_OTHER_companies_are_not_a_zero_of_them_nor_served(served):
    """JNJ dépose 9 `DFAN14A` sur d'autres sociétés : aucun ne vise JNJ (R42-0 §5.1-2)."""
    client, _, _ = served
    block = client.get(URL.format("JNJ")).json()["proxy_contests"]
    assert block["total"] == 0 and block["filings"] == []


def test_a_us_title_the_job_never_read_is_NULL_with_its_reason_never_zero(served):
    client, _, _ = served
    body = client.get(URL.format("NVDA")).json()
    assert body["proxy_contests"] is None
    assert body["proxy_contests_unavailable_reason"] == "not_in_dataset"
    assert "Aucune course" in body["proxy_contests_detail"]


def test_a_non_us_title_is_still_refused_before_any_read(served):
    client, _, _ = served
    assert client.get(URL.format("AIXA.DE")).status_code == 404


def test_an_unreachable_store_costs_the_block_not_the_governance(monkeypatch):
    client, _ = _client(monkeypatch, None)
    body = client.get(URL.format("EOG")).json()
    assert body["data"] == {"proxy": None}  # le proxy est servi quand même
    assert body["proxy_contests"] is None
    assert body["proxy_contests_unavailable_reason"] == "store_unreachable"


def test_an_old_dataset_is_served_flagged_stale(monkeypatch):
    factory = _factory()
    _run(factory, _Sec(), ["EOG"])
    late = TODAY + timedelta(days=FRESHNESS_MAX_AGE_DAYS["proxy_contests"] + 1)
    client, _ = _client(monkeypatch, factory, today=late)
    block = client.get(URL.format("EOG")).json()["proxy_contests"]
    assert (block["stale"], block["stale_after_days"]) == (True, 10)
    assert block["total"] == 0  # servi, jamais retiré : un zéro vieux reste un zéro daté


def test_the_cached_proxy_payload_is_not_mutated(served):
    client, stub, _ = served
    client.get(URL.format("EOG"))
    assert "proxy_contests" not in stub.payload  # le cache de 7 jours ne porte pas le jeu


def test_the_block_follows_the_dataset_not_the_cache(served):
    """Un jeu relu le jeudi s'y lit tout de suite : le jeu est lu à chaque requête."""
    client, _, factory = served
    assert client.get(URL.format("EOG")).json()["proxy_contests"]["total"] == 0
    extra = {"EOG": [{"form": "DEFC14A", "filing_date": "2026-11-20",
                      "accession_no": "0000000000-26-000001",
                      "filer_ciks": ["821189"], "subject_ciks": []}]}
    _run(factory, _Sec(extra=extra), ["EOG"], force=True)
    block = client.get(URL.format("EOG")).json()["proxy_contests"]
    assert block["total"] == 1 and block["filings"][0]["by_issuer"] is True
    assert block["filings"][0]["filers"] == [{"cik": 821189, "name": None}]


def test_the_block_size_stays_bounded(served):
    import json

    client, _, _ = served
    block = client.get(URL.format("DIS")).json()["proxy_contests"]
    assert len(json.dumps(block, separators=(",", ":"), ensure_ascii=False).encode()) < 8_000

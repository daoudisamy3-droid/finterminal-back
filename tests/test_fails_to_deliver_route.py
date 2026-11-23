"""R40-1b — la route `/fails-to-deliver` sert le jeu tel qu'écrit, et distingue le zéro cité de l'absence.

Hors réseau : le jeu est écrit par le VRAI job (`scripts.refresh_fails_to_deliver.run`)
depuis la SEC rebâtie sur le gel de R40-0 (`tests/test_refresh_fails_to_deliver._Sec`),
dans un vrai moteur SQLite. La route ne touche jamais la SEC.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.routes import fails_to_deliver as route
from app.services import fails_to_deliver as ftd
from scripts import refresh_fails_to_deliver as job
from tests.test_refresh_fails_to_deliver import TODAY, _raw, _Sec, _text, _zip

URL = "/api/v1/ticker/{}/fails-to-deliver"


def _app():
    from fastapi import FastAPI

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler

    app = FastAPI()
    app.include_router(route.router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    return app


def _client(monkeypatch, sec: _Sec, symbols: list[str]):
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool

    from app.db import database as db_module
    from app.db.models import Base, FailsToDeliver, FailsToDeliverFile

    monkeypatch.setattr(job, "WINDOW", 6)
    holder: dict[str, Any] = {"today": TODAY}
    monkeypatch.setattr(route, "today_utc", lambda: holder["today"])

    async def _setup() -> None:
        engine = create_async_engine(
            "sqlite+aiosqlite://", poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
        holder["engine"] = engine
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=[
                FailsToDeliver.__table__, FailsToDeliverFile.__table__,
            ])
        factory = async_sessionmaker(engine, expire_on_commit=False)
        code = await job.run(session_factory=factory, symbols=symbols, get=sec.get,
                             today=TODAY, dry_run=False, force=False)
        assert code == job.EXIT_OK
        monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)

    client = TestClient(_app())
    client.__enter__()
    client.portal.call(_setup)
    return client, holder, sec


@pytest.fixture()
def served(monkeypatch: pytest.MonkeyPatch):
    """Le jeu écrit pour EOG, NVO et AIXA.DE, comme le job le ferait un mercredi."""
    client, holder, sec = _client(monkeypatch, _Sec(), ["EOG", "NVO", "AIXA.DE"])
    yield client, holder, sec
    client.portal.call(holder["engine"].dispose)
    client.__exit__(None, None, None)


def _panel(symbol: str) -> list[list[str]]:
    return [r for f in _raw()["files"] for r in f["panel"] if r[2] == symbol]


def test_every_covered_date_is_served_published_or_a_cited_zero(served):
    client, _, sec = served
    sec.gets.clear()
    body = client.get(URL.format("nvo")).json()
    assert sec.gets == []  # jamais la SEC à la requête
    assert body["source"] == route.SOURCE
    assert body["symbol"] == "NVO" and body["family"] == "fails_to_deliver"
    data = body["data"]
    assert data["periods"] == ["202608a", "202608b", "202609a", "202609b", "202610a", "202610b"]

    # Les dates couvertes sont celles de TOUS les fichiers, symboles non suivis compris.
    covered = sorted({f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:]}"
                      for f in _raw()["files"] for r in f["panel"] + f["out_of_scope_by_name"]})
    days = data["days"]
    assert [d["settlement_date"] for d in days] == covered
    assert data["days_covered"] == len(covered)

    published = {f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:]}": int(r[3]) for r in _panel("NVO")}
    assert data["days_with_fails"] == len(published)
    for d in days:
        if d["settlement_date"] in published:
            assert d["quantity"] == published[d["settlement_date"]]
            assert len(d["records"]) == 1
        else:
            # Le zéro CITÉ : date couverte, titre lu, aucune ligne.
            assert d["quantity"] == 0 and d["records"] == []
    assert 0 < data["days_with_fails"] < data["days_covered"]

    first = next(d for d in days if d["settlement_date"] == "2026-10-01")
    assert first["records"] == [{"cusip": "670100205", "quantity": 52, "price": 37.91}]
    assert data["cusips"][0]["cusip"] == "670100205"
    assert data["cusips"][0]["rows"] == len(published)


def test_the_two_sentences_of_the_page_and_the_meaning_of_zero_go_with_every_answer(served):
    client, _, _ = served
    data = client.get(URL.format("EOG")).json()["data"]
    assert any("not a daily amount of fails" in n for n in data["notes"])
    assert any("not evidence of abusive short selling" in n for n in data["notes"])
    assert "no record will be present" in data["zero_meaning"]
    assert data["source_page"] == ftd.PAGE


def test_a_tracked_symbol_outside_the_cns_is_out_of_coverage_never_a_year_of_zeros(served):
    """AIXA.DE est dans `symbols` du jeu (titre suivi), mais pas dans le champ de
    la SEC : R40-0 n'y trouve aucune ligne, et ce n'est PAS un zéro."""
    client, _, sec = served
    sec.gets.clear()
    for symbol in ("AIXA.DE", "6525.T"):
        r = client.get(URL.format(symbol))
        assert r.status_code == 404
        assert r.json()["error"] == "out_of_coverage"
    assert sec.gets == []


def test_a_dash_class_is_refused_its_spelling_in_the_files_was_not_measured(served):
    client, _, _ = served
    r = client.get(URL.format("BRK-B"))
    assert r.status_code == 404
    assert "classe à tiret" in r.json()["detail"]


def test_a_us_symbol_not_tracked_is_not_in_dataset_not_zero(served):
    client, _, _ = served
    body = client.get(URL.format("AAPL")).json()
    assert body["data"] is None
    assert body["unavailable_reason"] == "not_in_dataset"
    assert "mercredi" in body["detail"]


def test_a_stale_set_is_served_flagged(served):
    client, holder, _ = served
    threshold = FRESHNESS_MAX_AGE_DAYS["fails_to_deliver"]
    holder["today"] = TODAY + timedelta(days=threshold)
    data = client.get(URL.format("EOG")).json()["data"]
    assert data["stale"] is False and data["checked_age_days"] == threshold
    holder["today"] = TODAY + timedelta(days=threshold + 1)
    data = client.get(URL.format("EOG")).json()["data"]
    assert data["stale"] is True
    assert data["checked_on"] == TODAY.isoformat()
    assert data["days"]  # servi quand même


def test_an_unreachable_store_is_named(monkeypatch):
    from fastapi.testclient import TestClient

    from app.db import database as db_module

    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    with TestClient(_app()) as client:
        body = client.get(URL.format("EOG")).json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "store_unreachable",
                    "symbol": "EOG", "family": "fails_to_deliver"}


def test_an_empty_store_is_not_in_dataset(monkeypatch):
    """Le job n'a pas encore tourné : tables nées au démarrage, vides."""
    sec = _Sec()
    client, holder, _ = _client(monkeypatch, sec, ["EOG"])
    try:
        async def _wipe() -> None:
            from sqlalchemy import delete

            from app.db import database as db_module
            from app.db.models import FailsToDeliver, FailsToDeliverFile
            async with db_module.AsyncSessionLocal() as session:
                await session.execute(delete(FailsToDeliver))
                await session.execute(delete(FailsToDeliverFile))
                await session.commit()

        client.portal.call(_wipe)
        body = client.get(URL.format("EOG")).json()
        assert body["unavailable_reason"] == "not_in_dataset"
    finally:
        client.portal.call(holder["engine"].dispose)
        client.__exit__(None, None, None)


def test_two_cusips_on_one_day_are_served_side_by_side_never_summed(monkeypatch):
    """Mesuré sur un an, tout le marché (R40-1a) : TTE le 2025-12-08 porte deux lignes."""
    rows = [["20261015", "89151E109", "TTE", "100", "TOTALENERGIES SE ADR", "60.00"],
            ["20261015", "89151E208", "TTE", "50", "TOTALENERGIES SE", "."],
            ["20261016", "89151E109", "TTE", "70", "TOTALENERGIES SE ADR", "60.20"]]
    sec = _Sec()
    sec.blobs[sec.urls["202610b"]] = _zip(_text(rows))
    client, holder, _ = _client(monkeypatch, sec, ["TTE"])
    try:
        data = client.get(URL.format("TTE")).json()["data"]
    finally:
        client.portal.call(holder["engine"].dispose)
        client.__exit__(None, None, None)
    by_day = {d["settlement_date"]: d for d in data["days"]}
    double = by_day["2026-10-15"]
    assert double["quantity"] is None  # jamais 150
    assert double["records"] == [
        {"cusip": "89151E109", "quantity": 100, "price": 60.0},
        {"cusip": "89151E208", "quantity": 50, "price": None},  # « . » = null, jamais 0
    ]
    assert by_day["2026-10-16"]["quantity"] == 70
    assert [c["cusip"] for c in data["cusips"]] == ["89151E109", "89151E208"]
    assert data["cusips"][0]["rows"] == 2


def test_the_worst_year_stays_far_below_the_mcp_ceiling():
    """R40-0, C5 : ≈ 10 Ko de lignes par an au pire titre (AAPL, 179 lignes).
    Ici le pire cas servi : une ligne CHAQUE jour couvert d'un an, mesuré au
    format servi (JSON compact)."""
    from datetime import date

    from app.db.models import FailsToDeliver, FailsToDeliverFile

    start = date(2025, 11, 3)
    dates = [start + timedelta(days=i) for i in range(366) if (start + timedelta(days=i)).weekday() < 5]
    files = [FailsToDeliverFile(
        period="202610b", url="u", checked_on=TODAY, read_on=TODAY, rows_total=1,
        trailer_quantity=1, settlement_dates=json.dumps([d.isoformat() for d in dates]),
        symbols='["AAPL"]',
    )]
    rows = [FailsToDeliver(symbol="AAPL", settlement_date=d, cusip="037833100",
                           quantity=1_234_567, price=234.56, description="APPLE INC",
                           period="202610b") for d in dates]
    payload = route.build_payload(files, rows, today=TODAY)
    size = len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
    assert len(payload["days"]) == len(dates)
    assert size < 50_000, size

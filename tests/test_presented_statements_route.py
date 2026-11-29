"""R34-1b — la route `/presented-statements` sert le jeu tel qu'écrit, et nomme chaque absence.

Hors réseau : le jeu est écrit par le VRAI job (`scripts.refresh_presented_statements.run`)
à partir du gel de R34-0, dans un vrai moteur SQLite ; la SEC n'est appelée que
pour la table `company_tickers`, simulée ici.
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
from app.routes import presented_statements as route
from scripts import refresh_presented_statements as job

RAW = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "etats-presentes-brut.json"
NOW = datetime(2026, 11, 29, 4, 0, tzinfo=timezone.utc)
CHECKED = NOW.date()
URL = "/api/v1/ticker/{}/presented-statements"
CAPITALIZED = "us-gaap_InterestCostsCapitalizedAdjustment"


@lru_cache(maxsize=None)
def _raw() -> dict:
    return json.loads(RAW.read_text(encoding="utf-8"))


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
    """Un client sur une base où le job a écrit EOG et VOXR depuis le gel."""
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool

    from app.db import database as db_module
    from app.db.models import Base, PresentedStatements

    edgar = _Edgar()
    holder: dict[str, Any] = {"today": CHECKED}
    monkeypatch.setattr(route, "today_utc", lambda: holder["today"])

    def latest(symbol: str) -> str:
        return _raw()["symbols"][symbol]["filings"][0]["accession_no"]

    def read(symbol: str) -> dict:
        row = json.loads(json.dumps(_raw()["symbols"][symbol]))
        # Le gel de R34-0 ne porte pas `preferred_signs` : `sec_read` le lit
        # depuis R34-1a (EOG « Capitalized » relu −1 à la SEC le 2026-11-23).
        # On le pose comme edgartools le rend, une clé par période.
        for f in row["filings"]:
            for r in (f.get("statements") or {}).get("IncomeStatement", []):
                if r.get("concept") == CAPITALIZED:
                    r["preferred_signs"] = {k: -1 for k in r["values"]}
        return {"form": row["form"], "filings": row["filings"]}

    async def _setup() -> None:
        engine = create_async_engine(
            "sqlite+aiosqlite://", poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
        holder["engine"] = engine
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=[PresentedStatements.__table__])
        factory = async_sessionmaker(engine, expire_on_commit=False)
        code = await job.run(
            session_factory=factory, symbols=["EOG", "VOXR"], latest=latest, read=read,
            today=CHECKED, dry_run=False, force=False, now=NOW,
        )
        assert code == job.EXIT_OK
        monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)

    with TestClient(_app(edgar)) as client:
        client.portal.call(_setup)
        yield client, edgar, holder
        client.portal.call(holder["engine"].dispose)


def _row(statement: dict, concept: str) -> dict:
    return next(r for r in statement["rows"] if r["concept"] == concept)


def test_the_corrected_figure_is_served_and_the_first_one_named(served):
    client, edgar, _ = served
    body = client.get(URL.format("eog")).json()

    assert body["source"] == route.SOURCE
    assert body["symbol"] == "EOG" and body["family"] == "presented_statements"
    data = body["data"]
    assert data["form"] == "10-K"
    income = data["statements"]["IncomeStatement"]
    assert [c["fiscal_year_end"] for c in income["columns"]] == [
        "2025-12-31", "2024-12-31", "2023-12-31", "2022-12-31", "2021-12-31",
    ]
    revenue = _row(income, "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax")
    # R34-0, C4a : le dépôt le plus récent gagne. Le gel de R34-0 ne dit pas
    # quelles valeurs sont des sommes (D78) : `restated` y reste posé.
    assert revenue["values"][4] == 19_669_000_000.0
    assert revenue["restated"] == [{
        "column": 4, "first_reported": 18_642_000_000.0,
        "first_reported_in": "0000821189-22-000017",
        "sign_flip": False,
    }]
    # Une ligne recodée reste deux lignes, chacune nomme l'autre.
    interest = _row(income, "us-gaap_InterestExpenseNonoperating")
    assert interest["same_label_concepts"] == ["us-gaap_InterestExpense"]
    # Un titre présent ne coûte aucune lecture SEC.
    assert edgar.calls == []


def test_the_stored_value_and_the_presented_sign_are_both_served(served):
    client, _, _ = served
    income = client.get(URL.format("EOG")).json()["data"]["statements"]["IncomeStatement"]

    capitalized = _row(income, CAPITALIZED)
    assert capitalized["presented_sign"] == -1
    # La valeur servie est la valeur STOCKÉE (positive), jamais retournée.
    assert capitalized["values"][:3] == [86_000_000.0, 45_000_000.0, 33_000_000.0]


def test_a_change_of_sign_is_named_and_no_value_is_flipped(served):
    """D77 : VOXR publie la meme charge positive dans un 40-F, negative dans un autre."""
    client, _, _ = served
    income = client.get(URL.format("VOXR")).json()["data"]["statements"]["IncomeStatement"]
    opex = _row(income, "ifrs-full_OperatingExpense")
    years = [c["fiscal_year_end"][:4] for c in income["columns"]]
    column = years.index("2024")
    entry = next(r for r in opex["restated"] if r["column"] == column)

    assert entry["sign_flip"] is True
    # Les valeurs servies restent celles des depots, signe compris.
    assert opex["values"][column] == 6_821_000.0
    assert entry["first_reported"] == -6_820_676.0
    assert opex["values"][years.index("2023")] < 0


def test_the_three_statements_and_the_ages_are_served(served):
    client, _, holder = served
    holder["today"] = CHECKED + timedelta(days=3)
    data = client.get(URL.format("EOG")).json()["data"]

    assert set(data["statements"]) == {"IncomeStatement", "BalanceSheet", "CashFlowStatement"}
    assert data["checked_on"] == "2026-11-29" and data["checked_age_days"] == 3
    assert data["computed_on"] == "2026-11-29" and data["computed_age_days"] == 3
    assert data["stale"] is False
    assert data["stale_after_days"] == FRESHNESS_MAX_AGE_DAYS["presented_statements"]
    assert data["latest_accession"] == data["filings"][0]["accession_no"]
    assert data["latest_filing_date"] == data["filings"][0]["filing_date"]
    assert len(data["filings"]) == 5


def test_a_stale_dataset_is_served_and_said_stale(served):
    client, _, holder = served
    threshold = FRESHNESS_MAX_AGE_DAYS["presented_statements"]
    holder["today"] = CHECKED + timedelta(days=threshold)
    assert client.get(URL.format("EOG")).json()["data"]["stale"] is False
    holder["today"] = CHECKED + timedelta(days=threshold + 1)
    data = client.get(URL.format("EOG")).json()["data"]

    assert data["stale"] is True
    assert data["statements"]["IncomeStatement"]["rows"], "périmé ne veut pas dire vide"


def test_a_foreign_form_is_served_like_a_10k(served):
    client, _, _ = served
    data = client.get(URL.format("VOXR")).json()["data"]

    assert data["form"] == "40-F"
    assert data["statements"]["IncomeStatement"]["fiscal_years"] == 4


def test_a_sec_filer_absent_from_the_dataset_is_not_an_empty_table(served):
    client, edgar, _ = served
    resp = client.get(URL.format("aapl"))

    assert resp.status_code == 200
    body = resp.json()
    assert body["data"] is None and body["source"] == "none"
    assert body["unavailable_reason"] == "not_in_dataset"
    assert body["sec_listed"] is True
    assert "watchlist" in body["detail"]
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
    assert resp.json()["error"] == "out_of_coverage"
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
        "symbol": "EOG", "family": "presented_statements",
    }
    assert edgar.calls == []


def test_a_failing_database_is_store_unreachable_too(monkeypatch):
    from fastapi.testclient import TestClient

    from app.db import database as db_module

    class _Broken:
        async def __aenter__(self):
            raise ConnectionError("connexion refusée")

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(db_module, "AsyncSessionLocal", lambda: _Broken())
    body = TestClient(_app(_Edgar())).get(URL.format("EOG")).json()

    assert body["unavailable_reason"] == "store_unreachable"


def test_the_route_is_mounted_on_the_real_application():
    from app.main import app

    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/api/v1/ticker/{symbol}/presented-statements" in paths


def test_the_worst_measured_title_fits_the_mcp_ceiling():
    """C5 : CRWD, le pire titre du panel, sous 100 000 octets au format servi."""
    from app.services.presented_statements import assemble

    filings = [f for f in _raw()["symbols"]["CRWD"]["filings"] if "statements" in f]
    size = len(json.dumps(assemble(filings), separators=(",", ":"), ensure_ascii=False).encode())
    assert size < 100_000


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
    asyncio.run(server.call_tool("ticker_presented_statements", {"symbol": "EOG"}))

    assert seen == [("/api/v1/ticker/EOG/presented-statements", None)]


def test_today_is_utc_like_the_job():
    assert route.today_utc() == datetime.now(timezone.utc).date()
    assert isinstance(route.today_utc(), date)

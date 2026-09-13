"""`GET /watchlist/metrics` sur un VRAI Postgres, et la garantie de non-ralentissement.

Le test central de ce module n'est pas une colonne : c'est que **l'endpoint des
six colonnes gratuites ne fait AUCUN appel des colonnes payantes**. Cette PR
tient sa promesse par construction — un endpoint séparé — et c'est
`test_the_free_endpoint_calls_nothing_paid` qui empêche cette séparation de se
reperdre.

Une mesure de temps ne conviendrait pas : elle dépend du réseau, de la machine
et du cache, donc elle serait instable là où la propriété, elle, est binaire.
On compte les APPELS.

Ce module écrit et supprime un schéma dédié ; le garde-fou est
`tests/db_guard.py`, partagé. Variable attendue : `TEST_DATABASE_URL`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.database import Base, get_db
from app.db.models import Universe, WatchlistItem
from app.exceptions import OutOfCoverageError, TickerNotFoundError
from app.routes.watchlist import router as watchlist_router
from app.services import watchlist_metrics as M
from tests.db_guard import make_engine

SCHEMA = "watchlist_metrics_test"
METRICS = Path(__file__).resolve().parent / "fixtures" / "watchlist_metrics"
SERIES = Path(__file__).resolve().parent / "fixtures" / "watchlist"
SNAPSHOT = date(2026, 8, 1)

PATH = "/api/v1/portfolio/watchlist"
METRICS_PATH = f"{PATH}/metrics"

SYMBOLS = ["EOG", "CRWD", "TTAN", "SBBP"]


def run(coro):
    return asyncio.run(coro)


def metrics_fixture(symbol: str) -> dict[str, Any]:
    name = f"metrics_{symbol.replace('.', '_')}.json"
    return json.loads((METRICS / name).read_text(encoding="utf-8"))


def series_rows(symbol: str) -> list[dict[str, Any]]:
    name = f"closes_{symbol.replace('.', '_')}.json"
    path = SERIES / name
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["rows"]


UNIVERSE_ROWS = [
    dict(symbol="EOG", name="EOG Resources, Inc.", sector="Energy",
         industry="Oil & Gas E&P", country="United States", market_cap="Large Cap",
         exchange="NYQ", mic="XNYS", summary=None, delisted=False),
    dict(symbol="CRWD", name="CrowdStrike Holdings, Inc. Class A",
         sector="Technology", industry="Software—Infrastructure",
         country="United States", market_cap="Large Cap", exchange="NMS",
         mic="XNAS", summary=None, delisted=False),
    dict(symbol="TTAN", name="ServiceTitan Inc. Class A Common Stock",
         sector="Technology", industry="Software—Application",
         country="United States", market_cap="Mid Cap", exchange="NMS",
         mic="XNAS", summary=None, delisted=False),
    dict(symbol="SBBP", name="Strongbridge Biopharma plc", sector="Healthcare",
         industry="Biotechnology", country="Ireland", market_cap="Small Cap",
         exchange="NMS", mic="XNAS", summary=None, delisted=False),
]


class _CountingYFinance:
    """Un double qui rend les données RÉELLES et compte ce qu'on lui demande.

    Les deux compteurs sont séparés : c'est leur écart qui prouve la
    séparation des deux endpoints.
    """

    def __init__(self) -> None:
        self.history_calls: list[str] = []
        self.quote_calls: list[str] = []

    async def get_history(self, symbol: str, **kwargs: Any) -> list[dict[str, Any]]:
        self.history_calls.append(symbol)
        rows = series_rows(symbol)
        if not rows:
            raise TickerNotFoundError()
        return rows

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        self.quote_calls.append(symbol)
        return metrics_fixture(symbol)["quote"]


class _CountingRisk:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def compute_ticker_volatility(self, symbol: str) -> dict[str, Any]:
        self.calls.append(symbol)
        data = metrics_fixture(symbol)
        if data["volatility_error"] == "OutOfCoverageError":
            raise OutOfCoverageError(symbol, "436 séances exploitables, 1000 requises")
        if data["volatility_error"]:
            raise TickerNotFoundError()
        return data["volatility"]


@pytest.fixture(scope="module")
def engine():
    engine = make_engine(SCHEMA)

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[WatchlistItem.__table__, Universe.__table__],
            )
            await conn.execute(
                Universe.__table__.insert(),
                [
                    {**row, "snapshot_date": SNAPSHOT, "snapshot_date_source": "test"}
                    for row in UNIVERSE_ROWS
                ],
            )

    async def _teardown() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await engine.dispose()

    run(_setup())
    try:
        yield engine
    finally:
        run(_teardown())


@pytest.fixture
def client(engine):
    """Une `FastAPI()` nue, aucun lifespan — donc aucun `init_db`.

    Même raison que `test_watchlist_endpoints` : `with TestClient(app)`
    démarrerait le lifespan sur l'engine de `DATABASE_URL`.
    """
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _seed() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'TRUNCATE TABLE "{SCHEMA}".watchlist'))
            await conn.execute(
                WatchlistItem.__table__.insert(), [{"symbol": s} for s in SYMBOLS]
            )

    run(_seed())

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    app = FastAPI()
    app.include_router(watchlist_router)
    app.dependency_overrides[get_db] = _override_get_db
    app.state.yfinance = _CountingYFinance()
    app.state.risk = _CountingRisk()
    return TestClient(app)


# ---------------------------------------------------------------------------
# LA GARANTIE : le chemin gratuit n'appelle rien de payant
# ---------------------------------------------------------------------------


def test_the_free_endpoint_calls_nothing_paid(client):
    """Le test qui porte la promesse de cette PR.

    L'endpoint des six colonnes gratuites fait **un `history` par titre et rien
    d'autre** : zéro relevé de cotation, zéro fit GARCH. Ce n'est pas une
    mesure de temps — instable par nature — c'est un compte d'appels, et la
    propriété est binaire.

    Il échoue le jour où quelqu'un glisserait les colonnes payantes dans la
    réponse gratuite, avec ou sans paramètre.
    """
    client.get(PATH)

    assert sorted(client.app.state.yfinance.history_calls) == sorted(SYMBOLS)
    assert client.app.state.yfinance.quote_calls == []
    assert client.app.state.risk.calls == []


def test_the_paid_endpoint_calls_nothing_free(client):
    """La réciproque : les colonnes payantes ne refont pas la série d'un an.

    Sans ça, l'endpoint différé paierait deux fois — une série d'un an dont il
    n'a aucun usage, en plus des deux paniers qu'il doit vraiment chercher.
    """
    client.get(METRICS_PATH)

    assert client.app.state.yfinance.history_calls == []
    assert sorted(client.app.state.yfinance.quote_calls) == sorted(SYMBOLS)
    assert sorted(client.app.state.risk.calls) == sorted(SYMBOLS)


def test_the_free_payload_carries_no_paid_field(client):
    """Et la forme gratuite n'a pas bougé : aucune clé payante n'y est apparue."""
    item = client.get(PATH).json()["items"][0]

    for field in M.empty_metrics():
        assert field not in item, field


# ---------------------------------------------------------------------------
# Les trois colonnes, servies par la route
# ---------------------------------------------------------------------------


def test_a_complete_row_carries_the_three_columns(client):
    body = client.get(METRICS_PATH).json()
    rows = {row["symbol"]: row for row in body["items"]}

    assert body["count"] == body["total"] == 4
    eog = rows["EOG"]
    assert eog["pe_ratio"] == pytest.approx(11.467704)
    assert eog["dividend_yield_pct"] == pytest.approx(2.77)
    assert eog["volatility_annualized_pct"] == pytest.approx(28.333941264383807)
    assert eog["currency"] == "USD"


def test_no_dividend_is_null_and_the_row_survives(client):
    rows = {row["symbol"]: row for row in client.get(METRICS_PATH).json()["items"]}

    crwd = rows["CRWD"]
    assert crwd["dividend_yield_pct"] is None
    assert crwd["dividend_yield_unavailable_reason"] == "not_published"
    assert crwd["pe_ratio"] == pytest.approx(5168.5005)
    assert crwd["volatility_annualized_pct"] == pytest.approx(63.32067304692059)


def test_a_short_history_nulls_only_its_own_column(client):
    rows = {row["symbol"]: row for row in client.get(METRICS_PATH).json()["items"]}

    ttan = rows["TTAN"]
    assert ttan["volatility_annualized_pct"] is None
    assert ttan["volatility_unavailable_reason"] == "insufficient_history"
    assert ttan["currency"] == "USD"


def test_a_silent_source_keeps_its_row(client):
    rows = {row["symbol"]: row for row in client.get(METRICS_PATH).json()["items"]}

    assert "SBBP" in rows
    assert rows["SBBP"]["volatility_unavailable_reason"] == "source_unavailable"
    assert rows["SBBP"]["pe_ratio"] is None


def test_every_row_carries_the_same_keys(client):
    items = client.get(METRICS_PATH).json()["items"]

    assert len({frozenset(row) for row in items}) == 1
    assert len(items) == 4


def test_an_empty_watchlist_answers_200_with_an_empty_list(client, engine):
    async def _empty() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'TRUNCATE TABLE "{SCHEMA}".watchlist'))

    run(_empty())

    response = client.get(METRICS_PATH)

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0
    # Et aucun appel réseau : une liste vide ne doit rien coûter.
    assert client.app.state.yfinance.quote_calls == []
    assert client.app.state.risk.calls == []


def test_the_page_survives_missing_services(client):
    """Sans service de cotation ni de risque, la réponse sort quand même."""
    del client.app.state.yfinance
    del client.app.state.risk

    body = client.get(METRICS_PATH).json()

    assert body["count"] == 4
    for row in body["items"]:
        assert row["pe_ratio"] is None
        assert row["volatility_unavailable_reason"] == "source_unavailable"

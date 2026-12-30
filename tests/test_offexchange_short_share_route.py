"""R72-2b — la route `/markets/offexchange-short-share` sert le jeu du soir tel qu'écrit.

Hors réseau : le jeu est écrit par le VRAI passage du soir
(`scripts.refresh_offexchange_short_share.run`) depuis les sources rebâties de
`tests/test_offexchange_short_share._sources`, dans un vrai moteur SQLite. La
route ne touche jamais FINRA, Wikipédia ni Yahoo.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.routes import offexchange_short_share as route
from app.services import offexchange_short_share as oss
from scripts import refresh_offexchange_short_share as ross
from tests.test_offexchange_short_share import TODAY, _sources

URL = "/api/v1/markets/offexchange-short-share"


def _client(monkeypatch, **sources):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool

    from app.db import database as db_module
    from app.db.models import OffExchangeShortShare

    holder: dict[str, Any] = {"today": TODAY}
    monkeypatch.setattr(route, "today_utc", lambda: holder["today"])
    composition, finra, closes, calls = _sources(**sources)
    holder["calls"] = calls

    async def _setup() -> None:
        engine = create_async_engine(
            "sqlite+aiosqlite://", poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
        holder["engine"] = engine
        async with engine.begin() as conn:
            await conn.run_sync(OffExchangeShortShare.__table__.create)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        if holder.get("write", True):
            await ross.run(
                today=TODAY, dry_run=False, session_factory=factory,
                composition=composition, finra=finra, closes=closes,
            )
        monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)

    app = FastAPI()
    app.include_router(route.router)
    client = TestClient(app)
    client.__enter__()
    return client, holder, _setup


@pytest.fixture()
def served(monkeypatch: pytest.MonkeyPatch):
    """Neuf séances du 16 au 29/12 (le 25 férié), trois clôtures manquantes le 29."""
    client, holder, setup = _client(
        monkeypatch, holiday=date(2026, 12, 25), no_close={TODAY: {"S1", "S2", "S3"}},
    )
    client.portal.call(setup)
    yield client, holder
    client.portal.call(holder["engine"].dispose)
    client.__exit__(None, None, None)


def test_every_written_session_is_served_in_order_and_no_source_is_read(served):
    client, holder = served
    before = {k: list(v) for k, v in holder["calls"].items()}
    body = client.get(URL).json()
    assert holder["calls"] == before  # jamais FINRA ni Yahoo à la requête
    assert body["source"] == route.SOURCE and body["family"] == "offexchange_short_share"
    data = body["data"]
    days = [s["session_date"] for s in data["sessions"]]
    assert days == sorted(days) and len(days) == data["sessions_count"] == 9
    assert "2026-12-25" not in days  # férié : pas de fichier FINRA, pas de ligne
    assert data["first_session"] == "2026-12-16" and data["last_session"] == "2026-12-29"
    one = next(s for s in data["sessions"] if s["session_date"] == "2026-12-28")
    assert one["value"] == pytest.approx(0.25) and data["unit"] == "fraction"
    assert one["coverage"] == 1.0 and one["members"] == one["covered"] == 100
    assert one["missing_finra"] == [] and one["missing_close"] == []
    assert one["short_dollar_volume"] == pytest.approx(1000.0)
    assert one["total_dollar_volume"] == pytest.approx(4000.0)


def test_a_null_session_is_served_with_its_reason_and_the_missing_NAMED(served):
    client, _ = served
    data = client.get(URL).json()["data"]
    last = data["sessions"][-1]
    assert last["session_date"] == TODAY.isoformat()
    assert last["value"] is None and last["null_reason"] == oss.NULL_LOW_COVERAGE
    assert last["missing_close"] == ["S1", "S2", "S3"] and last["missing_finra"] == []
    assert last["coverage"] == pytest.approx(0.97)
    assert data["sessions_null"] == 1


def test_the_label_is_the_module_one_and_never_says_purchase(served):
    client, _ = served
    data = client.get(URL).json()["data"]
    assert data["label"] == oss.LABEL
    assert "achat" not in data["label"].lower()
    assert data["coverage_threshold"] == oss.COVERAGE_THRESHOLD
    assert "ni un volume d'achat ni un signal" in data["not_a_purchase"]


def test_the_formula_source_is_cited_by_page_and_the_validation_is_aggregate_only(served):
    """Aucune valeur de la série publiée : seulement les écarts agrégés de R72 § 4."""
    client, _ = served
    data = client.get(URL).json()["data"]
    assert data["sources"]["formula"]["pages"] == [5, 7]
    assert data["sources"]["volumes"]["url_pattern"] == oss.FINRA_URL
    assert data["validation"]["median_abs_gap_points"] == 0.04
    assert data["validation"]["sessions"] == 250
    assert all(not isinstance(v, list) for v in data["validation"].values())
    # Les chiffres servis sont ceux du gel de R72, arrondis, jamais recopiés de mémoire.
    with open("docs/phase0/indice-achats-hors-bourse.json", encoding="utf-8") as fh:
        gel = json.load(fh)["against_published"]["dollar_weighted_sp500"]
    served_v = data["validation"]
    assert served_v["sessions"] == gel["sessions"]
    assert served_v["window"] == {"from": gel["first"], "to": gel["last"]}
    assert served_v["median_abs_gap_points"] == round(gel["median_abs_gap_pts"], 2)
    assert served_v["max_abs_gap_points"] == round(gel["max_abs_gap_pts"], 2)
    assert served_v["level_correlation"] == round(gel["level_correlation"], 4)
    assert served_v["change_correlation"] == round(gel["daily_change_correlation"], 4)
    assert "published" not in served_v and "url" not in json.dumps(served_v)


@pytest.mark.parametrize("extra, stale", [(4, False), (5, True)])
def test_stale_follows_the_health_threshold_on_the_last_session(served, extra, stale):
    client, holder = served
    assert FRESHNESS_MAX_AGE_DAYS["offexchange_short_share"] == 4
    holder["today"] = TODAY + timedelta(days=extra)
    data = client.get(URL).json()["data"]
    assert data["age_days"] == extra and data["stale"] is stale
    assert data["stale_after_days"] == 4


def test_an_empty_table_says_no_rows(monkeypatch):
    client, holder, setup = _client(monkeypatch)
    holder["write"] = False
    client.portal.call(setup)
    try:
        body = client.get(URL).json()
        assert body == {
            "source": "none", "data": None, "unavailable_reason": "no_rows",
            "family": "offexchange_short_share",
        }
    finally:
        client.portal.call(holder["engine"].dispose)
        client.__exit__(None, None, None)


def test_no_database_says_store_unreachable(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db import database as db_module

    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    app = FastAPI()
    app.include_router(route.router)
    with TestClient(app) as client:
        body = client.get(URL).json()
    assert body["data"] is None and body["unavailable_reason"] == "store_unreachable"


def test_the_route_is_mounted_in_the_app():
    from app.main import app

    assert URL in {getattr(r, "path", None) for r in app.routes}


# --- L'outil MCP ---------------------------------------------------------------------------


def _tool():
    import asyncio

    from app.mcp_server import build_server

    return {t.name: t for t in asyncio.run(build_server().list_tools())}[
        "markets_offexchange_short_share"
    ]


def test_the_mcp_tool_takes_no_argument_and_names_what_the_figure_is_not():
    tool = _tool()
    assert not tool.inputSchema.get("properties")
    d = tool.description
    assert "DÉCLARÉE vendue à découvert" in d or "déclarée vendue à découvert" in d
    assert "n'est PAS un volume d'achat" in d
    assert "AUCUN SEUIL, AUCUN VERDICT" in d
    assert "null_reason" in d and "NOMMÉS" in d

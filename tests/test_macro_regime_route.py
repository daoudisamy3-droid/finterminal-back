"""Lot 10a-3 — servir l'axe stress : la route LIT la table, l'outil RELAIE la route.

Hors réseau, sur un vrai moteur SQLite. Ce qui se teste ici, c'est ce que la
route sert de la ligne écrite par le job du lot 10a-2 — et surtout qu'elle
NOMME ses absences au lieu de rendre une probabilité par défaut.
"""

import asyncio
import json
from datetime import date, datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp.server.fastmcp import FastMCP
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import Base
from app.db.models import MacroRegimeStress
from app.routes import macro as macro_routes
from app.routes.macro import REGIME_DEFAULT_WEEKS, REGIME_MAX_WEEKS, router

PATH = "/api/v1/macro/us/regime/stress"


def _factory(rows: list[dict]):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as session:
            for values in rows:
                session.add(MacroRegimeStress(**values))
            await session.commit()

    asyncio.run(init())
    return factory


def _row(computed_on: date, *, points: int = 200, probability=0.8123, **over) -> dict:
    last = computed_on - timedelta(days=7)
    series = [
        {
            "date": (last - timedelta(weeks=points - 1 - i)).isoformat(),
            # Six décimales, comme `stress_regime` les arrondit : la taille servie en dépend.
            "stress_probability": round(0.1 + 0.8 * i / points, 6),
        }
        for i in range(points)
    ]
    values = {
        "series_id": "NFCI",
        "computed_on": computed_on,
        "computed_at": datetime(computed_on.year, computed_on.month, computed_on.day, 5, tzinfo=timezone.utc),
        "first_observation": date.fromisoformat(series[0]["date"]),
        "last_observation": last,
        "observations": points,
        "probability_basis": "filtered",
        "threshold": 0.5,
        "stress_probability": probability,
        "regime": "stressed" if probability is not None and probability > 0.5 else None,
        "stressed_regime_index": 1,
        "variances": json.dumps([0.0463, 1.2754]),
        "converged": True,
        "unavailable_reason": None,
        "fit_error": None,
        "series": json.dumps(series, separators=(",", ":")),
    }
    values.update(over)
    return values


def _get(monkeypatch, factory, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        return client.get(PATH, params=params)


def test_the_LATEST_calculation_is_served_with_its_basis_and_both_ages(monkeypatch):
    today = datetime.now(timezone.utc).date()
    factory = _factory([_row(today - timedelta(days=14), probability=0.1), _row(today - timedelta(days=4))])

    response = _get(monkeypatch, factory)

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "database"
    data = body["data"]
    assert data["computed_on"] == (today - timedelta(days=4)).isoformat()
    assert data["stress_probability"] == 0.8123
    assert data["regime"] == "stressed"
    assert data["probability_basis"] == "filtered"
    assert data["threshold"] == 0.5
    assert data["variances"] == [0.0463, 1.2754]
    # Les deux âges ne se confondent pas : le job a 4 jours, la donnée 11.
    assert data["computed_age_days"] == 4
    assert data["last_observation_age_days"] == 11


def test_the_series_is_a_TAIL_of_52_weeks_by_default_and_says_what_it_hides(monkeypatch):
    today = datetime.now(timezone.utc).date()
    factory = _factory([_row(today, points=200)])

    data = _get(monkeypatch, factory).json()["data"]

    assert data["series_points_total"] == 200
    assert data["series_points_served"] == REGIME_DEFAULT_WEEKS
    assert len(data["series"]) == REGIME_DEFAULT_WEEKS
    # Les plus RÉCENTES, dans l'ordre : la dernière est la dernière observation.
    assert data["series"][-1]["date"] == data["last_observation"]

    full = _get(monkeypatch, factory, weeks=REGIME_MAX_WEEKS).json()["data"]
    assert full["series_points_served"] == 200


def test_weeks_outside_its_bounds_is_a_422_before_any_read(monkeypatch):
    factory = _factory([])
    assert _get(monkeypatch, factory, weeks=0).status_code == 422
    assert _get(monkeypatch, factory, weeks=REGIME_MAX_WEEKS + 1).status_code == 422


def test_a_fit_without_probability_is_served_as_NULL_with_its_reason(monkeypatch):
    today = datetime.now(timezone.utc).date()
    row = _row(
        today, probability=None, regime=None, stressed_regime_index=None, variances=None,
        converged=False, unavailable_reason="fit_did_not_converge", series="[]",
    )
    data = _get(monkeypatch, _factory([row])).json()["data"]

    assert data["stress_probability"] is None
    assert data["regime"] is None
    assert data["variances"] is None
    assert data["unavailable_reason"] == "fit_did_not_converge"
    assert data["series"] == [] and data["series_points_total"] == 0


def test_no_row_is_NAMED_no_rows_never_a_default_probability(monkeypatch):
    body = _get(monkeypatch, _factory([])).json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "no_rows"}


def test_no_database_is_NAMED_store_unreachable_in_200(monkeypatch):
    response = _get(monkeypatch, None)
    assert response.status_code == 200
    assert response.json()["unavailable_reason"] == "store_unreachable"


def test_the_route_never_calls_FRED():
    """La route LIT ; elle ne doit pas pouvoir recalculer à la requête (0,62 s
    mesurés en Phase 0 pour un résultat inchangé toute la semaine)."""
    import inspect

    source = inspect.getsource(macro_routes.macro_regime_stress)
    assert "_fred(" not in source and "stress_regime(" not in source


def test_the_FULL_real_series_fits_under_the_MCP_transport_ceiling_for_years():
    """2 913 points au 2026-10-30, 52 de plus par an : la série entière doit
    tenir sous le plafond de 200 Ko, avec dix ans de marge.

    Mesurée au format SERVI — JSON compact, comme le rend Starlette. Avec les
    espaces de `json.dumps` par défaut, la même série pèse 228 Ko et ce test
    concluait au refus : le format compte autant que le nombre de points.
    """
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    today = datetime(2026, 11, 13, tzinfo=timezone.utc).date()
    row = MacroRegimeStress(**_row(today, points=2913 + 52 * 10, probability=0.123456))
    payload = macro_routes._stress_payload(row, today=today, weeks=REGIME_MAX_WEEKS)
    body = json.dumps(
        {"source": "database", "data": payload}, ensure_ascii=False, separators=(",", ":")
    )
    size = len(body.encode())
    assert payload["series_points_served"] == 3433
    assert size < PAYLOAD_LIMIT_BYTES, size


def test_the_tool_forwards_only_the_params_given(monkeypatch):
    import app.mcp_tools_data as module

    calls: list[tuple] = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params, narrow_with))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-regime")
    module.register(server)

    asyncio.run(server.call_tool("macro_regime_stress", {}))
    asyncio.run(server.call_tool("macro_regime_stress", {"weeks": 520}))

    assert calls[0] == (PATH, None, "un `weeks` plus petit")
    assert calls[1] == (PATH, {"weeks": 520}, "un `weeks` plus petit")

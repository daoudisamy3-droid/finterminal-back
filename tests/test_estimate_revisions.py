"""`GET /ticker/{symbol}/estimate-revisions` — lecture seule du snapshot d'estimations.

Deux niveaux :

1. la mise en forme pure (`app/services/estimate_revisions.py`), hors base ;
2. la route, sur une **vraie base SQLite en mémoire** (`aiosqlite`) où les
   deux tables du snapshot sont créées et peuplées : c'est le vrai `SELECT`
   de la route qui s'exécute. Aucune base externe n'est ouverte — le moteur
   est construit ici, jamais depuis `DATABASE_URL`, et seules les deux tables
   du snapshot y sont créées.

Les valeurs des lignes reprennent celles lues en production le 2026-09-16
(EOG `0y` 16,57 -> 16,93 en dix captures, le refus FMP 402 d'EOG, AIXA stocké
sous deux symboles depuis le 09/09) — `docs/phase0/analysts-yfinance.md`.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from app.services import estimate_revisions as rev

# Jour GELÉ. Les lignes du snapshot sont bâties relativement à lui, et
# l'horloge de la route est figée dessus par `_frozen_clock` : le test ne lit
# donc plus l'horloge du tout. Avant, `date.today()` était lu à la COLLECTE et
# la route relisait la sienne à la REQUÊTE — troisième exemplaire de la famille
# de #168 et #169, resté INERTE parce que ses lignes sont à 26 jours de leurs
# bornes, et une marge n'est pas une garde.
CLOCK_DAY = date(2026, 9, 16)
TODAY = CLOCK_DAY


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fige l'UNIQUE horloge de `app/routes/estimate_revisions.py`."""
    from app.routes import estimate_revisions as rev_routes

    monkeypatch.setattr(rev_routes, "today_local", lambda: CLOCK_DAY)


def _row(source: str, symbol: str, period_end: str, day: date, **values: Any) -> dict[str, Any]:
    base = {
        "source": source,
        "symbol": symbol,
        "period_type": "annual",
        "period_end": date.fromisoformat(period_end),
        "snapshot_date": day,
        "symbol_returned": symbol,
        "symbol_matches": True,
        "period_label": "0y" if source == "yfinance" else None,
        "fiscal_year": int(period_end[:4]),
        "fetched_at": datetime(day.year, day.month, day.day, 22, 0, tzinfo=timezone.utc),
    }
    base.update(values)
    return base


def _capture(source: str, symbol: str, day: date, status: str = "ok",
             http_status: int | None = 200, rows: int = 2, message: str | None = None) -> dict:
    return {
        "source": source, "symbol": symbol, "snapshot_date": day, "status": status,
        "rows_written": rows, "http_status": http_status, "error_message": message,
        "symbol_returned": symbol,
        "fetched_at": datetime(day.year, day.month, day.day, 22, 0, tzinfo=timezone.utc),
    }


# --- Mise en forme pure ------------------------------------------------------


def test_a_series_is_columnar_and_aligned_on_its_dates():
    days = [TODAY - timedelta(days=2), TODAY - timedelta(days=1), TODAY]
    rows = [
        _row("yfinance", "EOG", "2026-12-31", d, eps_avg=v, revenue_avg=29839714780.0)
        for d, v in zip(days, (16.57013, 16.63865, 16.93215))
    ]
    series = rev.build_series(rows)

    assert len(series) == 1
    s = series[0]
    assert s["snapshot_dates"] == [d.isoformat() for d in days]
    assert s["values"]["eps_avg"] == [16.57013, 16.63865, 16.93215]
    assert s["points"] == 3
    assert s["change"]["eps_avg"]["change_pct"] == pytest.approx(0.021847746517378027)
    assert s["change"]["revenue_avg"]["change_pct"] == 0.0


def test_rows_arrive_in_any_order_and_are_served_chronologically():
    rows = [
        _row("yfinance", "EOG", "2026-12-31", TODAY, eps_avg=2.0),
        _row("yfinance", "EOG", "2026-12-31", TODAY - timedelta(days=1), eps_avg=1.0),
    ]
    s = rev.build_series(rows)[0]

    assert s["values"]["eps_avg"] == [1.0, 2.0]
    assert s["change"]["eps_avg"]["first"] == 1.0


def test_two_sources_are_never_merged_into_one_series():
    rows = [
        _row("yfinance", "AAPL", "2026-09-27", TODAY, eps_avg=8.81),
        _row("fmp", "AAPL", "2026-09-27", TODAY, eps_avg=8.79),
    ]
    series = rev.build_series(rows)

    assert [(s["source"], s["values"]["eps_avg"]) for s in series] == [
        ("fmp", [8.79]), ("yfinance", [8.81]),
    ]


def test_each_source_serves_its_own_columns_only():
    """Pas de `null` par absence de CONCEPT : l'EBITDA n'est pas une colonne yfinance."""
    series = rev.build_series([
        _row("yfinance", "EOG", "2026-12-31", TODAY),
        _row("fmp", "BAC", "2026-12-31", TODAY),
    ])
    by_source = {s["source"]: s for s in series}

    assert "ebitda_avg" not in by_source["yfinance"]["values"]
    assert "eps_up_7d" in by_source["yfinance"]["values"]
    assert "eps_90d" in by_source["yfinance"]["values"]
    assert "ebitda_avg" in by_source["fmp"]["values"]
    assert "eps_up_7d" not in by_source["fmp"]["values"]
    assert by_source["fmp"]["fields"] == list(rev.SOURCE_FIELDS["fmp"])


def test_the_same_instrument_under_two_stored_symbols_stays_two_series():
    """Mesuré en prod : AIXA et AIXA.DE capturés tous deux depuis le 09/09."""
    series = rev.build_series([
        _row("yfinance", "AIXA", "2026-12-31", TODAY, eps_avg=0.73555),
        _row("yfinance", "AIXA.DE", "2026-12-31", TODAY, eps_avg=0.73555),
    ])

    assert sorted(s["stored_symbol"] for s in series) == ["AIXA", "AIXA.DE"]


def test_the_label_change_of_a_period_is_kept():
    """Un exercice est `+1y` avant de devenir `0y` : c'est de la donnée."""
    s = rev.build_series([
        _row("yfinance", "EOG", "2027-12-31", TODAY - timedelta(days=1), period_label="+1y"),
        _row("yfinance", "EOG", "2027-12-31", TODAY, period_label="0y"),
    ])[0]

    assert s["period_labels"] == ["+1y", "0y"]


def test_only_symbol_mismatches_are_listed():
    s = rev.build_series([
        _row("yfinance", "RIO", "2026-12-31", TODAY - timedelta(days=1)),
        _row("yfinance", "RIO", "2026-12-31", TODAY, symbol_returned="RIO.L", symbol_matches=False),
    ])[0]

    assert s["symbol_mismatch_dates"] == [TODAY.isoformat()]


@pytest.mark.parametrize(
    "values,expected",
    [
        ([None, None], None),
        ([1.5, None], None),
        ([0.0, 1.0], None),
        ([-2.0, -1.0], 0.5),
        ([2.0, 1.0], -0.5),
    ],
    ids=["aucune", "une-seule", "base-nulle", "bpa-negatif-remonte", "baisse"],
)
def test_the_change_is_only_computed_between_two_known_measures(values, expected):
    change = rev._change(["2026-09-01", "2026-09-02"], values)
    assert change["change_pct"] == expected


def test_captures_are_served_with_refusals():
    caps = rev.build_captures([
        _capture("fmp", "EOG", TODAY, status="refused", http_status=402, rows=0,
                 message="plan insuffisant (HTTP 402 Payment Required)"),
        _capture("yfinance", "EOG", TODAY - timedelta(days=1)),
    ])

    assert [c["status"] for c in caps] == ["ok", "refused"]
    assert caps[1]["http_status"] == 402
    assert set(caps[0]) == set(rev.CAPTURE_FIELDS)
    json.dumps(caps)


@pytest.mark.parametrize(
    "rows,captures,reason",
    [
        ([], [], rev.UNAVAILABLE_NO_CAPTURE),
        ([], [_capture("fmp", "TMDX", TODAY, status="refused", rows=0)], rev.UNAVAILABLE_NOTHING_WRITTEN),
        ([_row("yfinance", "TMDX", "2026-12-31", TODAY)], [], None),
    ],
)
def test_an_empty_answer_always_says_why(rows, captures, reason):
    payload = rev.build_payload(rows, captures, symbol="tmdx", days=30,
                                since=TODAY, source_filter=None)

    assert payload["unavailable_reason"] == reason
    assert payload["coverage"]["requested_symbol"] == "TMDX"


def test_the_unreachable_store_is_not_an_absence():
    payload = rev.store_unreachable_payload(symbol="EOG", days=30, since=TODAY, source_filter=None)

    assert payload["unavailable_reason"] == rev.UNAVAILABLE_STORE
    assert payload["series"] == [] and payload["captures"] == []


@pytest.mark.parametrize(
    "symbol,expected",
    [("AIXA", ["AIXA", "AIXA.DE"]), ("aixa.de", ["AIXA.DE", "AIXA"]), ("EOG", ["EOG"])],
)
def test_both_forms_of_a_mapped_symbol_are_searched(symbol, expected):
    assert rev.candidate_symbols(symbol) == expected


def test_the_default_window_of_the_widest_source_fits_under_the_mcp_ceiling():
    """Le pire cas mesuré : un titre FMP, 10 exercices, 20 champs, 30 jours.

    Valeurs aux ordres de grandeur réels (BAC en prod) : c'est le NOMBRE de
    caractères qui pèse, pas la valeur. Le même payload à 60 jours dépasse le
    plafond — c'est ce qui a fixé le défaut à 30.
    """
    def payload(days: int) -> dict:
        rows = []
        for offset in range(days):
            day = TODAY - timedelta(days=offset)
            for year in range(2020, 2030):
                values = {f: 131389603524.123 for f in rev.SOURCE_FIELDS["fmp"]}
                values.update(eps_low=6.68639, eps_avg=6.82, eps_high=7.01358,
                              num_analysts_eps=15, num_analysts_revenue=12)
                rows.append(_row("fmp", "BAC", f"{year}-12-31", day, **values))
        caps = [_capture("fmp", "BAC", TODAY - timedelta(days=o), rows=10) for o in range(days)]
        data = rev.build_payload(rows, caps, symbol="BAC", days=days,
                                 since=TODAY - timedelta(days=days - 1), source_filter=None)
        return {"source": "estimates_snapshot", "data": data, "symbol": "BAC",
                "family": rev.FAMILY}

    size_default = len(json.dumps(payload(rev.DEFAULT_DAYS)).encode("utf-8"))
    size_sixty = len(json.dumps(payload(60)).encode("utf-8"))

    assert size_default < 200_000
    assert size_sixty > 200_000


# --- La route, sur une vraie base SQLite en mémoire -------------------------------


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool

    from app.db import database as db_module
    from app.db.models import AnalystEstimatesCapture, AnalystEstimatesSnapshot, Base
    from app.routes.estimate_revisions import router

    app = FastAPI()
    app.include_router(router)
    engine_holder: dict[str, Any] = {}

    rows = []
    for offset, (eps0, eps1) in enumerate(
        [(16.93215, 14.73138), (16.87215, 14.66552), (16.57013, 14.35556)]
    ):
        day = TODAY - timedelta(days=offset)
        rows.append(_row("yfinance", "EOG", "2026-12-31", day, eps_avg=eps0,
                         eps_up_7d=0, eps_down_30d=11, eps_7d=16.57013))
        rows.append(_row("yfinance", "EOG", "2027-12-31", day, eps_avg=eps1, period_label="+1y"))
    # Hors fenêtre de 30 jours : ne doit jamais sortir par défaut.
    rows.append(_row("yfinance", "EOG", "2026-12-31", TODAY - timedelta(days=40), eps_avg=99.0))
    rows.append(_row("yfinance", "AIXA", "2026-12-31", TODAY, eps_avg=0.73555))
    rows.append(_row("yfinance", "AIXA.DE", "2026-12-31", TODAY, eps_avg=0.73555))
    rows.append(_row("fmp", "BAC", "2026-12-31", TODAY, eps_avg=4.64277,
                     ebitda_avg=41717859541.0))
    captures = [
        _capture("yfinance", "EOG", TODAY),
        _capture("fmp", "EOG", TODAY, status="refused", http_status=402, rows=0,
                 message="plan insuffisant (HTTP 402 Payment Required)"),
        _capture("fmp", "TMDX", TODAY, status="refused", http_status=402, rows=0),
    ]

    async def _setup() -> None:
        engine = create_async_engine(
            "sqlite+aiosqlite://", poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
        engine_holder["engine"] = engine
        async with engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[AnalystEstimatesSnapshot.__table__, AnalystEstimatesCapture.__table__],
            )
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            session.add_all([AnalystEstimatesSnapshot(**r) for r in rows])
            session.add_all([AnalystEstimatesCapture(**c) for c in captures])
            await session.commit()
        monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)

    with TestClient(app) as test_client:
        test_client.portal.call(_setup)
        yield test_client
        test_client.portal.call(engine_holder["engine"].dispose)


def test_the_route_serves_the_captured_history(client):
    body = client.get("/api/v1/ticker/eog/estimate-revisions").json()

    assert body["source"] == "estimates_snapshot"
    assert body["family"] == "estimate_revisions"
    assert body["symbol"] == "EOG"
    data = body["data"]
    assert data["unavailable_reason"] is None
    current = next(s for s in data["series"] if s["period_end"] == "2026-12-31")
    assert current["values"]["eps_avg"] == [16.57013, 16.87215, 16.93215]
    assert current["values"]["eps_down_30d"] == [11, 11, 11]
    assert current["values"]["eps_up_7d"] == [0, 0, 0]  # un zéro de comptage est un fait
    assert data["coverage"]["points"] == 6
    assert data["coverage"]["days"] == rev.DEFAULT_DAYS


def test_the_window_excludes_older_captures_and_widens_on_demand(client):
    narrow = client.get("/api/v1/ticker/EOG/estimate-revisions").json()["data"]
    wide = client.get("/api/v1/ticker/EOG/estimate-revisions?days=60").json()["data"]

    assert 99.0 not in [v for s in narrow["series"] for v in s["values"]["eps_avg"]]
    assert 99.0 in [v for s in wide["series"] for v in s["values"]["eps_avg"]]


def test_the_refusal_is_served_next_to_the_series(client):
    data = client.get("/api/v1/ticker/EOG/estimate-revisions").json()["data"]

    refusals = [c for c in data["captures"] if c["status"] == "refused"]
    assert refusals and refusals[0]["http_status"] == 402
    assert data["coverage"]["sources"] == ["yfinance"]


def test_the_source_filter_applies_to_series_and_captures(client):
    data = client.get("/api/v1/ticker/EOG/estimate-revisions?source=fmp").json()["data"]

    assert data["series"] == []
    assert {c["source"] for c in data["captures"]} == {"fmp"}
    assert data["unavailable_reason"] == rev.UNAVAILABLE_NOTHING_WRITTEN


@pytest.mark.parametrize("query", ["source=finnhub", "days=0", "days=1096"])
def test_bad_parameters_are_refused(client, query):
    assert client.get(f"/api/v1/ticker/EOG/estimate-revisions?{query}").status_code == 422


def test_the_quote_form_finds_the_portfolio_form_and_keeps_both(client):
    data = client.get("/api/v1/ticker/AIXA.DE/estimate-revisions").json()["data"]

    assert data["coverage"]["stored_symbols"] == ["AIXA", "AIXA.DE"]
    assert len(data["series"]) == 2


def test_fmp_series_carry_fmp_columns(client):
    series = client.get("/api/v1/ticker/BAC/estimate-revisions").json()["data"]["series"]

    assert series[0]["source"] == "fmp"
    assert series[0]["values"]["ebitda_avg"] == [41717859541.0]
    assert series[0]["period_labels"] == [None]


def test_a_symbol_never_captured_answers_200_with_its_reason(client):
    body = client.get("/api/v1/ticker/RIO.L/estimate-revisions").json()

    assert body["source"] == "estimates_snapshot"
    assert body["data"]["unavailable_reason"] == rev.UNAVAILABLE_NO_CAPTURE


def test_a_refused_only_symbol_is_not_a_never_captured_one(client):
    data = client.get("/api/v1/ticker/TMDX/estimate-revisions").json()["data"]

    assert data["unavailable_reason"] == rev.UNAVAILABLE_NOTHING_WRITTEN


def test_a_missing_database_is_store_unreachable_not_empty(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db import database as db_module
    from app.routes.estimate_revisions import router

    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    app = FastAPI()
    app.include_router(router)
    body = TestClient(app).get("/api/v1/ticker/EOG/estimate-revisions").json()

    assert body["source"] == "none"
    assert body["data"]["unavailable_reason"] == rev.UNAVAILABLE_STORE


def test_a_failing_database_is_store_unreachable_too(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db import database as db_module
    from app.routes.estimate_revisions import router

    class _Broken:
        async def __aenter__(self):
            raise ConnectionError("connexion refusée")

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(db_module, "AsyncSessionLocal", lambda: _Broken())
    app = FastAPI()
    app.include_router(router)
    body = TestClient(app).get("/api/v1/ticker/EOG/estimate-revisions").json()

    assert body["source"] == "none"
    assert body["data"]["unavailable_reason"] == rev.UNAVAILABLE_STORE


def test_the_route_is_mounted_on_the_real_application():
    from app.main import app

    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/api/v1/ticker/{symbol}/estimate-revisions" in paths
    assert "/api/v1/ticker/{symbol}/analyst-actions" in paths
    assert "/api/v1/ticker/{symbol}/growth-estimates" in paths

"""Les neuf matières premières par catégorie (badges de Marchés › Matières premières).

Hors réseau : séances RÉELLES de Yahoo (`period="2y"`, `interval="1d"`) pour
les neuf contrats, enregistrées le 2027-01-01 (dernière séance : 2026-12-31),
colonnes Date et Close seules : `tests/fixtures/commodity_performance/`.
"""

from __future__ import annotations

import gzip
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import SourceUnavailableError
from app.routes import discovery as routes
from app.services import commodity_performance as CP
from app.services.commodity_detail import FIRST_NINE, PANEL, SERVED
from app.services.sector_performance import minus_months

FIXTURE = json.load(gzip.open(
    Path(__file__).parent / "fixtures" / "commodity_performance" / "series_2y.json.gz",
    "rt", encoding="utf-8",
))
SERIES = FIXTURE["series"]
NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


def _closes(symbol: str) -> list[tuple[date, float]]:
    return [(date.fromisoformat(b["Date"][:10]), b["Close"]) for b in SERIES[symbol]]


def _expected(symbol: str, bound: date) -> tuple[float, str]:
    rows = _closes(symbol)
    d_close = rows[-1][1]
    ref_day, ref_close = [r for r in rows if r[0] <= bound][-1]
    return round(d_close / ref_close - 1, 6), ref_day.isoformat()


@pytest.fixture
def client(monkeypatch):
    state: dict[str, Any] = {"asked": [], "down": set()}

    class _YF:
        async def get_history(self, symbol, period="max", interval="1d", *, settled_day=None):
            state["asked"].append((symbol, period))
            if symbol in state["down"]:
                raise SourceUnavailableError("yfinance", "panne simulee")
            return SERIES[symbol]

    monkeypatch.setattr(routes, "_utcnow", lambda: NOW)
    app = FastAPI()
    app.include_router(routes.router)
    app.state.yfinance = _YF()
    c = TestClient(app)
    c.state = state  # type: ignore[attr-defined]
    return c


def test_the_nine_are_grouped_once_each_in_the_tab_order() -> None:
    symbols = [s for _, _, group in CP.CATEGORIES for s in group]
    # R164 : le détail sert vingt-deux contrats, cette vue reste sur les neuf cartes.
    assert sorted(symbols) == sorted(FIRST_NINE) == sorted(CP.KEYS)
    assert [k for k, _, _ in CP.CATEGORIES] == ["precious", "energy", "industrial", "agriculture"]


def test_the_route_reads_two_years_for_the_nine(client) -> None:
    body = client.get("/api/v1/markets/commodities-performance").json()
    assert body["source"] == "yfinance"
    assert sorted(client.state["asked"]) == sorted((s, "2y") for s in FIRST_NINE)
    assert body["data"]["served"] == body["data"]["total"] == 9


def test_the_horizons_match_the_recorded_closes(client) -> None:
    body = client.get("/api/v1/markets/commodities-performance").json()
    lines = {m["symbol"]: m for c in body["data"]["categories"] for m in c["members"]}
    gold = lines["GC=F"]
    assert gold["d"] == "2026-12-31" and gold["excluded_partial"] is None
    d = date(2026, 12, 31)
    for horizon, bound in (("week", date(2026, 12, 24)), ("month", minus_months(d, 1)),
                           ("year", minus_months(d, 12))):
        value, ref = _expected("GC=F", bound)
        assert gold["horizons"][horizon] == {"value": value, "ref_date": ref, "unavailable_reason": None}
    rows = _closes("GC=F")
    assert gold["horizons"]["day"]["value"] == round(rows[-1][1] / rows[-2][1] - 1, 6)


def test_each_line_carries_the_detail_basis_and_its_card_key(client) -> None:
    body = client.get("/api/v1/markets/commodities-performance").json()
    for cat in body["data"]["categories"]:
        for m in cat["members"]:
            assert m["basis"] == SERVED[m["symbol"]]["basis"]
            assert m["key"] == CP.KEYS[m["symbol"]]
    assert "indice" in body["data"]["category_note"]
    # Aucun chiffre de catégorie : une moyenne serait un indice inventé.
    assert all(set(c) == {"key", "label", "members"} for c in body["data"]["categories"])


def test_a_silent_series_is_a_named_line_not_a_gap(client) -> None:
    client.state["down"].add("PL=F")
    body = client.get("/api/v1/markets/commodities-performance").json()
    plat = body["data"]["categories"][0]["members"][2]
    assert plat["symbol"] == "PL=F" and plat["served"] is False
    assert plat["unavailable_reason"] == "yfinance_unreachable"
    assert body["data"]["served"] == 8


def test_all_silent_is_source_none(client) -> None:
    client.state["down"].update(PANEL)
    body = client.get("/api/v1/markets/commodities-performance").json()
    assert body["source"] == "none" and body["unavailable_reason"] == "no_commodity_series_served"


def test_the_payload_stays_small(client) -> None:
    raw = client.get("/api/v1/markets/commodities-performance").content
    assert len(raw) < 204_800
    assert len(raw) < 12_000


def test_no_verdict_word_is_served(client) -> None:
    text = client.get("/api/v1/markets/commodities-performance").text.lower()
    for word in ("achat", "vente", "acheter", "vendre", "surperform", "sous-perform", "signal"):
        assert word not in text

"""`/portfolio/macro-context` applique la règle d'indice de `risk-metrics` (D39)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import SourceUnavailableError
from app.routes import portfolio as routes

PATH = "/api/v1/portfolio/macro-context"
FROZEN = json.loads(
    Path("docs/phase0/indice-macro-context.json").read_text(encoding="utf-8")
)["markets"]


def _tx(ticker: str) -> dict:
    return {
        "id": 1, "ticker": ticker, "transaction_type": "BUY", "date": "2026-03-03",
        "quantity": 1.0, "price_native": 100.0, "currency": "USD",
        "company": ticker, "isin": None, "fees_native": 0, "fx_rate_to_eur": 1.0,
    }


class _YF:
    def __init__(self, markets: dict):
        self.markets = markets
        self.info_calls: list[str] = []

    async def get_info(self, symbol: str) -> dict:
        self.info_calls.append(symbol)
        market = self.markets[symbol]
        if isinstance(market, Exception):
            raise market
        return {"market": market}

    async def get_yahoo_quote_enriched(self, symbol: str) -> dict:
        return {
            "price": 1.0, "percent_change": None, "price_date": "2026-11-27",
            "change_unavailable_reason": "previous_close_unavailable",
        }


class _Cache:
    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


def _get(tickers: list[str], markets: dict) -> tuple[dict, _YF]:
    class _Row:
        def __init__(self, d):
            self._d = d

        def to_dict(self):
            return self._d

    class _Result:
        def scalars(self):
            return self

        def all(self):
            return [_Row(_tx(t)) for t in tickers]

    class _DB:
        async def execute(self, *a, **k):
            return _Result()

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_db] = lambda: _DB()
    yf = _YF(markets)
    app.state.yfinance = yf
    app.state.cache = _Cache()
    body = TestClient(app).get(PATH).json()
    return {p["ticker"]: p for p in body["positions_with_index"]}, yf


def test_every_held_line_gets_the_index_of_the_written_rule() -> None:
    lines, _ = _get(list(FROZEN), dict(FROZEN))
    served = {t: (p["index_ref"]["symbol"], p["index_selection"]) for t, p in lines.items()}
    assert served == {
        "RIO": ("^FTSE", "portfolio_mapping"),
        "AIXA": ("^GDAXI", "portfolio_mapping"),
        "EOG": ("^GSPC", "portfolio_mapping"),
        "TMDX": ("^GSPC", "market_rule"),
        "AIXA.DE": ("^GDAXI", "portfolio_mapping"),
        "TTAN": ("^GSPC", "market_rule"),
    }
    assert lines["TMDX"]["index_ref"]["name"] == "S&P 500"


def test_a_line_of_the_manual_list_costs_no_metadata_call() -> None:
    _, yf = _get(["RIO", "AIXA", "AIXA.DE", "TMDX"], {"TMDX": "us_market"})
    assert yf.info_calls == ["TMDX"]


@pytest.mark.parametrize(
    "market",
    [None, "br_market", SourceUnavailableError("yfinance", "muet")],
    ids=["market absent", "marche non tabule", "source muette"],
)
def test_without_a_readable_tabulated_market_the_index_stays_null(market) -> None:
    lines, _ = _get(["ZZZZ"], {"ZZZZ": market})
    assert lines["ZZZZ"]["index_ref"] is None
    assert lines["ZZZZ"]["index_selection"] is None
    # La règle ne vaut que pour les indices : aucune matière n'est attribuée.
    assert lines["ZZZZ"]["commodities"] == []


def test_a_quote_is_the_official_one_with_its_session_and_its_reason() -> None:
    """D60 : la carte lit la même cotation que la page Marchés."""
    lines, _ = _get(["EOG"], dict(FROZEN))
    brent = next(c for c in lines["EOG"]["commodities"] if c["symbol"] == "BZ=F")
    for quote in (lines["EOG"]["index_ref"], brent):
        assert quote["price_date"] == "2026-11-27"
        assert quote["percent_change"] is None
        assert quote["change_unavailable_reason"] == "previous_close_unavailable"

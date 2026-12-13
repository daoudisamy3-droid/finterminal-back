"""D51 : la fiche d'une ligne détenue sous sa forme portefeuille (`AIXA`).

Mesuré le 2026-11-27 : `/ticker/AIXA/profile` rendait 404 pendant que
`AIXA.DE` répondait. La table de `ticker_mapping` est suivie pour les lectures
de marché, et pour elles seules.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.quote_symbol import HELD_FORM_FAMILIES, MARKET_FAMILIES, rewrite_path

PREFIX = "/api/v1/ticker/{symbol}/"


def _served_families() -> set[str]:
    return {
        r.path[len(PREFIX):] for r in app.routes
        if getattr(r, "path", "").startswith(PREFIX)
    }


def test_every_ticker_route_is_classified_exactly_once():
    """Une route neuve doit CHOISIR : cotation, ou forme détenue."""
    assert not MARKET_FAMILIES & HELD_FORM_FAMILIES
    assert _served_families() == MARKET_FAMILIES | HELD_FORM_FAMILIES


@pytest.mark.parametrize("family", sorted(MARKET_FAMILIES))
def test_market_read_follows_the_table(family):
    assert rewrite_path(f"/api/v1/ticker/aixa/{family}") == f"/api/v1/ticker/AIXA.DE/{family}"


@pytest.mark.parametrize("family", sorted(HELD_FORM_FAMILIES))
def test_stored_or_sec_read_keeps_the_held_form(family):
    path = f"/api/v1/ticker/AIXA/{family}"
    assert rewrite_path(path) == path


@pytest.mark.parametrize("path", [
    "/api/v1/ticker/ZZZZ/profile",
    "/api/v1/ticker/EOG/ohlcv",
    "/api/v1/ticker/AIXA.DE/profile",
    "/api/v1/portfolio/watchlist/AIXA",
])
def test_anything_else_is_untouched(path):
    assert rewrite_path(path) == path


class _Source:
    """Retient les symboles demandés ; ne rend jamais rien."""

    def __init__(self):
        self.seen: list[str] = []

    def __getattr__(self, name):
        async def _call(symbol, *args, **kwargs):
            self.seen.append(symbol)
            return None

        return _call


def test_the_served_route_reads_the_quote_symbol_and_says_so(monkeypatch):
    monkeypatch.delenv("FINTERMINAL_API_KEY", raising=False)
    source = _Source()
    for name in ("fmp", "edgar", "yfinance", "twelvedata"):
        monkeypatch.setattr(app.state, name, source, raising=False)

    body = TestClient(app).get("/api/v1/ticker/AIXA/quote").json()

    assert body["symbol"] == "AIXA.DE"
    assert source.seen and set(source.seen) == {"AIXA.DE"}


def test_the_all_in_one_route_is_gone():
    """R77 : `/all` recopiait cinq familles et avait divergé de ses voisines."""
    assert "all" not in _served_families()

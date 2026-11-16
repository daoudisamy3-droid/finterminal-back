"""Lot 9b — la route `/portfolio/sizing` et son outil MCP.

Hors réseau : `get_risk` et `load_sector_map` sont remplacés dans l'espace de
noms de la route. Ce qui se teste ici n'est pas l'arithmétique — elle a ses
propres tests dans `tests/test_volatility_sizing.py` — mais le CÂBLAGE : que les
σ servis soient bien ceux de `/portfolio/risk`, que le secteur passe par le
symbole de cotation, et que le panier d'actions reste un bloc séparé.
"""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.routes.portfolio as portfolio_routes
from app.db.database import get_db

# Extrait du payload RÉEL de `/portfolio/risk`, `as_of` 2026-11-06.
RISK = {
    "as_of": "2026-11-06",
    "base_currency": "USD",
    "lines_sharing_a_quote_ticker": {"AIXA.DE": ["AIXA", "AIXA.DE"]},
    "positions": [
        {
            "ticker": "RIO",
            "close_usd": 83.73,
            "volatility_annualized_pct": {"native": 29.015560479166858},
        },
        {
            "ticker": "AIXA",
            "close_usd": 33.95,
            "volatility_annualized_pct": {"native": 53.34512397482898},
        },
        {
            "ticker": "EOG",
            "close_usd": 147.13,
            "volatility_annualized_pct": {"native": 32.356696916193705},
        },
        {
            "ticker": "TMDX",
            "close_usd": 88.24,
            "volatility_annualized_pct": {"native": 72.53289499229693},
        },
        {
            "ticker": "AIXA.DE",
            "close_usd": 33.95,
            "volatility_annualized_pct": {"native": 53.34512397482898},
        },
        {
            "ticker": "TTAN",
            "close_usd": 81.77,
            "volatility_annualized_pct": {"native": 57.084182774426075},
        },
    ],
}

SECTORS = {
    "RIO": "Materials",
    "AIXA": "Information Technology",
    "EOG": "Energy",
    "TMDX": "Health Care",
    "AIXA.DE": "Information Technology",
    "TTAN": "Information Technology",
}


@pytest.fixture
def client(monkeypatch) -> TestClient:
    async def fake_risk(request: Any, db: Any) -> dict[str, Any]:
        return RISK

    async def fake_sectors(db: Any, tickers: Any) -> dict[str, str | None]:
        return {t: SECTORS.get(t) for t in tickers}

    monkeypatch.setattr(portfolio_routes, "get_risk", fake_risk)
    monkeypatch.setattr(portfolio_routes, "load_sector_map", fake_sectors)

    app = FastAPI()
    app.include_router(portfolio_routes.router)

    async def _db():
        yield None

    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_the_route_serves_the_target_weights_and_what_made_them(client):
    body = client.get("/api/v1/portfolio/sizing").json()
    assert body["as_of"] == "2026-11-06"
    sizing = body["sizing"]
    # Les plafonds déterminent tout : cinq sous-jacents à 20 %.
    assert sizing["weights"]["TMDX"] == pytest.approx(0.20, abs=5e-5)
    assert sizing["weights"]["AIXA"] == pytest.approx(0.10, abs=5e-5)
    # Et ce qui les a produits est SERVI, pas à deviner.
    assert "line:RIO" in sizing["binding"]
    assert sizing["passes"] >= 2
    assert sizing["by_sector"]["Information Technology"] == pytest.approx(0.40, abs=5e-5)
    assert sizing["by_underlying"]["AIXA.DE"] == pytest.approx(0.20, abs=5e-5)
    assert sizing["sigma_source"] == "position_own_history_annualized"


def test_the_sigmas_served_are_EXACTLY_those_of_the_risk_payload(client):
    """Le câblage qui compte : aucun second calcul de volatilité."""
    body = client.get("/api/v1/portfolio/sizing").json()
    attendu = {
        p["ticker"]: p["volatility_annualized_pct"]["native"] for p in RISK["positions"]
    }
    assert body["sigma_annualized_pct"] == attendu


def test_WITHOUT_an_amount_there_is_no_basket_at_all(client):
    """Pas de panier inventé : `null`, pas un bloc vide."""
    assert client.get("/api/v1/portfolio/sizing").json()["whole_shares"] is None


def test_WITH_an_amount_the_basket_is_a_SEPARATE_block_that_names_its_holes(client):
    body = client.get("/api/v1/portfolio/sizing", params={"amount": 500}).json()
    basket = body["whole_shares"]
    # `EOG` coûte 147,13 $ pour une cible de 100 $ : zéro action, et c'est dit.
    assert basket["zero_share_lines"] == ["EOG"]
    assert basket["min_amount"] == pytest.approx(735.65, abs=1.0)
    assert basket["uninvested"] > 0
    # Les poids cibles ne bougent pas d'un bit parce qu'on a demandé un panier.
    sans = client.get("/api/v1/portfolio/sizing").json()["sizing"]["weights"]
    assert body["sizing"]["weights"] == sans


def test_a_zero_or_negative_amount_is_refused_in_422(client):
    for montant in (0, -10):
        assert (
            client.get("/api/v1/portfolio/sizing", params={"amount": montant}).status_code
            == 422
        )


def test_a_line_whose_sector_is_unknown_is_NAMED_by_the_route(client, monkeypatch):
    """`AIXA` est absente d'`universe` : son secteur peut manquer, et le payload
    doit le dire au lieu de laisser la ligne hors de tout plafond en silence."""

    async def sans_aixa(db: Any, tickers: Any) -> dict[str, str | None]:
        return {t: (None if t == "AIXA" else SECTORS.get(t)) for t in tickers}

    monkeypatch.setattr(portfolio_routes, "load_sector_map", sans_aixa)
    sizing = client.get("/api/v1/portfolio/sizing").json()["sizing"]
    assert sizing["lines_without_sector"] == ["AIXA"]
    assert sizing["uncapped_sector_weight"] == pytest.approx(sizing["weights"]["AIXA"])


def test_the_basket_has_NO_currency_suffix_the_currency_is_base_currency(client):
    """D15 : v1 servait `price_eur` = 158,32 pour EOG, son cours en DOLLARS. Un
    nom en `_eur` sur un montant en USD trompe un lecteur du MCP ; la devise est
    `base_currency`, une seule fois, et aucun champ du panier ne la répète."""
    body = client.get("/api/v1/portfolio/sizing", params={"amount": 500}).json()
    assert body["shape_version"] == "v2"
    basket = body["whole_shares"]
    assert not [k for k in basket if k.endswith("_eur")]
    assert not [k for line in basket["lines"] for k in line if k.endswith("_eur")]
    assert not [k for k in basket["min_amount_per_line"] if k.endswith("_eur")]
    assert {"amount", "invested", "uninvested", "min_amount"} <= set(basket)
    priced = [line for line in basket["lines"] if line.get("shares") is not None]
    assert priced and {"price", "target_amount", "spent"} <= set(priced[0])


def test_the_payload_shape_is_stable(client):
    body = client.get("/api/v1/portfolio/sizing", params={"amount": 500}).json()
    assert set(body) == {
        "shape_version",
        "as_of",
        "base_currency",
        "lines",
        "lines_sharing_a_quote_ticker",
        "sigma_annualized_pct",
        "sectors",
        "sizing",
        "whole_shares",
    }

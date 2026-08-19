"""Endpoint `/ticker/{symbol}/short-interest` — gate, enveloppe, dégradation.

Monte le routeur ticker sur une app minimale, sans `lifespan` ni base : cet
endpoint ne dépend que de `app.state.finra`. On peut donc le tester sans
Postgres, et sans réseau.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import out_of_coverage_handler
from app.exceptions import OutOfCoverageError
from app.routes.ticker import router
from app.services import short_interest as si

FIXTURES = json.loads(
    (Path(__file__).parent / "fixtures" / "finra_short_interest.json").read_text(
        encoding="utf-8"
    )
)

TODAY = date(2026, 8, 19)


class StubFinra:
    """Service factice : rend ce qu'on lui donne, note ce qu'on lui demande."""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[tuple[str, int]] = []

    async def get_short_interest(
        self, symbol: str, years: int = 2, today: date | None = None
    ) -> Any:
        self.calls.append((symbol, years))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def make_client(finra: Any) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.finra = finra
    return TestClient(app)


def real(ticker: str) -> dict:
    return si.build_short_interest(
        FIXTURES[ticker],
        symbol=ticker,
        finra_symbol=si.to_finra_symbol(ticker),
        today=TODAY,
    )


# ---------------------------------------------------------------------------
# Enveloppe
# ---------------------------------------------------------------------------


def test_response_carries_the_standard_envelope() -> None:
    client = make_client(StubFinra(real("AAPL")))
    resp = client.get("/api/v1/ticker/AAPL/short-interest")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["source"] == "finra"
    assert payload["symbol"] == "AAPL"
    assert payload["family"] == "short_interest"
    assert payload["data"]["latest"]["settlement_date"] == "2026-07-31"


def test_years_parameter_is_forwarded() -> None:
    stub = StubFinra(real("AAPL"))
    client = make_client(stub)

    client.get("/api/v1/ticker/AAPL/short-interest", params={"years": 5})
    assert stub.calls == [("AAPL", 5)]


def test_years_is_bounded() -> None:
    client = make_client(StubFinra(real("AAPL")))
    assert client.get(
        "/api/v1/ticker/AAPL/short-interest", params={"years": 0}
    ).status_code == 422
    assert client.get(
        "/api/v1/ticker/AAPL/short-interest", params={"years": 99}
    ).status_code == 422


# ---------------------------------------------------------------------------
# Gate de couverture US — option (A), coût assumé
# ---------------------------------------------------------------------------


def test_non_us_ticker_is_404_out_of_coverage() -> None:
    client = make_client(StubFinra(real("AAPL")))
    resp = client.get("/api/v1/ticker/AIXA.DE/short-interest")

    assert resp.status_code == 404
    body = resp.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "AIXA.DE"
    assert body["detail"].startswith("Short interest FINRA —")


def test_dual_class_ticker_is_rejected_by_the_shared_gate() -> None:
    """`BRK-B` est couvert par FINRA (sous `BRKB`) mais rejeté par la gate.

    C'est le **coût assumé** de l'option (A) : réutiliser
    `_require_us_coverage` garde une sémantique unique sur les huit endpoints
    adossés à une source US, au prix des ~593 symboles à séparateur.

    Ce test n'entérine pas un bug, il documente un arbitrage. Le jour où une
    gate FINRA propre (option B) est ouverte, c'est lui qu'il faut retourner —
    en même temps que `test_finra_symbol_collision_is_real_and_documented`,
    qui dit pourquoi la conversion inverse reste interdite.
    """
    stub = StubFinra(real("AAPL"))
    client = make_client(stub)
    resp = client.get("/api/v1/ticker/BRK-B/short-interest")

    assert resp.status_code == 404
    body = resp.json()
    assert body["error"] == "out_of_coverage"
    # La gate coupe AVANT la source : aucun appel réseau n'a été tenté.
    assert stub.calls == []
    # …et la raison servie ne ment pas : FINRA couvre `BRKB`, c'est notre gate
    # qui écarte le ticker. Invoquer la couverture SEC ici serait faux.
    assert "SEC" not in body["detail"]
    assert "séparateur" in body["detail"]


# ---------------------------------------------------------------------------
# Dégradation — jamais de 500, jamais une forme différente
# ---------------------------------------------------------------------------


def test_empty_data_is_200_with_a_complete_shape() -> None:
    """Un ticker sans position déclarée : 200, `latest: null`, `series: []`."""
    vide = si.build_short_interest(
        [], symbol="ZZZZ", finra_symbol="ZZZZ", today=TODAY
    )
    client = make_client(StubFinra(vide))
    resp = client.get("/api/v1/ticker/ZZZZ/short-interest")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["source"] == "finra"
    assert payload["data"]["latest"] is None
    assert payload["data"]["series"] == []


def test_source_failure_is_200_with_the_same_shape() -> None:
    """Source en panne ⇒ `source: "none"`, mais la FORME ne change pas.

    Le front lit toujours `data.latest` et `data.series`. Servir une liste nue
    en cas d'échec le forcerait à gérer deux formes pour la même famille.
    """
    client = make_client(StubFinra(None))
    resp = client.get("/api/v1/ticker/AAPL/short-interest")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["source"] == "none"
    assert payload["data"]["latest"] is None
    assert payload["data"]["series"] == []
    assert payload["data"]["coverage"]["finra_symbol"] == "AAPL"


def test_a_raising_source_never_becomes_a_500() -> None:
    client = make_client(StubFinra(RuntimeError("boom")))
    resp = client.get("/api/v1/ticker/AAPL/short-interest")

    assert resp.status_code == 200
    assert resp.json()["source"] == "none"


def test_missing_service_degrades_instead_of_crashing() -> None:
    """`app.state.finra` absent (config partielle) ⇒ 200 vide, pas 500."""
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    client = TestClient(app)

    resp = client.get("/api/v1/ticker/AAPL/short-interest")
    assert resp.status_code == 200
    assert resp.json()["source"] == "none"


# ---------------------------------------------------------------------------
# Le payload porte bien les retraitements
# ---------------------------------------------------------------------------


def test_clamped_days_to_cover_is_visible_through_the_endpoint() -> None:
    client = make_client(StubFinra(real("AMC")))
    latest = client.get("/api/v1/ticker/AMC/short-interest").json()["data"]["latest"]

    assert latest["days_to_cover"] == 0.79
    assert latest["days_to_cover_finra"] == 1.0
    assert latest["days_to_cover_is_clamped"] is True


def test_series_break_is_visible_through_the_endpoint() -> None:
    client = make_client(StubFinra(real("GORO")))
    data = client.get("/api/v1/ticker/GORO/short-interest").json()["data"]

    assert data["latest"]["series_break"] is True
    assert data["latest"]["change_percent"] is None
    assert data["coverage"]["series_breaks"][0]["settlement_date"] == "2026-07-31"


def test_percent_of_float_is_absent_from_the_payload() -> None:
    """Reporté en v2 : FINRA ne le fournit pas, et yfinance rend 1 009 % sur BRK-B.

    Le champ ne doit pas apparaître « à moitié » (présent mais toujours nul) :
    ce serait promettre une donnée qu'on ne sert pas.
    """
    client = make_client(StubFinra(real("AAPL")))
    latest = client.get("/api/v1/ticker/AAPL/short-interest").json()["data"]["latest"]

    assert "percent_of_float" not in latest
    assert "float_shares" not in latest

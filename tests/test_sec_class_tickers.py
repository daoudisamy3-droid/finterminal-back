"""D19-1 — la porte SEC des actions de classe à tiret (`BRK-B`).

Décision : `docs/phase0/classes-tiret.md` §6. Les familles qui ne lisent QUE le
CIK s'ouvrent au symbole à tiret EXACT présent dans la table SEC ; le plan de
sources de toutes les autres familles ne bouge pas.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import routing
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.services import sec_entity, shelf_registration, watchlist_filings

PHASE0 = json.loads(
    (Path(__file__).resolve().parent.parent / "docs/phase0/classes-tiret.json").read_text(
        encoding="utf-8"
    )
)
PANEL: list[str] = PHASE0["snapshot"]["panel"]


# ---------------------------------------------------------------------------
# la règle


def test_the_panel_is_the_phase0_one():
    assert len(PANEL) == 30
    assert {"BRK-A", "BRK-B", "TY-P", "UHAL-B"} <= set(PANEL)


@pytest.mark.parametrize("symbol", PANEL)
def test_every_measured_dash_class_may_consult_the_table(symbol: str):
    assert routing.is_sec_class_ticker(symbol)
    assert routing.may_have_sec_cik(symbol)


@pytest.mark.parametrize("symbol", PANEL)
def test_the_us_rule_and_its_source_plan_do_not_move(symbol: str):
    """C4 n'est pas mesuré côté SEC : un BPA ou un nombre d'actions de
    companyfacts n'a pas de classe. `fundamentals_long` et `quality` restent
    sur Yahoo, et les familles EDGAR fermées dans le plan ordinaire."""
    assert not routing.is_us_ticker(symbol)
    plan = routing.get_data_sources(symbol)
    assert plan["fundamentals_long"] == ["yfinance"]
    assert plan["quality"] == ["yfinance"]
    assert plan["filings"] == []


@pytest.mark.parametrize(
    "symbol",
    # deux lettres après le tiret (505 dans la table, jamais lues au MCP),
    # point, place, jeton crypto, ticker US classique.
    ["BAC-PL", "WFC-PL", "BRK.B", "AIXA.DE", "6525.T", "BRKB-USD", "XOM-USD", "EOG", ""],
)
def test_other_forms_are_not_dash_classes(symbol: str):
    assert not routing.is_sec_class_ticker(symbol)


def test_lower_case_is_read_like_the_route_reads_it():
    assert routing.is_sec_class_ticker("brk-b")


def test_the_plan_is_the_us_one_and_only_for_cik_families():
    for family in sorted(routing.SEC_CIK_ONLY_FAMILIES):
        assert routing.sec_cik_plan(family) == ["edgar"]
    for family in ("fundamentals_long", "quality", "insiders", "holders", "profile"):
        with pytest.raises(ValueError):
            routing.sec_cik_plan(family)


def test_an_explicit_plan_replaces_the_routing_one():
    async def edgar(symbol: str) -> Any:
        return {"symbol": symbol}

    out = asyncio.run(
        routing.try_sources("BRK-B", "filings", {"edgar": edgar}, plan=["edgar"])
    )
    assert out["source"] == "edgar"
    with pytest.raises(SourceUnavailableError):
        asyncio.run(routing.try_sources("BRK-B", "filings", {"edgar": edgar}))


# ---------------------------------------------------------------------------
# les trois blocs lus hors des routes EDGAR


class _Edgar:
    """Table SEC réduite à `BRK-B` ; chaque appel est noté."""

    TABLE = {"BRK-B": "0001067983", "EOG": "0000821189"}

    def __init__(self, cik_error: Exception | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.cik_error = cik_error

    def _known(self, name: str, symbol: str) -> None:
        self.calls.append((name, symbol))
        if symbol.upper() not in self.TABLE:
            raise TickerNotFoundError()

    async def get_cik(self, symbol: str) -> str:
        self.calls.append(("get_cik", symbol))
        if self.cik_error is not None:
            raise self.cik_error
        if symbol.upper() not in self.TABLE:
            raise TickerNotFoundError()
        return self.TABLE[symbol.upper()]

    async def get_submissions(self, symbol: str) -> Any:
        self._known("get_submissions", symbol)
        return {"cik": "1067983", "name": "BERKSHIRE HATHAWAY INC", "tickers": ["BRK-B", "BRK-A"],
                "exchanges": ["NYSE", "NYSE"], "filings": {"recent": {}}}

    async def get_submissions_resolved(self, symbol: str) -> Any:
        return await self.get_submissions(symbol), {"merged": False}

    async def get_submissions_fresh(self, symbol: str) -> Any:
        return await self.get_submissions(symbol)

    async def get_filings_payload(self, symbol: str) -> Any:
        self._known("get_filings_payload", symbol)
        return {"cik": "1067983", "filings": {"recent": {}}, "cik_source": {"merged": False}}

    async def search_filings(self, symbol: str, q: str) -> Any:
        self._known("search_filings", symbol)
        return {"hits": []}

    async def get_ownership_filings(self, symbol: str) -> Any:
        self._known("get_ownership_filings", symbol)
        return {"blocks": [], "planned_sales": []}

    async def get_governance(self, symbol: str) -> Any:
        self._known("get_governance", symbol)
        return {"pay_ratio": None}

    async def get_filing_alerts(self, symbol: str) -> Any:
        self._known("get_filing_alerts", symbol)
        raise SourceUnavailableError("edgar", "doublure : la route a bien appelé la SEC")

    async def close(self) -> None:
        pass


def test_sec_entity_reads_a_dash_class_on_the_table():
    edgar = _Edgar()
    block, reason = asyncio.run(sec_entity.read_sec_entity("BRK-B", edgar))
    assert reason is None
    assert block["cik"] == "0001067983"
    assert block["listings"] == [
        {"ticker": "BRK-B", "exchange": "NYSE"},
        {"ticker": "BRK-A", "exchange": "NYSE"},
    ]


def test_sec_entity_names_a_dash_class_absent_from_the_table():
    edgar = _Edgar()
    assert asyncio.run(sec_entity.read_sec_entity("ABC-Z", edgar)) == (
        None,
        "not_in_sec_ticker_table",
    )


def test_sec_entity_never_consults_the_table_for_another_form():
    edgar = _Edgar()
    for symbol in ("BAC-PL", "BRK.B", "AIXA.DE"):
        assert asyncio.run(sec_entity.read_sec_entity(symbol, edgar)) == (
            None,
            "out_of_coverage",
        )
    assert edgar.calls == []


def test_shelf_registration_reads_a_dash_class():
    edgar = _Edgar()
    block, reason = asyncio.run(shelf_registration.read_shelf_registration("BRK-B", edgar))
    assert reason is None and block is not None
    assert ("get_submissions", "BRK-B") in edgar.calls


def test_watchlist_filings_reads_a_dash_class():
    status, index, reason = asyncio.run(watchlist_filings._read_one(_Edgar(), "BRK-B"))
    assert (status, reason) == ("read", None)
    assert index["cik"] == "1067983"


# ---------------------------------------------------------------------------
# les cinq routes qui ne lisent que le CIK


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as c:
        yield c, main_module.app


URLS = [
    "/api/v1/ticker/{s}/filings",
    "/api/v1/ticker/{s}/filings/search?q=risk",
    "/api/v1/ticker/{s}/ownership-filings",
    "/api/v1/ticker/{s}/governance",
]


@pytest.mark.parametrize("url", URLS)
def test_a_dash_class_in_the_table_is_served_by_the_sec(client, url):
    c, app = client
    app.state.edgar = _Edgar()
    r = c.get(url.format(s="BRK-B"))
    assert r.status_code == 200, r.text
    assert r.json()["source"] == "edgar"


def test_filing_alerts_reaches_the_sec_for_a_dash_class(client):
    c, app = client
    edgar = _Edgar()
    app.state.edgar = edgar
    r = c.get("/api/v1/ticker/BRK-B/filing-alerts")
    assert r.status_code == 503
    assert ("get_filing_alerts", "BRK-B") in edgar.calls


@pytest.mark.parametrize("url", URLS + ["/api/v1/ticker/{s}/filing-alerts"])
def test_a_dash_class_absent_from_the_table_stays_out_of_coverage(client, url):
    c, app = client
    edgar = _Edgar()
    app.state.edgar = edgar
    r = c.get(url.format(s="ABC-Z"))
    assert r.status_code == 404
    body = r.json()
    assert body["error"] == "out_of_coverage"
    assert "company_tickers" in body["detail"]
    assert edgar.calls == [("get_cik", "ABC-Z")]


@pytest.mark.parametrize("symbol", ["BAC-PL", "BRK.B", "AIXA.DE"])
def test_another_form_never_consults_the_table(client, symbol):
    c, app = client
    edgar = _Edgar()
    app.state.edgar = edgar
    r = c.get(f"/api/v1/ticker/{symbol}/filings")
    assert r.status_code == 404
    assert r.json()["error"] == "out_of_coverage"
    assert edgar.calls == []


def test_an_unreadable_table_is_a_503_not_out_of_coverage(client):
    c, app = client
    app.state.edgar = _Edgar(cik_error=SourceUnavailableError("edgar", "HTTP 503"))
    r = c.get("/api/v1/ticker/BRK-B/filings")
    assert r.status_code == 503


def test_a_us_ticker_does_not_read_the_table_first(client):
    c, app = client
    edgar = _Edgar()
    app.state.edgar = edgar
    r = c.get("/api/v1/ticker/EOG/filings")
    assert r.status_code == 200
    assert edgar.calls == [("get_filings_payload", "EOG")]


def test_insiders_stays_closed_to_a_dash_class(client):
    """Hors du point 1 de la décision : Form 4 et 13F ne sont pas ouverts."""
    c, app = client
    edgar = _Edgar()
    app.state.edgar = edgar
    r = c.get("/api/v1/ticker/BRK-B/insiders")
    assert r.status_code == 404
    assert r.json()["error"] == "out_of_coverage"
    assert edgar.calls == []

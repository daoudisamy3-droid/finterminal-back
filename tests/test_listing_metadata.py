"""R33-1 — le bloc `listing` de `/profile` : fuseau et première séance.

Les entrées sont les clés `.info` figées par
`docs/phase0/metadonnees-cotation-us-brut.json` (treize titres lus sur Yahoo le
2026-11-17) : aucune n'est écrite à la main, sauf les cas limites nommés.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.routes.ticker import get_services, router
from app.services import listing_metadata

BRUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "metadonnees-cotation-us-brut.json"
ROWS: dict[str, Any] = json.loads(BRUT.read_text(encoding="utf-8"))["symbols"]


def _compact(obj: Any) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


# ---------------------------------------------------------------------------
# le module pur, sur le gel de la Phase 0


@pytest.mark.parametrize("symbol", sorted(ROWS))
def test_the_first_session_is_the_first_daily_bar(symbol: str):
    """C2 de la Phase 0 : 13 titres sur 13, la date convertie dans le fuseau
    de la place égale la première bougie quotidienne servie."""
    block, reason = listing_metadata.listing_block(ROWS[symbol]["info"])
    assert reason is None
    assert block["first_trade_date"] == ROWS[symbol]["first_bar"]
    assert block["exchange_timezone"] == ROWS[symbol]["info"]["exchangeTimezoneName"]


def test_sydney_is_read_in_its_own_timezone_never_in_utc():
    """C3 : BHP.AX ouvre le 1988-01-29 à Sydney, soit le 28 en UTC."""
    block, _ = listing_metadata.listing_block(ROWS["BHP.AX"]["info"])
    assert block["first_trade_date"] == "1988-01-29"
    assert block["first_trade_date_basis"] == "exchange_local_date"


def test_us_titles_get_the_timezone_the_fmp_profile_lacks():
    block, _ = listing_metadata.listing_block(ROWS["EOG"]["info"])
    assert block == {
        "source": "yfinance_info",
        "exchange": "NYSE",
        "exchange_timezone": "America/New_York",
        "first_trade_date": "1989-10-04",
        "first_trade_date_basis": "exchange_local_date",
    }


def test_the_block_is_small():
    for row in ROWS.values():
        block, _ = listing_metadata.listing_block(row["info"])
        assert _compact(block) < 250


def test_no_timezone_is_ever_guessed_from_the_suffix():
    """Cas limite écrit à la main : sans fuseau servi, pas de date non plus —
    la convertir exigerait un fuseau, et le deviner du `.DE` est interdit."""
    block, reason = listing_metadata.listing_block(
        {"fullExchangeName": "XETRA", "firstTradeDateMilliseconds": 879235200000}
    )
    assert reason is None
    assert block["exchange_timezone"] is None
    assert block["first_trade_date"] is None
    assert block["first_trade_date_unavailable_reason"] == "no_exchange_timezone"


def test_a_missing_first_trade_is_null_never_a_default():
    block, _ = listing_metadata.listing_block({"exchangeTimezoneName": "America/New_York"})
    assert block["first_trade_date"] is None
    assert block["first_trade_date_unavailable_reason"] == "not_served_by_source"


def test_an_unknown_timezone_is_not_disguised():
    block, _ = listing_metadata.listing_block(
        {"exchangeTimezoneName": "Mars/Olympus", "firstTradeDateMilliseconds": 0}
    )
    assert block["exchange_timezone"] == "Mars/Olympus"
    assert block["first_trade_date"] is None
    assert block["first_trade_date_unavailable_reason"] == "unknown_timezone"


def test_nothing_served_is_a_named_absence():
    assert listing_metadata.listing_block({"longName": "x"}) == (None, "not_served_by_source")


# ---------------------------------------------------------------------------
# la lecture : `.info` déjà en main sur la voie yfinance, un appel sinon


class _Yf:
    def __init__(self, info: Any = None, error: Exception | None = None):
        self.info, self.error, self.calls = info, error, []

    async def get_info(self, symbol: str) -> Any:
        self.calls.append(symbol)
        if self.error:
            raise self.error
        return self.info


def test_the_yfinance_path_costs_no_call():
    yf = _Yf()
    payload = {"source": "yfinance", "data": ROWS["AIXA.DE"]["info"]}
    block, reason = asyncio.run(listing_metadata.read_listing("AIXA.DE", payload, yf))
    assert yf.calls == []
    assert block["first_trade_date"] == "1997-11-11"


def test_the_fmp_path_reads_info():
    yf = _Yf(info=ROWS["RIO"]["info"])
    block, reason = asyncio.run(listing_metadata.read_listing("RIO", {"source": "fmp", "data": [{}]}, yf))
    assert yf.calls == ["RIO"]
    assert block["first_trade_date"] == "1990-06-28"


@pytest.mark.parametrize(
    "error, reason",
    [
        (SourceUnavailableError("yfinance", "429"), "source_unavailable"),
        (TickerNotFoundError(), "not_found_by_source"),
    ],
)
def test_each_known_refusal_has_its_own_reason(error: Exception, reason: str):
    block, got = asyncio.run(listing_metadata.read_listing("EOG", {"source": "fmp"}, _Yf(error=error)))
    assert block is None
    assert got == reason


# ---------------------------------------------------------------------------
# la route : le bloc est À CÔTÉ de `data`, jamais dedans


class _Fmp:
    async def get_profile(self, symbol: str) -> Any:
        return [{"symbol": symbol, "companyName": "x", "ipoDate": "1989-10-04"}]


class _Edgar:
    async def get_submissions(self, symbol: str) -> Any:
        raise SourceUnavailableError("edgar", "hors ligne")


@pytest.fixture
def client() -> Any:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_route_serves_the_block_beside_data(client: Any):
    client.app.dependency_overrides[get_services] = lambda: (
        _Fmp(), _Edgar(), _Yf(info=ROWS["EOG"]["info"]),
    )
    body = client.get("/api/v1/ticker/EOG/profile").json()
    assert body["source"] == "fmp"
    assert body["listing"]["exchange_timezone"] == "America/New_York"
    assert body["listing"]["first_trade_date"] == "1989-10-04"
    assert body["listing_unavailable_reason"] is None
    assert "listing" not in body["data"][0]


def test_route_keeps_the_profile_when_yahoo_is_down(client: Any):
    client.app.dependency_overrides[get_services] = lambda: (
        _Fmp(), _Edgar(), _Yf(error=SourceUnavailableError("yfinance", "429")),
    )
    response = client.get("/api/v1/ticker/EOG/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]
    assert body["listing"] is None
    assert body["listing_unavailable_reason"] == "source_unavailable"

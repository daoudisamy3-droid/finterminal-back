"""R7-1 — le bloc `sec_entity` de `/profile`, rejoué sur la Phase 0.

Les entrées sont les champs d'entité figés par `docs/phase0/profil-sec-brut.json`
(treize titres lus par `ticker_filings` le 2026-11-16) : aucune n'est écrite à
la main, sauf les cas limites nommés comme tels.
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
from app.exceptions import (
    DataIncompleteError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routes.ticker import get_services, router
from app.services import sec_entity

BRUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "profil-sec-brut.json"
ROWS: dict[str, Any] = json.loads(BRUT.read_text(encoding="utf-8"))["rows"]
COVERED = {s: r["entity"] for s, r in ROWS.items() if r["http_status"] == 200}


def _compact(obj: Any) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


# ---------------------------------------------------------------------------
# le module pur, sur les onze titres couverts


def test_the_panel_is_the_phase0_one():
    assert len(ROWS) == 13
    assert len(COVERED) == 11
    assert {s for s, r in ROWS.items() if r["http_status"] == 404} == {"AIXA.DE", "6525.T"}


@pytest.mark.parametrize("symbol", sorted(COVERED))
def test_the_four_fields_of_the_leaf_are_served_on_every_covered_title(symbol: str):
    """C1 de la Phase 0 : 11 sur 11, aucun vide."""
    block = sec_entity.build_sec_entity(COVERED[symbol])
    assert block["sic"]
    assert block["filer_category"]
    assert block["fiscal_year_end"] and block["fiscal_year_end_iso"]
    assert block["listings"] and block["listings_unavailable_reason"] is None
    assert block["cik"] == COVERED[symbol]["cik"]
    assert block["cik_basis"] == "company_tickers_table"
    assert block["source"] == "sec_submissions"


@pytest.mark.parametrize("symbol", sorted(COVERED))
def test_the_block_stays_under_one_kilobyte(symbol: str):
    """C4 : 285 à 339 octets mesurés pour les champs bruts ; le bloc reste < 1 Ko."""
    assert _compact(sec_entity.build_sec_entity(COVERED[symbol])) < 1024


def test_dmrc_category_is_cut_on_the_html_separator():
    block = sec_entity.build_sec_entity(COVERED["DMRC"])
    assert block["filer_category"] == ["Non-accelerated filer", "Smaller reporting company"]
    assert sum("<br>" in e["category"] for e in COVERED.values()) == 1


def test_a_single_category_stays_a_one_element_list():
    assert sec_entity.build_sec_entity(COVERED["EOG"])["filer_category"] == [
        "Large accelerated filer"
    ]


def test_ttan_closes_in_january_and_is_never_assumed_december():
    block = sec_entity.build_sec_entity(COVERED["TTAN"])
    assert block["fiscal_year_end"] == "0131"
    assert block["fiscal_year_end_iso"] == "--01-31"
    others = {s for s, e in COVERED.items() if e["fiscalYearEnd"] != "1231"}
    assert others == {"TTAN"}


def test_rio_serves_two_venues_for_two_symbols_as_pairs():
    block = sec_entity.build_sec_entity(COVERED["RIO"])
    assert block["listings"] == [
        {"ticker": "RIO", "exchange": "NYSE"},
        {"ticker": "RTPPF", "exchange": "OTC"},
    ]


def test_nothing_is_corrected():
    """La coquille de la SEC (RS) et le code pays EDGAR (RIO) sortent tels quels."""
    assert sec_entity.build_sec_entity(COVERED["RS"])["sic_description"] == (
        "Wholesale-Metals Service Centers & of fices"
    )
    assert sec_entity.build_sec_entity(COVERED["RIO"])["state_of_incorporation"] == "X0"


def test_sic_keeps_its_served_string_form():
    """Un code SIC est un code : « 0100 » ne doit pas devenir 100."""
    assert sec_entity.build_sec_entity({"sic": "0100"})["sic"] == "0100"
    assert sec_entity.build_sec_entity(COVERED["EOG"])["sic"] == "1311"


# ---------------------------------------------------------------------------
# cas limites — écrits à la main, et nommés comme tels


def test_absent_fields_are_null_never_a_default():
    block = sec_entity.build_sec_entity({"cik": "821189"})
    assert block["cik"] == "0000821189"
    for key in ("sic", "sic_description", "filer_category", "fiscal_year_end",
                "fiscal_year_end_iso", "state_of_incorporation"):
        assert block[key] is None, key
    # Deux listes absentes sont deux listes vides de même longueur : aucune place.
    assert block["listings"] == []


def test_an_empty_category_is_null_not_an_empty_list():
    assert sec_entity.filer_category("") is None
    assert sec_entity.filer_category("<br>") is None


@pytest.mark.parametrize("raw", ["", "131", "1331", "0230", "1300", "abcd", "01-31"])
def test_a_malformed_fiscal_year_end_has_no_iso_form(raw: str):
    assert sec_entity.fiscal_year_end_iso(raw or None) is None


def test_mismatched_lists_are_never_paired_by_guess():
    pairs, reason = sec_entity.listings(["A", "B"], ["NYSE"])
    assert pairs is None
    assert reason == "tickers_exchanges_length_mismatch"


def test_a_null_venue_stays_null():
    pairs, reason = sec_entity.listings(["A", "B"], ["NYSE", None])
    assert pairs == [{"ticker": "A", "exchange": "NYSE"}, {"ticker": "B", "exchange": None}]
    assert reason is None


# ---------------------------------------------------------------------------
# la lecture


class _Edgar:
    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[str] = []

    async def get_submissions(self, symbol: str) -> Any:
        self.calls.append(symbol)
        if self.error is not None:
            raise self.error
        return self.result


def test_out_of_us_coverage_costs_no_call():
    edgar = _Edgar(result=COVERED["EOG"])
    for symbol in ("AIXA.DE", "6525.T"):
        assert asyncio.run(sec_entity.read_sec_entity(symbol, edgar)) == (None, "out_of_coverage")
    assert edgar.calls == []


@pytest.mark.parametrize(
    "error, reason",
    [
        (TickerNotFoundError(), "not_in_sec_ticker_table"),
        (SourceUnavailableError("edgar", "User-Agent absent"), "source_unavailable"),
        (DataIncompleteError(200), "empty_submissions"),
    ],
)
def test_each_known_refusal_has_its_own_reason(error: Exception, reason: str):
    assert asyncio.run(sec_entity.read_sec_entity("EOG", _Edgar(error=error))) == (None, reason)


def test_an_unknown_defect_is_not_disguised_as_an_absence():
    with pytest.raises(RuntimeError):
        asyncio.run(sec_entity.read_sec_entity("EOG", _Edgar(error=RuntimeError("bug"))))


def test_a_covered_title_is_read_on_the_table_cik():
    edgar = _Edgar(result=COVERED["XOM"])
    block, reason = asyncio.run(sec_entity.read_sec_entity("XOM", edgar))
    assert reason is None
    assert edgar.calls == ["XOM"]
    assert block["cik"] == "0002115436"
    assert block["listings"] == [{"ticker": "XOM", "exchange": "NYSE"}]


# ---------------------------------------------------------------------------
# la route : le bloc est À CÔTÉ de `data`, jamais dedans


class _Profile:
    """FMP et yfinance servent le même profil minimal, sans réseau."""

    async def get_profile(self, symbol: str) -> Any:
        return [{"symbol": symbol, "companyName": "x"}]

    async def get_info(self, symbol: str) -> Any:
        return {"symbol": symbol, "longName": "x"}


@pytest.fixture
def client() -> Any:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_route_serves_the_block_beside_data(client: Any):
    fake = _Profile()
    client.app.dependency_overrides[get_services] = lambda: (
        fake, _Edgar(result=COVERED["TTAN"]), fake,
    )
    body = client.get("/api/v1/ticker/TTAN/profile").json()
    assert body["family"] == "profile"
    assert "sec_entity" not in (body["data"] if isinstance(body["data"], dict) else body["data"][0])
    assert body["sec_entity"]["fiscal_year_end_iso"] == "--01-31"
    assert body["sec_entity_unavailable_reason"] is None


def test_route_names_the_absence_out_of_the_us(client: Any):
    fake = _Profile()
    edgar = _Edgar(result=COVERED["EOG"])
    client.app.dependency_overrides[get_services] = lambda: (fake, edgar, fake)
    response = client.get("/api/v1/ticker/AIXA.DE/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["sec_entity"] is None
    assert body["sec_entity_unavailable_reason"] == "out_of_coverage"
    assert edgar.calls == []


def test_route_keeps_the_profile_when_the_sec_is_down(client: Any):
    fake = _Profile()
    edgar = _Edgar(error=SourceUnavailableError("edgar", "User-Agent absent"))
    client.app.dependency_overrides[get_services] = lambda: (fake, edgar, fake)
    response = client.get("/api/v1/ticker/EOG/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]
    assert body["sec_entity"] is None
    assert body["sec_entity_unavailable_reason"] == "source_unavailable"

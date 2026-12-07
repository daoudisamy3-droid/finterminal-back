"""D133 : le plus haut et le plus bas sur 52 semaines disent leur base.

Mesures et critères : `docs/phase0/base-52-semaines.md`, rejoués ici sur le gel.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from app.models.global_screener import GlobalScreenerResponse
from app.mcp_server import build_server
from app.services import normalize, tear_sheet
from app.services import watchlist as W
from app.services.markets_enrichment import CONTRACT_UNAVAILABLE, build_enriched_quote
from scripts import measure_base_52_semaines as M

ROOT = Path(__file__).resolve().parent
BASIS, REASON = "high_low_52w_basis", "high_low_52w_basis_unavailable_reason"


def _payload(name: str):
    return json.loads(
        (ROOT / "fixtures" / "quote" / f"{name}.json").read_text(encoding="utf-8")
    )["payload"]


@pytest.fixture(scope="module")
def frozen() -> list[dict]:
    rows = json.loads(M.FREEZE.read_text(encoding="utf-8"))["rows"]
    return [r for r in rows if r["span_days"] >= M.MIN_SPAN_DAYS]


@pytest.mark.parametrize("groups", [("title", "witness"), ("index",), ("screen",)])
def test_yahoo_serves_session_extremes_on_the_frozen_panel(frozen, groups):
    verdict = M.c1([(r, r["yahoo"]) for r in frozen if r["group"] in groups])
    assert verdict["basis"] == "intraday"
    assert verdict["close"] == 0


def test_c1_names_no_basis_on_too_few_titles(frozen):
    assert M.c1([(r, r["yahoo"]) for r in frozen[:4]])["basis"] is None


def test_a_yahoo_quote_is_intraday():
    row = normalize.yfinance_quote_to_fmp(
        {"regularMarketPrice": 3.44, "fiftyTwoWeekHigh": 8.4, "fiftyTwoWeekLow": 2.8}, "ARDX"
    )[0]
    assert (row[BASIS], row[REASON]) == ("intraday", None)


def test_a_quote_without_extremes_has_no_basis():
    row = normalize.yfinance_quote_to_fmp({"regularMarketPrice": 3.44}, "X")[0]
    assert (row[BASIS], row[REASON]) == (None, "not_served_by_source")


def test_fmp_and_twelvedata_bases_are_not_guessed():
    """Aucune des deux n'a servi une cotation du panel : rien ne dit leur base."""
    fmp = normalize.fmp_quote_enrich(_payload("quote_fmp_AAPL"))[0]
    twelve = normalize.twelvedata_quote_to_fmp(_payload("quote_twelvedata_AAPL"), "AAPL")[0]
    for row in (fmp, twelve):
        assert row["yearHigh"] is not None
        assert (row[BASIS], row[REASON]) == (None, "basis_not_measured_for_source")


CLOSES = [("2026-12-02", 10.0), ("2026-12-03", 12.0), ("2026-12-04", 11.0)]


@pytest.mark.parametrize(
    "closes_basis, expected",
    [
        ("daily_bar", ("close", None)),
        ("last_hourly_bar_before_17h_new_york", ("close", None)),
        ("listed_contract", ("close", None)),
        # La barre quotidienne du change est proche de l'OUVERTURE (D105).
        ("fx_daily_bar_near_open", (None, "fx_daily_bar_near_open")),
        (CONTRACT_UNAVAILABLE, (None, CONTRACT_UNAVAILABLE)),
    ],
)
def test_markets_name_their_basis(closes_basis, expected):
    out = build_enriched_quote("X", CLOSES, "USD", None, closes_basis)
    assert (out[BASIS], out[REASON]) == expected


def test_the_watchlist_envelope_names_closes():
    assert W.build_payload([], total=0)[BASIS] == "close"


def test_the_tear_sheet_relays_the_basis_of_the_quote():
    quote = normalize.yfinance_quote_to_fmp(
        {"regularMarketPrice": 3.44, "fiftyTwoWeekHigh": 8.4, "fiftyTwoWeekLow": 2.8}, "ARDX"
    )
    sheet = tear_sheet.compose(
        "ARDX",
        {"ticker_quote": {"http_status": 200, "body": {"source": "yfinance", "data": quote}}},
    )
    price = sheet["rubrics"]["price"]
    for concept in ("high_52w", "low_52w"):
        assert (price[concept][BASIS], price[concept][REASON]) == ("intraday", None)
    assert BASIS not in price["price"]


def test_the_global_screener_names_session_extremes():
    assert GlobalScreenerResponse.model_fields[BASIS].default == "intraday"


def test_the_descriptions_say_which_basis_is_served():
    tools = {t.name: t.description for t in asyncio.run(build_server().list_tools())}
    for name in (
        "ticker_quote", "ticker_tear_sheet", "watchlist", "markets_indices", "screener_global",
    ):
        assert BASIS in tools[name], name

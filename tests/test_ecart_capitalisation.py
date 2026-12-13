"""D163 — notre capitalisation et celle de la cotation, côte à côte.

Mesures : `docs/phase0/ecart-capitalisation.md`. Comptes et clôtures réels (AAPL,
fixtures de `/quality`) ; `EG` : les nombres servis par le MCP le 2026-12-13.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.services import quality, relative_valuation as rv, relative_value
from tests.test_prix_manquant_cache import _Edgar, _history, _Yf

LAST = [row for row in _history() if row["Close"]][-1]["Close"]

EG_OURS = {"value": 28889519091.796875, "price": 388.29998779296875,
           "price_close_split_adjusted": 388.29998779296875, "price_date": "2026-12-11",
           "shares": 74400000.0, "shares_basis": "shares_outstanding_end", "shares_filed": "2026-02-26"}
EG_QUOTE = {"marketCap": 14383795200, "regularMarketPrice": 388.3, "regularMarketTime": 1797022802,
            "currency": "USD"}


class _Quoted(_Yf):
    """Coté à la dernière clôture ; `caps` : la capitalisation de la cotation, par titre."""

    def __init__(self, caps: dict[str, float | None]) -> None:
        super().__init__()
        self.caps = caps

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        return {"marketCap": self.caps[symbol], "regularMarketPrice": LAST, "currency": "USD"}

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _ours() -> float:
    bands = run(relative_value.get_valuation_bands("AAPL", _Edgar(), _Yf()))
    return bands["current"]["market_value_of_equity"]["value"]


def test_everest_is_served_with_both_numbers_and_the_gap():
    check = rv.market_cap_check(EG_OURS, rv.quoted_market_cap(EG_QUOTE), "USD")
    assert check["status"] == "compared"
    assert check["served_value"] == EG_OURS["value"]
    assert check["quoted"]["value"] == 14383795200
    assert check["quoted"]["source"] == "yfinance"
    assert check["quoted"]["priced_at"].startswith("2026-12-11T21:00")
    assert check["ratio"] == pytest.approx(2.0085, abs=1e-3)
    # Le nombre d'actions de la cotation n'est jamais servi comme le nôtre.
    assert "shares" not in json.dumps(check["quoted"])


def test_the_gap_is_judged_at_the_same_price():
    """En séance, la cotation vit à un autre cours que notre clôture : ce n'est pas un écart."""
    moved = {**EG_QUOTE, "regularMarketPrice": 776.6, "marketCap": EG_OURS["shares"] * 776.6}
    check = rv.market_cap_check(EG_OURS, rv.quoted_market_cap(moved), "USD")
    assert check["ratio"] == pytest.approx(1.0)


def test_no_alert_is_served_because_no_threshold_held():
    """Servir une alerte demanderait un seuil tenu : la mesure n'en a retenu aucun."""
    frozen = Path(__file__).parents[1] / "docs" / "phase0" / "ecart-capitalisation.json"
    assert json.loads(frozen.read_text(encoding="utf-8"))["retained"] is None
    check = rv.market_cap_check(EG_OURS, rv.quoted_market_cap(EG_QUOTE), "USD")
    assert set(check) == {"status", "reason", "ratio", "served_value", "quoted"}


@pytest.mark.parametrize(("ours", "quote", "currency", "reason"), [
    (None, EG_QUOTE, "USD", "no_served_market_value"),
    (EG_OURS, None, "USD", "quote_unreadable"),
    (EG_OURS, {**EG_QUOTE, "marketCap": None}, "USD", "quote_without_market_cap"),
    (EG_OURS, {**EG_QUOTE, "currency": "EUR"}, "USD", "quote_currency_differs"),
])
def test_an_unreadable_side_is_unavailable_and_never_compared(ours, quote, currency, reason):
    check = rv.market_cap_check(ours, rv.quoted_market_cap(quote), currency)
    assert (check["status"], check["reason"], check["ratio"]) == ("unavailable", reason, None)


@pytest.mark.parametrize("factor", [1.0, 0.4])
def test_the_bands_serve_the_ratio_and_change_nothing_else(factor):
    cap = _ours()
    bands = run(relative_value.get_valuation_bands("AAPL", _Edgar(), _Quoted({"AAPL": cap * factor})))
    current = bands["current"]
    assert current["market_cap_check"]["ratio"] == pytest.approx(1 / factor)
    # Rien n'est retiré ni corrigé.
    assert current["market_value_of_equity"]["value"] == cap
    assert current["multiples"]["pe"]["value"] is not None


def test_the_bands_without_a_quote_say_it_was_not_read():
    bands = run(relative_value.get_valuation_bands("AAPL", _Edgar(), _Yf()))
    assert bands["current"]["market_cap_check"]["reason"] == "quote_unreadable"


def test_the_peer_block_serves_the_ratio_of_each_issuer():
    cap = _ours()
    yf = _Quoted({"AAPL": cap, "B": cap * 0.4, "C": None})
    block = run(relative_value.load_peer_block("AAPL", ["B", "C"], _Edgar(), yf))
    checks = block["market_cap_checks"]
    assert checks["target"]["ratio"] == pytest.approx(1.0)
    assert checks["peers"]["B"] == {"ratio": pytest.approx(2.5), "reason": None}
    assert checks["peers"]["C"] == {"ratio": None, "reason": "quote_without_market_cap"}
    # L'écart est dit, le pair reste dans les médianes.
    assert "B" in block["peers_comparable"]


def test_the_raw_quote_never_reaches_the_three_payloads():
    yf = _Quoted({"AAPL": 1.0})
    edgar = _Edgar()
    for out in (run(quality.get_quality("AAPL", edgar, yf)),
                run(relative_value.get_valuation_bands("AAPL", edgar, yf)),
                run(relative_value.get_shareholder_returns("AAPL", edgar, yf))):
        assert "quote" not in out["market_data"]


def test_the_two_caches_were_bumped():
    assert int(relative_value.RELATIVE_VALUATION_CACHE_VERSION[1:]) >= 9
    assert int(relative_value.PEERS_CACHE_VERSION[1:]) >= 8

"""D228-2 — la cible et ses pairs sur douze mois, à côté de l'exercice.

Comptes réels (AAPL, fixture de `/quality`) ; seules les fenêtres sont posées par le
test. Mesure : `docs/phase0/pairs-douze-mois.md`.
"""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.services import relative_valuation as rv, relative_value, xbrl_ttm
from tests.test_prix_manquant_cache import TRUNCATED, _Edgar, _fundamentals, _Yf, run

BASE = _fundamentals("quality/AAPL")
PEERS = ["B", "C", "D"]


def _year(name: str) -> float:
    return BASE["concepts"][name]["series"][0]["value"]


def _trailing(factor: float, refused: str | None = None) -> dict[str, Any]:
    """Les flux de l'exercice multipliés par `factor`, arrêtés il y a un mois."""
    end = (date.today() - timedelta(days=30)).isoformat()
    return {"end": end, "reason": None, "concepts": {
        name: {"value": None if refused else _year(name) * factor, "end": end,
               "basis": None if refused else xbrl_ttm.ROLLED, "reason": refused}
        for name in xbrl_ttm.TTM_CONCEPTS
    }}


class _Windows(_Edgar):
    def __init__(self, windows: dict[str, dict[str, Any] | None]) -> None:
        super().__init__()
        self.windows = windows

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        data = copy.deepcopy(BASE)
        if self.windows.get(symbol):
            data["trailing_twelve_months"] = self.windows[symbol]
        return data


def _block(windows: dict[str, Any], yf: Any = None) -> dict[str, Any]:
    return run(relative_value.load_peer_block("AAPL", PEERS, _Windows(windows), yf or _Yf()))


def test_target_and_peers_are_compared_on_twelve_months():
    """Bénéfice de la cible doublé, pairs inchangés : elle passe à moitié prix."""
    block = _block({"AAPL": _trailing(2.0), **{s: _trailing(1.0) for s in PEERS}})
    pe, year = block["ttm"]["multiples"]["pe"], block["multiples"]["pe"]
    assert pe["target"] == pytest.approx(year["target"] / 2)
    assert pe["peer_median"] == pytest.approx(year["peer_median"])
    assert (year["premium_pct"], pe["premium_pct"]) == (0.0, -50.0)
    assert pe["peers_left_out"] == {}


def test_a_peer_without_a_window_never_lends_its_fiscal_year():
    refused = _trailing(1.0, refused=xbrl_ttm.COMPARATIVE_RESTATED)
    block = _block({"AAPL": _trailing(1.0), "B": _trailing(1.0), "C": _trailing(1.0), "D": refused})
    pe = block["ttm"]["multiples"]["pe"]
    assert pe["peers_used"] == ["B", "C"]
    assert pe["peers_left_out"] == {"D": xbrl_ttm.COMPARATIVE_RESTATED}
    assert (pe["peer_median"], pe["premium_pct"]) == (None, None)
    assert pe["reason"] == "fewer_than_three_comparable_peers"
    # L'exercice, lui, garde ses trois pairs.
    assert block["multiples"]["pe"]["peers_used"] == PEERS


def test_the_target_without_a_window_says_why():
    block = _block({s: _trailing(1.0) for s in PEERS})
    pe = block["ttm"]["multiples"]["pe"]
    assert (pe["target"], pe["target_reason"]) == (None, rv.TTM_NOT_LOADED)
    assert pe["peer_median"] is not None and pe["premium_pct"] is None


def test_the_fiscal_year_comparison_does_not_move():
    with_windows = _block({s: _trailing(3.0) for s in ("AAPL", *PEERS)})
    without = _block({})
    assert with_windows["multiples"] == without["multiples"]
    assert with_windows["status"] == without["status"]


def test_price_to_book_has_no_twelve_months_and_each_window_is_dated():
    window = _trailing(1.0)
    block = _block({"AAPL": window, "B": window})
    assert set(block["ttm"]["multiples"]) == {"pe", "pfcf", "ev_ebitda"}
    assert block["multiples_basis"] == rv.LAST_FISCAL_YEAR
    assert block["ttm"]["window_ends"] == {
        "target": window["end"], "peers": {"B": window["end"], "C": None, "D": None}}


def test_an_issuer_without_a_price_carries_the_price_reason():
    """Le même motif sur les deux bases : le prix manque, pas la fenêtre."""
    windows = {s: _trailing(1.0) for s in ("AAPL", *PEERS)}
    pe = _block(windows, _Yf({"AAPL": TRUNCATED}))["ttm"]["multiples"]["pe"]
    assert (pe["target"], pe["target_reason"]) == (None, "price_history_truncated")


def test_the_frozen_panel_still_holds_its_criteria():
    root = Path(__file__).parents[1] / "docs" / "phase0" / "pairs-douze-mois.json"
    blocks = json.loads(root.read_text(encoding="utf-8"))["blocks"]
    cells = [
        (b["multiples"][n]["peer_median"], b["ttm"]["multiples"][n]["peer_median"])
        for b in blocks.values() for n in rv.TTM_INPUTS
    ]
    served = [ttm for year, ttm in cells if year is not None]
    assert sum(v is not None for v in served) / len(served) >= 0.8


def test_the_peer_cache_was_bumped():
    assert int(relative_value.PEERS_CACHE_VERSION[1:]) >= 13

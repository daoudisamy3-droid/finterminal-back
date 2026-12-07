"""D136 — une réponse calculée sans prix ne vit pas 24 h, et nomme l'amputation.

Mesures : `docs/phase0/prix-manquant-cache.md`. Comptes et clôtures réels (AAPL,
fixtures de `/quality`) ; seules les pannes sont jouées.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from app.cache import Cache
from app.config import CACHE_TTL
from app.exceptions import (
    EntityWithoutXBRLFactsError,
    HistoryTruncatedError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services import quality, relative_value, xbrl_facts

ROOT = Path(__file__).parent / "fixtures"
SHORT = 600
DAY = 86400

TRUNCATED = HistoryTruncatedError("AAPL", 1, date(2025, 12, 7))
FAILURES = [
    pytest.param(TRUNCATED, "price_history_truncated", id="amputation"),
    pytest.param(
        SourceUnavailableError("yfinance", "HTTP 503"), "price_source_unavailable", id="panne"
    ),
    # P2 : réseau coupé, yfinance rend une série vide, donc « introuvable ».
    pytest.param(TickerNotFoundError(), "price_source_unavailable", id="reseau-coupe"),
]


@lru_cache(maxsize=None)
def _fundamentals(path: str) -> dict[str, Any]:
    return xbrl_facts.extract_fundamentals(
        json.loads((ROOT / f"{path}.json").read_text(encoding="utf-8"))
    )


def _history() -> list[dict[str, Any]]:
    """La fixture, avec la colonne `Stock Splits` que porte toute ligne yfinance."""
    raw = json.loads((ROOT / "quality" / "market.json").read_text(encoding="utf-8"))["AAPL"]
    return [{**row, "Stock Splits": 0.0} for row in raw["history"]] + [
        {"Date": when, "Close": None, "Stock Splits": ratio}
        for when, ratio in raw["splits"].items()
    ]


class _Cache(Cache):
    def __init__(self) -> None:
        super().__init__()
        self.ttl: dict[str, int] = {}
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key], self.ttl[key] = value, ttl

    def only_ttl(self, family: str) -> int:
        (ttl,) = [v for k, v in self.ttl.items() if k.startswith(family + ":")]
        return ttl


class _Edgar:
    def __init__(self, errors: dict[str, Exception] | None = None, path: str = "quality/AAPL"):
        self.cache = _Cache()
        self.errors = errors or {}
        self.path = path

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        if symbol in self.errors:
            raise self.errors[symbol]
        return _fundamentals(self.path)

    async def get_submissions(self, symbol: str) -> dict[str, Any]:
        return {"sic": "3571", "sicDescription": "Electronic Computers"}


class _Yf:
    """`get_splits` rend un plan VIDE : celui d'une panne, gardé 24 h (P2, P3)."""

    def __init__(self, errors: dict[str, Exception] | None = None) -> None:
        self.errors = errors or {}

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {"currency": "USD"}

    async def get_history(self, symbol: str, period: str = "max", *, auto_adjust: bool = True) -> Any:
        if symbol in self.errors:
            raise self.errors[symbol]
        return _history()

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        return {}


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_the_short_ttl_is_the_one_of_an_open_daily_series():
    assert CACHE_TTL["price_unavailable"] == CACHE_TTL["ohlcv_daily_open"] == SHORT


@pytest.mark.parametrize(("error", "reason"), FAILURES)
def test_quality_without_a_price_names_why_and_is_kept_ten_minutes(error, reason):
    edgar = _Edgar()
    out = run(quality.get_quality("AAPL", edgar, _Yf({"AAPL": error})))
    assert out["market_data"]["status"] == "unavailable"
    assert out["market_data"]["reason"] == reason
    assert edgar.cache.only_ttl("quality") == SHORT


@pytest.mark.parametrize(("error", "reason"), FAILURES)
def test_bands_and_returns_without_a_price_name_why_and_are_kept_ten_minutes(error, reason):
    edgar = _Edgar()
    yf = _Yf({"AAPL": error})
    bands = run(relative_value.get_valuation_bands("AAPL", edgar, yf))
    returns = run(relative_value.get_shareholder_returns("AAPL", edgar, yf))
    assert bands["price_basis"]["reason"] == returns["price_basis"]["reason"] == reason
    assert edgar.cache.only_ttl("relative_valuation") == SHORT


@pytest.mark.parametrize(("error", "reason"), FAILURES)
def test_a_target_without_a_price_shortens_the_peer_block(error, reason):
    edgar = _Edgar()
    block = run(relative_value.load_peer_block("AAPL", ["B"], edgar, _Yf({"AAPL": error})))
    assert block["multiples"]["pe"]["target_reason"] == reason
    assert edgar.cache.only_ttl("relative_valuation_peers") == SHORT


def test_a_truncated_peer_is_named_and_shortens_the_block():
    edgar = _Edgar()
    block = run(relative_value.load_peer_block("AAPL", ["B", "C"], edgar, _Yf({"C": TRUNCATED})))
    assert block["peers_comparable"] == ["B"]
    assert block["peers_not_comparable"] == {
        "C": {name: "price_history_truncated" for name in ("pe", "pfcf", "pb", "ev_ebitda")}
    }
    assert edgar.cache.only_ttl("relative_valuation_peers") == SHORT


@pytest.mark.parametrize(("error", "ttl"), [
    (EntityWithoutXBRLFactsError("C", "aucun fait"), DAY),  # `CBRS`, P4
    (TickerNotFoundError(), DAY),
    (SourceUnavailableError("edgar", "HTTP 503"), SHORT),
])
def test_a_peer_without_accounts_shortens_the_block_only_if_the_sec_failed(error, ttl):
    edgar = _Edgar({"C": error})
    block = run(relative_value.load_peer_block("AAPL", ["B", "C"], edgar, _Yf()))
    assert block["peers_not_comparable"]["C"]["pe"] == "issuer_data_unavailable"
    assert edgar.cache.only_ttl("relative_valuation_peers") == ttl


def test_a_loaded_price_and_a_lasting_absence_keep_a_day():
    for path in ("quality/AAPL", "xbrl/RIO"):  # prix chargé ; ADR, jamais demandé
        edgar = _Edgar(path=path)
        run(quality.get_quality("X", edgar, _Yf()))
        run(relative_value.get_valuation_bands("X", edgar, _Yf()))
        run(relative_value.load_peer_block("X", [], edgar, _Yf()))
        assert set(edgar.cache.ttl.values()) == {DAY}, path


def test_the_split_plan_is_read_in_the_same_answer_as_the_closes():
    """Un plan vide ou partiel gardé 24 h ne doit pas croiser un historique revenu."""
    market = run(quality.load_prices("AAPL", _Yf()))
    assert [(when[:10], ratio) for when, ratio in market["splits"]] == [
        ("1987-06-16", 2.0), ("2000-06-21", 2.0), ("2005-02-28", 2.0),
        ("2014-06-09", 7.0), ("2020-08-31", 4.0),
    ]


def test_a_series_without_its_split_column_is_not_read_as_without_splits():
    class _Bare(_Yf):
        async def get_history(self, *_: Any, **__: Any) -> Any:
            return [{"Date": "2025-09-26", "Close": 255.46}]

    assert run(quality.load_prices("AAPL", _Bare()))["status"] == "unavailable"


def test_the_three_caches_were_bumped():
    """Une entrée vide d'avant le correctif vivrait encore 24 h."""
    assert int(quality.QUALITY_CACHE_VERSION[1:]) >= 6
    assert int(relative_value.RELATIVE_VALUATION_CACHE_VERSION[1:]) >= 6
    assert int(relative_value.PEERS_CACHE_VERSION[1:]) >= 5

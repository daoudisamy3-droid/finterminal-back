"""D138 — une panne de la SEC sur le code SIC n'est pas une absence de SIC.

Comptes et clôtures réels (AAPL, fixtures de `/quality`) ; seules les pannes de
`get_submissions` sont jouées, sur le vrai `get_quality`.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.config import CACHE_TTL
from app.exceptions import (
    OutOfCoverageError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services import quality
from tests.test_prix_manquant_cache import DAY, SHORT, _Edgar, _Yf


class _SecDown(_Edgar):
    """`submissions` en panne, puis revenue : `fail` se baisse entre deux appels."""

    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error
        self.fail = True

    async def get_submissions(self, symbol: str) -> dict[str, Any]:
        if self.fail:
            raise self.error
        return await super().get_submissions(symbol)


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.mark.parametrize("error", [
    SourceUnavailableError("edgar", "HTTP 503"),
    SourceUnavailableError("edgar", "erreur réseau : timeout"),
    RateLimitError("edgar"),
], ids=["http-503", "reseau", "debit"])
def test_a_sec_outage_is_named_and_kept_ten_minutes(error):
    edgar = _SecDown(error)
    out = run(quality.get_quality("AAPL", edgar, _Yf()))
    assert out["issuer"] == {
        "status": "unavailable", "reason": "sec_submissions_unavailable",
        "sic": None, "sic_description": None,
    }
    assert out["years"][0]["altman"]["z"]["reason"] == "sic_unavailable"
    assert edgar.cache.only_ttl("quality") == SHORT == CACHE_TTL["input_unavailable"]


def test_the_sec_back_the_altman_z_returns_once_the_short_entry_expired():
    edgar = _SecDown(SourceUnavailableError("edgar", "HTTP 503"))
    run(quality.get_quality("AAPL", edgar, _Yf()))
    edgar.fail = False
    edgar.cache.store.clear()  # l'entrée de 600 s a expiré
    out = run(quality.get_quality("AAPL", edgar, _Yf()))
    assert out["issuer"]["status"] == "loaded"
    assert out["issuer"]["sic"] == 3571
    assert out["years"][0]["altman"]["z"]["value"] is not None
    assert edgar.cache.only_ttl("quality") == DAY


@pytest.mark.parametrize("error", [TickerNotFoundError(), OutOfCoverageError("AAPL", "hors table")])
def test_a_lasting_absence_keeps_a_day(error):
    edgar = _SecDown(error)
    out = run(quality.get_quality("AAPL", edgar, _Yf()))
    assert out["issuer"]["status"] == "not_found"
    assert out["issuer"]["reason"] == "not_in_sec_submissions"
    assert edgar.cache.only_ttl("quality") == DAY


def test_an_index_without_a_sic_is_an_absence_kept_a_day():
    class _NoSic(_Edgar):
        async def get_submissions(self, symbol: str) -> dict[str, Any]:
            return {"sic": "", "sicDescription": ""}

    edgar = _NoSic()
    out = run(quality.get_quality("AAPL", edgar, _Yf()))
    assert out["issuer"] == {
        "status": "loaded", "reason": None, "sic": None, "sic_description": None,
    }
    assert out["years"][0]["altman"]["z"]["reason"] == "sic_unavailable"
    assert edgar.cache.only_ttl("quality") == DAY


def test_the_quality_cache_was_bumped():
    """Une entrée vide d'une panne d'avant le correctif vivrait encore 24 h."""
    assert int(quality.QUALITY_CACHE_VERSION[1:]) >= 7

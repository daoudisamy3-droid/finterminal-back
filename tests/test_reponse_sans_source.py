"""Ce que rend chaque famille quand AUCUNE source ne répond (D67).

La description d'un outil MCP est le seul avertissement qu'un agent reçoit.
Quatre d'entre elles annonçaient « 200 avec `data` vide » là où la route lève,
ou sert un bloc sous un nom de source. Ces tests épinglent le comportement des
routes que les descriptions décrivent. Mesures :
`docs/phase0/reponse-sans-source.md`.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.exceptions import SourceUnavailableError, TickerNotFoundError


class _AllFail:
    """Tout appel de source lève `exc`, quel que soit son nom."""

    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def __getattr__(self, name: str) -> Any:
        async def _raise(*args: Any, **kwargs: Any) -> Any:
            raise self.exc

        return _raise


def _get(path: str, exc: Exception):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.state.fmp = _AllFail(exc)
    app.state.yfinance = _AllFail(exc)
    app.state.edgar = None
    return TestClient(app).get(path)


RAISING_PATHS = ["fundamentals", "dividends-splits", "earnings-surprises"]


@pytest.mark.parametrize("family", RAISING_PATHS)
def test_toutes_les_sources_en_panne_rendent_503(family: str):
    response = _get(
        f"/api/v1/ticker/AAPL/{family}", SourceUnavailableError("x", "HTTP 503")
    )

    assert response.status_code == 503


@pytest.mark.parametrize("family", RAISING_PATHS)
def test_toutes_les_sources_sans_le_ticker_rendent_404(family: str):
    response = _get(f"/api/v1/ticker/ZZZZ/{family}", TickerNotFoundError())

    assert response.status_code == 404

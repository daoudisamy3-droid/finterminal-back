"""`/fundamentals` nomme les lignes de Yahoo qui manquent (D236-3) — hors réseau.

Depuis décembre 2026, Yahoo répond une liste VIDE pour six lignes du compte de
résultat (D236 : `EOG`, `RIO`, `AIXA.DE`, 33 cotations ; `Total Revenue` sur 0
titre sur 60 à D236-2). `/fundamentals` relaie les états tels quels : l'écran
lisait `Total Revenue` et affichait une ligne vide sans dire pourquoi. Les
états ci-dessous sont recopiés de la réponse servie au MCP le 2026-12-20
(`ticker_fundamentals("EOG")`), réduits à quelques lignes.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import SourceUnavailableError
from app.routes.ticker import router
from app.services import yf_fundamentals

D = "2025-12-31 00:00:00"

# EOG, 2026-12-20 : `Operating Revenue` et `Normalized EBITDA` servis, les six
# lignes surveillées absentes.
EOG_INCOME = {
    "Operating Revenue": {D: 22582000000},
    "Normalized EBITDA": {D: 11923000000},
    "Net Income": {D: 4980000000},
}


class _FmpDown:
    def __getattr__(self, name: str) -> Any:
        async def _raise(*args: Any, **kwargs: Any) -> Any:
            raise SourceUnavailableError("fmp", "HTTP 503")

        return _raise


class _Yf:
    def __init__(self, income: dict[str, Any]) -> None:
        self.income = income

    async def get_financials(self, symbol: str, period: str = "annual") -> dict[str, Any]:
        return self.income

    async def get_balance_sheet(self, symbol: str, period: str = "annual") -> dict[str, Any]:
        return {"Total Assets": {D: 51799000000}}

    async def get_cashflow(self, symbol: str, period: str = "annual") -> dict[str, Any]:
        return {"Operating Cash Flow": {D: 10044000000}}


def _get(yf: Any, fmp: Any = None) -> dict[str, Any]:
    app = FastAPI()
    app.include_router(router)
    app.state.fmp = fmp or _FmpDown()
    app.state.yfinance = yf
    app.state.edgar = None
    r = TestClient(app).get("/api/v1/ticker/EOG/fundamentals")
    assert r.status_code == 200
    return r.json()


def test_les_six_lignes_absentes_sont_nommees():
    body = _get(_Yf(EOG_INCOME))
    assert body["source"] == "yfinance"
    block = body["absent_lines"]
    assert block["income"] == list(yf_fundamentals.WATCHED_INCOME_LINES)
    assert block["reason"] == "not_in_source_response"
    assert body["absent_lines_unavailable_reason"] is None
    # Les états restent servis tels quels : rien n'est mis à la place.
    assert "Total Revenue" not in body["data"]["income"]
    assert body["data"]["income"]["Operating Revenue"] == {D: 22582000000}


def test_une_ligne_presente_n_est_pas_nommee_une_ligne_toute_nulle_l_est():
    income = {
        **EOG_INCOME,
        "Total Revenue": {D: 22582000000},
        "Diluted EPS": {D: None, "2024-12-31 00:00:00": None},
    }
    block = _get(_Yf(income))["absent_lines"]
    assert "Total Revenue" not in block["income"]
    assert "Diluted EPS" in block["income"]
    assert len(block["income"]) == 5


def test_un_zero_est_une_valeur_pas_une_absence():
    income = {**EOG_INCOME, "EBITDA": {D: 0}}
    assert "EBITDA" not in _get(_Yf(income))["absent_lines"]["income"]


def test_une_autre_source_n_est_pas_jugee():
    class _Fmp:
        async def get_income_statement(self, s, period="annual"):
            return [{"date": "2025-12-31", "revenue": 1.0}]

        async def get_balance_sheet(self, s, period="annual"):
            return [{"date": "2025-12-31"}]

        async def get_cash_flow(self, s, period="annual"):
            return [{"date": "2025-12-31"}]

    body = _get(_Yf(EOG_INCOME), fmp=_Fmp())
    assert body["source"] == "fmp"
    assert body["absent_lines"] is None
    assert body["absent_lines_unavailable_reason"] == "source_is_not_yahoo"

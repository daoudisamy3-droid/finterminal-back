"""D309 : un ticker de la table SEC sans aucun fait XBRL ne se dit plus « introuvable ».

Mesuré en production le 2026-12-31, au MCP : `ticker_fundamentals_long("OZK")`
rend `{"detail": "Ticker OZK introuvable"}`, **au caractère près** la réponse
d'un symbole qui n'existe nulle part (`ZZZZQ`), pendant que `ticker_filings`
sert pour le même `OZK` l'index de 88 dépôts de Bank OZK. La Phase 0 du
2026-09-19 (`docs/phase0/tickers-sans-donnee.md`) a compté 1 265 tickers dans
ce cas et conclu : rien à corriger sur la donnée (0 récupérable sur 295 tirés
au hasard), une seule chose à corriger sur la réponse (§6.2, §9 point 2).

Ce que ces tests verrouillent :

- le refus porte une étiquette, `no_xbrl_facts_for_cik`, le CIK, le nom de
  l'entité et les formes réellement déposées lues dans l'index — la classe
  (fonds, ADR, fiducie, banque sans holding) se lit dans la réponse ;
- **le symbole inconnu reste un 404 nu**, octet pour octet ;
- l'étiquette est la même par `_route`, par le filet global de `app.main` et
  par l'enveloppe des routes calculées : la même question, la même réponse ;
- le service n'ajoute **aucun** appel SEC (les pairs de `relative_value`
  chargent ces comptes en boucle) ; l'index n'est lu qu'au moment de répondre,
  et il est en cache 24 h depuis `/filings`.

Fixtures : `tests/fixtures/d309/`, recopiées de la réponse du MCP de
production le 2026-12-31 (`mesures/d309_fige.py` pour `SJT`).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import (
    CIKWithoutXBRLFactsError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.main import app
from app.routing import try_sources
from app.services import relative_value, sec_entity, valuation
from app.services.edgar import EDGARService
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

FIXTURES = Path(__file__).parent / "fixtures" / "d309"
TABLE = {"OZK": 1569650, "SJT": 319655}


def _index(symbol: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{symbol}.json").read_text(encoding="utf-8"))


def _service(calls: dict[str, int], submissions_status: int = 200) -> EDGARService:
    """La SEC rejouée : table, companyfacts en 404 (cas A), index des dépôts."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "company_tickers" in url:
            calls["table"] = calls.get("table", 0) + 1
            return httpx.Response(
                200,
                json={
                    str(i): {"cik_str": cik, "ticker": t}
                    for i, (t, cik) in enumerate(TABLE.items())
                },
            )
        if "companyfacts" in url:
            calls["facts"] = calls.get("facts", 0) + 1
            return httpx.Response(404)
        if "/submissions/" in url:
            calls["submissions"] = calls.get("submissions", 0) + 1
            if submissions_status != 200:
                return httpx.Response(submissions_status)
            for symbol, cik in TABLE.items():
                if str(cik).zfill(10) in url:
                    return httpx.Response(200, json=_index(symbol))
            return httpx.Response(404)
        raise AssertionError(f"appel sortant non prévu : {url}")

    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, handler)
    return svc


# --- Le service : le CIK est porté, aucun appel n'est ajouté -------------------


def test_a_companyfacts_404_on_a_ticker_OF_THE_TABLE_is_labelled_with_its_cik() -> None:
    calls: dict[str, int] = {}
    svc = _service(calls)
    with pytest.raises(CIKWithoutXBRLFactsError) as caught:
        asyncio.run(svc.get_fundamentals_long("OZK"))
    assert caught.value.symbol == "OZK"
    assert caught.value.cik == "0001569650"
    # Sous-classe : la quarantaine de lecteurs qui attrapent déjà
    # `TickerNotFoundError` (pairs, stress, risque…) ne changent pas d'un octet.
    assert isinstance(caught.value, TickerNotFoundError)


def test_the_service_adds_NO_sec_call_to_name_the_forms() -> None:
    """Le chemin d'échec du service coûte ce qu'il coûtait : table + companyfacts."""
    calls: dict[str, int] = {}
    svc = _service(calls)
    with pytest.raises(CIKWithoutXBRLFactsError):
        asyncio.run(svc.get_fundamentals_long("OZK"))
    assert calls.get("submissions", 0) == 0
    assert calls["facts"] == 1


def test_a_ticker_ABSENT_from_the_table_stays_a_bare_not_found() -> None:
    calls: dict[str, int] = {}
    svc = _service(calls)
    with pytest.raises(TickerNotFoundError) as caught:
        asyncio.run(svc.get_fundamentals_long("ZZZZQ"))
    assert type(caught.value) is TickerNotFoundError
    assert calls.get("facts", 0) == 0


def test_try_sources_keeps_the_label_when_the_next_source_fails_too() -> None:
    """Plan `edgar` puis `fmp` : le repli muet ne doit pas effacer la raison."""

    async def edgar(_s: str) -> Any:
        raise CIKWithoutXBRLFactsError("OZK", "0001569650")

    async def fmp(_s: str) -> Any:
        raise SourceUnavailableError("fmp", "HTTP 402")

    with pytest.raises(CIKWithoutXBRLFactsError) as caught:
        asyncio.run(
            try_sources("OZK", "fundamentals_long", {"edgar": edgar, "fmp": fmp})
        )
    assert caught.value.cik == "0001569650"


def test_try_sources_still_returns_a_source_that_answers() -> None:
    async def edgar(_s: str) -> Any:
        raise CIKWithoutXBRLFactsError("OZK", "0001569650")

    async def fmp(_s: str) -> Any:
        return [{"revenue": 1}]

    out = asyncio.run(
        try_sources("OZK", "fundamentals_long", {"edgar": edgar, "fmp": fmp})
    )
    assert out["source"] == "fmp"


# --- Le texte du refus, pur ----------------------------------------------------


def test_the_forms_are_read_from_the_index_most_recent_first() -> None:
    summary = sec_entity.filed_forms(_index("OZK"))
    assert summary["entity_name"] == "Bank OZK"
    assert summary["filings_read"] == 20
    assert summary["forms"] == [
        "13F-HR", "N-PX", "SCHEDULE 13G/A", "SC 13G/A",
    ]
    assert summary["last_annual_report"] is None


def test_the_last_annual_report_is_named_with_its_date_and_its_xbrl_flag() -> None:
    summary = sec_entity.filed_forms(_index("SJT"))
    assert summary["last_annual_report"] == {
        "form": "10-K", "filed": "2026-03-27", "is_xbrl": False,
    }


def test_the_detail_names_cik_entity_and_forms_for_OZK() -> None:
    detail = sec_entity.no_xbrl_facts_detail(
        "OZK", "0001569650", sec_entity.filed_forms(_index("OZK")), None
    )
    assert "0001569650" in detail
    assert "Bank OZK" in detail
    assert "13F-HR" in detail and "N-PX" in detail
    assert "aucun rapport annuel" in detail
    assert "introuvable" not in detail


def test_the_detail_says_the_annual_report_carries_no_xbrl_for_SJT() -> None:
    detail = sec_entity.no_xbrl_facts_detail(
        "SJT", "0000319655", sec_entity.filed_forms(_index("SJT")), None
    )
    assert "10-K du 2026-03-27" in detail
    assert "sans XBRL" in detail


def test_an_unread_index_is_SAID_never_filled() -> None:
    detail = sec_entity.no_xbrl_facts_detail(
        "OZK", "0001569650", None, sec_entity.REASON_SOURCE_UNAVAILABLE
    )
    assert "0001569650" in detail
    assert "pas pu être lu" in detail
    assert "Bank OZK" not in detail


# --- Les routes : la vraie application ----------------------------------------


class _EmptyResult:
    def scalars(self) -> "_EmptyResult":
        return self

    def all(self) -> list[Any]:
        return []

    def scalar_one_or_none(self) -> None:
        return None

    def first(self) -> None:
        return None


class _FakeSession:
    async def execute(self, *_a: Any, **_k: Any) -> _EmptyResult:
        return _EmptyResult()


class _DeadFMP:
    """FMP est le repli de `fundamentals_long` ; ici il ne répond pas."""

    async def get_income_statement(self, *_a: Any, **_k: Any) -> Any:
        raise SourceUnavailableError("fmp", "HTTP 402")


@pytest.fixture()
def wire() -> Any:
    def _wire(svc: EDGARService) -> TestClient:
        app.state.fmp = _DeadFMP()
        app.state.edgar = svc
        app.state.yfinance = None
        app.dependency_overrides[get_db] = lambda: _FakeSession()
        return TestClient(app, raise_server_exceptions=False)

    yield _wire
    app.dependency_overrides.pop(get_db, None)
    app.state.fmp = None
    app.state.edgar = None


def test_the_routed_family_serves_the_label(wire: Any) -> None:
    calls: dict[str, int] = {}
    client = wire(_service(calls))
    response = client.get("/api/v1/ticker/OZK/fundamentals/long")
    assert response.status_code == 404, response.text
    body = response.json()
    assert body["error"] == "no_xbrl_facts_for_cik"
    assert body["symbol"] == "OZK"
    assert "Bank OZK" in body["detail"]
    # Une lecture d'index, au moment de répondre, et une seule.
    assert calls["submissions"] == 1


def test_an_unknown_symbol_is_STILL_the_bare_404_byte_for_byte(wire: Any) -> None:
    client = wire(_service({}))
    response = client.get("/api/v1/ticker/ZZZZQ/fundamentals/long")
    assert response.status_code == 404
    assert response.json() == {"detail": "Ticker ZZZZQ introuvable"}


def test_a_dead_index_keeps_the_label_and_the_404(wire: Any) -> None:
    """La SEC qui tombe entre les deux appels ne transforme pas le refus en 503."""
    client = wire(_service({}, submissions_status=503))
    response = client.get("/api/v1/ticker/OZK/fundamentals/long")
    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "no_xbrl_facts_for_cik"
    assert "pas pu être lu" in body["detail"]


@pytest.mark.parametrize(
    "path,module,func",
    [
        ("shareholder-returns", relative_value, "get_shareholder_returns"),
        ("valuation-bands", relative_value, "get_valuation_bands"),
        ("cost-of-capital", valuation, "get_cost_of_capital"),
        ("dcf", valuation, "get_dcf"),
    ],
)
def test_the_unrouted_families_serve_the_SAME_label(
    wire: Any, monkeypatch: pytest.MonkeyPatch, path: str, module: Any, func: str
) -> None:
    """Le filet global et l'enveloppe calculée répondent comme `_route`."""

    async def boom(*_a: Any, **_k: Any) -> Any:
        raise CIKWithoutXBRLFactsError("SJT", "0000319655")

    monkeypatch.setattr(module, func, boom)
    client = wire(_service({}))
    response = client.get(f"/api/v1/ticker/SJT/{path}")
    assert response.status_code == 404, response.text
    body = response.json()
    assert body["error"] == "no_xbrl_facts_for_cik"
    assert "10-K du 2026-03-27" in body["detail"]

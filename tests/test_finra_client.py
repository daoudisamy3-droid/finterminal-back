"""Client FINRA — sans réseau, via `httpx.MockTransport`.

Vérifie le contrat de la source : la requête émise, la traduction des codes
HTTP, et surtout la frontière entre « pas de donnée » (un fait) et « source en
panne » (un échec). Les deux ne doivent jamais se confondre : la première rend
une structure vide et valide, la seconde rend `None` pour que
`try_sources_chain` dégrade.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.services.finra import FinraService
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache

FIXTURES = json.loads(
    (Path(__file__).parent / "fixtures" / "finra_short_interest.json").read_text(
        encoding="utf-8"
    )
)

TODAY = date(2026, 8, 19)


def run(coro):
    return asyncio.run(coro)


def make_service(handler) -> FinraService:
    """Service câblé sur un transport mocké, limiteur neutralisé.

    Le limiteur est remplacé par une instance à débit très élevé : le budget
    de production n'a rien à faire dans une suite de tests, il ne ferait que
    la ralentir.
    """
    svc = FinraService(cache=FakeCache())
    svc.limiter = RateLimiter(rate_per_sec=10_000)
    svc.client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=15.0
    )
    return svc


def rows_handler(rows, captured: dict | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured["url"] = str(request.url)
            captured["body"] = json.loads(request.content)
            captured["headers"] = dict(request.headers)
        return httpx.Response(200, json=rows)

    return handler


# ---------------------------------------------------------------------------
# Requête émise
# ---------------------------------------------------------------------------


def test_request_targets_the_consolidated_dataset_and_filters_by_symbol() -> None:
    captured: dict = {}
    svc = make_service(rows_handler(FIXTURES["AAPL"], captured))

    run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    assert captured["url"] == (
        "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
    )
    body = captured["body"]
    assert body["compareFilters"] == [
        {"fieldName": "symbolCode", "fieldValue": "AAPL", "compareType": "equal"}
    ]
    # Bornage par dateRangeFilters, pas par tri : l'API refuse le tri tant que
    # les clés de partition ne sont pas figées (HTTP 400).
    assert "sortFields" not in body
    assert body["dateRangeFilters"][0]["fieldName"] == "settlementDate"
    assert body["limit"] == 5000


def test_symbol_is_normalised_to_the_finra_form_before_querying() -> None:
    """`BRK-B` doit partir en `BRKB` : FINRA n'utilise aucun séparateur."""
    captured: dict = {}
    svc = make_service(rows_handler([], captured))

    run(svc.get_short_interest("BRK-B", years=2, today=TODAY))
    run(svc.close())

    assert captured["body"]["compareFilters"][0]["fieldValue"] == "BRKB"


def test_no_authorization_header_without_credentials() -> None:
    """Sans credentials, l'appel part nu — l'accès anonyme fonctionne."""
    captured: dict = {}
    svc = make_service(rows_handler([], captured))
    assert svc.authenticated is False

    run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    assert "authorization" not in captured["headers"]


def test_bearer_token_is_attached_when_credentials_are_configured() -> None:
    """Le porteur OAuth est câblé dès la v1, prêt si FINRA ferme l'anonyme."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "oauth2" in str(request.url):
            return httpx.Response(
                200, json={"access_token": "jeton-de-test", "expires_in": 1800}
            )
        return httpx.Response(200, json=FIXTURES["AAPL"])

    svc = make_service(handler)
    svc.client_id, svc.client_secret = "id-test", "secret-test"
    assert svc.authenticated is True

    run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    token_request, data_request = seen[0], seen[1]
    assert "oauth2" in str(token_request.url)
    assert token_request.headers["authorization"].startswith("Basic ")
    assert data_request.headers["authorization"] == "Bearer jeton-de-test"


def test_a_failed_token_exchange_falls_back_to_anonymous() -> None:
    """Un échange de jeton refusé ne doit pas tuer la source.

    L'accès anonyme fonctionne : abandonner parce que des credentials mal
    saisis ont été refusés perdrait une donnée disponible.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2" in str(request.url):
            return httpx.Response(401, json={"error": "invalid_client"})
        return httpx.Response(200, json=FIXTURES["AAPL"])

    svc = make_service(handler)
    svc.client_id, svc.client_secret = "mauvais", "mauvais"

    result = run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    assert result is not None
    assert result["latest"]["settlement_date"] == "2026-07-31"


# ---------------------------------------------------------------------------
# Absence de donnée ≠ panne
# ---------------------------------------------------------------------------


def test_http_204_is_empty_data_not_a_source_failure() -> None:
    """204 ⇒ structure vide et valide, JAMAIS `None`.

    C'est la distinction centrale de ce client. Rendre `None` ferait basculer
    `try_sources_chain` sur `source: "none"` et laisserait croire à une panne,
    là où le ticker n'a simplement aucune position courte déclarée.
    """
    svc = make_service(lambda request: httpx.Response(204))

    result = run(svc.get_short_interest("NOSUCH", years=2, today=TODAY))
    run(svc.close())

    assert result is not None
    assert result["latest"] is None
    assert result["series"] == []
    assert result["coverage"]["points"] == 0
    assert result["coverage"]["finra_symbol"] == "NOSUCH"


def test_empty_body_with_200_is_also_empty_data() -> None:
    svc = make_service(lambda request: httpx.Response(200, content=b""))

    result = run(svc.get_short_interest("NOSUCH", years=2, today=TODAY))
    run(svc.close())

    assert result is not None
    assert result["series"] == []


# ---------------------------------------------------------------------------
# Pannes réelles — `None`, jamais d'exception
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500, 503])
def test_http_errors_return_none_without_raising(status: int) -> None:
    """Le client ne lève jamais : `None` + warning suffisent au routeur."""
    svc = make_service(lambda request: httpx.Response(status, json={"e": "x"}))

    result = run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    assert result is None


def test_network_error_returns_none_without_raising() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("réseau injoignable")

    svc = make_service(handler)
    result = run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    assert result is None


def test_non_json_body_returns_none() -> None:
    svc = make_service(lambda request: httpx.Response(200, content=b"<html>nope"))

    result = run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    assert result is None


def test_unexpected_shape_returns_none() -> None:
    """Un objet là où on attend une liste est une panne, pas une donnée vide."""
    svc = make_service(lambda request: httpx.Response(200, json={"statusCode": 400}))

    result = run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    assert result is None


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------


def test_cache_key_carries_a_shape_version() -> None:
    """Sans version de forme, un correctif ne toucherait pas les tickers chauds.

    Le cas s'est produit sur `holders` et `smart_money` (PR #18/#19) : le
    payload corrigé n'était servi qu'aux entrées écrites après le déploiement.
    Toute nouvelle famille cachée expose sa constante dès l'écriture.
    """
    assert FinraService._SHORT_INTEREST_CACHE_VERSION.startswith("v")


def test_cache_key_separates_symbol_and_depth() -> None:
    """Deux profondeurs différentes ne doivent pas se marcher dessus."""
    captured: list[str] = []

    class RecordingCache(FakeCache):
        async def set(self, key, value, ttl):
            captured.append(key)

    svc = FinraService(cache=RecordingCache())
    svc.limiter = RateLimiter(rate_per_sec=10_000)
    svc.client = httpx.AsyncClient(
        transport=httpx.MockTransport(rows_handler(FIXTURES["AAPL"])), timeout=15.0
    )

    run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.get_short_interest("AAPL", years=5, today=TODAY))
    run(svc.get_short_interest("BRK-B", years=2, today=TODAY))
    run(svc.close())

    assert len(set(captured)) == 3
    assert all("FINRA" in k.upper() for k in captured)
    # Le symbole stocké est la forme FINRA, pas la nôtre : deux symboles
    # distincts de notre univers qui se réduisent au même code FINRA
    # partagent légitimement la même entrée.
    assert any("BRKB" in k for k in captured)


def test_a_cache_hit_short_circuits_the_network() -> None:
    class WarmCache(FakeCache):
        async def get(self, key):
            return {"latest": None, "series": [], "coverage": {"points": 0}}

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("le réseau ne doit pas être touché sur un hit de cache")

    svc = FinraService(cache=WarmCache())
    svc.limiter = RateLimiter(rate_per_sec=10_000)
    svc.client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=15.0
    )

    result = run(svc.get_short_interest("AAPL", years=2, today=TODAY))
    run(svc.close())

    assert result == {"latest": None, "series": [], "coverage": {"points": 0}}


# ---------------------------------------------------------------------------
# Bout en bout sur fixtures réelles
# ---------------------------------------------------------------------------


def test_end_to_end_on_real_rows_applies_the_pure_logic() -> None:
    """Le client rend bien la forme retraitée, pas les lignes brutes."""
    svc = make_service(rows_handler(FIXTURES["AMC"]))

    result = run(svc.get_short_interest("AMC", years=2, today=TODAY))
    run(svc.close())

    latest = result["latest"]
    assert latest["settlement_date"] == "2026-07-31"
    assert latest["days_to_cover"] == 0.79
    assert latest["days_to_cover_finra"] == 1.0
    assert latest["days_to_cover_is_clamped"] is True
    assert latest["published_date"] == "2026-08-11"
    assert latest["data_age_days"] == 19

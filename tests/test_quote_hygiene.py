"""Hygiène du chemin quote yfinance : fraîcheur du fallback, et 404 vs 503.

Deux défauts de la même famille, tous deux mesurés avant correctif.

1. La chaîne quote tombe RÉELLEMENT sur yfinance en prod — mesuré le 20/08 :
   `/ticker/EOG/quote` et `/ticker/RIO/quote` servis par le fallback (à 142,61
   et 95,68, les clôtures du 14/08) pendant qu'AAPL passait par FMP. Le
   fallback lisait `get_info`, caché 7 jours sous le TTL `profile`.

2. Un ticker inexistant rendait 503 au lieu de 404, parce que yfinance plante
   dans son propre gestionnaire d'erreur et noie le code HTTP.

Les fixtures de `tests/fixtures/quote/` sont des `.info` yfinance réels
(cf. leur clé `_meta`), pas des dictionnaires inventés.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from curl_cffi.requests.exceptions import ConnectionError as CurlConnectionError
from curl_cffi.requests.exceptions import DNSError, HTTPError

from app.config import CACHE_TTL
from app.exceptions import (
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services import normalize
from app.services.yfinance_service import YFinanceService

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quote"


def _info(symbol: str) -> dict:
    return json.loads((FIXTURES / f"info_{symbol}.json").read_text(encoding="utf-8"))["info"]


def _yahoo_404_error(status: int = 404) -> Exception:
    """Reconstruit la chaîne d'exceptions EXACTE d'un symbole inconnu.

    Capturée sur ZZZZ, QQQQQQQ et NOTAREALTICKER1 — signature identique aux
    trois. yfinance/scrapers/quote.py:592 rattrape l'HTTPError de curl_cffi
    puis fait `str(e) + e.response.text` ; `raise_for_status` n'attache jamais
    de `response`, d'où l'AttributeError qui masque le statut.
    """
    try:
        raise HTTPError(f"HTTP Error {status}: ")
    except HTTPError as http_error:
        try:
            _ = str(http_error) + http_error.response.text  # type: ignore[union-attr]
        except AttributeError as attribute_error:
            return attribute_error
    raise AssertionError("la reconstruction n'a pas produit d'AttributeError")


# --- FIX 2 : classification 404 / 503 ----------------------------------------


def test_an_unknown_symbol_is_a_not_found_not_an_outage():
    assert isinstance(
        YFinanceService._classify_error(_yahoo_404_error()), TickerNotFoundError
    )


@pytest.mark.parametrize("status", [500, 502, 503, 401, 403])
def test_a_yahoo_outage_never_becomes_a_not_found(status: int):
    """Le test qui compte le plus de tout ce fichier.

    L'AttributeError est rigoureusement IDENTIQUE pour 404, 500, 502, 503, 429
    et 401 — mesuré. Déduire « ticker introuvable » de son message
    transformerait chaque panne Yahoo en faux 404, ce qui serait pire que le
    503 qu'on corrige. Seul le statut porté par `__context__` discrimine.
    """
    classified = YFinanceService._classify_error(_yahoo_404_error(status))

    assert isinstance(classified, SourceUnavailableError)
    assert not isinstance(classified, TickerNotFoundError)
    assert str(status) in str(classified)


def test_a_rate_limit_stays_a_rate_limit():
    assert isinstance(
        YFinanceService._classify_error(_yahoo_404_error(429)), RateLimitError
    )


@pytest.mark.parametrize(
    "network_failure",
    [
        DNSError("Failed to perform, curl: (6) Could not resolve host: query2.finance.yahoo.com"),
        CurlConnectionError("Failed to perform, curl: (7) Failed to connect to query2.finance.yahoo.com port 443"),
        TimeoutError("timed out"),
    ],
)
def test_a_network_outage_is_never_a_not_found(network_failure: Exception):
    """Coupure réseau : aucune HTTPError dans la chaîne, donc aucun statut.

    C'est la branche qui garantit qu'une panne de lien ne peut pas se
    présenter comme un ticker inexistant — le scénario nommé comme
    inacceptable au cadrage.
    """
    classified = YFinanceService._classify_error(network_failure)

    assert isinstance(classified, SourceUnavailableError)
    assert not isinstance(classified, TickerNotFoundError)


def test_the_status_is_read_from_the_exception_type_not_from_loose_text():
    """Un message qui ressemble à un statut sans en être un ne passe pas.

    `_http_status` exige une `HTTPError` de curl_cffi en plus du motif : le
    format `HTTP Error {code}` est produit par `raise_for_status`, c'est une
    chaîne de la librairie et non un texte venu de Yahoo.
    """
    impostor = ValueError("le serveur a repondu HTTP Error 404: pour un autre appel")

    assert YFinanceService._http_status(impostor) is None
    assert isinstance(
        YFinanceService._classify_error(impostor), SourceUnavailableError
    )


def test_a_price_that_merely_contains_404_is_not_a_status():
    assert YFinanceService._http_status(ValueError("price=404.12 volume=50429")) is None


def test_the_existing_message_heuristics_still_apply_without_a_status():
    """Bornes existantes inchangées : sans statut, l'ancien comportement tient."""
    assert isinstance(
        YFinanceService._classify_error(Exception("No data found, symbol may be delisted")),
        TickerNotFoundError,
    )
    assert isinstance(
        YFinanceService._classify_error(Exception("Expecting value: line 1 column 1")),
        RateLimitError,
    )
    assert isinstance(
        YFinanceService._classify_error(Exception("quelque chose d'inconnu")),
        SourceUnavailableError,
    )


def test_the_context_walk_survives_a_cyclic_chain():
    """Une chaîne d'exceptions circulaire ne doit pas boucler indéfiniment."""
    first = ValueError("a")
    second = ValueError("b")
    first.__context__ = second
    second.__context__ = first

    assert YFinanceService._http_status(first) is None


# --- FIX 1 : le fallback quote est daté et lu sous la bonne clé --------------


def test_the_quote_fallback_dates_the_price_it_serves():
    """Fixture réelle EOG : le prix servi porte son horodatage et sa provenance."""
    quote = normalize.yfinance_quote_to_fmp(_info("EOG"), "EOG")[0]

    assert quote["price"] == 149.48
    assert quote["price_source"] == "regularMarketPrice"
    # 1787169603 -> 2026-08-19T20:00:03+00:00, la clôture NYSE du 19/08.
    assert quote["priced_at"].startswith("2026-08-19T20:00:03")
    assert quote["market_state"] == "PRE"


def test_the_fmp_contract_is_preserved_alongside_the_dating_keys():
    """Les clés de datation s'ajoutent, elles ne remplacent rien.

    Le front lit `price`, `changePercentage`, `volume`… comme avant ; c'est
    l'invariant d'enveloppe du dépôt et il ne bouge pas.
    """
    quote = normalize.yfinance_quote_to_fmp(_info("RIO"), "RIO")[0]

    for key in (
        "symbol", "name", "price", "changePercentage", "change", "dayLow",
        "dayHigh", "yearHigh", "yearLow", "marketCap", "volume", "avgVolume",
        "open", "previousClose",
    ):
        assert key in quote, key
    for key in normalize._YF_QUOTE_DATING_KEYS:
        assert key in quote, key
    assert quote["symbol"] == "RIO"


def test_a_quote_without_a_usable_price_is_not_given_a_date():
    """Pas de prix -> pas d'horodatage inventé, même si `regularMarketTime` existe."""
    quote = normalize.yfinance_quote_to_fmp(
        {"shortName": "X", "regularMarketTime": 1787169603, "marketState": "CLOSED"}, "X"
    )[0]

    assert quote["price"] is None
    assert quote["priced_at"] is None
    assert quote["price_source"] is None
    assert quote["market_state"] == "CLOSED"


def test_the_quote_fallback_reads_the_short_ttl_key_and_never_the_profile_key():
    """Le test de non-régression du bug de fraîcheur, côté /ticker.

    Il n'assert pas un prix mais la PORTE : un prix juste servi sous `profile`
    serait juste aujourd'hui et vieux d'une semaine la fois suivante.
    """
    import inspect

    from app.routes import ticker as ticker_routes

    source = inspect.getsource(ticker_routes)
    quote_fallbacks = [
        line.strip()
        for line in source.splitlines()
        if "yfsvc.get_info" in line and not line.strip().startswith("#")
    ]
    # Les seuls `get_info` restants servent le PROFIL (identité, devise, place)
    # et la market cap dénominateur du signal insiders — jamais une cotation.
    assert len(quote_fallbacks) == 3, quote_fallbacks
    assert CACHE_TTL["quote"] <= 3600 < CACHE_TTL["profile"]


# --- Bout en bout : FMP tombe, ticker inexistant -----------------------------


def _make_client(fmp: object, yfsvc: object) -> "TestClient":
    """Monte le routeur ticker sur une app minimale, sans lifespan ni base."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = fmp
    app.state.edgar = None
    app.state.yfinance = yfsvc
    app.state.twelvedata = None
    return TestClient(app)


class _DownFMP:
    """FMP en panne : lève sur tout, comme une clé révoquée ou un 5xx."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get_quote(self, symbol: str):
        self.calls.append(symbol)
        raise SourceUnavailableError("fmp", "HTTP 403 (plan)")

    async def get_ratios(self, symbol: str):
        self.calls.append(symbol)
        raise SourceUnavailableError("fmp", "HTTP 403 (plan)")


# Service réel non initialisé : aucune session réseau n'est créée, mais
# `_safe_call` et `_classify_error` sont ceux de production. C'est ce qui rend
# les tests bout-en-bout ci-dessous probants : la traduction erreur brute ->
# exception métier n'est pas simulée, elle est exécutée.
_REAL_CLASSIFIER = YFinanceService.__new__(YFinanceService)


class _StubYF:
    """yfinance factice : sert une fixture réelle, ou lève la vraie erreur.

    L'erreur brute passe par le VRAI `_safe_call`, donc par le vrai
    classificateur — sans lui, le test court-circuiterait précisément le code
    qu'il prétend vérifier.
    """

    def __init__(self, payload) -> None:
        self.payload = payload
        self.quote_calls: list[str] = []
        self.info_calls: list[str] = []

    async def get_quote_snapshot(self, symbol: str) -> dict:
        self.quote_calls.append(symbol)
        if isinstance(self.payload, Exception):
            def _raise() -> dict:
                raise self.payload

            return await _REAL_CLASSIFIER._safe_call(_raise)
        return self.payload

    async def get_info(self, symbol: str) -> dict:
        self.info_calls.append(symbol)
        raise AssertionError("get_info ne doit jamais servir une cotation")


def test_when_fmp_is_down_the_quote_is_served_by_yfinance_and_is_dated():
    """Cas fallback FMP-down : c'est l'état RÉEL de la prod sur EOG et RIO.

    Mesuré le 20/08 : `/ticker/EOG/quote` répondait `source: yfinance` avec
    142,61 — la clôture du 14/08 — pendant qu'AAPL passait par FMP.
    """
    fmp, yfsvc = _DownFMP(), _StubYF(_info("EOG"))
    response = _make_client(fmp, yfsvc).get("/api/v1/ticker/EOG/quote")

    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "yfinance"
    quote = payload["data"][0]

    # FMP a bien été tenté d'abord, et yfinance lu par la clé courte.
    assert fmp.calls == ["EOG"]
    assert yfsvc.quote_calls == ["EOG"] and yfsvc.info_calls == []
    # Le prix servi par le fallback est daté : c'est tout l'objet du correctif.
    assert quote["price"] == 149.48
    assert quote["priced_at"].startswith("2026-08-19T20:00:03")
    assert quote["market_state"] == "PRE"


def test_when_fmp_is_down_the_ratios_fallback_also_reads_the_short_ttl_key():
    fmp, yfsvc = _DownFMP(), _StubYF(_info("EOG"))
    response = _make_client(fmp, yfsvc).get("/api/v1/ticker/EOG/ratios")

    assert response.status_code == 200
    assert response.json()["source"] == "yfinance"
    assert yfsvc.quote_calls == ["EOG"] and yfsvc.info_calls == []


def test_an_unknown_ticker_answers_404_end_to_end():
    """ZZZZ : 404 nu, pas 503. Convention existante de `_route`."""
    fmp, yfsvc = _DownFMP(), _StubYF(_yahoo_404_error())
    response = _make_client(fmp, yfsvc).get("/api/v1/ticker/ZZZZ/ratios")

    assert response.status_code == 404
    assert response.json() == {"detail": "Ticker ZZZZ introuvable"}


def test_a_yahoo_outage_still_answers_503_end_to_end():
    """La contrepartie : panne des deux sources -> 503, jamais 404."""
    fmp, yfsvc = _DownFMP(), _StubYF(_yahoo_404_error(503))
    response = _make_client(fmp, yfsvc).get("/api/v1/ticker/EOG/ratios")

    assert response.status_code == 503

"""Tests OFFLINE du pipeline httpx d'EDGARService — aucun réseau.

Couvre ce qui n'avait aucun test avant cette PR : résolution CIK, cache,
mapping des statuts HTTP, encodage des paramètres de recherche. Plus les codes
de statut des endpoints adossés à EDGAR.

Le transport httpx est mocké via `attach_mock` (tests/conftest.py) ; le
limiteur est injecté à débit très élevé pour ne pas ralentir la suite — son
comportement propre est testé dans tests/test_rate_limiter.py.
"""

from __future__ import annotations

import asyncio
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services.edgar import EDGARService
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock


def _run(coro):
    return asyncio.run(coro)


# Deux entrées suffisent : le format de company_tickers.json est un dict
# indexé par rang, pas par ticker.
TICKERS_PAYLOAD = {
    "0": {"cik_str": 821189, "ticker": "EOG", "title": "EOG RESOURCES, INC."},
    "1": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
}


def _service(handler, limiter: RateLimiter | None = None) -> EDGARService:
    """EDGARService câblé sur un transport mocké et un cache no-op."""
    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        # Débit énorme : on teste le pipeline, pas la cadence.
        limiter=limiter or RateLimiter(100_000),
    )
    attach_mock(svc, handler)
    return svc


def _tickers_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=TICKERS_PAYLOAD)


# ---------------------------------------------------------------------------
# Activation / désactivation
# ---------------------------------------------------------------------------


def test_service_disabled_without_user_agent():
    svc = EDGARService(user_agent=None, cache=FakeCache())
    assert svc.client is None
    with pytest.raises(SourceUnavailableError) as exc:
        _run(svc.get_cik("EOG"))
    assert exc.value.source == "edgar"


# ---------------------------------------------------------------------------
# Résolution CIK
# ---------------------------------------------------------------------------


def test_get_cik_resolves_and_zero_pads():
    svc = _service(_tickers_handler)
    assert _run(svc.get_cik("EOG")) == "0000821189"
    assert len(_run(svc.get_cik("AAPL"))) == 10


def test_get_cik_is_case_insensitive():
    svc = _service(_tickers_handler)
    assert _run(svc.get_cik("eog")) == _run(svc.get_cik("EOG"))


def test_get_cik_unknown_ticker_raises_not_found():
    svc = _service(_tickers_handler)
    with pytest.raises(TickerNotFoundError):
        _run(svc.get_cik("ZZZZ"))


def test_cik_mapping_is_fetched_once_then_reused():
    """Le mapping est chargé en lazy puis mémorisé sur l'instance."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json=TICKERS_PAYLOAD)

    svc = _service(handler)
    _run(svc.get_cik("EOG"))
    _run(svc.get_cik("AAPL"))
    assert len(calls) == 1, "le mapping ne doit être téléchargé qu'une fois"


def test_cik_mapping_uses_cache_when_available():
    """Un mapping en cache évite tout appel réseau."""

    class _PrimedCache(FakeCache):
        async def get(self, key):
            if key.endswith("CIK_MAPPING"):
                return {"EOG": "0000821189"}
            return None

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("aucun appel réseau ne devait partir")

    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=_PrimedCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, handler)
    assert _run(svc.get_cik("EOG")) == "0000821189"


# ---------------------------------------------------------------------------
# Mapping des statuts HTTP
# ---------------------------------------------------------------------------


def _status_handler(status: int, payload=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(request.url):
            return httpx.Response(200, json=TICKERS_PAYLOAD)
        if payload is None:
            return httpx.Response(status, text="")
        return httpx.Response(status, json=payload)

    return handler


@pytest.mark.parametrize(
    "status, expected",
    [
        (429, RateLimitError),
        (404, TickerNotFoundError),
        (500, SourceUnavailableError),
        (503, SourceUnavailableError),
        (403, SourceUnavailableError),
    ],
)
def test_http_status_mapping(status, expected):
    svc = _service(_status_handler(status))
    with pytest.raises(expected):
        _run(svc.get_submissions("EOG"))


def test_empty_body_raises_data_incomplete():
    svc = _service(_status_handler(200, payload={}))
    with pytest.raises(DataIncompleteError):
        _run(svc.get_submissions("EOG"))


def test_non_json_body_raises_source_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(request.url):
            return httpx.Response(200, json=TICKERS_PAYLOAD)
        return httpx.Response(200, text="<html>maintenance</html>")

    svc = _service(handler)
    with pytest.raises(SourceUnavailableError):
        _run(svc.get_submissions("EOG"))


def test_network_error_raises_source_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connexion refusée", request=request)

    svc = _service(handler)
    with pytest.raises(SourceUnavailableError):
        _run(svc.get_cik("EOG"))


def test_rate_limit_on_cik_mapping_raises_rate_limit_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="slow down")

    svc = _service(handler)
    with pytest.raises(RateLimitError):
        _run(svc.get_cik("EOG"))


# ---------------------------------------------------------------------------
# URLs construites
# ---------------------------------------------------------------------------


def test_company_facts_and_submissions_hit_expected_paths():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        if "company_tickers" in url:
            return httpx.Response(200, json=TICKERS_PAYLOAD)
        return httpx.Response(200, json={"ok": True})

    svc = _service(handler)
    _run(svc.get_company_facts("EOG"))
    _run(svc.get_submissions("EOG"))

    assert any("/api/xbrl/companyfacts/CIK0000821189.json" in u for u in seen)
    assert any("/submissions/CIK0000821189.json" in u for u in seen)


# ---------------------------------------------------------------------------
# Encodage des paramètres de recherche — régression "oil&gas"
# ---------------------------------------------------------------------------


def _capture_search_handler(captured: list[httpx.Request]):
    """Ne capture QUE l'appel plein-texte.

    `search_filings` lit d'abord l'index `submissions` : c'est là que vit le
    pré-filtre qui décide s'il faut interroger un second CIK. L'index rendu ici
    porte un `10-K`, donc le pré-filtre reste muet et la recherche part sur le
    seul CIK de la table — le chemin nominal, exactement comme avant.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "company_tickers" in url:
            return httpx.Response(200, json=TICKERS_PAYLOAD)
        if "/submissions/" in url:
            return httpx.Response(
                200,
                json={
                    "cik": "0000821189",
                    "name": "EOG RESOURCES INC",
                    "filings": {
                        "recent": {
                            "form": ["10-K"],
                            "filingDate": ["2026-02-20"],
                            "accessionNumber": ["0000821189-26-000012"],
                        }
                    },
                },
            )
        captured.append(request)
        return httpx.Response(200, json={"hits": {"total": {"value": 1}}})

    return handler


def test_search_filings_encodes_ampersand_query():
    """Régression : `q=oil&gas` doit rester UNE valeur, pas deux paramètres.

    Avant le passage à `params=`, l'URL était bâtie en f-string : le `&` de la
    requête coupait la query string et EDGAR ne recherchait que « oil », en
    renvoyant 200. Résultat faux et silencieux, et un `q` arbitraire pouvait
    injecter n'importe quel paramètre dans l'appel SEC.
    """
    captured: list[httpx.Request] = []
    svc = _service(_capture_search_handler(captured))
    _run(svc.search_filings("EOG", "oil&gas"))

    assert len(captured) == 1
    params = parse_qs(urlparse(str(captured[0].url)).query, keep_blank_values=True)
    assert params["q"] == ["oil&gas"]
    assert params["ciks"] == ["0000821189"]
    # Le `&` ne doit pas avoir créé de paramètre parasite.
    assert set(params) == {"q", "ciks"}


def test_search_filings_cannot_inject_extra_params():
    """Un `q` hostile ne doit pas pouvoir ajouter/écraser un paramètre SEC."""
    captured: list[httpx.Request] = []
    svc = _service(_capture_search_handler(captured))
    _run(svc.search_filings("EOG", "risk&ciks=0000320193&forms=10-K"))

    params = parse_qs(urlparse(str(captured[0].url)).query, keep_blank_values=True)
    assert set(params) == {"q", "ciks"}
    assert params["ciks"] == ["0000821189"], "le CIK ne doit pas être écrasable"
    assert "forms" not in params


def test_bounded_search_passes_its_bounds_as_params_never_in_the_url():
    """R13-1b : formes, dates et page en `params`, la phrase reste UNE valeur."""
    captured: list[httpx.Request] = []
    svc = _service(_capture_search_handler(captured))
    _run(svc.search_filings_bounded(
        "EOG", '"at-the-market"&forms=10-K', "424B5,S-3", "2023-11-23", "2026-11-23", 100))

    params = parse_qs(urlparse(str(captured[0].url)).query, keep_blank_values=True)
    assert params == {
        "q": ['"at-the-market"&forms=10-K'], "ciks": ["0000821189"], "forms": ["424B5,S-3"],
        "dateRange": ["custom"], "startdt": ["2023-11-23"], "enddt": ["2026-11-23"], "from": ["100"],
    }


def test_search_filings_encodes_spaces():
    captured: list[httpx.Request] = []
    svc = _service(_capture_search_handler(captured))
    _run(svc.search_filings("EOG", "climate risk"))

    params = parse_qs(urlparse(str(captured[0].url)).query)
    assert params["q"] == ["climate risk"]


# ---------------------------------------------------------------------------
# Budget de débit partagé
# ---------------------------------------------------------------------------


def test_httpx_path_consumes_the_shared_budget():
    """Chaque requête httpx réclame une autorisation au limiteur injecté."""

    class _CountingLimiter(RateLimiter):
        def __init__(self):
            super().__init__(100_000)
            self.acquired = 0

        async def acquire(self) -> None:
            self.acquired += 1
            await super().acquire()

    limiter = _CountingLimiter()
    svc = _service(_status_handler(200, payload={"ok": True}), limiter=limiter)
    _run(svc.get_submissions("EOG"))

    # 1 pour le mapping CIK + 1 pour submissions.
    assert limiter.acquired == 2


def test_edgar_service_shares_the_process_wide_limiter_by_default():
    """Sans injection, toutes les instances tirent sur le même budget."""
    from app.services.edgar import SEC_LIMITER

    a = EDGARService(user_agent="X y@z.com", cache=FakeCache())
    b = EDGARService(user_agent="X y@z.com", cache=FakeCache())
    assert a.limiter is SEC_LIMITER
    assert b.limiter is SEC_LIMITER


# ---------------------------------------------------------------------------
# Codes de statut des endpoints EDGAR
# ---------------------------------------------------------------------------


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as c:
        yield c


# `/fundamentals/long` a QUITTÉ cette liste le 2026-09-18 : sa source n'est
# plus la SEC seule (états normalisés de Yahoo hors US, mesurés sur 31
# cotations locales). **`/holders` l'a quittée le 2026-11-09**, au lot 7b, pour
# la même raison et sur la même forme de mesure : ses trois jambes yfinance
# répondent hors US (`institutional_holders` et `mutualfund_holders` 27 fois
# sur 30 à 40 jours d'âge médian, `heldPercentInstitutions` 7 sur 7 —
# `docs/phase0/inities-hors-us.md` §5). Seule sa breadth 13F reste américaine,
# et son absence est NOMMÉE dans le payload au lieu de fermer l'endpoint.
#
# Les trois qui restent LISENT la SEC et rien d'autre — l'index `submissions`,
# la recherche plein texte `efts`, les Form 4 — et aucune source de repli
# n'existe pour elles. `/insiders` en particulier : le cadre d'initiés de Yahoo
# ne répond que 12 fois sur 30 hors US, et son verdict de flux est bâti sur les
# codes P/S du Form 4, absents hors US.
NON_US_EDGAR_ENDPOINTS = [
    "/api/v1/ticker/AIXA.DE/filings",
    "/api/v1/ticker/AIXA.DE/filings/search?q=risk",
    "/api/v1/ticker/AIXA.DE/insiders",
]


def test_holders_is_the_one_that_LEFT_the_non_us_gate(client):
    """Le pendant du test ci-dessus : `/holders` doit répondre 200 hors US, et
    nommer ce que la breadth ne peut pas dire. Sans ce test, un retour de la
    grille passerait pour une correction."""
    response = client.get("/api/v1/ticker/AIXA.DE/holders")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["breadth_unavailable_reason"] == "out_of_us_coverage"
    assert body["data"]["signal"]["verdict"] is None


@pytest.mark.parametrize("url", NON_US_EDGAR_ENDPOINTS)
def test_non_us_gate_is_404_out_of_coverage_everywhere(client, url):
    """Une seule cause métier, un seul code, sur les cinq endpoints.

    Avant : 400 pour filings/filings-search, 503 pour holders/insiders/
    fundamentals-long.
    """
    r = client.get(url)
    assert r.status_code == 404, url
    body = r.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "AIXA.DE"
    assert isinstance(body["detail"], str) and body["detail"]


def test_non_us_gate_body_is_flat_like_peers(client):
    """Corps plat {error, detail, symbol}, pas imbriqué sous `detail`."""
    body = client.get("/api/v1/ticker/AIXA.DE/filings").json()
    assert set(body) == {"error", "detail", "symbol"}


def test_brk_dot_b_follows_the_same_gate(client):
    """`BRK.B` est US mais tombe côté non-US par la regex : même traitement."""
    r = client.get("/api/v1/ticker/BRK.B/filings")
    assert r.status_code == 404
    assert r.json()["error"] == "out_of_coverage"


def test_us_ticker_is_not_gated(client, monkeypatch):
    """La gate ne doit pas se déclencher sur un ticker US."""
    import app.main as main_module

    class _EdgarStub:
        async def get_submissions(self, symbol):
            return {"cik": "0000821189", "filings": {"recent": {}}}

        async def get_filings_payload(self, symbol):
            # La route passe par `get_filings_payload`, qui compose l'index
            # resolu et `cik_source`. On delegue : la doublure garde donc
            # exactement son comportement, valeur rendue comme exception.
            index = await self.get_submissions(symbol)
            return {**index, "cik_source": {"merged": False}}

        async def close(self):
            pass

    main_module.app.state.edgar = _EdgarStub()
    r = client.get("/api/v1/ticker/EOG/filings")
    assert r.status_code == 200
    assert r.json()["source"] == "edgar"


# ---------------------------------------------------------------------------
# Sanitisation des erreurs
# ---------------------------------------------------------------------------


def test_503_does_not_leak_source_internals(client):
    """Les internes edgartools/httpx ne doivent jamais sortir dans un 503."""
    import app.main as main_module

    leaky = (
        "CompanyNotFoundError: Company not found: 'ZZZZ'\n"
        '  Tip: Search by name with find_company("...") or pass a CIK directly.'
    )

    class _EdgarStub:
        async def get_submissions(self, symbol):
            raise SourceUnavailableError("edgar", leaky)

        async def get_filings_payload(self, symbol):
            # La route passe par `get_filings_payload`, qui compose l'index
            # resolu et `cik_source`. On delegue : la doublure garde donc
            # exactement son comportement, valeur rendue comme exception.
            index = await self.get_submissions(symbol)
            return {**index, "cik_source": {"merged": False}}

        async def close(self):
            pass

    main_module.app.state.edgar = _EdgarStub()
    r = client.get("/api/v1/ticker/EOG/filings")

    assert r.status_code == 503
    detail = r.json()["detail"]
    for forbidden in ("CompanyNotFoundError", "find_company", "Tip:", "Traceback"):
        assert forbidden not in detail
    assert "indisponibles" in detail


def test_500_does_not_leak_exception_text(client):
    import app.main as main_module

    class _EdgarStub:
        async def get_submissions(self, symbol):
            raise ValueError("secret interne /var/run/token")

        async def get_filings_payload(self, symbol):
            # La route passe par `get_filings_payload`, qui compose l'index
            # resolu et `cik_source`. On delegue : la doublure garde donc
            # exactement son comportement, valeur rendue comme exception.
            index = await self.get_submissions(symbol)
            return {**index, "cik_source": {"merged": False}}

        async def close(self):
            pass

    main_module.app.state.edgar = _EdgarStub()
    r = client.get(
        "/api/v1/ticker/EOG/filings", headers={"accept": "application/json"}
    )
    assert r.status_code == 500
    assert "secret interne" not in json.dumps(r.json())


def test_unknown_us_ticker_still_404_on_filings(client):
    """Le 404 « ticker introuvable » reste distinct de la gate de couverture."""
    import app.main as main_module

    class _EdgarStub:
        async def get_submissions(self, symbol):
            raise TickerNotFoundError()

        async def get_filings_payload(self, symbol):
            # La route passe par `get_filings_payload`, qui compose l'index
            # resolu et `cik_source`. On delegue : la doublure garde donc
            # exactement son comportement, valeur rendue comme exception.
            index = await self.get_submissions(symbol)
            return {**index, "cik_source": {"merged": False}}

        async def close(self):
            pass

    main_module.app.state.edgar = _EdgarStub()
    r = client.get("/api/v1/ticker/ZZZZ/filings")
    assert r.status_code == 404
    body = r.json()
    # Corps historique (detail nu), pas le corps `out_of_coverage`.
    assert "introuvable" in body["detail"]
    assert body.get("error") != "out_of_coverage"


# ---------------------------------------------------------------------------
# Chemin edgartools : fenêtre effective, mapping 404, budget partagé
# ---------------------------------------------------------------------------


class _FakeFiling:
    """Filing edgartools minimal : une date de dépôt et un Form 4 parsable."""

    def __init__(self, filing_date, trades=None):
        self.filing_date = filing_date
        self._trades = trades or []

    def obj(self):
        import pandas as pd

        class _Form4:
            insider_name = "Alice Example"
            market_trades = pd.DataFrame(self._trades)

        return _Form4()


class _FakeFilings:
    """Collection edgartools minimale : len / head / sort_by / itération."""

    def __init__(self, filings):
        self._filings = list(filings)

    def __len__(self):
        return len(self._filings)

    def __iter__(self):
        return iter(self._filings)

    def sort_by(self, spec):
        return _FakeFilings(sorted(self._filings, key=lambda f: f.filing_date, reverse=True))

    def head(self, n):
        return _FakeFilings(self._filings[:n])


def _install_fake_edgar(monkeypatch, company_factory):
    """Injecte un module `edgar` factice pour l'import local du service."""
    import sys
    import types

    module = types.ModuleType("edgar")
    module.Company = company_factory
    monkeypatch.setitem(sys.modules, "edgar", module)


def test_smart_money_maps_company_not_found_to_ticker_not_found(monkeypatch):
    """CompanyNotFoundError d'edgartools → TickerNotFoundError → 404.

    Avant, elle tombait dans le `except Exception` générique et sortait en 503,
    alors que /filings répondait 404 pour le même ticker inconnu.
    """
    from app.services.edgar import _fetch_smart_money_sync

    class CompanyNotFoundError(LookupError):
        pass

    def _company(symbol):
        raise CompanyNotFoundError(
            "Company not found: 'ZZZZ'\n  Tip: Search by name with find_company(...)"
        )

    _install_fake_edgar(monkeypatch, _company)

    with pytest.raises(TickerNotFoundError):
        _fetch_smart_money_sync("ZZZZ", 180, 50, None, RateLimiter(100_000))


def test_smart_money_other_errors_are_not_swallowed_as_not_found(monkeypatch):
    """Une panne réseau reste une panne, pas un « ticker introuvable »."""
    from app.services.edgar import _fetch_smart_money_sync

    def _company(symbol):
        raise ConnectionError("SEC injoignable")

    _install_fake_edgar(monkeypatch, _company)

    with pytest.raises(ConnectionError):
        _fetch_smart_money_sync("EOG", 180, 50, None, RateLimiter(100_000))


def _company_with_filings(filings):
    class _Company:
        def __init__(self, symbol):
            self.cik = 821189

        def get_filings(self, form, filing_date):
            return _FakeFilings(filings)

    return _Company


class _UnsortableFilings:
    """La VRAIE forme d'`EntityFilings` : ni `sort_by`, ni ordre garanti.

    Mesuré sur edgartools 5.49 — `hasattr(filings, "sort_by")` est **False**,
    et aucune méthode du type ne contient « sort ». Le code appelait pourtant
    `sort_by` dans un try/except : l'appel levait à chaque requête et était
    avalé. La fixture `_FakeFilings`, elle, EXPOSE `sort_by` — elle rendait
    donc le défaut invisible aux tests. Celle-ci ne l'expose pas.
    """

    def __init__(self, filings):
        self._filings = list(filings)

    def __len__(self):
        return len(self._filings)

    def __iter__(self):
        return iter(self._filings)


def test_the_cap_keeps_the_most_recent_even_without_a_sortable_collection(monkeypatch):
    """Le cap doit garder les dépôts RÉCENTS, et le garantir lui-même.

    L'ordre natif de la sélection est décroissant aujourd'hui (vérifié sur
    CRWD, 138 dépôts), si bien que le cap gardait les bons par chance. Ce test
    sert la collection dans l'ordre INVERSE — le plus ancien d'abord — pour
    que l'ordre natif ne puisse plus porter la garantie à la place du tri.
    """
    from datetime import date, timedelta

    from app.services.edgar import _fetch_smart_money_sync

    today = date.today()
    # Croissant : le plus ANCIEN en tête. Sans tri, le cap garderait ceux-là.
    filings = [_FakeFiling(today - timedelta(days=5 * i)) for i in range(11, -1, -1)]

    class _Company:
        def __init__(self, symbol):
            self.cik = 821189

        def get_filings(self, form, filing_date):
            return _UnsortableFilings(filings)

    _install_fake_edgar(monkeypatch, _Company)

    out = _fetch_smart_money_sync("EOG", 365, 4, None, RateLimiter(100_000))
    sig = out["signal"]

    assert sig["filings_count"] == 4
    # Les 4 plus RÉCENTS sont à 0, 5, 10 et 15 jours : 15 j de recul.
    # Sans tri, ce seraient les 4 plus anciens (55, 50, 45, 40 j) et la
    # fenêtre effective vaudrait 55.
    assert sig["window_days_effective"] == 15


def test_window_days_effective_equals_requested_when_not_truncated(monkeypatch):
    from datetime import date, timedelta

    from app.services.edgar import _fetch_smart_money_sync

    today = date.today()
    filings = [_FakeFiling(today - timedelta(days=d)) for d in (5, 20, 60)]
    _install_fake_edgar(monkeypatch, _company_with_filings(filings))

    out = _fetch_smart_money_sync("EOG", 180, 50, None, RateLimiter(100_000))
    sig = out["signal"]
    assert sig["window_truncated"] is False
    assert sig["window_days_requested"] == 180
    assert sig["window_days_effective"] == 180


def test_window_days_effective_shrinks_when_cap_truncates(monkeypatch):
    """Cap atteint → la fenêtre annoncée est celle du plus ancien dépôt retenu."""
    from datetime import date, timedelta

    from app.services.edgar import _fetch_smart_money_sync

    today = date.today()
    # 12 dépôts espacés de 5 jours ; le cap n'en garde que 4 (donc 15 j de recul).
    filings = [_FakeFiling(today - timedelta(days=5 * i)) for i in range(12)]
    _install_fake_edgar(monkeypatch, _company_with_filings(filings))

    out = _fetch_smart_money_sync("EOG", 365, 4, None, RateLimiter(100_000))
    sig = out["signal"]

    assert sig["window_truncated"] is True
    assert sig["filings_count"] == 4
    assert sig["window_days_requested"] == 365
    assert sig["window_days_effective"] == 15
    assert sig["window_days_effective"] < sig["window_days_requested"]


def test_smart_money_meters_every_edgartools_call(monkeypatch):
    """1 autorisation pour Company, 1 pour get_filings, 1 par .obj()."""
    from datetime import date, timedelta

    from app.services.edgar import _fetch_smart_money_sync

    class _CountingLimiter(RateLimiter):
        def __init__(self):
            super().__init__(100_000)
            self.acquired = 0

        def acquire_sync(self) -> None:
            self.acquired += 1
            super().acquire_sync()

    today = date.today()
    filings = [_FakeFiling(today - timedelta(days=i)) for i in range(3)]
    _install_fake_edgar(monkeypatch, _company_with_filings(filings))

    limiter = _CountingLimiter()
    _fetch_smart_money_sync("EOG", 180, 50, None, limiter)

    assert limiter.acquired == 1 + 1 + 3


def test_empty_window_still_reports_the_requested_window(monkeypatch):
    from app.services.edgar import _fetch_smart_money_sync

    _install_fake_edgar(monkeypatch, _company_with_filings([]))

    out = _fetch_smart_money_sync("EOG", 90, 50, None, RateLimiter(100_000))
    assert out["transactions"] == []
    assert out["signal"]["window_days_requested"] == 90
    assert out["signal"]["window_days_effective"] == 90
    assert out["signal"]["window_truncated"] is False


# ---------------------------------------------------------------------------
# Versionnage des clés de cache
# ---------------------------------------------------------------------------


def test_smart_money_cache_key_carries_a_shape_version():
    """La clé porte une version de forme, distincte par (symbole, fenêtre).

    Sans elle, un correctif de payload reste invisible jusqu'à expiration du
    TTL sur tout ticker déjà en cache — 6 h ici, 7 jours côté holders. Observé
    en prod juste après le déploiement de cette PR.
    """
    from app.services.edgar import EDGARService

    version = EDGARService._SMART_MONEY_CACHE_VERSION
    assert version.startswith("v")

    keys: list[str] = []

    class _RecordingCache(FakeCache):
        async def get(self, key):
            keys.append(key)
            return {"transactions": [], "signal": {}}

    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=_RecordingCache(),
        limiter=RateLimiter(100_000),
    )
    monkey = pytest.MonkeyPatch()
    monkey.setenv("EDGAR_IDENTITY", "FinTerminal test@example.com")
    try:
        _run(svc.get_smart_money("EOG", window_days=180))
        _run(svc.get_smart_money("EOG", window_days=365))
    finally:
        monkey.undo()

    assert len(keys) == 2
    assert all(version.upper() in k for k in keys), keys
    assert keys[0] != keys[1], "la fenêtre doit rester dans la clé"


def test_holders_cache_key_carries_a_shape_version():
    from app.cache import Cache
    from app.services.holders import _CACHE_KEY_VERSION

    assert _CACHE_KEY_VERSION.startswith("v")
    key = Cache.build_key("holders", "EOG", _CACHE_KEY_VERSION)
    assert key.endswith(_CACHE_KEY_VERSION.upper())


# ---------------------------------------------------------------------------
# Ordre des caches
# ---------------------------------------------------------------------------


def test_parsed_cache_hit_never_reads_the_raw_companyfacts():
    """Un hit sur le parsé ne doit pas désérialiser les companyfacts.

    L'ordre inverse obligeait à sortir jusqu'à 7,5 Mo de Redis à chaque appel
    (JPM) pour un résultat parsé de 20 Ko déjà présent — mesuré en prod à
    15,1 s sur un second appel censé être servi par le cache.
    """
    from app.services.edgar import EDGARService

    parsed = {"entity_name": "Apple Inc.", "concepts": {}, "coverage": {}}
    raw_reads = []

    class _PrimedCache(FakeCache):
        async def get(self, key):
            return parsed if "FUNDAMENTALS_LONG" in key else None

    def handler(request: httpx.Request) -> httpx.Response:
        raw_reads.append(str(request.url))
        return httpx.Response(200, json=TICKERS_PAYLOAD)

    service = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=_PrimedCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(service, handler)

    assert _run(service.get_fundamentals_long("AAPL")) is parsed
    assert raw_reads == [], "aucun appel réseau ni lecture du brut sur un hit"


def test_parsed_cache_miss_fetches_and_stores():
    from app.services.edgar import EDGARService

    written = {}

    class _RecordingCache(FakeCache):
        async def set(self, key, value, ttl):
            written[key] = value

    facts = {
        "entityName": "Apple Inc.",
        "cik": 320193,
        "facts": {"us-gaap": {"Assets": {"units": {"USD": [
            {"val": 50, "end": "2024-09-28", "filed": "2024-11-01", "form": "10-K"}
        ]}}}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(request.url):
            return httpx.Response(200, json=TICKERS_PAYLOAD)
        return httpx.Response(200, json=facts)

    service = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=_RecordingCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(service, handler)

    out = _run(service.get_fundamentals_long("AAPL"))
    assert out["concepts"]["assets"]["series"][0]["value"] == 50.0
    assert any("FUNDAMENTALS_LONG" in k for k in written)


def test_issuer_outside_both_taxonomies_raises_out_of_coverage():
    """Un fonds (`ffd`) passe la regex `^[A-Z]{1,5}$` : seule la détection
    post-fetch l'attrape."""
    from app.exceptions import OutOfCoverageError
    from app.services.edgar import EDGARService

    facts = {
        "entityName": "SOME CLOSED-END FUND",
        "cik": 1234567,
        "facts": {"dei": {}, "ffd": {"TotalFeeAmt": {"units": {}}}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(request.url):
            return httpx.Response(200, json={"0": {"cik_str": 1234567, "ticker": "FUND"}})
        return httpx.Response(200, json=facts)

    service = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(service, handler)

    with pytest.raises(OutOfCoverageError) as exc:
        _run(service.get_fundamentals_long("FUND"))
    assert "ffd" in exc.value.detail
    assert exc.value.symbol == "FUND"


def test_ifrs_only_issuer_is_now_served():
    """RIO ne dépose qu'en `ifrs-full` : 404 jusqu'à la v3, servi en v4, dans
    sa devise de présentation."""
    from app.services.edgar import EDGARService

    facts = {
        "entityName": "RIO TINTO PLC",
        "cik": 863064,
        "facts": {"dei": {}, "ifrs-full": {"Assets": {"units": {"USD": [
            {"val": 102_789_000_000, "end": "2025-12-31", "filed": "2026-02-20",
             "form": "20-F", "accn": "0000863064-26-000010"}
        ]}}}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(request.url):
            return httpx.Response(200, json={"0": {"cik_str": 863064, "ticker": "RIO"}})
        return httpx.Response(200, json=facts)

    service = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(service, handler)

    out = _run(service.get_fundamentals_long("RIO"))
    assert out["taxonomy"] == "ifrs-full"
    assert out["currency"] == "USD"
    point = out["concepts"]["assets"]["series"][0]
    assert point["value"] == 102_789_000_000.0
    assert point["taxonomy"] == "ifrs-full"

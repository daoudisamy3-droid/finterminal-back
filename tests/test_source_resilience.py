"""Chantier « résilience des sources » — cache négatif FMP, repli TwelveData,
préchauffage macro, alertes de péremption.

Tout est HORS RÉSEAU : `MockTransport` via `attach_mock` pour les clients HTTP,
fixtures réelles figées par `scripts/extract_source_resilience_fixtures.py`
pour les séries de prix, doublures pour le reste. Aucun test de ce fichier ne
porte `pytestmark = pytest.mark.network`, et c'est vérifiable — il n'émet
aucune requête sortante.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app import config
from app.cache import Cache
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services import normalize
from app.services.fmp import FMPService
from app.services.twelvedata import TwelveDataClient
from tests.conftest import attach_mock

FIXTURES = Path(__file__).parent / "fixtures" / "source_resilience"


def run(coro):
    return asyncio.run(coro)


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class DictCache:
    """Cache Redis simulé, avec un vrai `delete` et les TTL retenus.

    `FakeCache` de `conftest` est un no-op : il ne peut pas montrer qu'un refus
    est MÉMORISÉ, ce qui est tout l'objet de la moitié de ce fichier. D'où une
    doublure qui stocke réellement, et qui compte les écritures pour que les
    tests parlent de faits et non d'intentions.
    """

    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}
        self.deletes: list[str] = []

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value
        self.ttls[key] = ttl

    async def delete(self, key: str) -> None:
        self.deletes.append(key)
        self.store.pop(key, None)
        self.ttls.pop(key, None)

    build_key = staticmethod(Cache.build_key)


class CountingHandler:
    """Handler `MockTransport` qui COMPTE les requêtes réellement émises.

    Le compteur est le seul fait qui prouve qu'un appel n'a pas eu lieu. Un
    test qui vérifierait seulement le type de l'exception passerait à
    l'identique avec et sans cache négatif.
    """

    def __init__(self, respond) -> None:
        self.respond = respond
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url.path))
        return self.respond(request)


def _fmp(cache: Any, respond) -> tuple[FMPService, CountingHandler]:
    service = FMPService(api_key="k", cache=cache)
    handler = CountingHandler(respond)
    attach_mock(service, handler)
    return service, handler


# --------------------------------------------------------------------------
# 1. Cache négatif FMP — un refus ne rappelle pas FMP
# --------------------------------------------------------------------------


def test_a_plan_refusal_is_remembered_and_fmp_is_never_called_again():
    """LE test du chantier : deux requêtes, UN SEUL appel sortant.

    Mesure qui le motive (2026-09-18, production, sept symboles jamais
    consultés) : FMP a servi 2 appels sur 56 et les 54 refus reconsommaient le
    budget de 250/jour à CHAQUE requête.
    """
    cache = DictCache()
    service, handler = _fmp(
        cache, lambda r: httpx.Response(402, text="Payment Required")
    )

    with pytest.raises(SourceUnavailableError):
        run(service.get_ratios("PG"))
    with pytest.raises(SourceUnavailableError):
        run(service.get_ratios("PG"))

    assert len(handler.calls) == 1


def test_the_legacy_endpoint_body_is_a_refusal_even_under_http_200():
    """Le refus le plus coûteux du dépôt : un `Error Message` sous un 200.

    Rien dans le statut HTTP ne le signale, donc rien ne l'aurait attrapé si la
    mémorisation n'était branchée que sur les statuts.
    """
    cache = DictCache()
    service, handler = _fmp(
        cache,
        lambda r: httpx.Response(200, json={"Error Message": "Legacy Endpoint"}),
    )

    for _ in range(3):
        with pytest.raises(SourceUnavailableError):
            run(service.get_income_statement("PG"))

    assert len(handler.calls) == 1
    entry = cache.store[FMPService.negative_key("income_annual_10", "PG", "x")]
    assert entry["kind"] == "refused"
    assert entry["http_status"] == 200


def test_an_outage_is_NEVER_cached_as_a_refusal():
    """Une panne n'est pas un refus, et c'est la garde la plus importante.

    Trois pannes, trois espèces : 5xx, rate limit, erreur réseau. Aucune ne
    doit laisser de trace — la cacher transformerait une coupure de trente
    secondes en source éteinte pendant six heures, et rien dans la réponse ne
    dirait pourquoi.
    """
    for respond, expected in (
        (lambda r: httpx.Response(503, text="oops"), SourceUnavailableError),
        (lambda r: httpx.Response(429, text="slow down"), RateLimitError),
        (lambda r: httpx.Response(200, text="<html>pas du json</html>"),
         SourceUnavailableError),
    ):
        cache = DictCache()
        service, handler = _fmp(cache, respond)
        for _ in range(2):
            with pytest.raises(expected):
                run(service.get_ratios("PG"))
        assert cache.store == {}, expected
        # Deux requêtes RÉELLEMENT émises : la source est retentée.
        assert len(handler.calls) == 2, expected


def test_a_network_error_is_an_outage_too():
    def _boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("réseau", request=request)

    cache = DictCache()
    service, handler = _fmp(cache, _boom)
    for _ in range(2):
        with pytest.raises(SourceUnavailableError):
            run(service.get_ratios("PG"))
    assert cache.store == {}
    assert len(handler.calls) == 2


def test_an_invalid_key_is_a_configuration_outage_not_a_plan_refusal():
    """401 n'est PAS mémorisé : figer six heures une variable mal remplie
    ferait survivre l'erreur à sa correction."""
    cache = DictCache()
    service, handler = _fmp(cache, lambda r: httpx.Response(401, text="bad key"))
    for _ in range(2):
        with pytest.raises(SourceUnavailableError):
            run(service.get_ratios("PG"))
    assert cache.store == {}
    assert len(handler.calls) == 2


def test_the_three_species_are_never_confused():
    """Refus, absence et vide : trois espèces, trois exceptions, trois TTL.

    Les rejouer sous une seule exception ferait mentir les chaînes de routing :
    `try_sources` distingue « au moins une source a dit introuvable » de
    « toutes ont échoué » pour choisir entre 404 et 503.
    """
    cases = [
        (lambda r: httpx.Response(403, text="restricted"),
         SourceUnavailableError, "refused", "fmp_refusal"),
        (lambda r: httpx.Response(404, text="nope"),
         TickerNotFoundError, "not_found", "fmp_not_found"),
        (lambda r: httpx.Response(200, json=[]),
         DataIncompleteError, "empty", "fmp_empty"),
    ]
    for respond, exc_type, kind, ttl_key in cases:
        cache = DictCache()
        service, handler = _fmp(cache, respond)

        with pytest.raises(exc_type):
            run(service.get_ratios("PG"))
        # Le REJEU doit lever la même espèce, sans appel.
        with pytest.raises(exc_type):
            run(service.get_ratios("PG"))

        assert len(handler.calls) == 1, kind
        key = FMPService.negative_key("ratios_annual_10", "PG", "x")
        assert cache.store[key]["kind"] == kind
        assert cache.ttls[key] == config.CACHE_TTL[ttl_key], kind

    # Et les trois durées sont bien celles décidées : le vide expire le premier
    # (un split s'annonce du jour au lendemain), les deux autres tiennent 6 h.
    assert config.CACHE_TTL["fmp_empty"] < config.CACHE_TTL["fmp_refusal"]
    assert config.CACHE_TTL["fmp_refusal"] == config.CACHE_TTL["fmp_not_found"]


def test_the_negative_key_cannot_collide_with_the_positive_one():
    """Un refus écrit sous la clé du succès serait relu comme une réponse."""
    positive = Cache.build_key("fmp", "quote", "PG")
    negative = FMPService.negative_key("quote", "PG", "/stable/quote")
    assert negative != positive
    assert negative.startswith("fmp:NEG:")


def test_the_refusal_is_remembered_per_symbol_not_per_endpoint():
    """FMP refuse `analyst-estimates` sur EOG et le sert sur ADBE le MÊME jour
    (mesuré le 2026-09-18). Un cache par endpoint éteindrait la source pour
    tout le monde sur le refus d'un seul titre."""
    cache = DictCache()

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("symbol") == "EOG":
            return httpx.Response(402, text="plan")
        return httpx.Response(200, json=[{"symbol": "ADBE"}])

    service, handler = _fmp(cache, respond)

    with pytest.raises(SourceUnavailableError):
        run(service.get_analyst_estimates("EOG"))
    assert run(service.get_analyst_estimates("ADBE")) == [{"symbol": "ADBE"}]
    assert len(handler.calls) == 2


def test_a_success_erases_a_remembered_refusal():
    """Les deux TTL ne sont pas ordonnés : `quote` positif vaut 60 s, le refus
    6 h. Sans effacement, un succès obtenu par `bypass_cache` serait suivi, une
    minute plus tard, du rejeu d'un refus que la source ne fait plus."""
    cache = DictCache()
    key = FMPService.negative_key("analyst_estimates", "EOG", "x")
    run(cache.set(key, {"kind": "refused", "reason": "vieux", "at": "hier"}, 21600))

    service, _ = _fmp(cache, lambda r: httpx.Response(200, json=[{"symbol": "EOG"}]))
    # `bypass_cache=True` : le job de snapshot saute la LECTURE des deux caches.
    assert run(service.get_analyst_estimates("EOG", bypass_cache=True))
    assert key in cache.deletes
    assert key not in cache.store


def test_bypass_cache_skips_the_negative_read_but_still_writes_it():
    """Même asymétrie que le cache positif : le job voit la donnée fraîche,
    l'API n'a aucune raison de revérifier un refus vingt fois par heure."""
    cache = DictCache()
    service, handler = _fmp(cache, lambda r: httpx.Response(402, text="plan"))

    with pytest.raises(SourceUnavailableError):
        run(service.get_analyst_estimates("EOG", bypass_cache=True))
    with pytest.raises(SourceUnavailableError):
        run(service.get_analyst_estimates("EOG", bypass_cache=True))

    # Deux appels : la lecture est sautée les deux fois.
    assert len(handler.calls) == 2
    # Mais le refus est bien écrit, donc l'API, elle, en profitera.
    assert cache.store[FMPService.negative_key("analyst_estimates", "EOG", "x")]


def test_without_redis_nothing_is_remembered_and_nothing_breaks():
    """Dégradation gracieuse : sans Redis, on retombe exactement sur le
    comportement d'avant — un appel par requête, et aucune erreur."""
    from tests.conftest import FakeCache

    service, handler = _fmp(FakeCache(), lambda r: httpx.Response(402, text="plan"))
    for _ in range(3):
        with pytest.raises(SourceUnavailableError):
            run(service.get_ratios("PG"))
    assert len(handler.calls) == 3


def test_the_dead_fmp_methods_are_gone():
    """`get_key_metrics` et `get_institutional_positions_summary` : vérifiées
    une par une par grep avant suppression, zéro appelant dans `app/`,
    `tests/` et `scripts/`."""
    for name in ("get_key_metrics", "get_institutional_positions_summary"):
        assert not hasattr(FMPService, name), name


# --------------------------------------------------------------------------
# 2. TwelveData — normalizer mesuré, limiteur, ménage
# --------------------------------------------------------------------------


def test_the_twelvedata_normalizer_matches_the_measured_payload():
    """Forme figée par `scripts/extract_source_resilience_fixtures.py` le
    2026-09-18 (clé `demo`, AAPL, `1day`)."""
    payload = _fixture("twelvedata_time_series_AAPL")
    # La fixture est bien celle qu'on croit : trois traits mesurés.
    assert payload["status"] == "ok"
    raw = payload["values"]
    assert all(isinstance(row["close"], str) for row in raw), "valeurs en chaînes"
    assert raw[0]["datetime"] > raw[-1]["datetime"], "ordre descendant"
    assert "dividends" not in raw[0] and "Dividends" not in raw[0]

    records = normalize.twelvedata_time_series_to_ohlcv(payload)

    assert len(records) == len(raw)
    # ASCENDANT après normalisation : `closes[-1]` doit être le point le plus
    # RÉCENT, sans quoi toutes les variations du dépôt sont à l'envers.
    dates = [r["Date"] for r in records]
    assert dates == sorted(dates)
    assert records[-1]["Date"] == f"{raw[0]['datetime']}T00:00:00"
    assert records[0]["Date"] == f"{raw[-1]['datetime']}T00:00:00"

    last = records[-1]
    assert last["Close"] == float(raw[0]["close"])
    assert isinstance(last["Close"], float)
    assert last["Volume"] == int(float(raw[0]["volume"]))
    assert isinstance(last["Volume"], int)
    assert set(last) == {"Date", "Open", "High", "Low", "Close", "Volume"}


def test_the_twelvedata_normalizer_serves_the_same_keys_as_the_yfinance_path():
    """« La forme servie » n'est pas une idée : c'est l'ensemble de clés que
    la tête de chaîne produit, et le repli doit en être un SOUS-ENSEMBLE."""
    yf_record = _fixture("yf_per_ticker_AAPL")[-1]
    td_record = normalize.twelvedata_time_series_to_ohlcv(
        _fixture("twelvedata_time_series_AAPL")
    )[-1]
    assert set(td_record).issubset(set(yf_record))
    # Et `Date` reste lisible par le même parseur que la voie yfinance.
    from app.services.watchlist import parse_closes

    assert parse_closes([td_record])[0][1] == td_record["Close"]


def test_the_normalizer_drops_a_row_without_a_close_rather_than_serving_null():
    payload = {
        "values": [
            {"datetime": "2026-09-17", "open": "1", "close": "2", "volume": "3"},
            {"datetime": "2026-09-16", "open": "1", "close": None, "volume": "3"},
            {"datetime": "2026-09-15", "open": "1", "close": "4", "volume": None},
        ]
    }
    records = normalize.twelvedata_time_series_to_ohlcv(payload)
    assert [r["Date"] for r in records] == [
        "2026-09-15T00:00:00",
        "2026-09-17T00:00:00",
    ]
    # Un volume absent reste `null` — c'est une absence, pas un zéro.
    assert records[0]["Volume"] is None


def test_the_normalizer_is_empty_on_an_error_payload():
    assert normalize.twelvedata_time_series_to_ohlcv(None) == []
    assert normalize.twelvedata_time_series_to_ohlcv({"status": "error"}) == []
    assert normalize.twelvedata_time_series_to_ohlcv({"values": []}) == []


class _CountingLimiter:
    def __init__(self) -> None:
        self.acquired = 0

    async def acquire(self) -> None:
        self.acquired += 1


def test_every_outgoing_twelvedata_call_takes_a_token_and_a_cache_hit_takes_none():
    """Le budget compte les appels SORTANTS. Une entrée chaude n'en consomme
    aucun — même ordre que `EDGARService._get`."""
    cache = DictCache()
    limiter = _CountingLimiter()
    client = TwelveDataClient(api_key="k", cache=cache, limiter=limiter)
    attach_mock(client, lambda r: httpx.Response(200, json={"values": []}))

    run(client.get_time_series("AAPL"))
    assert limiter.acquired == 1
    run(client.get_time_series("AAPL"))  # servi par le cache
    assert limiter.acquired == 1


def test_the_twelvedata_budget_never_exceeds_eight_calls_per_minute():
    """Pire cas GCRA sur 60 s = `rafale + débit × 60`. Le plan gratuit
    plafonne à 8/min, et c'est exactement ce que la configuration autorise."""
    worst_case = (
        config.TWELVEDATA_RATE_BURST
        + config.TWELVEDATA_RATE_LIMIT_PER_SEC * 60
    )
    assert worst_case == pytest.approx(8.0)


def test_the_time_series_outputsize_is_bounded_and_not_left_to_the_api_default():
    """Le défaut d'API vaut 30 points — six semaines servies sous une famille
    qui promet un historique."""
    cache = DictCache()
    seen: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params.get("outputsize"))
        return httpx.Response(200, json={"values": []})

    client = TwelveDataClient(api_key="k", cache=cache, limiter=_CountingLimiter())
    attach_mock(client, respond)
    run(client.get_time_series("AAPL"))
    run(client.get_time_series("MSFT", outputsize=99999))
    run(client.get_time_series("KO", outputsize=0))
    assert seen == [
        str(TwelveDataClient.DEFAULT_OUTPUTSIZE),
        str(TwelveDataClient.MAX_OUTPUTSIZE),
        "1",
    ]


def test_the_credit_burning_news_method_is_gone_and_so_is_its_chain_entry():
    """Mesuré le 2026-09-18 en production avant retrait :
    `GET /ticker/AIXA.DE/news` rendait `{"source":"twelvedata","data":[]}` —
    un crédit brûlé ET un nom de source posé sur une liste vide."""
    from app.config_routing import ROUTING_POLICY

    assert not hasattr(TwelveDataClient, "get_news")
    assert not hasattr(TwelveDataClient, "get_statistics")
    assert "twelvedata" not in ROUTING_POLICY["news"]


def test_time_series_is_no_longer_a_dead_method():
    """`AUDIT_DATA.md` §1.4 : `twelvedata.get_time_series` écrite, jamais
    appelée. Elle est maintenant DANS la chaîne OHLCV quotidienne."""
    from app.routing import get_data_sources

    assert get_data_sources("AAPL")["ohlcv"][-1] == "twelvedata"
    assert "twelvedata" in get_data_sources("AIXA.DE")["ohlcv"]


def _ohlcv_client(fmp: Any, yfsvc: Any, twelvedata: Any):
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
    app.state.twelvedata = twelvedata
    return TestClient(app)


class _DeadFMP:
    async def get_historical_prices(self, symbol: str):
        raise SourceUnavailableError("fmp", "plan insuffisant (HTTP 402)")


class _DeadYF:
    async def get_history(self, symbol: str, **kwargs: Any):
        raise TickerNotFoundError()


class _LiveYF:
    def __init__(self, records: Any) -> None:
        self.records = records

    async def get_history(self, symbol: str, **kwargs: Any):
        return self.records


class _TDStub:
    def __init__(self, payload: Any) -> None:
        self.payload = payload
        self.calls: list[str] = []

    async def get_time_series(self, symbol: str, interval: str = "1day", **kw: Any):
        self.calls.append(symbol)
        return self.payload


def test_the_twelvedata_fallback_serves_the_right_shape_end_to_end():
    """FMP refusé, yfinance muet : TwelveData répond, et sous la forme servie.

    C'est la PREMIÈRE redondance réelle sur les prix du dépôt : avant, cette
    requête sortait en 503.
    """
    td = _TDStub(_fixture("twelvedata_time_series_AAPL"))
    body = _ohlcv_client(_DeadFMP(), _DeadYF(), td).get(
        "/api/v1/ticker/AAPL/ohlcv?period=1y"
    )

    assert body.status_code == 200
    payload = body.json()
    assert payload["source"] == "twelvedata"
    assert td.calls == ["AAPL"]

    rows = payload["data"]
    assert rows and set(rows[0]) == {
        "Date",
        "Open",
        "High",
        "Low",
        "Close",
        "Volume",
    }
    dates = [r["Date"] for r in rows]
    assert dates == sorted(dates)


def test_twelvedata_is_not_called_when_yfinance_answers():
    """Dernier de chaîne = zéro crédit tant que la tête répond. C'est ce qui
    tient les 800 crédits/jour, pas le limiteur à la minute."""
    td = _TDStub(_fixture("twelvedata_time_series_AAPL"))
    body = _ohlcv_client(
        _DeadFMP(), _LiveYF(_fixture("yf_per_ticker_AAPL")), td
    ).get("/api/v1/ticker/AAPL/ohlcv?period=1y")

    assert body.json()["source"] == "yfinance"
    assert td.calls == []


def test_an_empty_twelvedata_reply_does_not_get_crowned_as_a_source():
    """`get_time_series` ne lève pas — il rend `None`. Sans traduction en
    `DataIncompleteError`, `try_sources` ne verrait pas l'échec et... rien ne
    se passerait, car il n'avance que sur exception. Le contrat est donc :
    aucune donnée ⇒ 503, jamais `source: "twelvedata"` sur une liste vide."""
    body = _ohlcv_client(_DeadFMP(), _DeadYF(), _TDStub(None)).get(
        "/api/v1/ticker/ZZZZ/ohlcv"
    )
    assert body.status_code in (404, 503)
    assert "twelvedata" not in body.text


def test_the_route_still_answers_when_twelvedata_is_not_wired_at_all():
    """Dégradation gracieuse : clé absente ⇒ `app.state.twelvedata` est un
    client sans clé, et en test il peut carrément valoir `None`."""
    body = _ohlcv_client(
        _DeadFMP(), _LiveYF(_fixture("yf_per_ticker_EOG")), None
    ).get("/api/v1/ticker/EOG/ohlcv?period=1y")
    assert body.status_code == 200
    assert body.json()["source"] == "yfinance"


# --------------------------------------------------------------------------
# 3. Ordre des chaînes — ce que la mesure a décidé
# --------------------------------------------------------------------------


def test_yfinance_leads_only_where_it_signals_absence_by_raising():
    """La contrainte qui décide du recul n'est pas la couverture, c'est la
    sémantique d'échec : `try_sources` ne passe à la suivante que sur une
    EXCEPTION. Reculer FMP derrière une tête qui rend `{}` le supprimerait."""
    from app.config_routing import ROUTING_POLICY
    from app.routing import get_data_sources

    plan = get_data_sources("AAPL")
    # La cotation se décide dans `ROUTING_POLICY` : sa jumelle par famille
    # n'était lue que par l'ancienne `/all` (R77).
    plan["quote"] = ROUTING_POLICY["quote"]
    # Reculés : la tête lève (ou rend `None` à `try_sources_chain`).
    assert plan["quote"][0] == "yfinance"
    assert plan["ratios"][0] == "yfinance"
    assert plan["ohlcv"][0] == "yfinance"
    # Non reculés : la tête yfinance « réussit » avec un vide.
    assert plan["fundamentals"][0] == "fmp"
    assert plan["dividends_splits"][0] == "fmp"
    # D158 : reculé malgré le vide, pour le compte d'analystes ; la route
    # redemande FMP sur un vide (`test_price_target.py`).
    assert plan["price_target"] == ["yfinance", "fmp"]
    # Exceptions motivées par la MESURE, pas par la sémantique :
    # `profile` (seul payload FMP normalisé), `analyst_estimates` (2/7 à froid).
    assert plan["profile"][0] == "fmp"
    assert plan["analyst_estimates"][0] == "fmp"


def test_fmp_is_recule_never_deleted():
    """Une source dernière ne coûte rien tant que la tête répond, et garde le
    chemin de retour ouvert le jour où le plan change."""
    from app.config_routing import ROUTING_POLICY
    from app.routing import get_data_sources

    plan = get_data_sources("AAPL")
    plan["quote"] = ROUTING_POLICY["quote"]
    for family in ("quote", "ratios", "ohlcv"):
        assert "fmp" in plan[family], family


# --------------------------------------------------------------------------
# 4. Watchlist — l'abandon du groupé, et le fait qui le rend lisible
# --------------------------------------------------------------------------


def test_the_grouped_path_and_the_per_ticker_path_serve_the_SAME_watchlist_rows():
    """Sur fixture RÉELLE, quatre places, un an de séances.

    Le chemin groupé a été abandonné sur une mesure de temps (aucun gain, cf.
    le docstring de `load_series`). Ce test garde le fait qui a coûté le plus
    cher à établir, et qui vaut pour tout futur chantier de ce genre : les
    ENREGISTREMENTS diffèrent — `yf.download` rend un index sans fuseau et
    convertit en float32 — mais les LIGNES SERVIES sont identiques, parce que
    la watchlist ne lit que `Date` (au jour près) et `Close`.

    Autrement dit : c'est le temps qui a tranché, pas la justesse. Le jour où
    un vrai endpoint groupé existera, la question de la forme est déjà réglée.
    """
    from app.services.watchlist import build_row

    batch = _fixture("yf_batch")
    for symbol in ("AAPL", "EOG", "AIXA.DE", "RIO.L"):
        per_ticker = _fixture(f"yf_per_ticker_{symbol}")
        grouped = batch[symbol]
        assert len(grouped) == len(per_ticker), symbol

        item = {"symbol": symbol}
        assert build_row(item, None, "yfinance", per_ticker) == build_row(
            item, None, "yfinance", grouped
        ), symbol


def test_the_two_paths_really_do_differ_at_the_record_level():
    """Sans ce test, celui d'au-dessus se lirait comme « les deux chemins sont
    identiques » — ce qui est faux, et c'est précisément pourquoi ils ne
    peuvent pas partager une clé de cache."""
    per_ticker = _fixture("yf_per_ticker_AIXA.DE")[0]
    grouped = _fixture("yf_batch")["AIXA.DE"][0]
    assert per_ticker != grouped
    assert "+" in per_ticker["Date"] and "+" not in grouped["Date"]
    # Et pourtant la même date calendaire : `yf.download` garde minuit LOCAL,
    # pas minuit UTC. C'est ce qui évitait le décalage d'un jour sur XETRA.
    assert per_ticker["Date"][:10] == grouped["Date"][:10]
    assert per_ticker["Close"] == grouped["Close"]


# --------------------------------------------------------------------------
# 5. Préchauffage macro
# --------------------------------------------------------------------------


class _FredDouble:
    def __init__(self, api_key: str | None = "k", fail: set[str] | None = None) -> None:
        self.api_key = api_key
        self.calls: list[str] = []
        self.fail = fail or set()

    async def get_extended_group(self, group: str) -> dict[str, Any]:
        self.calls.append(group)
        if group in self.fail:
            raise RuntimeError("FRED muet")
        return {"label": group, "status": "ok", "indicators": {}}


class _RecordingSleep:
    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


def test_prewarm_does_not_start_without_redis_without_a_key_or_when_disabled():
    """Trois des quatre gardes. La quatrième — ne jamais retarder le
    démarrage — est structurelle : `lifespan` crée la tâche sans l'attendre."""
    from app.services.macro_prewarm import should_prewarm

    cache_on = type("C", (), {"enabled": True})()
    cache_off = type("C", (), {"enabled": False})()

    assert should_prewarm(_FredDouble(), cache_on, enabled=True)[0] is True
    assert should_prewarm(_FredDouble(), cache_off, enabled=True)[0] is False
    assert should_prewarm(_FredDouble(api_key=None), cache_on, enabled=True)[0] is False
    assert should_prewarm(_FredDouble(), cache_on, enabled=False)[0] is False
    assert should_prewarm(None, cache_on, enabled=True)[0] is False
    # La raison est TOUJOURS rendue : un démarrage silencieux ne se distingue
    # pas d'un démarrage cassé.
    for args in ((None, cache_on), (_FredDouble(), cache_off)):
        assert should_prewarm(*args, enabled=True)[1]


def test_prewarm_warms_ONE_group_at_a_time_in_order_and_spaced():
    """Sept groupes lancés ensemble, ce sont 63 appels d'un coup dans
    `FRED_LIMITER`, donc 28,7 s pendant lesquelles un vrai visiteur passe
    derrière. Le but est l'inverse."""
    from app.services import macro_extended as mx
    from app.services.macro_prewarm import prewarm_once

    fred = _FredDouble()
    sleep = _RecordingSleep()
    outcome = run(prewarm_once(fred, spacing=20.0, sleep=sleep))

    assert fred.calls == list(mx.GROUP_IDS)
    assert outcome == {g: "ok" for g in mx.GROUP_IDS}
    # Espacement ENTRE les groupes, jamais après le dernier : une attente
    # finale décalerait le cycle suivant sans rien réchauffer.
    assert sleep.waits == [20.0] * (len(mx.GROUP_IDS) - 1)


def test_a_failing_group_does_not_stop_the_sweep():
    from app.services import macro_extended as mx
    from app.services.macro_prewarm import prewarm_once

    first = mx.GROUP_IDS[0]
    fred = _FredDouble(fail={first})
    outcome = run(prewarm_once(fred, spacing=0.0, sleep=_RecordingSleep()))
    assert fred.calls == list(mx.GROUP_IDS)
    assert outcome[first] == "error"


def test_the_loop_waits_before_its_first_group_then_cycles():
    from app.services import macro_extended as mx
    from app.services.macro_prewarm import prewarm_loop

    fred = _FredDouble()
    sleep = _RecordingSleep()
    run(
        prewarm_loop(
            fred,
            first_delay=30.0,
            spacing=20.0,
            cycle=900.0,
            sleep=sleep,
            max_cycles=2,
        )
    )
    n = len(mx.GROUP_IDS)
    assert fred.calls == list(mx.GROUP_IDS) * 2
    assert sleep.waits[0] == 30.0
    assert 900.0 in sleep.waits
    # Pas d'attente de cycle après le DERNIER balayage : la boucle sort.
    assert sleep.waits[-1] == 20.0
    assert sleep.waits.count(900.0) == 1
    assert len(fred.calls) == 2 * n


def test_cancellation_is_re_raised_so_the_shutdown_can_finish():
    """Une tâche qui avale sa propre annulation empêche le shutdown de se
    terminer, et Railway finit par tuer le process — un arrêt propre devenu un
    arrêt brutal, par excès de robustesse."""
    from app.services.macro_prewarm import prewarm_loop

    async def scenario() -> str:
        task = asyncio.create_task(
            prewarm_loop(
                _FredDouble(), first_delay=3600.0, spacing=0.0, cycle=3600.0
            )
        )
        await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            return "cancelled"
        return "swallowed"

    assert run(scenario()) == "cancelled"


# --------------------------------------------------------------------------
# 6. Alertes de péremption
# --------------------------------------------------------------------------


def test_the_freshness_entry_compares_the_measured_age_to_its_OWN_threshold():
    from app.routes.health import _freshness_entry

    today = date(2026, 9, 18)
    fresh = _freshness_entry("universe", today - timedelta(days=10), today)
    assert fresh["age_days"] == 10
    assert fresh["max_age_days"] == config.FRESHNESS_MAX_AGE_DAYS["universe"]
    assert fresh["stale"] is False

    stale = _freshness_entry("universe", today - timedelta(days=101), today)
    assert stale["stale"] is True

    # Pile sur le seuil : pas encore périmé. `>` et non `>=` — un jeu du jour
    # du seuil a encore l'âge qu'on a jugé acceptable.
    edge = _freshness_entry("universe", today - timedelta(days=100), today)
    assert edge["stale"] is False


def test_each_table_carries_its_OWN_threshold_and_they_differ():
    """Un seuil global serait faux quatre fois sur cinq : à chaque séance pour
    les cours, quotidien pour la capture d'estimations, trimestriel pour le 13F
    et le bulk, et le 13F porte en plus les ~65 jours de délai de publication
    des jeux SEC.

    `universe` est passé de 90 à 100 avec la planification trimestrielle : un
    trimestre calendaire va jusqu'à 92 jours, donc un seuil de 90 aurait crié
    la veille de chaque exécution normale.

    `cvm_financial_metrics` est le sixième, et le plus long : son job est
    SEMESTRIEL (`0 3 1 6,12 *`), soit 183 jours entre deux passages, parce que
    la CVM remplit un millésime pendant sa saison de dépôt et ne le republie
    pas au fil de l'eau — 86,1 % des dépôts de l'exercice 2024 reçus fin mars,
    95,3 % fin mai. 200 laisse 17 jours de marge pour un run raté rattrapé au
    tour suivant.

    `universe_b3_listed` est le huitième, et il partage sa TABLE avec
    `universe` sans partager son seuil : l'un vient de 85 CSV GitHub
    rafraîchis trimestriellement, l'autre d'un annuaire B3 interrogé tous les
    mois. Leur donner les mêmes 100 jours laisserait une tranche mensuelle
    morte depuis trois mois se lire comme fraîche.
    """
    t = config.FRESHNESS_MAX_AGE_DAYS
    assert t["discovery_metrics_market"] == 4
    assert t["analyst_estimates_capture"] == 3
    assert t["financial_metrics"] == 120
    assert t["thirteenf_breadth"] > t["financial_metrics"]
    assert t["universe"] == 100
    assert t["cvm_financial_metrics"] == 200
    assert t["universe_b3_listed"] == 45
    # Deux jeux dans la même table, deux seuils : le partage d'une table ne
    # fait pas le partage d'une cadence.
    assert t["universe_b3_listed"] != t["universe"]
    # Le plus long de tous : c'est le seul jeu dont la source publie une fois
    # par an, et le seul job semestriel de la grille.
    assert t["cvm_financial_metrics"] == max(t.values())
    # Les listes d'exclusion apportent une HUITIÈME valeur distincte, 10 jours,
    # et son invariant n'est pas celui des autres : il encadre une cadence
    # hebdomadaire (`min_interval_days` 5 < 7 < 10) sur une colonne qui date la
    # VÉRIFICATION, pas la donnée servie.
    assert t["exclusions"] == 10
    # Le régime macro reprend les 10 jours des exclusions, et c'est la même
    # raison : un job hebdomadaire daté par le jour du CALCUL, pas par la
    # donnée. Aucune valeur distincte de plus, donc le compte ne bouge pas.
    assert t["macro_regime_stress"] == 10
    # La saisie à la main (lot 26-1) apporte la NEUVIÈME valeur : 21 jours,
    # rejoués sur le carnet réel, sans cadence de cron à encadrer.
    assert t["transactions_entry"] == 21
    # Capture des multiples (R132, P26) : 5 jours, cadence de jours ouvrés (1 < 3 < 5) — valeur NEUVE.
    assert t["valuation_multiples_capture"] == 5
    # Trésor américain (R127, P25) : 7 jours, daté par l'arrivée d'une valeur neuve — valeur NEUVE.
    assert t["treasury_fiscal"] == 7
    # Compteurs des sources (D310-2a) : 1 jour, écrits chaque heure par le
    # service API lui-même — le seuil le plus court, valeur NEUVE.
    assert t["source_call_hours"] == 1
    assert t["source_call_hours"] == min(t.values())
    assert len(set(t.values())) == 12


def test_no_rows_and_no_database_are_NOT_a_fresh_verdict():
    """`stale: null` n'est pas un `false` timide : une table vide ne dit pas
    qu'un jeu est frais, elle dit qu'on n'a pas pu regarder."""
    from app.routes.health import _freshness_entry

    empty = _freshness_entry("financial_metrics", None, date(2026, 9, 18))
    assert empty["stale"] is None
    assert empty["age_days"] is None
    assert empty["unavailable_reason"] == "no_rows"
    # Le seuil est servi quand même : le lecteur doit pouvoir juger seul.
    assert empty["max_age_days"] == config.FRESHNESS_MAX_AGE_DAYS["financial_metrics"]


def test_the_freshness_block_covers_the_rebuilt_datasets_and_only_those():
    """La TABLE `transactions` y entre au lot 26-1, sous `transactions_entry`,
    et ce docstring disait l'inverse : « une transaction ancienne n'est pas une
    transaction périmée ». C'est vrai d'une ligne, pas du carnet : à jour 18
    jours sur 187 sans qu'aucune ligne le dise
    (`docs/phase0/saisie-fraicheur.md`). Elle reste la seule table non
    reconstructible du dépôt : lue, jamais écrite, et jamais datée par un job.

    `cvm_financial_metrics` y entre EN MÊME TEMPS que la table qu'elle date, et
    pas après : un jeu peuplé dont l'âge n'est lisible nulle part est une panne
    qui attend son heure. Le cas s'est déjà produit une fois —
    `discovery_metrics_market`, la donnée la plus périssable du dépôt, a vécu un
    chantier entier sans âge lisible.

    **`discovery_metrics_market_bvmf` est la septième, et elle lit la MÊME
    colonne que la cinquième.** Ce n'est pas un doublon : `discovery_metrics`
    est écrite par DEUX jobs, sur deux places, à deux cadences. Un seul `max()`
    rendrait la date la plus fraîche des deux, donc une tranche brésilienne
    morte depuis trois semaines se lirait « 0 jour » derrière la tranche
    américaine du jour — et le cron mort serait invisible. Le filtre qui les
    sépare vit dans `_FRESHNESS_FILTERS` ; `tests/test_b3_market_cap.py` le
    vérifie sur un moteur réel.

    **`universe_b3_listed` est la huitième, et elle lit la MÊME colonne que la
    première.** Même raison, et un cran plus loin : les deux tranches
    d'`universe` sont filtrées toutes les deux — le jeu amont est daté par la
    plus VIEILLE de ses tranches, donc la tranche B3 du jour l'aurait rajeuni,
    et côté planificateur elle l'aurait rendu perpétuellement frais
    (`docs/b3-universe.md` §4, A7).

    **Ce docstring affirmait que « la tranche brésilienne de
    `discovery_metrics` pouvait laisser sa jumelle américaine sans filtre », et
    l'assertion ci-dessous tolérait donc UN jeu non filtré par colonne
    partagée (`len(sans_filtre) <= 1`).** C'était faux, et le défaut a vécu en
    production : `b3_market_cap` écrivait la date du jour sur les lignes `.SA`
    à 21:30, et 90 minutes plus tard la garde d'âge non filtrée de
    `discovery_market` y lisait un jeu frais et sautait — chaque jour ouvré,
    muettement (`docs/discovery-metrics-symmetric-filter.md`).

    La tolérance avait l'air juste parce qu'elle décrivait l'ORDRE d'arrivée :
    un jeu existant, un jeu neuf qui vient se tailler une tranche dedans. Mais
    la direction du masquage ne dépend pas de l'ordre d'arrivée, elle dépend de
    **qui écrit le plus souvent** — et le jeu neuf écrivait à chaque séance là
    où l'ancien le faisait aussi. `== []`, donc : **pour toute colonne partagée
    par deux jeux ou plus, CHACUN porte un filtre**, dans les deux registres.
    """
    from app.routes.health import _FRESHNESS_FILTERS, _FRESHNESS_SOURCES

    assert set(_FRESHNESS_SOURCES) == set(config.FRESHNESS_MAX_AGE_DAYS)
    assert set(_FRESHNESS_SOURCES) == {
        "universe",
        "thirteenf_breadth",
        "financial_metrics",
        "analyst_estimates_capture",
        "discovery_metrics_market",
        "cvm_financial_metrics",
        "discovery_metrics_market_bvmf",
        "universe_b3_listed",
        # Livre fictif de l'équipe du fonds : entré dans le bloc EN MÊME
        # TEMPS que ses tables, et sur sa propre colonne
        # (`fund_valuation.session_date`), qu'aucun autre jeu ne partage.
        "fund_valuation",
        # Le SECOND avis sur ces mêmes clôtures (S10-1, R116) : il entre EN
        # MÊME TEMPS que sa table et son étape de job, et sur sa propre
        # colonne (`fund_close_check.session_date`), qu'aucun autre jeu ne
        # partage. Pas d'ordinal ici à dessein : deux branches ajoutent un
        # jeu en parallèle, donc le rang serait faux selon l'ordre de
        # fusion — c'est le même défaut que les compteurs d'outils MCP que
        # ce dépôt a déjà payé quatre fois.
        #
        # Son seuil est celui de la valorisation qu'il contrôle, et c'est
        # voulu : si les deux âges divergent, c'est que l'étape de contrôle
        # est morte pendant que la valorisation tourne.
        "fund_close_check",
        # Part hors bourse vendue à découvert, S&P 500 (R72-2a) : seconde
        # étape de `discovery_market`, entrée EN MÊME TEMPS que sa table et
        # son étape, sur sa propre colonne (`offexchange_short_share.session_date`).
        "offexchange_short_share",
        # Listes d'exclusion éthique : le DIXIÈME jeu, et le premier dont la
        # colonne d'âge ne porte pas la donnée servie mais la date de
        # VÉRIFICATION (`exclusion_source_state.last_checked_on`). On n'écrit un
        # instantané que si le fichier a changé, et le fichier public d'AFSC n'a
        # pas bougé depuis 16 mois : un seuil sur `exclusion_entry.snapshot_date`
        # crierait en permanence sur une source en parfait état. L'âge de chaque
        # LISTE est servi à part, par `/api/v1/exclusions/sources`.
        "exclusions",
        # Régime macro, axe stress (lot 10a-2) : le ONZIÈME, entré EN MÊME
        # TEMPS que sa table et son job. Daté par le JOUR DU CALCUL
        # (`macro_regime_stress.computed_on`) et non par la dernière
        # observation de `NFCI`, qui a 7 à 13 jours quand tout va bien : un
        # seuil sur elle mesurerait le calendrier de publication de la Fed de
        # Chicago, pas notre cron. Colonne qu'aucun autre jeu ne partage.
        "macro_regime_stress",
        # États tels que présentés (R34-1a) : le DOUZIÈME, entré EN MÊME TEMPS
        # que sa table et son job. Daté par le jour de la VÉRIFICATION
        # (`presented_statements.checked_on`) et non par le dépôt annuel, qui
        # a jusqu'à douze mois quand tout va bien. Colonne qu'aucun autre jeu
        # ne partage.
        "presented_statements",
        # Défauts de livraison (R40-1a) : le TREIZIÈME, entré EN MÊME TEMPS que
        # ses tables et son job. Daté par le jour de la VÉRIFICATION
        # (`fails_to_deliver_files.checked_on`) et non par la date de
        # règlement, que la SEC publie deux fois par mois sans date garantie.
        # Colonne qu'aucun autre jeu ne partage.
        "fails_to_deliver",
        # Courses aux procurations (R42-1b) : le QUATORZIÈME, entré EN MÊME
        # TEMPS que ses tables et son job. Daté par le jour de la VÉRIFICATION
        # (`proxy_contest_checks.checked_on`) : un titre sans course n'écrit
        # aucun dépôt. Colonne qu'aucun autre jeu ne partage.
        "proxy_contests",
        # Communiqués 6-K (R45-1a) : le QUINZIÈME, entré EN MÊME TEMPS que ses
        # tables et son job. Daté par le jour de la VÉRIFICATION
        # (`foreign_report_checks.checked_on`) : un titre américain n'écrit
        # aucun 6-K. Colonne qu'aucun autre jeu ne partage.
        "foreign_reports",
        # Chiffre d'affaires par segment et par zone (R35-1a) : le SEIZIÈME,
        # entré EN MÊME TEMPS que sa table et son job. Daté par le jour de la
        # VÉRIFICATION (`revenue_segments.checked_on`), pas par le dépôt annuel.
        # Colonne qu'aucun autre jeu ne partage.
        "revenue_segments",
        # Sections du 10-K (R47-1a) : le DIX-SEPTIÈME, entré EN MÊME TEMPS que
        # ses tables et son job. Daté par la table de CONTRÔLE
        # (`tenk_section_checks.checked_on`) : un émetteur à 20-F n'écrit aucune
        # ligne de 10-K. Colonne qu'aucun autre jeu ne partage.
        "tenk_sections",
        # Achats groupés d'initiés (D57) : le DIX-HUITIÈME, entré avec son job
        # hebdomadaire, sorti du trimestriel manuel. Mesuré le 2026-11-27 :
        # servis du 2026-09-18 sans que ce bloc le dise. Daté par
        # `insider_snapshot_date`, colonne qu'aucun autre jeu ne partage.
        "discovery_metrics_insiders",
        # Lignes d'initiés de tout le marché (D299-2a) : entrées EN MÊME TEMPS
        # que leur table et leur job, datées par `snapshot_date`, colonne
        # qu'aucun autre jeu ne partage.
        "insider_form345_lines",
        # La saisie à la main (lot 26-1) : le seul jeu qu'aucun job n'écrit.
        # Daté par la dernière OPÉRATION (`transactions.date`).
        "transactions_entry",
        # Lignes que Yahoo ne sert plus (D236-5) : le DIX-NEUVIÈME, entré EN
        # MÊME TEMPS que sa table et son étape de job. Daté par le jour de la
        # SURVEILLANCE (`yahoo_line_watch.checked_on`) et non par le dépôt que
        # la ligne traduit : on mesure si la SOURCE sert encore le libellé,
        # donc c'est notre passage qu'il faut dater, pas la publication de
        # l'émetteur. Colonne qu'aucun autre jeu ne partage.
        "yahoo_line_watch",
        # Capture quotidienne des multiples (R132, P26) : entrée EN MÊME TEMPS
        # que sa table, datée par `capture_date`.
        "valuation_multiples_capture",
        # Eurostat par pays (R130, P24), daté par le jour de lecture `captured_on`.
        "eurostat_observations",
        # Trésor américain, Fiscal Data (P25/R127) : entré EN MÊME TEMPS que sa
        # table et son job quotidien. Daté par `treasury_fiscal_values.captured_on`
        # (valeur neuve ou changée), colonne qu'aucun autre jeu ne partage.
        "treasury_fiscal",
        # BRI (R129) : daté par le jour de la VÉRIFICATION (`bis_series.checked_on`).
        "bis",
        # Banque mondiale, WDI (R131, lot P24) : entré EN MÊME TEMPS que sa
        # table et son job. Daté par le jour de CAPTURE
        # (`worldbank_indicator_values.captured_on`), pas par l'année de la
        # valeur. Colonne qu'aucun autre jeu ne partage.
        "worldbank_wdi",
        # FMI, budget et dette des États (R149-1, lot P25) : entré EN MÊME TEMPS
        # que ses tables et son job, daté par le jour de la VÉRIFICATION
        # (`imf_fiscal_series.checked_on`), colonne qu'aucun autre jeu ne partage.
        "imf_fiscal",
        # EIA, réserves de charbon (R149-5b) : SECONDE étape de
        # `worldbank_wdi`, entrée EN MÊME TEMPS que ses tables et son étape,
        # datée par `eia_coal_series.checked_on`, colonne qu'aucun autre jeu
        # ne partage.
        "eia_coal",
        # NOAA, indices El Niño (R151) : SECONDE étape de `bis`, entrée EN
        # MÊME TEMPS que ses tables et son étape, datée par
        # `climat_oni_series.checked_on`, colonne qu'aucun autre jeu ne partage.
        "climat_oni",
        # FAO, indice des prix alimentaires (R152) : TROISIÈME étape de `bis`,
        # entrée EN MÊME TEMPS que ses tables et son étape, datée par
        # `fao_food_price_series.checked_on`, colonne qu'aucun autre jeu ne partage.
        "fao_food_prices",
        # FAOSTAT, production des huit cultures (R154) : QUATRIÈME étape de
        # `bis`, entrée EN MÊME TEMPS que ses tables et son étape, datée par
        # `faostat_production_file.checked_on`, colonne qu'aucun autre jeu ne partage.
        "faostat_production",
        # USGS, métaux par pays (R162) : TROISIÈME étape de `worldbank_wdi`,
        # entrée EN MÊME TEMPS que ses tables et son étape, datée par
        # `usgs_mcs_editions.checked_on`, colonne qu'aucun autre jeu ne partage.
        "usgs_minerals",
        # Courbe des échéances (R171) : SECONDE étape de `valuation_multiples`,
        # entrée EN MÊME TEMPS que sa table et son étape, datée par
        # `futures_curve_closes.captured_on`, colonne qu'aucun autre jeu ne partage.
        "futures_curve",
        # Noyau OFR (R128) : entré EN MÊME TEMPS que sa table et son job, daté
        # par le jour de la LECTURE (`ofr_observations.checked_on`).
        "ofr_observations",
        # Secteurs France (P30 étape 2) : entré EN MÊME TEMPS que sa table et
        # son job, daté par la SÉANCE capturée (`session_date`).
        "sector_constituent_snapshot",
        # Compteurs des sources (D310-2a) : le second jeu qu'aucun job n'écrit,
        # après la saisie — le service API l'écrit lui-même à chaque heure
        # pleine. Daté par `source_call_hours.recorded_on`, colonne qu'aucun
        # autre jeu ne partage.
        "source_call_hours",
    }
    # Deux jeux qui partagent une colonne DOIVENT être départagés par un filtre,
    # **et tous les deux**, sinon celui qui écrit le plus souvent date celui qui
    # écrit le moins souvent et la garde d'âge devient inerte sans rien casser.
    #
    # **Le contrôle est PAR GROUPE de colonne, et pas en somme globale.** Une
    # somme sur tout le registre se laisserait compenser : deux groupes dont
    # l'un a zéro ligne non filtrée et l'autre deux passeraient pour corrects.
    #
    # **Et il est DÉRIVÉ des registres, sans aucune liste de noms à tenir.** Le
    # jour où quelqu'un ajoute un troisième jeu sur une colonne déjà partagée,
    # ce test rougit tout seul — c'est la forme non périssable que le dépôt
    # retient ailleurs : une comparaison entre deux longueurs d'ensembles
    # plutôt qu'un total écrit en dur. (La formule n'est pas recopiée ici : le
    # grep qui recense les compteurs épinglés d'outils MCP la cherche
    # littéralement et ne filtre rien, donc l'écrire ajouterait une ligne de
    # leurre à son relevé.)
    # `len(partagees) == 2` reste épinglé parce que c'est un INVARIANT de forme
    # du registre (deux colonnes sont partagées aujourd'hui), pas un compteur
    # qui mesure le travail d'un autre chantier : y ajouter une colonne
    # partagée est une décision, et elle doit passer par ici.
    #
    # **Les DEUX registres, pas seulement celui de `/health`.** Ils ont vécu
    # faux de la MÊME façon, donc en phase, et l'égalité
    # `set(_FRESHNESS_FILTERS) == set(_SNAPSHOT_FILTERS)` que vérifient les
    # tests B3 passait sans rien attraper. Deux registres en phase peuvent être
    # faux ensemble ; seule la complétude le voit.
    from scripts.scheduled_refresh import _SNAPSHOT_FILTERS

    groupes: dict[int, list[str]] = {}
    for name, column in _FRESHNESS_SOURCES.items():
        groupes.setdefault(id(column), []).append(name)
    partagees = [noms for noms in groupes.values() if len(noms) > 1]
    assert partagees, "le cas doit exister, sinon ce contrôle ne mesure rien"
    assert len(partagees) == 2, "DiscoveryMetrics.market et Universe.snapshot"
    for registre, etiquette in (
        (_FRESHNESS_FILTERS, "_FRESHNESS_FILTERS"),
        (_SNAPSHOT_FILTERS, "_SNAPSHOT_FILTERS"),
    ):
        for noms in partagees:
            sans_filtre = [n for n in noms if n not in registre]
            assert sans_filtre == [], (
                f"{sans_filtre} partagent une colonne sans filtre dans "
                f"{etiquette} : chacun lirait l'âge des lignes de l'autre, et "
                "celui qui écrit le plus souvent daterait l'autre"
            )


# Instant de reference de TOUS les scenarios de fraicheur de ce fichier.
#
# Fixe, et choisi expres : a 23h30 UTC le 1er mars, l'heure LOCALE du poste
# (UTC+1 en hiver, UTC+2 en ete) tombe DEJA le 2 mars. Les deux dates civiles
# diffèrent donc toujours, a n'importe quelle heure de passage — si quelqu'un
# reintroduit une lecture d'horloge locale dans un scenario, l'age calcule se
# decale d'un jour et le test rougit TOUT DE SUITE, au lieu d'attendre la
# fenetre de minuit a 02h00 qui avait cache le defaut.
#
# Fixe plutot que « l'heure UTC lue une fois » : une date d'instantane n'a
# aucune raison de dependre du jour ou la suite tourne, et deux lectures
# d'horloge — meme toutes deux en UTC — gardent une fenetre de course de
# quelques millisecondes a minuit.
MAINTENANT = datetime(2026, 3, 1, 23, 30, tzinfo=timezone.utc)


def test_the_freshness_block_reads_a_REAL_engine_and_dates_what_it_finds():
    """Sur un moteur réel (SQLite en mémoire), pas sur une doublure.

    Les trois autres tests de ce bloc portent sur la logique pure ; celui-ci
    porte sur le `SELECT max(snapshot_date)` lui-même. Une requête qui ne
    compile pas ne se verrait qu'en production, sur le seul endpoint qui doit
    répondre quand tout le reste est cassé.
    """
    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base, Universe

    async def scenario() -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                insert(Universe).values(
                    symbol="X",
                    name="x",
                    snapshot_date=MAINTENANT.date() - timedelta(days=200),
                    snapshot_date_source="test",
                )
            )
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness(now=MAINTENANT)
        finally:
            health_module.engine = original
            await engine.dispose()

    payload = run(scenario())
    assert payload["universe"]["age_days"] == 200
    assert payload["universe"]["stale"] is True
    assert payload["universe"]["unavailable_reason"] is None
    # Les tables vides disent `no_rows`, pas « frais ».
    for name in (
        "thirteenf_breadth",
        "financial_metrics",
        "analyst_estimates_capture",
        "discovery_metrics_market",
    ):
        assert payload[name]["unavailable_reason"] == "no_rows"
        assert payload[name]["stale"] is None


def test_the_freshness_block_degrades_instead_of_failing_the_healthcheck():
    """Railway redémarre en boucle un service dont le healthcheck échoue : un
    bloc d'observabilité ne doit jamais pouvoir le faire tomber."""
    import app.routes.health as health_module

    original = health_module.engine
    health_module.engine = None
    try:
        payload = run(health_module._freshness())
    finally:
        health_module.engine = original

    assert set(payload) == set(config.FRESHNESS_MAX_AGE_DAYS)
    for name, entry in payload.items():
        assert entry["stale"] is None
        assert entry["unavailable_reason"] == "database_unreachable"
        assert entry["max_age_days"] == config.FRESHNESS_MAX_AGE_DAYS[name]


# ---------------------------------------------------------------------------
# L'âge servi est celui de la tranche la plus VIEILLE
#
# `universe` vient de 85 CSV amont dont les dates de dernier commit s'étalent,
# mesuré le 2026-09-20, de 7 jours (`NYQ`, `NMS`) à 110 jours (`BTS`, `NAE`,
# `OBB`, `OEM`, `OQX`). `max(snapshot_date)` annonçait 7 jours pour tout
# l'univers : la tranche brésilienne `SAO.csv` (49 jours réels) était donnée
# 42 jours trop jeune, sous un champ que l'API sert et que le front affiche.
# ---------------------------------------------------------------------------




def _univers(*tranches: tuple[str, int, str, int]) -> dict[str, Any]:
    """Un univers bâti de plusieurs tranches amont.

    Chaque tranche : (code de place, âge en jours, source amont, nb de lignes).
    """
    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base, Universe

    lignes = []
    for code, age, source, n in tranches:
        for i in range(n):
            lignes.append(
                {
                    "symbol": f"{code}{i}",
                    "name": code,
                    "exchange": code,
                    "snapshot_date": MAINTENANT.date() - timedelta(days=age),
                    "snapshot_date_source": source,
                }
            )

    async def scenario() -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(insert(Universe).values(lignes))
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness(now=MAINTENANT)
        finally:
            health_module.engine = original
            await engine.dispose()

    return run(scenario())


COMMIT = "github_commit"
JAMAIS = "github_commit_never_updated"


def test_l_age_servi_ne_rajeunit_JAMAIS_la_tranche_la_plus_vieille():
    """Le verrou du défaut, avec les deux âges mesurés le 2026-09-20."""
    payload = _univers(("SAO", 49, COMMIT, 1), ("NYQ", 7, COMMIT, 2))
    univers = payload["universe"]

    # Avant ce chantier : 7. C'est très exactement le défaut.
    assert univers["age_days"] == 49
    assert univers["snapshot_date"] == (MAINTENANT.date() - timedelta(days=49)).isoformat()
    # 42 jours, l'écart mesuré sur `SAO.csv`.
    assert univers["age_days"] - 7 == 42


def test_le_sous_bloc_slices_porte_les_DEUX_ages_et_leur_poids():
    """Additif : un consommateur qui l'ignore n'est pas cassé, celui qui le lit
    voit que l'univers a plusieurs âges — ce qu'un champ unique ne peut pas dire."""
    slices = _univers(("SAO", 49, COMMIT, 1), ("NYQ", 7, COMMIT, 2))["universe"][
        "slices"
    ]

    assert slices["distinct_dates"] == 2
    assert slices["rows_total"] == 3
    assert slices["oldest"]["age_days"] == 49
    assert slices["oldest"]["rows"] == 1
    assert slices["newest"]["age_days"] == 7
    assert slices["newest"]["rows"] == 2


# ---------------------------------------------------------------------------
# « En retard » et « abandonné par l'amont » sont deux faits, donc deux champs
# ---------------------------------------------------------------------------


def test_une_tranche_ABANDONNEE_par_l_amont_ne_rougit_PAS_stale():
    """Le premier sens du verrou.

    Mesuré : `BTS`, `NAE`, `OBB`, `OEM`, `OQX` — 7 lignes sur 112 688 — n'ont
    qu'un seul commit amont depuis leur création du 2026-06-02. Aucun
    `refresh_universe` ne fera baisser cet âge, donc une alerte de péremption
    serait perpétuelle et inagissable.
    """
    payload = _univers(("BTS", 110, JAMAIS, 3), ("NYQ", 7, COMMIT, 2))
    univers = payload["universe"]

    assert univers["stale"] is False, "une place abandonnée ne dit pas un retard"
    assert univers["age_days"] == 7
    assert univers["max_age_days"] == 100, "le seuil n'est pas relevé pour verdir"


def test_une_tranche_ENTRETENUE_au_dela_du_seuil_rougit_TOUJOURS_stale():
    """Le second sens, et c'est lui qui interdit de maquiller.

    Même âge, même poids : seule change l'origine amont. Un jeu réellement en
    retard doit toujours crier — sinon le partage serait une mise en sourdine.
    """
    payload = _univers(("XXX", 110, COMMIT, 3), ("NYQ", 7, COMMIT, 2))
    univers = payload["universe"]

    assert univers["stale"] is True
    assert univers["age_days"] == 110
    assert univers["abandoned_slices"]["count"] == 0


def test_les_tranches_abandonnees_sont_NOMMEES_et_PESEES_jamais_masquees():
    """On ne cache pas 7 lignes mortes : on les nomme."""
    bloc = _univers(
        ("BTS", 110, JAMAIS, 3),
        ("NAE", 110, JAMAIS, 1),
        ("OBB", 112, JAMAIS, 1),
        ("NYQ", 7, COMMIT, 2),
    )["universe"]["abandoned_slices"]

    assert bloc["count"] == 3
    assert bloc["rows"] == 5
    assert bloc["exchanges"] == ["BTS", "NAE", "OBB"]
    assert bloc["oldest_age_days"] == 112
    assert bloc["criterion"], "le critère est servi, pas seulement appliqué"


def test_slices_et_abandoned_slices_PARTITIONNENT_la_table():
    """La somme se vérifie de l'extérieur : rien n'est perdu entre les deux."""
    univers = _univers(
        ("BTS", 110, JAMAIS, 3), ("SAO", 49, COMMIT, 4), ("NYQ", 7, COMMIT, 2)
    )["universe"]

    assert univers["slices"]["rows_total"] == 6
    assert univers["abandoned_slices"]["rows"] == 3
    assert univers["slices"]["rows_total"] + univers["abandoned_slices"]["rows"] == 9


def test_une_tranche_jamais_mise_a_jour_mais_RECENTE_reste_entretenue():
    """Les deux moitiés du critère sont nécessaires.

    Un fichier créé hier n'a évidemment qu'un commit : le déclarer abandonné
    écarterait de `stale` toute place neuve.
    """
    univers = _univers(("NEW", 3, JAMAIS, 2), ("NYQ", 7, COMMIT, 2))["universe"]

    assert univers["abandoned_slices"]["count"] == 0
    assert univers["slices"]["rows_total"] == 4
    assert univers["age_days"] == 7


def test_les_jeux_mono_fichier_gardent_la_regle_du_plus_RECENT():
    """Le basculement `min` est réservé aux jeux bâtis de plusieurs fichiers."""
    import app.routes.health as health_module

    assert health_module._FRESHNESS_OLDEST_SLICE_WINS == frozenset({"universe"})
    assert set(health_module._FRESHNESS_OLDEST_SLICE_WINS) <= set(
        health_module._FRESHNESS_SOURCES
    )


def test_read_snapshot_est_DETERMINISTE_et_ecarte_les_tranches_abandonnees():
    """Le `limit(1)` sans `order_by` rendait une ligne arbitraire.

    Invisible tant que les 112 688 lignes partageaient une date ; non
    déterministe dès qu'elles ne la partagent plus. Le screener sert cette date
    sous « Univers arrêté au… », et la SOURCE rendue doit rester
    `github_commit` — sinon le front annonce « la date du dataset amont n'a pas
    pu être lue » pour une valeur qu'il ne connaît pas.
    """
    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.db.models import Base, Universe
    from app.models.universe import read_snapshot

    abandonnee = MAINTENANT.date() - timedelta(days=110)
    vieille = MAINTENANT.date() - timedelta(days=49)
    recente = MAINTENANT.date() - timedelta(days=7)

    async def scenario() -> list[tuple[Any, Any]]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                insert(Universe).values(
                    [
                        {"symbol": "NYQ1", "snapshot_date": recente,
                         "snapshot_date_source": COMMIT},
                        {"symbol": "BTS1", "snapshot_date": abandonnee,
                         "snapshot_date_source": JAMAIS},
                        {"symbol": "SAO1", "snapshot_date": vieille,
                         "snapshot_date_source": COMMIT},
                        {"symbol": "AAA1", "snapshot_date": recente,
                         "snapshot_date_source": COMMIT},
                    ]
                )
            )
        maker = async_sessionmaker(engine, expire_on_commit=False)
        try:
            out = []
            for _ in range(3):
                async with maker() as session:
                    out.append(await read_snapshot(session, today=MAINTENANT.date()))
            return out
        finally:
            await engine.dispose()

    lectures = run(scenario())
    assert lectures == [(vieille, COMMIT)] * 3, (
        "stable d'un appel à l'autre, la plus vieille ENTRETENUE, source github_commit"
    )


# ===========================================================================
# L'HORLOGE DU BLOC DE FRAÎCHEUR — injectée, jamais lue deux fois
# ===========================================================================
#
# Mesuré le 2026-10-04 : SEPT tests de ce fichier ne pouvaient échouer
# qu'entre minuit et 02h00 heure locale. Ils bâtissaient leurs lignes avec
# `date.today()` — la date LOCALE — quand `_freshness()` compte l'âge sur la
# date **UTC**. À 00h22 locale il était 22h22 UTC la veille : deux dates
# civiles différentes, donc un âge d'un jour trop court (`assert 199 == 200`).
# Les 22 autres heures, ils étaient verts ; la CI, en UTC, ne les a jamais vus
# rougir. **Un test qui dépend de l'heure est pire qu'un test rouge : il
# apprend à ne pas croire le rouge.**
#
# La production a RAISON de compter en UTC — une date d'instantané est une date
# UTC. Le défaut était donc entièrement dans les tests, et le correctif n'est
# pas de recopier `datetime.now(timezone.utc).date()` de leur côté : deux
# lectures d'horloge, même alignées sur UTC, gardent une fenêtre de course de
# quelques millisecondes à minuit. `_freshness()` accepte désormais un `now`
# injecté, comme `calendar_dates.build_dates(today=…)` et
# `halal_status.build_payload(today=…)` le faisaient déjà : l'horloge se lit
# UNE fois, du côté de l'appelant.


def test_le_bloc_de_fraicheur_lit_l_horloge_QU_ON_LUI_DONNE():
    """Deux `now` à un jour d'écart, sur la MÊME ligne : un âge, puis un de plus.

    C'est la preuve que l'horloge est injectée et non lue : si `_freshness()`
    consultait l'horloge lui-même, les deux appels rendraient le MÊME âge et
    ce test échouerait. Il ne dépend d'aucune heure de passage, donc il vaut
    aussi la nuit.
    """
    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base, Universe

    # Une date fixe, et volontairement un instant où l'heure LOCALE du poste
    # (UTC+1 ou UTC+2) tombe le lendemain : un correctif qui aurait seulement
    # remplacé une horloge par l'autre se verrait ici.
    veille = datetime(2026, 3, 1, 23, 30, tzinfo=timezone.utc)
    lendemain = veille + timedelta(days=1)
    instantane = veille.date() - timedelta(days=200)

    async def scenario(now: datetime) -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                insert(Universe).values(
                    symbol="X", name="x",
                    snapshot_date=instantane, snapshot_date_source="test",
                )
            )
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness(now=now)
        finally:
            health_module.engine = original
            await engine.dispose()

    assert run(scenario(veille))["universe"]["age_days"] == 200
    assert run(scenario(lendemain))["universe"]["age_days"] == 201


def test_aucun_test_de_ce_fichier_ne_lit_l_horloge_LOCALE():
    """L'appel `date.today()` est banni de ce fichier, et le test dit pourquoi.

    Il y a coûté sept tests rouges une nuit sur douze heures. La garde porte sur
    le fichier entier et non sur les seules fonctions concernées : le prochain
    scénario de fraîcheur sera écrit par copie d'un voisin, et c'est le voisin
    qu'il faut garder propre.

    **La garde lit l'ARBRE SYNTAXIQUE, pas le texte.** Une recherche de chaîne
    aurait été fausse dans les deux sens : elle attrape les docstrings qui
    NOMMENT l'appel pour en expliquer le bannissement — celle-ci comprise —
    et elle raterait un `from datetime import date as d; d.today()`. Chercher
    un nœud d'appel, c'est chercher ce qui s'exécute. Première version de cette
    garde écrite en `str in`, et elle échouait sur sa propre documentation.
    """
    import ast

    arbre = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    coupables = [
        n.lineno
        for n in ast.walk(arbre)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "today"
    ]
    assert coupables == [], (
        "ce fichier compare des âges calculés en UTC : une horloge LOCALE y "
        "rend les tests faux entre minuit et 02h00, et verts le reste du "
        "temps. Bâtir les lignes sur `MAINTENANT` et passer l'horloge en "
        f"paramètre. Lignes fautives : {coupables}"
    )


def test_read_snapshot_compte_en_UTC_comme_le_bloc_de_fraicheur():
    """La MÊME règle d'abandon ne peut pas s'évaluer sur deux horloges.

    Défaut trouvé le 2026-10-04 en corrigeant les tests : `read_snapshot`
    passait `date.today()` — la date LOCALE — à `abandoned_slice_clause`, quand
    `/health` lui passe la date UTC. Or le verdict d'abandon est DÉRIVÉ de ce
    `today` (c'est pourquoi la fonction le prend en paramètre), et il décide
    quelles tranches sont écartées de la date servie au screener sous
    « Univers arrêté au… ».

    Conséquence mesurable : pendant les heures où les deux dates civiles
    diffèrent, une tranche pile sur le seuil pouvait être abandonnée pour
    `/health` et entretenue pour le screener — deux réponses pour une même
    ligne, et aucune des deux ne se contredisant à l'écran.

    Ce test épingle la borne : une tranche dont l'âge dépasse le seuil d'un
    jour EXACTEMENT est écartée, et le `today` qui en décide est celui qu'on
    donne. Avant le correctif, `read_snapshot` n'acceptait pas de `today`.
    """
    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app import config
    from app.db.models import Base, Universe
    from app.models.universe import read_snapshot

    seuil = config.FRESHNESS_MAX_AGE_DAYS["universe"]
    reference = MAINTENANT.date()
    # Une tranche JAMAIS mise à jour et juste au-delà du seuil : abandonnée.
    abandonnee = reference - timedelta(days=seuil + 1)
    entretenue = reference - timedelta(days=5)

    async def scenario(today: date) -> tuple[Any, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                insert(Universe).values(
                    [
                        {"symbol": "OLD1", "snapshot_date": abandonnee,
                         "snapshot_date_source": JAMAIS},
                        {"symbol": "NEW1", "snapshot_date": entretenue,
                         "snapshot_date_source": COMMIT},
                    ]
                )
            )
        maker = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with maker() as session:
                return await read_snapshot(session, today=today)
        finally:
            await engine.dispose()

    # Au jour de référence, la vieille tranche est abandonnée : la date servie
    # est celle de la tranche ENTRETENUE.
    date_servie, source = run(scenario(reference))
    assert date_servie == entretenue
    assert source == COMMIT

    # Reculé d'un jour, le même jeu met la vieille tranche PILE au seuil, donc
    # elle n'est plus abandonnée et c'est elle qui date l'univers. C'est la
    # preuve que le verdict suit le `today` qu'on donne, et non une horloge
    # lue au fond de la pile.
    date_servie, source = run(scenario(reference - timedelta(days=1)))
    assert date_servie == abandonnee
    assert source == JAMAIS

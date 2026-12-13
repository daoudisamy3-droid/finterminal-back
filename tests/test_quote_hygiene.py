"""Hygiène de la famille quote : datation des trois sources, et 404 vs 503.

Trois défauts de la même famille, tous mesurés avant correctif.

1. La chaîne quote tombe RÉELLEMENT sur yfinance en prod — mesuré le 20/08 :
   `/ticker/EOG/quote` et `/ticker/RIO/quote` servis par le fallback (à 142,61
   et 95,68, les clôtures du 14/08) pendant qu'AAPL passait par FMP. Le
   fallback lisait `get_info`, caché 7 jours sous le TTL `profile`.

2. Un ticker inexistant rendait 503 au lieu de 404, parce que yfinance plante
   dans son propre gestionnaire d'erreur et noie le code HTTP.

3. FMP et TwelveData servaient un prix NU — ni `priced_at`, ni `market_state`,
   ni `price_source` — alors que les deux portent l'information. Mesuré sur
   `/ticker/AAPL/quote` (source `fmp`) : les trois clés absentes, pendant que
   le même endpoint sur EOG (source `yfinance`) les servait toutes les trois.
   Le piège mesuré côté TwelveData : `timestamp` date l'OUVERTURE de séance,
   pas le prix — c'est `last_quote_at` qu'il faut lire.

Toutes les fixtures de `tests/fixtures/quote/` sont des payloads RÉELS
(cf. leur clé `_meta`), pas des dictionnaires inventés.
"""

from __future__ import annotations

import json
from datetime import datetime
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
    #
    # Égalité et non `startswith` : le préfixe coupait EXACTEMENT au décalage
    # horaire, donc un `2026-08-19T20:00:03` naïf serait passé — dans un test
    # dont tout le sujet est qu'un prix porte sa date. Un horodatage sans
    # fuseau n'est pas comparable à un autre, ce qui est précisément le défaut
    # que ce fichier verrouille.
    assert quote["priced_at"] == "2026-08-19T20:00:03+00:00"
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
    for key in normalize._QUOTE_DATING_KEYS:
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
    # Le troisième (R46-1) lit le NOM de l'émetteur pour la recherche
    # d'actualités hors US : une donnée d'identité, stable, à sa place sous
    # `profile`. Un quatrième, le bloc profil de `/all`, est parti avec elle
    # (R77). R82-1 en remet un quatrième : marché et fuseau de l'étude
    # d'événements, deux données stables, aucun prix.
    assert len(quote_fallbacks) == 4, quote_fallbacks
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

    **L'assertion sur l'ordre a changé le 2026-09-18, et c'est le sujet du
    chantier.** Ce test épinglait « FMP a bien été tenté d'abord »
    (`fmp.calls == ["EOG"]`). La chaîne `quote` a été retournée sur mesure :
    FMP a servi 0 des 7 symboles froids sondés en production ce jour-là, et
    `health?deep` — qui pingue exactement `fmp.get_quote("AAPL")` — rendait
    `ok: false`. Ce qui est vérifié maintenant est l'inverse, et c'est
    l'économie visée : **yfinance répond, donc FMP n'est même pas appelé.**
    """
    fmp, yfsvc = _DownFMP(), _StubYF(_info("EOG"))
    response = _make_client(fmp, yfsvc).get("/api/v1/ticker/EOG/quote")

    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "yfinance"
    quote = payload["data"][0]

    # Le budget de 250 appels/jour n'est pas entamé quand la tête répond.
    assert fmp.calls == []
    assert yfsvc.quote_calls == ["EOG"] and yfsvc.info_calls == []
    # Le prix servi par le fallback est daté : c'est tout l'objet du correctif.
    assert quote["price"] == 149.48
    assert quote["priced_at"] == "2026-08-19T20:00:03+00:00"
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


# --- É5 : FMP et TwelveData datent leur prix, comme yfinance le fait déjà ----
#
# Fixtures RÉELLES (cf. leur `_meta`) : le payload FMP vient de
# `/ticker/AAPL/quote` en prod, où la route servait FMP en passe-plat ; le
# payload TwelveData d'un appel direct à `api.twelvedata.com/quote`.


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["payload"]


def test_the_fmp_quote_is_dated_from_the_timestamp_it_already_carried():
    """Payload FMP réel : `timestamp` 1787169601 -> la clôture US du 19/08."""
    enriched = normalize.fmp_quote_enrich(_fixture("quote_fmp_AAPL"))
    row = enriched[0]

    assert row["price"] == 316.83
    assert row["priced_at"] == "2026-08-19T20:00:01+00:00"
    assert row["price_source"] == "fmp"


def test_fmp_has_no_market_state_field_so_it_stays_null():
    """FMP ne publie aucun état de marché : on ne le déduit pas de l'horloge.

    Vérifié sur les 17 clés du payload réel — aucune ne porte cette
    information. Un `REGULAR` déduit d'une heure serait une donnée inventée,
    d'autant qu'on ignore ici la place de cotation du titre.
    """
    raw = _fixture("quote_fmp_AAPL")[0]
    assert not any("market" in k.lower() and "cap" not in k.lower() for k in raw)

    assert normalize.fmp_quote_enrich([raw])[0]["market_state"] is None


def test_the_fmp_contract_survives_the_enrichment():
    """Les trois clés s'ajoutent ; aucune clé FMP n'est perdue ni renommée."""
    raw = _fixture("quote_fmp_AAPL")[0]
    row = normalize.fmp_quote_enrich([raw])[0]

    for key, value in raw.items():
        assert row[key] == value, key
    for key in normalize._QUOTE_DATING_KEYS:
        assert key in row, key


@pytest.mark.parametrize(
    "timestamp",
    [None, 0, -1, "", "hier", float("nan"), [], {}],
    ids=["absent", "zero", "negatif", "vide", "texte", "nan", "liste", "dict"],
)
def test_an_unusable_fmp_timestamp_gives_null_never_an_invented_date(timestamp):
    """`null ≠ 0` appliqué au temps. Le piège est `0` -> 1970-01-01.

    `_iso_from_unix(0)` rend bien une date ; c'est pour ça que le chemin de
    datation passe par `_epoch_to_iso`, qui traite `<= 0` comme une absence.
    """
    row = normalize.fmp_quote_enrich([{"symbol": "X", "price": 1.0, "timestamp": timestamp}])[0]

    assert row["priced_at"] is None
    assert row["price_source"] == "fmp"


def test_an_fmp_quote_without_a_price_is_not_given_a_date():
    """Pas de prix -> rien à dater, même si `timestamp` est bien là."""
    row = normalize.fmp_quote_enrich([{"symbol": "X", "timestamp": 1787169601}])[0]

    assert row["priced_at"] is None
    assert row["price_source"] is None


@pytest.mark.parametrize(
    "payload", [None, [], {}, "", 0, [1, 2], [None]], ids=lambda p: repr(p)
)
def test_enrichment_never_invents_a_failure(payload):
    """`try_sources_chain` lit `None` comme un échec de source.

    Une réponse valide ne doit jamais devenir `None` en traversant
    l'enrichissement : FMP serait déclarée en panne alors qu'elle a répondu.
    Un `None` en entrée reste `None` — c'est déjà un échec en amont.
    """
    result = normalize.fmp_quote_enrich(payload)

    if payload is None:
        assert result is None
    else:
        assert result is not None


@pytest.mark.parametrize(
    "payload", ["", 0, "AAPL", 3.14], ids=lambda p: repr(p)
)
def test_a_shape_that_is_neither_list_nor_dict_passes_through_untouched(payload):
    """On n'enrichit que ce qu'on reconnaît. Le reste ressort tel quel."""
    assert normalize.fmp_quote_enrich(payload) == payload


def test_a_non_dict_row_inside_the_list_is_left_alone():
    """Une ligne inattendue ne fait pas tomber les lignes voisines."""
    result = normalize.fmp_quote_enrich(
        [{"symbol": "X", "price": 1.0, "timestamp": 1787169601}, None, "bruit"]
    )

    assert result[0]["priced_at"] == "2026-08-19T20:00:01+00:00"
    assert result[1] is None
    assert result[2] == "bruit"


def test_the_two_dating_paths_agree_on_the_same_market_close():
    """FMP et yfinance datent la clôture du 19/08 à 2 s l'un de l'autre.

    Le couple est CROISÉ (AAPL/FMP contre EOG/yfinance) et pas sur un même
    ticker, parce qu'un tel couple n'existe pas dans nos données : FMP échoue
    sur EOG en étant saine — c'est la découverte de la PR #33, et la raison
    d'être du fallback. Ce qui est vérifié est ce qui compte : les deux
    chemins de datation tombent sur le même instant de clôture.
    """
    fmp_row = normalize.fmp_quote_enrich(_fixture("quote_fmp_AAPL"))[0]
    yf_row = normalize.yfinance_quote_to_fmp(_info("EOG"), "EOG")[0]

    fmp_at = datetime.fromisoformat(fmp_row["priced_at"])
    yf_at = datetime.fromisoformat(yf_row["priced_at"])

    assert abs((fmp_at - yf_at).total_seconds()) < 5
    assert fmp_at.tzinfo is not None and yf_at.tzinfo is not None


def test_the_twelvedata_quote_is_dated_from_last_quote_at_not_timestamp():
    """Payload TwelveData réel : `timestamp` date l'OUVERTURE, pas le prix.

    La preuve est interne au payload — `open` (317.455) et `close` (316.63)
    sont deux prix différents, et `timestamp` est l'instant du premier.
    Mapper `timestamp` figerait l'horodatage à 09:30 toute la séance.
    """
    raw = _fixture("quote_twelvedata_AAPL")
    assert raw["timestamp"] == 1787232600           # 09:30:00 ET, ouverture
    assert raw["last_quote_at"] == 1787235900       # 10:25:00 ET, le prix
    assert float(raw["open"]) != float(raw["close"])

    row = normalize.twelvedata_quote_to_fmp(raw, "AAPL")[0]

    assert row["price"] == 316.63
    assert row["priced_at"] == "2026-08-20T14:25:00+00:00"
    assert row["priced_at"] != normalize._epoch_to_iso(raw["timestamp"])
    assert row["price_source"] == "twelvedata"


def test_twelvedata_market_open_maps_to_regular_and_closed_maps_to_null():
    """Un booléen ne porte pas quatre états.

    `true` -> `REGULAR`, sans perte. `false` recouvre PRE, POST et CLOSED :
    en choisir un fabriquerait une distinction que la source ne fait pas.
    """
    raw = dict(_fixture("quote_twelvedata_AAPL"))

    raw["is_market_open"] = True
    assert normalize.twelvedata_quote_to_fmp(raw, "AAPL")[0]["market_state"] == "REGULAR"

    raw["is_market_open"] = False
    assert normalize.twelvedata_quote_to_fmp(raw, "AAPL")[0]["market_state"] is None

    raw.pop("is_market_open")
    assert normalize.twelvedata_quote_to_fmp(raw, "AAPL")[0]["market_state"] is None


def test_the_twelvedata_fmp_contract_still_holds_alongside_the_dating_keys():
    """Les clés du contrat FMP restent toutes présentes après enrichissement."""
    row = normalize.twelvedata_quote_to_fmp(_fixture("quote_twelvedata_AAPL"), "AAPL")[0]

    for key in (
        "symbol", "name", "price", "changePercentage", "change", "dayLow",
        "dayHigh", "yearHigh", "yearLow", "marketCap", "volume", "avgVolume",
        "open", "previousClose",
    ):
        assert key in row, key
    for key in normalize._QUOTE_DATING_KEYS:
        assert key in row, key


def test_the_three_quote_sources_expose_the_same_dating_keys():
    """L'invariant d'enveloppe : trois sources, un seul contrat de datation."""
    rows = [
        normalize.fmp_quote_enrich(_fixture("quote_fmp_AAPL"))[0],
        normalize.yfinance_quote_to_fmp(_info("EOG"), "EOG")[0],
        normalize.twelvedata_quote_to_fmp(_fixture("quote_twelvedata_AAPL"), "AAPL")[0],
    ]

    for row in rows:
        for key in normalize._QUOTE_DATING_KEYS:
            assert key in row, key
        assert row["priced_at"] is not None
        assert row["price_source"] is not None


class _LiveFMP:
    """FMP saine : sert le payload RÉEL capturé en prod, sans le dater.

    C'est l'état exact d'avant ce correctif — la route servait ce payload en
    passe-plat, et c'est ce que `/ticker/AAPL/quote` rendait encore en prod au
    moment d'ouvrir la PR.
    """

    def __init__(self, payload) -> None:
        self.payload = payload
        self.calls: list[str] = []

    async def get_quote(self, symbol: str):
        self.calls.append(symbol)
        return self.payload


def test_the_route_serves_a_dated_quote_when_fmp_answers():
    """Bout en bout : FMP répond, la réponse HTTP porte les trois clés.

    C'est le test du branchement (`app/routes/ticker.py`, branche `_fmp`).
    Les tests de `fmp_quote_enrich` ci-dessus vérifient la fonction ; celui-ci
    vérifie qu'elle est bien appelée sur le chemin réel.
    """
    fmp = _LiveFMP(_fixture("quote_fmp_AAPL"))
    response = _make_client(fmp, _StubYF({}))
    result = response.get("/api/v1/ticker/AAPL/quote")

    assert result.status_code == 200
    body = result.json()
    assert body["source"] == "fmp"

    row = body["data"][0]
    assert row["price"] == 316.83
    assert row["priced_at"] == "2026-08-19T20:00:01+00:00"
    assert row["price_source"] == "fmp"
    assert row["market_state"] is None
    assert fmp.calls == ["AAPL"]


def test_the_yfinance_branch_is_untouched_by_this_change():
    """Non-régression : quand FMP tombe, le fallback date comme avant.

    Les valeurs sont celles de la fixture EOG réelle, inchangées par la PR.
    """
    response = _make_client(_DownFMP(), _StubYF(_info("EOG")))
    body = response.get("/api/v1/ticker/EOG/quote").json()

    assert body["source"] == "yfinance"
    row = body["data"][0]
    assert row["price"] == 149.48
    assert row["priced_at"] == "2026-08-19T20:00:03+00:00"
    assert row["price_source"] == "regularMarketPrice"
    assert row["market_state"] == "PRE"

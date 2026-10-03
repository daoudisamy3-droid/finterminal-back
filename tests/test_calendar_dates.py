"""`Ticker.calendar` : dates ex-dividende, de paiement, et le témoin qui n'en est pas un.

Décision : `docs/yahoo-calendar-dates.md`. Mesures :
`docs/phase0/yahoo-calendar-dates.md`.

Les payloads de ce fichier sont des **captures du 2026-10-04**, rejouées à cette
date-là (`AS_OF`). Les dates servies par la source changeront ; ce qui est
verrouillé ici, ce sont les cinq propriétés structurelles qui ont été mesurées,
pas les dates elles-mêmes.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest

from app.services import calendar_dates as C

AS_OF = date(2026, 10, 4)


def run(coro):
    return asyncio.run(coro)


# --- Captures réelles du 2026-10-04 ----------------------------------------
#
# Telles que `yf.Ticker(s).calendar` les a rendues, converties en ISO comme le
# fait `YFinanceService.get_calendar`.

EOG = {
    "Dividend Date": "2026-10-30",
    "Ex-Dividend Date": "2026-10-16",
    "Earnings Date": ["2026-11-05"],
    "Earnings High": 4.89,
    "Earnings Low": 3.0256,
    "Earnings Average": 4.23077,
    "Revenue High": 8441000000,
    "Revenue Low": 6287566520,
    "Revenue Average": 7472095060,
}

# Paiement ABSENT — le cas majoritaire (13 sur 21 mesurés).
RIO_L = {
    "Ex-Dividend Date": "2026-08-13",
    "Earnings Date": ["2026-07-28"],
    "Earnings High": None,
    "Earnings Low": None,
    "Earnings Average": None,
    "Revenue High": None,
    "Revenue Low": None,
    "Revenue Average": None,
}

# `Earnings Date` VIDE, et les deux blocs d'estimation dissociés.
PETR4 = {
    "Ex-Dividend Date": "2026-08-24",
    "Earnings Date": [],
    "Earnings High": None,
    "Earnings Low": None,
    "Earnings Average": None,
    "Revenue High": 185269428730,
    "Revenue Low": 151228983500,
    "Revenue Average": 162166386450,
}

# Le pire cas mesuré : une date ex-dividende de 1989.
KEX = {"Ex-Dividend Date": "1989-08-08", "Earnings Date": ["2026-10-28"]}

# Le couple INCOHÉRENT : paiement 361 jours AVANT le détachement.
NESN = {
    "Ex-Dividend Date": "2026-04-20",
    "Dividend Date": "2025-04-24",
    "Earnings Date": [],
}

# Aucun dividende (CRWD n'en verse pas).
CRWD = {"Earnings Date": ["2026-12-01"]}


# --- Lecture d'une date ------------------------------------------------------


def test_a_date_is_read_without_guessing() -> None:
    assert C.parse_calendar_date("2026-10-16") == date(2026, 10, 16)
    assert C.parse_calendar_date(date(2026, 10, 16)) == date(2026, 10, 16)
    assert C.parse_calendar_date("2026-10-16T00:00:00-04:00") == date(2026, 10, 16)


@pytest.mark.parametrize("value", [None, "", "pas une date", "2026-13-99", 42, [], {}])
def test_an_unreadable_value_is_null_and_never_a_default(value) -> None:
    """Jamais de `date.today()` de repli : une date illisible n'est pas une date."""
    assert C.parse_calendar_date(value) is None


def test_a_date_carries_whether_it_is_upcoming_and_by_how_many_days() -> None:
    d = C.describe_date("2026-10-16", today=AS_OF)
    assert d == {"date": "2026-10-16", "is_upcoming": True, "days_until": 12}


def test_today_counts_as_upcoming() -> None:
    """Un détachement du jour est encore à venir pour qui ouvre l'écran le matin.

    Même règle que `watchlist_calendar.next_publication`, et volontairement la
    même : deux seuils différents sur deux écrans qui parlent de dates feraient
    diverger ce que le terminal appelle « à venir ».
    """
    d = C.describe_date(AS_OF.isoformat(), today=AS_OF)
    assert d["is_upcoming"] is True
    assert d["days_until"] == 0


def test_a_past_date_says_so_and_its_distance_is_negative() -> None:
    d = C.describe_date("1989-08-08", today=AS_OF)
    assert d["is_upcoming"] is False
    assert d["days_until"] < 0


def test_an_absent_date_keeps_the_same_three_keys_all_null() -> None:
    """La forme ne dépend pas du contenu : un consommateur lit toujours 3 clés."""
    assert C.describe_date(None, today=AS_OF) == {
        "date": None,
        "is_upcoming": None,
        "days_until": None,
    }


# --- Le payload de la fiche --------------------------------------------------


def test_the_full_case_serves_both_dates_and_both_estimate_blocks() -> None:
    out = C.build_dates(EOG, today=AS_OF)
    assert out["ex_dividend"]["date"] == "2026-10-16"
    assert out["ex_dividend"]["is_upcoming"] is True
    assert out["dividend_payment"]["date"] == "2026-10-30"
    assert out["dividend_payment"]["unavailable_reason"] is None
    assert out["earnings_estimates"] == {"high": 4.89, "low": 3.0256, "average": 4.23077}
    assert out["revenue_estimates"]["average"] == 7472095060


def test_an_absent_payment_date_stays_null_WITH_a_reason_and_is_never_derived() -> None:
    """Mesuré absente sur 13 titres de 21. Interdiction de dériver : les
    décalages réels mesurés vont de +5 j (AIXA) à +41 j (RIO), facteur 8."""
    out = C.build_dates(RIO_L, today=AS_OF)
    assert out["ex_dividend"]["date"] == "2026-08-13"
    assert out["dividend_payment"]["date"] is None
    assert out["dividend_payment"]["unavailable_reason"] == C.REASON_NOT_SERVED
    assert out["dividend_payment"]["days_until"] is None


def test_no_payment_date_is_within_sixty_days_of_the_ex_date_by_construction() -> None:
    """Le test qui interdirait une dérivation accidentelle : sans date servie,
    aucune valeur ne doit apparaître, quelle que soit la date de détachement."""
    for raw in (RIO_L, PETR4, KEX):
        assert C.build_dates(raw, today=AS_OF)["dividend_payment"]["date"] is None


def test_an_incoherent_pair_is_flagged_and_not_presented_as_a_couple() -> None:
    """NESN.SW mesuré : paiement 2025-04-24, détachement 2026-04-20.

    Un consommateur qui ferait `paiement - détachement` lirait -361 jours. Le
    booléen existe pour qu'il puisse le voir au lieu de le subir.
    """
    out = C.build_dates(NESN, today=AS_OF)
    assert out["pair_consistent"] is False
    assert out["dividend_payment"]["date"] == "2025-04-24"
    assert out["ex_dividend"]["date"] == "2026-04-20"


def test_a_coherent_pair_says_so() -> None:
    assert C.build_dates(EOG, today=AS_OF)["pair_consistent"] is True


def test_pair_consistency_is_null_when_one_of_the_two_is_missing() -> None:
    """`null` et pas `True` : on n'affirme rien sur un couple qu'on n'a pas."""
    assert C.build_dates(RIO_L, today=AS_OF)["pair_consistent"] is None
    assert C.build_dates(CRWD, today=AS_OF)["pair_consistent"] is None


def test_a_thirty_seven_year_old_ex_date_is_served_as_past_not_hidden() -> None:
    """KEX mesuré à 1989-08-08. On sert la donnée telle qu'elle est, avec son
    caractère passé CALCULÉ — on ne la cache pas, et on ne la promet pas."""
    out = C.build_dates(KEX, today=AS_OF)
    assert out["ex_dividend"]["date"] == "1989-08-08"
    assert out["ex_dividend"]["is_upcoming"] is False


def test_the_earnings_date_list_is_served_as_a_list() -> None:
    out = C.build_dates(EOG, today=AS_OF)
    assert out["earnings_dates"] == [
        {"date": "2026-11-05", "is_upcoming": True, "days_until": 32}
    ]


def test_an_empty_earnings_list_is_an_empty_list_not_a_null() -> None:
    """PETR4.SA et NESN.SW mesurés à `[]` : la source a répondu, sans date."""
    out = C.build_dates(PETR4, today=AS_OF)
    assert out["earnings_dates"] == []
    assert out["next_earnings_date"] is None


def test_the_next_earnings_date_ignores_past_ones() -> None:
    """RIO.L mesuré : seule date 2026-07-28, passée. `next` doit être null."""
    out = C.build_dates(RIO_L, today=AS_OF)
    assert out["earnings_dates"][0]["is_upcoming"] is False
    assert out["next_earnings_date"] is None


def test_the_two_estimate_blocks_are_independent() -> None:
    """PETR4.SA mesuré : `Earnings *` à None, `Revenue *` renseignés."""
    out = C.build_dates(PETR4, today=AS_OF)
    assert out["earnings_estimates"] == {"high": None, "low": None, "average": None}
    assert out["revenue_estimates"]["high"] == 185269428730


def test_a_none_calendar_is_handled_as_an_empty_one() -> None:
    """Garde `(ticker.calendar or {})`.

    NOTE : le `None` annoncé sur VOXR.DE ne s'est PAS reproduit le 2026-10-04 —
    ce titre LÈVE. Ce test verrouille la garde, il ne prétend pas mesurer un
    `None` de terrain.
    """
    for raw in (None, {}):
        out = C.build_dates(raw, today=AS_OF)
        assert out["ex_dividend"]["date"] is None
        assert out["earnings_dates"] == []
        assert out["unavailable_reason"] == C.REASON_NOT_SERVED


def test_a_served_calendar_has_no_unavailable_reason() -> None:
    assert C.build_dates(EOG, today=AS_OF)["unavailable_reason"] is None


def test_the_shape_is_identical_whatever_the_content() -> None:
    """Un consommateur lit les mêmes clés sur les six captures."""
    keys = {frozenset(C.build_dates(r, today=AS_OF)) for r in (EOG, RIO_L, PETR4, KEX, NESN, CRWD, {})}
    assert len(keys) == 1


# --- Le cœur de l'arbitrage : l'indépendance, servie dans le payload ---------


def test_the_earnings_date_declares_that_it_is_NOT_a_third_source() -> None:
    """La mesure qui renverse le chantier : 26 identiques sur 26, 0 différente.

    `calendar["Earnings Date"]` et `earnings_dates` sont deux lectures du MÊME
    fournisseur. Un 3e témoin qui ne contredit jamais le 2e EST le 2e, et le
    servir comme un vote fabriquerait un `confirmed` — le faux vert que
    `watchlist_calendar` interdit déjà sous `same_underlying_source`.
    """
    block = C.build_dates(EOG, today=AS_OF)["earnings_date_independence"]
    assert block["counts_as_third_source"] is False
    assert block["provider"] == "yahoo"
    assert block["shares_provider_with"] == "earnings_surprises:yfinance"
    assert block["measured_identical"] == 26
    assert block["measured_different"] == 0


def test_the_independence_block_is_served_even_when_there_is_no_earnings_date() -> None:
    """L'avertissement ne dépend pas du contenu : il décrit la SOURCE."""
    for raw in (PETR4, {}, None):
        block = C.build_dates(raw, today=AS_OF)["earnings_date_independence"]
        assert block["counts_as_third_source"] is False


# --- Le service : sérialisation, cache, et ce qu'il ne rattrape pas ----------


class _Cache:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value
        self.ttls[key] = ttl


def _service(monkeypatch, calendar):
    from app.services import yfinance_service as Y

    cache = _Cache()
    svc = Y.YFinanceService.__new__(Y.YFinanceService)
    svc.cache = cache
    svc.session = None

    class _T:
        def __init__(self, *a, **k) -> None:
            pass

        @property
        def calendar(self):
            if isinstance(calendar, BaseException):
                raise calendar
            return calendar

    monkeypatch.setattr(Y.yf, "Ticker", _T)
    return svc, cache


def test_the_service_serialises_dates_to_iso_so_the_payload_can_be_cached(monkeypatch) -> None:
    """`Ticker.calendar` rend des `datetime.date` NUS, que `json` refuse."""
    raw = {
        "Ex-Dividend Date": date(2026, 10, 16),
        "Dividend Date": date(2026, 10, 30),
        "Earnings Date": [date(2026, 11, 5)],
        "Earnings High": 4.89,
    }
    svc, _ = _service(monkeypatch, raw)
    out = run(svc.get_calendar("EOG"))
    assert out["Ex-Dividend Date"] == "2026-10-16"
    assert out["Earnings Date"] == ["2026-11-05"]
    import json

    json.dumps(out)  # ne doit pas lever


def test_the_empty_earnings_list_survives_serialisation(monkeypatch) -> None:
    """`[]` est une réponse. L'aplatir en `None` en ferait une absence."""
    svc, _ = _service(monkeypatch, {"Earnings Date": []})
    assert run(svc.get_calendar("PETR4.SA"))["Earnings Date"] == []


def test_a_none_calendar_becomes_an_empty_dict_at_the_service_boundary(monkeypatch) -> None:
    svc, _ = _service(monkeypatch, None)
    assert run(svc.get_calendar("X")) == {}


def test_the_cache_key_carries_a_shape_version_and_the_right_ttl(monkeypatch) -> None:
    """Invariant du dépôt : une famille cachée expose sa version dès l'écriture."""
    from app.config import CACHE_TTL
    from app.services.yfinance_service import YFinanceService

    svc, cache = _service(monkeypatch, {"Ex-Dividend Date": date(2026, 10, 16)})
    run(svc.get_calendar("eog"))
    key = next(iter(cache.store))
    assert YFinanceService._CALENDAR_CACHE_VERSION.upper() in key
    assert "EOG" in key
    assert cache.ttls[key] == CACHE_TTL["calendar_dates"]


def test_the_ttl_is_NOT_the_seven_days_of_fundamentals() -> None:
    """Un dividende déclaré lundi serait invisible jusqu'au lundi suivant."""
    from app.config import CACHE_TTL

    assert CACHE_TTL["calendar_dates"] == 86400
    assert CACHE_TTL["calendar_dates"] < CACHE_TTL["fundamentals"]


def test_a_raising_calendar_is_classified_not_swallowed(monkeypatch) -> None:
    """Les 4 titres mesurés qui LÈVENT doivent sortir en exception classée, pas
    en `{}` — sinon une panne Yahoo se lirait « ce titre n'a pas de calendrier ».
    """
    from curl_cffi import requests as curl_requests

    from app.exceptions import TickerNotFoundError

    boom = AttributeError("'NoneType' object has no attribute 'text'")
    boom.__context__ = curl_requests.exceptions.HTTPError("HTTP Error 404: ")
    svc, _ = _service(monkeypatch, boom)
    with pytest.raises(TickerNotFoundError):
        run(svc.get_calendar("ISDW.L"))


def test_a_server_error_is_NOT_turned_into_a_missing_ticker(monkeypatch) -> None:
    from curl_cffi import requests as curl_requests

    from app.exceptions import SourceUnavailableError

    boom = AttributeError("'NoneType' object has no attribute 'text'")
    boom.__context__ = curl_requests.exceptions.HTTPError("HTTP Error 503: ")
    svc, _ = _service(monkeypatch, boom)
    with pytest.raises(SourceUnavailableError):
        run(svc.get_calendar("X"))


# --- La route de la fiche ----------------------------------------------------


@pytest.fixture
def ticker_client(monkeypatch):
    """Une `FastAPI()` nue : la route ne lit aucune base."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes import ticker as routes

    state: dict[str, Any] = {}

    class _YF:
        async def get_calendar(self, symbol: str):
            if isinstance(state["calendar"], BaseException):
                raise state["calendar"]
            state["asked"] = symbol
            return state["calendar"]

    app = FastAPI()
    app.include_router(routes.router)
    # `get_services` lit `app.state` : on le peuple plutôt que de le remplacer,
    # pour que la vraie dépendance soit exercée.
    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = _YF()
    client = TestClient(app)
    client.state = state  # type: ignore[attr-defined]
    return client


def test_the_route_serves_the_standard_envelope(ticker_client) -> None:
    ticker_client.state["calendar"] = EOG
    body = ticker_client.get("/api/v1/ticker/eog/calendar-dates").json()
    assert body["source"] == "yfinance"
    assert body["symbol"] == "EOG"
    assert body["family"] == C.FAMILY
    assert body["data"]["ex_dividend"]["date"] == "2026-10-16"


def test_the_route_upcases_the_symbol_before_asking_the_source(ticker_client) -> None:
    ticker_client.state["calendar"] = EOG
    ticker_client.get("/api/v1/ticker/eog/calendar-dates")
    assert ticker_client.state["asked"] == "EOG"


def test_an_empty_calendar_answers_200_not_a_failure(ticker_client) -> None:
    """La source a répondu sans rien porter : c'est une réponse."""
    ticker_client.state["calendar"] = {}
    r = ticker_client.get("/api/v1/ticker/x/calendar-dates")
    assert r.status_code == 200
    assert r.json()["data"]["unavailable_reason"] == C.REASON_NOT_SERVED


def test_an_unknown_ticker_answers_404(ticker_client) -> None:
    from app.exceptions import TickerNotFoundError

    ticker_client.state["calendar"] = TickerNotFoundError()
    assert ticker_client.get("/api/v1/ticker/zzzz/calendar-dates").status_code == 404


def test_a_broken_source_answers_503_and_NOT_404(ticker_client) -> None:
    """Un 503 dit « reviens » ; un 404 dirait « ce titre n'existe pas »."""
    from app.exceptions import SourceUnavailableError

    ticker_client.state["calendar"] = SourceUnavailableError("yfinance", "boom")
    assert ticker_client.get("/api/v1/ticker/eog/calendar-dates").status_code == 503


def test_a_rate_limit_answers_503(ticker_client) -> None:
    from app.exceptions import RateLimitError

    ticker_client.state["calendar"] = RateLimitError("yfinance")
    assert ticker_client.get("/api/v1/ticker/eog/calendar-dates").status_code == 503


def test_the_route_serves_the_independence_warning(ticker_client) -> None:
    """L'avertissement voyage avec la donnée : un consommateur de l'API le voit
    sans avoir lu la doc."""
    ticker_client.state["calendar"] = EOG
    body = ticker_client.get("/api/v1/ticker/eog/calendar-dates").json()
    assert body["data"]["earnings_date_independence"]["counts_as_third_source"] is False

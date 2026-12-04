"""Le panneau calendrier de la watchlist — la règle d'accord, sur fixtures RÉELLES.

Décisions : `docs/watchlist-calendar.md`. Les dix fixtures de
`tests/fixtures/watchlist_calendar/` sont les réponses des deux routes servies,
figées par `GET` le 2026-09-14 (`scripts/extract_watchlist_calendar_fixtures.py`).
Rien n'a été écrit dans la base de production pour les obtenir.

Chaque fixture se rejoue à SA date d'extraction (`as_of`) : sans ça, `MU` perdrait
sa date le 1er octobre et le test d'accord deviendrait un test de calendrier.

Les tests de route tournent SANS base : les deux lectures SQL de la route sont
remplacées, et la propriété vérifiée — le panneau ne ralentit ni le tableau ni
ses colonnes payantes — se prouve en COMPTANT les appels, jamais au chronomètre.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.db.database import get_db
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.routes import ticker
from app.services import earnings_routes as E
from app.services import normalize
from app.services import watchlist_calendar as C
from app.services import watchlist_metrics as M

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "watchlist_calendar"

SYMBOLS = ["RS", "MU", "KEX", "NKE", "AIXA.DE", "6525.T", "TTAN", "CSWI", "SBBP", "EUNL.DE"]

PATH = "/api/v1/portfolio/watchlist"


def run(coro):
    return asyncio.run(coro)


def fixture(symbol: str) -> dict[str, Any]:
    name = f"calendar_{symbol.replace('.', '_')}.json"
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def as_of(symbol: str) -> date:
    return date.fromisoformat(fixture(symbol)["as_of"])


AS_OF = as_of("RS")


def outcomes(symbol: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Les deux `route_outcome` d'un titre, depuis ce que les routes ont servi.

    Les sources sautées viennent de `calendar_route_sources` lui-même, pas
    d'une heuristique du test : c'est la même décision que la production.
    """
    today = as_of(symbol)
    routes = fixture(symbol)["routes"]
    _, skipped = E.calendar_route_sources(symbol, None, None, today)

    def one(name: str, skip: dict[str, str]) -> dict[str, Any]:
        source = routes[name]["source"]
        data = routes[name]["data"] if source != "none" else None
        return C.route_outcome(source, data, today, skip)

    return one("earnings_calendar", skipped), one("earnings_surprises", {})


def item(symbol: str) -> dict[str, Any]:
    return C.build_item(symbol, *outcomes(symbol))


# ---------------------------------------------------------------------------
# Doublures qui REJOUENT les fixtures et comptent ce qu'on leur demande
# ---------------------------------------------------------------------------

# Inverse de `normalize.finnhub_earnings_to_fmp`, qui n'est qu'un renommage de
# clés. La route servie rend la forme normalisée ; la doublure Finnhub doit
# rendre l'enveloppe brute, pour que le panneau traverse le VRAI normalizer.
# Aucune valeur n'est inventée, et `test_the_finnhub_envelope_is_the_exact_inverse`
# vérifie l'aller-retour sur chaque fixture.
_FINNHUB_KEYS = {
    "date": "date",
    "symbol": "symbol",
    "actualEarningResult": "epsActual",
    "estimatedEarning": "epsEstimate",
    "revenueActual": "revenueActual",
    "revenueEstimate": "revenueEstimate",
    "quarter": "quarter",
    "year": "year",
}


def finnhub_envelope(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"earningsCalendar": [{_FINNHUB_KEYS[k]: v for k, v in row.items()} for row in rows]}


class ReplayFinnhub:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get_earnings_calendar(self, from_date: str, to_date: str, symbol: str | None = None):
        self.calls.append(symbol)
        route = fixture(symbol)["routes"]["earnings_calendar"]
        return finnhub_envelope(route["data"]) if route["source"] == "finnhub" else None


class ReplayFMP:
    """FMP répond là où la production a répondu par FMP, et refuse ailleurs.

    Refuser, et non rendre `None` : c'est ce qui fait tomber la chaîne sur la
    source suivante, exactement comme la production l'a fait pour ces titres.
    """

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get_earnings_surprises(self, symbol: str):
        self.calls.append(symbol)
        for route in fixture(symbol)["routes"].values():
            if route["source"] == "fmp":
                return route["data"]
        raise SourceUnavailableError("fmp", "absent de la fixture")


class ReplayYFinance:
    def __init__(self) -> None:
        self.earnings_calls: list[str] = []
        self.history_calls: list[str] = []
        self.quote_calls: list[str] = []

    async def get_earnings_dates(self, symbol: str):
        self.earnings_calls.append(symbol)
        route = fixture(symbol)["routes"]["earnings_surprises"]
        if route["source"] == "yfinance":
            return route["data"]
        raise SourceUnavailableError("yfinance", "absent de la fixture")

    async def get_history(self, symbol: str, **kwargs: Any):
        self.history_calls.append(symbol)
        raise TickerNotFoundError()

    async def get_quote_snapshot(self, symbol: str):
        self.quote_calls.append(symbol)
        return None


class CountingRisk:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def compute_ticker_volatility(self, symbol: str):
        self.calls.append(symbol)
        raise TickerNotFoundError()


def test_the_finnhub_envelope_is_the_exact_inverse():
    for symbol in SYMBOLS:
        route = fixture(symbol)["routes"]["earnings_calendar"]
        if route["source"] == "finnhub":
            assert normalize.finnhub_earnings_to_fmp(finnhub_envelope(route["data"])) == route["data"]


# ---------------------------------------------------------------------------
# LA RÈGLE : accord -> confirmed, désaccord -> estimated avec les deux dates
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("symbol, expected", [("RS", "2026-10-21"), ("MU", "2026-09-30")])
def test_agreement_is_confirmed(symbol, expected):
    row = item(symbol)

    assert row["status"] == "confirmed"
    assert row["dates"] == [
        {"date": expected, "routes": ["earnings_calendar", "earnings_surprises"]}
    ]
    assert row["spread_days"] is None
    assert row["single_source_cause"] is None
    assert row["unavailable_reason"] is None
    # Deux fournisseurs DISTINCTS, sinon l'accord serait une tautologie.
    assert row["routes"]["earnings_calendar"]["source"] == "finnhub"
    assert row["routes"]["earnings_surprises"]["source"] == "yfinance"


@pytest.mark.parametrize(
    "symbol, calendar_date, surprises_date, spread, surprises_source",
    [
        # forme yfinance, `Earnings Date`
        ("KEX", "2026-10-27", "2026-10-29", 2, "yfinance"),
        # forme FMP, `date` — les deux vocabulaires sont à parité d'usage
        ("NKE", "2026-09-28", "2026-10-01", 3, "fmp"),
    ],
)
def test_disagreement_is_estimated_and_serves_both_dates(
    symbol, calendar_date, surprises_date, spread, surprises_source
):
    row = item(symbol)

    assert row["status"] == "estimated"
    assert row["dates"] == [
        {"date": calendar_date, "routes": ["earnings_calendar"]},
        {"date": surprises_date, "routes": ["earnings_surprises"]},
    ]
    assert row["spread_days"] == spread
    assert row["routes"]["earnings_surprises"]["source"] == surprises_source
    assert row["unavailable_reason"] is None


def test_no_date_is_ever_elected():
    """Aucun champ de premier niveau ne peut porter une date choisie.

    La forme de la ligne est FERMÉE : ajouter un `next_date` ou un `best_date`
    ferait casser ce test, et c'est voulu — ce serait l'arbitrage muet que la
    règle interdit.
    """
    for symbol in SYMBOLS:
        row = item(symbol)
        assert set(row) == {
            "symbol", "status", "dates", "spread_days",
            "single_source_cause", "unavailable_reason", "routes",
        }
        assert set(row["routes"]) == {"earnings_calendar", "earnings_surprises"}


def test_no_order_ranks_a_route():
    """Les dates par ordre chronologique, les routes par ordre alphabétique."""
    for symbol in SYMBOLS:
        row = item(symbol)
        values = [entry["date"] for entry in row["dates"]]
        assert values == sorted(values)
        for entry in row["dates"]:
            assert entry["routes"] == sorted(entry["routes"])
    assert list(C.ROUTES) == sorted(C.ROUTES)


def test_the_payload_never_calls_a_route_more_reliable():
    note = C.build_payload([], as_of=AS_OF)["note"]

    assert "Aucune route n'est présentée comme plus fiable que l'autre" in note
    assert "pas une confirmation de l'émetteur" in note
    for word in ("primaire", "préférée", "recommandée", "la plus fiable"):
        assert word not in note


def test_the_same_underlying_source_is_never_confirmed():
    """Deux routes qui lisent le MÊME fournisseur ne recoupent rien.

    Aucune fixture réelle ne porte ce cas aujourd'hui : il se produit quand
    `/earnings-calendar` se replie sur FMP et que `/earnings-surprises` répond
    par FMP. Le payload FMP de `NKE` est RÉEL ; seule la combinaison des deux
    routes est posée par le test.
    """
    today = as_of("NKE")
    data = fixture("NKE")["routes"]["earnings_surprises"]["data"]
    same = C.route_outcome("fmp", data, today)

    row = C.build_item("NKE", same, dict(same))

    assert row["status"] == "single_source"
    assert row["single_source_cause"] == "same_underlying_source"
    assert row["dates"] == [
        {"date": "2026-10-01", "routes": ["earnings_calendar", "earnings_surprises"]}
    ]


# ---------------------------------------------------------------------------
# Une seule route : ce n'est pas un échec, et la cause le dit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("symbol, expected", [("AIXA.DE", "2026-10-29"), ("6525.T", "2026-11-09")])
def test_a_non_us_listing_is_single_route_and_not_a_failure(symbol, expected):
    row = item(symbol)

    assert row["status"] == "single_source"
    assert row["single_source_cause"] == "other_route_does_not_cover_listing"
    assert row["unavailable_reason"] is None
    assert row["dates"] == [{"date": expected, "routes": ["earnings_surprises"]}]
    assert row["routes"]["earnings_calendar"]["skipped_sources"] == {"finnhub": "non_us_listing"}


def test_us_single_source_names_what_the_other_route_did():
    ttan, cswi = item("TTAN"), item("CSWI")

    # `/earnings-surprises` a répondu pour TTAN, sans publication à venir.
    assert ttan["status"] == "single_source"
    assert ttan["single_source_cause"] == "other_route_not_published"
    assert ttan["dates"] == [{"date": "2026-12-02", "routes": ["earnings_calendar"]}]

    # `/earnings-calendar` est muette pour CSWI — la seule cause qui vaille une relance.
    assert cswi["status"] == "single_source"
    assert cswi["single_source_cause"] == "other_route_unavailable"
    assert cswi["routes"]["earnings_calendar"]["skipped_sources"] == {}


def test_a_yfinance_date_is_read_in_the_offset_the_source_wrote():
    route = item("6525.T")["routes"]["earnings_surprises"]

    assert route["source_value"] == "2026-11-09T01:00:00-05:00"
    assert route["next_date"] == "2026-11-09"


def test_a_publication_today_is_still_upcoming():
    today = date(2026, 10, 21)
    routes = fixture("RS")["routes"]
    calendar = C.route_outcome("finnhub", routes["earnings_calendar"]["data"], today)
    surprises = C.route_outcome("yfinance", routes["earnings_surprises"]["data"], today)

    assert C.build_item("RS", calendar, surprises)["dates"][0]["date"] == "2026-10-21"


def test_past_publications_are_not_the_next_one():
    """Les lignes passées répondent à une autre question et ne comptent pas."""
    route = fixture("TTAN")["routes"]["earnings_surprises"]
    past = [row["Earnings Date"][:10] for row in route["data"]]

    assert past and max(past) < AS_OF.isoformat()
    assert C.next_publication(route["data"], AS_OF) == (None, None)


# ---------------------------------------------------------------------------
# Sans date : deux raisons d'ABSENCE, jamais mêlées au statut
# ---------------------------------------------------------------------------


def test_no_date_not_published():
    """`EUNL.DE` — un ETF, qui ne publie pas de résultats.

    La route hors couverture ne vote pas : sans cette règle, il sortirait
    `source_unavailable` et appellerait une relance qui ne rendra jamais rien.
    """
    row = item("EUNL.DE")

    assert row["status"] is None
    assert row["dates"] == []
    assert row["unavailable_reason"] == "not_published"


def test_no_date_source_unavailable():
    """`SBBP` — une route US muette : on ne peut pas affirmer qu'il n'y a rien."""
    row = item("SBBP")

    assert row["status"] is None
    assert row["dates"] == []
    assert row["unavailable_reason"] == "source_unavailable"
    assert row["routes"]["earnings_surprises"]["unavailable_reason"] == "not_published"


def test_status_and_absence_never_mix():
    """`status is None` ⟺ `dates == []` ⟺ `unavailable_reason is not None`."""
    for symbol in SYMBOLS:
        row = item(symbol)
        assert (row["status"] is None) == (row["dates"] == []) == (row["unavailable_reason"] is not None)
        assert row["status"] in (*C.STATUSES, None)
        assert row["unavailable_reason"] in (None, M.REASON_NOT_PUBLISHED, M.REASON_SOURCE_SILENT)
        assert (row["single_source_cause"] is not None) == (row["status"] == "single_source")
        assert row["single_source_cause"] in (*C.SINGLE_SOURCE_CAUSES, None)
        assert (row["spread_days"] is not None) == (row["status"] == "estimated")


def test_the_absence_vocabulary_is_the_paid_columns_one():
    assert C.REASON_NOT_PUBLISHED == M.REASON_NOT_PUBLISHED == "not_published"
    assert C.REASON_SOURCE_SILENT == M.REASON_SOURCE_SILENT == "source_unavailable"
    assert not set(C.STATUSES) & {M.REASON_NOT_PUBLISHED, M.REASON_SOURCE_SILENT}


def test_every_status_is_exercised_by_a_real_fixture():
    seen = {item(symbol)["status"] for symbol in SYMBOLS}
    causes = {item(symbol)["single_source_cause"] for symbol in SYMBOLS}
    reasons = {item(symbol)["unavailable_reason"] for symbol in SYMBOLS}

    assert seen == {*C.STATUSES, None}
    assert causes >= {
        "other_route_does_not_cover_listing",
        "other_route_not_published",
        "other_route_unavailable",
    }
    assert reasons == {None, "not_published", "source_unavailable"}


# ---------------------------------------------------------------------------
# Le chargeur : les VRAIES chaînes, traversées par les doublures
# ---------------------------------------------------------------------------


def test_the_loader_reaches_the_same_items_through_the_real_chains():
    finnhub, fmp, yfinance = ReplayFinnhub(), ReplayFMP(), ReplayYFinance()

    loaded = run(C.load_calendar(finnhub, fmp, yfinance, SYMBOLS, AS_OF))

    assert list(loaded) == SYMBOLS
    for symbol in SYMBOLS:
        assert loaded[symbol] == item(symbol), symbol


def test_finnhub_is_never_called_for_a_non_us_listing():
    finnhub = ReplayFinnhub()

    run(C.load_calendar(finnhub, ReplayFMP(), ReplayYFinance(), SYMBOLS, AS_OF))

    assert "AIXA.DE" not in finnhub.calls
    assert "6525.T" not in finnhub.calls
    assert "EUNL.DE" not in finnhub.calls
    assert "RS" in finnhub.calls


def test_the_loader_survives_missing_services():
    loaded = run(C.load_calendar(None, None, None, ["RS", "AIXA.DE"], AS_OF))

    for row in loaded.values():
        assert row["status"] is None
        assert row["unavailable_reason"] == "source_unavailable"


# ---------------------------------------------------------------------------
# D87 — une réponse VIDE est une réponse, pas une panne
# ---------------------------------------------------------------------------


class AnsweringFinnhub:
    """Rend l'enveloppe donnée ; `None` est ce que `_safe` rend sur une erreur."""

    def __init__(self, payload: Any) -> None:
        self.payload = payload

    async def get_earnings_calendar(self, from_date: str, to_date: str, symbol: str | None = None):
        return self.payload


class FixedFMP:
    def __init__(self, rows: list | None = None) -> None:
        self.rows = rows

    async def get_earnings_surprises(self, symbol: str):
        if self.rows is None:
            raise SourceUnavailableError("fmp", "refus")
        return self.rows


class DatedYFinance:
    async def get_earnings_dates(self, symbol: str):
        return [{"Earnings Date": "2027-02-18T16:00:00-05:00"}]


EMPTY_ENVELOPE = {"earningsCalendar": []}


@pytest.mark.parametrize("fmp", [FixedFMP(), None])
def test_an_empty_finnhub_answer_is_not_published(fmp):
    row = run(C.load_calendar(AnsweringFinnhub(EMPTY_ENVELOPE), fmp, DatedYFinance(), ["ARDX"], AS_OF))["ARDX"]

    calendar = row["routes"]["earnings_calendar"]
    assert calendar["source"] == "finnhub"
    assert calendar["unavailable_reason"] == "not_published"
    assert row["single_source_cause"] == "other_route_not_published"


@pytest.mark.parametrize("payload", [None, {}])
def test_a_finnhub_failure_stays_source_unavailable(payload):
    row = run(C.load_calendar(AnsweringFinnhub(payload), FixedFMP(), DatedYFinance(), ["ARDX"], AS_OF))["ARDX"]

    assert row["routes"]["earnings_calendar"]["source"] == "none"
    assert row["single_source_cause"] == "other_route_unavailable"


def test_an_empty_finnhub_answer_still_falls_back_to_fmp():
    rows = [{"date": "2027-02-19"}]
    row = run(C.load_calendar(AnsweringFinnhub(EMPTY_ENVELOPE), FixedFMP(rows), DatedYFinance(), ["ARDX"], AS_OF))["ARDX"]

    assert row["routes"]["earnings_calendar"]["source"] == "fmp"
    assert row["routes"]["earnings_calendar"]["next_date"] == "2027-02-19"


def test_the_ticker_route_names_the_source_that_answered_empty():
    app = FastAPI()
    app.include_router(ticker.router)
    app.dependency_overrides[ticker.get_services] = lambda: (FixedFMP(), None, None)
    app.state.finnhub = AnsweringFinnhub(EMPTY_ENVELOPE)

    body = TestClient(app).get(f"{ticker.router.prefix}/ARDX/earnings-calendar").json()

    assert body == {"source": "finnhub", "data": [], "symbol": "ARDX", "family": "earnings_calendar"}


def test_the_two_ticker_routes_and_the_panel_share_one_chain():
    """Le panneau voit ce que la fiche titre voit, parce que c'est le même code."""
    source = Path("app/routes/ticker.py").read_text(encoding="utf-8")

    assert "calendar_route_sources(symbol, finnhub, fmp, date.today())" in source
    assert "surprises_route_fetchers(fmp, yfsvc)" in source
    # L'ancienne copie locale de la chaîne a disparu : plus aucun appel direct
    # au calendrier Finnhub dans les routes.
    assert "finnhub.get_earnings_calendar(" not in source

    us, us_skipped = E.calendar_route_sources("RS", object(), object(), AS_OF)
    intl, intl_skipped = E.calendar_route_sources("AIXA.DE", object(), object(), AS_OF)
    assert [name for name, _ in us] == ["finnhub", "fmp"] and us_skipped == {}
    assert [name for name, _ in intl] == ["fmp"]
    assert intl_skipped == {"finnhub": "non_us_listing"}

    assert [n for n, _ in E.surprises_route_sources("RS", object(), object())] == ["fmp", "yfinance"]
    assert [n for n, _ in E.surprises_route_sources("AIXA.DE", object(), object())] == ["yfinance"]


# ---------------------------------------------------------------------------
# TTL : une date se CONFIRME, et le passage doit se voir
# ---------------------------------------------------------------------------


def test_the_surprises_route_dates_live_24h_and_not_7_days():
    assert CACHE_TTL["earnings_dates"] == 86400
    assert CACHE_TTL["earnings_dates"] < CACHE_TTL["fundamentals"]


def test_the_ttl_change_comes_with_a_new_cache_key():
    """Sans clé neuve, les entrées de 7 jours survivraient au déploiement."""
    fmp = Path("app/services/fmp.py").read_text(encoding="utf-8")
    yfinance = Path("app/services/yfinance_service.py").read_text(encoding="utf-8")

    assert '"earnings_v2",\n            "earnings_dates",' in fmp
    assert 'symbol, "earnings_dates_v2", "earnings_dates", _fetch' in yfinance


def test_the_panel_sets_no_cache_key_of_its_own():
    source = Path("app/services/watchlist_calendar.py").read_text(encoding="utf-8")

    assert "Cache.build_key" not in source
    assert "CACHE_TTL" not in source


# ---------------------------------------------------------------------------
# Les routes : un PANNEAU, qui ne ralentit rien — compté, pas chronométré
# ---------------------------------------------------------------------------


class _FrozenDate(date):
    @classmethod
    def today(cls) -> date:
        return AS_OF


@pytest.fixture
def client(monkeypatch):
    """Une `FastAPI()` nue, sans lifespan ni base : les deux lectures SQL de la
    route sont remplacées, et la date du jour est celle des fixtures."""
    import app.routes.watchlist as routes

    async def _items(db):
        return [{"symbol": s, "notes": None, "added_at": None} for s in SYMBOLS]

    async def _universe(db, symbols):
        return {}

    monkeypatch.setattr(routes, "_read_items", _items)
    monkeypatch.setattr(routes, "_read_universe", _universe)
    monkeypatch.setattr(routes, "date", _FrozenDate)

    async def _no_db():
        yield None

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_db] = _no_db
    app.state.finnhub = ReplayFinnhub()
    app.state.fmp = ReplayFMP()
    app.state.yfinance = ReplayYFinance()
    app.state.risk = CountingRisk()
    return TestClient(app)


def _calendar_calls(client) -> int:
    state = client.app.state
    return len(state.finnhub.calls) + len(state.fmp.calls) + len(state.yfinance.earnings_calls)


def test_the_table_calls_no_calendar_source(client):
    response = client.get(PATH)

    assert response.status_code == 200
    assert sorted(client.app.state.yfinance.history_calls) == sorted(SYMBOLS)
    assert _calendar_calls(client) == 0


def test_the_paid_columns_call_no_calendar_source(client):
    response = client.get(f"{PATH}/metrics")

    assert response.status_code == 200
    assert sorted(client.app.state.yfinance.quote_calls) == sorted(SYMBOLS)
    assert _calendar_calls(client) == 0


def test_the_calendar_calls_nothing_of_the_table(client):
    response = client.get(f"{PATH}/calendar")

    assert response.status_code == 200
    state = client.app.state
    assert state.yfinance.history_calls == []
    assert state.yfinance.quote_calls == []
    assert state.risk.calls == []
    assert _calendar_calls(client) > 0


def test_the_calendar_route_serves_the_rule(client):
    body = client.get(f"{PATH}/calendar").json()
    rows = {row["symbol"]: row for row in body["items"]}

    assert body["shape_version"] == "v1"
    assert body["as_of"] == "2026-09-14"
    assert body["count"] == body["total"] == len(SYMBOLS)
    assert body["statuses"] == ["confirmed", "estimated", "single_source"]
    assert body["routes"] == {
        "earnings_calendar": "/api/v1/ticker/{symbol}/earnings-calendar",
        "earnings_surprises": "/api/v1/ticker/{symbol}/earnings-surprises",
    }
    assert [row["symbol"] for row in body["items"]] == SYMBOLS
    for symbol in SYMBOLS:
        assert rows[symbol] == item(symbol), symbol


def test_the_calendar_is_not_a_column_of_the_table(client):
    """La troisième condition de réouverture : aucun champ calendrier sur le tableau."""
    table_row = client.get(PATH).json()["items"][0]

    for field in ("status", "dates", "spread_days", "single_source_cause", "routes", "next_date"):
        assert field not in table_row, field


def test_an_empty_watchlist_answers_200_and_calls_nothing(client, monkeypatch):
    import app.routes.watchlist as routes

    async def _empty(db):
        return []

    monkeypatch.setattr(routes, "_read_items", _empty)

    response = client.get(f"{PATH}/calendar")

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0
    assert _calendar_calls(client) == 0

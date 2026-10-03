"""`GET /portfolio/dividends/calendar` — le calendrier des dividendes À VENIR.

Décision : `docs/yahoo-calendar-dates.md`. Mesures :
`docs/phase0/yahoo-calendar-dates.md`.

Le piège que ces tests verrouillent : « à venir » **exige** un filtre sur la
date du jour. Deux tiers des dates servies par la source sont dans le passé, et
le pire cas mesuré est un détachement de **1989**. Sans filtre explicite, l'écran
annonçait un dividende versé il y a 37 ans comme à venir.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest

from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.services import dividend_calendar as D

AS_OF = date(2026, 10, 4)


def run(coro):
    return asyncio.run(coro)


# Les 6 lignes OUVERTES du portefeuille au 2026-10-04, lues dans
# `/portfolio/summary`, avec leur symbole de cotation résolu. AIXA et AIXA.DE
# sont deux lignes du MÊME émetteur (ISIN DE000A0WMPJ6) et partagent donc une
# cotation : c'est le cas qui a dicté la déduplication des appels.
LINES = [
    ("RIO", "RIO"),
    ("AIXA", "AIXA.DE"),
    ("EOG", "EOG"),
    ("TMDX", "TMDX"),
    ("AIXA.DE", "AIXA.DE"),
    ("TTAN", "TTAN"),
]

# Captures réelles du 2026-10-04.
CALENDARS: dict[str, dict] = {
    "RIO": {"Ex-Dividend Date": "2026-08-14", "Dividend Date": "2026-09-24"},
    "AIXA.DE": {"Ex-Dividend Date": "2026-05-14"},  # paiement ABSENT
    "EOG": {"Ex-Dividend Date": "2026-10-16", "Dividend Date": "2026-10-30"},
    "TMDX": {},  # ne verse pas de dividende
    "TTAN": {},
}


class FakeYF:
    """Doublure qui compte ses appels. Les propriétés de coût se prouvent en
    comptant, jamais au chronomètre."""

    def __init__(self, calendars=None, raises=None):
        self.calendars = CALENDARS if calendars is None else calendars
        self.raises = raises or {}
        self.calls: list[str] = []

    async def get_calendar(self, symbol: str):
        self.calls.append(symbol)
        if symbol in self.raises:
            raise self.raises[symbol]
        return self.calendars.get(symbol)


# --- La règle « à venir » ----------------------------------------------------


def test_an_upcoming_ex_date_is_upcoming() -> None:
    item = D.build_item("EOG", "EOG", CALENDARS["EOG"], today=AS_OF)
    assert item["status"] == D.STATUS_UPCOMING
    assert item["ex_dividend"]["date"] == "2026-10-16"
    assert item["ex_dividend"]["is_upcoming"] is True


def test_a_past_ex_date_is_NOT_announced_as_upcoming() -> None:
    """RIO mesuré : détachement 2026-08-14, soit 51 jours AVANT la date du jour.

    C'EST LE DÉFAUT À NE PAS LIVRER. La donnée est servie — elle est vraie —
    mais son statut dit `past`, et elle ne compte pas dans `upcoming_count`.
    """
    item = D.build_item("RIO", "RIO", CALENDARS["RIO"], today=AS_OF)
    assert item["status"] == D.STATUS_PAST
    assert item["ex_dividend"]["is_upcoming"] is False
    assert item["ex_dividend"]["days_until"] == -51


def test_a_nineteen_eighty_nine_ex_date_is_past_and_never_promised() -> None:
    """Le pire cas mesuré, sur KEX. Le filtre doit tenir à n'importe quel âge."""
    item = D.build_item("KEX", "KEX", {"Ex-Dividend Date": "1989-08-08"}, today=AS_OF)
    assert item["status"] == D.STATUS_PAST
    assert item["ex_dividend"]["days_until"] == -13571


def test_todays_ex_date_counts_as_upcoming() -> None:
    raw = {"Ex-Dividend Date": AS_OF.isoformat()}
    assert D.build_item("X", "X", raw, today=AS_OF)["status"] == D.STATUS_UPCOMING


def test_upcoming_count_counts_ONLY_the_upcoming_lines() -> None:
    """Sur le portefeuille réel au 2026-10-04 : une seule ligne à venir, EOG."""
    items = [
        D.build_item(t, q, CALENDARS.get(q), today=AS_OF) for t, q in LINES
    ]
    payload = D.build_payload(items, as_of=AS_OF)
    assert payload["count"] == 6
    assert payload["upcoming_count"] == 1
    assert [i["ticker"] for i in payload["items"] if i["status"] == D.STATUS_UPCOMING] == ["EOG"]


def test_the_upcoming_lines_are_sorted_by_ex_date() -> None:
    raws = {"A": {"Ex-Dividend Date": "2026-12-01"}, "B": {"Ex-Dividend Date": "2026-10-20"}}
    items = [D.build_item(s, s, raws[s], today=AS_OF) for s in ("A", "B")]
    payload = D.build_payload(items, as_of=AS_OF)
    upcoming = [i["ticker"] for i in payload["items"] if i["status"] == D.STATUS_UPCOMING]
    assert upcoming == ["B", "A"]


# --- Une ligne sans dividende, et une source muette : jamais confondues ------


def test_a_line_that_pays_no_dividend_says_so_and_is_not_an_error() -> None:
    """TMDX et TTAN mesurés : `calendar` répond, sans date de dividende.

    `status: null` + `not_served_by_source`, et PAS `source_unavailable` : la
    source a été jointe. Même distinction que `none_detached` contre `unknown`
    dans `dividend_reconciliation`.
    """
    item = D.build_item("TMDX", "TMDX", {}, today=AS_OF)
    assert item["status"] is None
    assert item["unavailable_reason"] == D.REASON_NOT_SERVED
    assert item["ex_dividend"]["date"] is None


def test_a_silent_source_is_source_unavailable_not_an_absence_of_dividend() -> None:
    """Les quatre titres mesurés qui LÈVENT ne doivent pas se lire « ne verse rien »."""
    item = D.build_item("VOXR", "VOXR", None, today=AS_OF, silent=True)
    assert item["status"] is None
    assert item["unavailable_reason"] == D.REASON_SOURCE_SILENT


def test_a_line_never_disappears_from_the_calendar() -> None:
    """Une ligne qu'on ne voit plus est indiscernable d'une ligne perdue."""
    yf = FakeYF(raises={"EOG": SourceUnavailableError("yfinance", "boom")})
    out = run(D.load_calendar(yf, LINES, AS_OF))
    assert len(out) == len(LINES)
    assert out["EOG"]["unavailable_reason"] == D.REASON_SOURCE_SILENT


def test_a_ticker_not_found_is_also_a_silent_source_here() -> None:
    """Le 404 de Yahoo sur un symbole qu'il ne connaît pas n'est pas une
    affirmation sur les dividendes de l'émetteur."""
    yf = FakeYF(raises={"TTAN": TickerNotFoundError()})
    out = run(D.load_calendar(yf, LINES, AS_OF))
    assert out["TTAN"]["unavailable_reason"] == D.REASON_SOURCE_SILENT


# --- La date de paiement, absente la plupart du temps ------------------------


def test_the_payment_date_is_served_when_the_source_has_it() -> None:
    item = D.build_item("EOG", "EOG", CALENDARS["EOG"], today=AS_OF)
    assert item["dividend_payment"]["date"] == "2026-10-30"


def test_an_absent_payment_date_stays_null_and_is_never_derived() -> None:
    """AIXA.DE mesuré sans date de paiement. Aucune dérivation : les décalages
    réels mesurés sur ce portefeuille vont de +5 j (AIXA) à +41 j (RIO)."""
    item = D.build_item("AIXA", "AIXA.DE", CALENDARS["AIXA.DE"], today=AS_OF)
    assert item["ex_dividend"]["date"] == "2026-05-14"
    assert item["dividend_payment"]["date"] is None
    assert item["dividend_payment"]["unavailable_reason"] == D.REASON_NOT_SERVED


# --- Les deux lignes du même émetteur ---------------------------------------


def test_both_lines_of_the_same_issuer_are_served_each_under_its_own_ticker() -> None:
    """AIXA et AIXA.DE sont deux lignes ouvertes du portefeuille. Les fusionner
    masquerait une ligne ; ne pas dire qu'elles partagent une cotation
    laisserait croire à deux dividendes distincts."""
    out = run(D.load_calendar(FakeYF(), LINES, AS_OF))
    assert out["AIXA"]["quote_symbol"] == "AIXA.DE"
    assert out["AIXA.DE"]["quote_symbol"] == "AIXA.DE"
    assert out["AIXA"]["ex_dividend"] == out["AIXA.DE"]["ex_dividend"]


def test_a_shared_quotation_is_fetched_ONCE() -> None:
    """Deux lignes, un symbole de cotation, un seul appel sortant."""
    yf = FakeYF()
    run(D.load_calendar(yf, LINES, AS_OF))
    assert yf.calls.count("AIXA.DE") == 1
    assert sorted(yf.calls) == sorted({q for _, q in LINES})


# --- L'enveloppe -------------------------------------------------------------


def test_an_empty_portfolio_answers_an_empty_calendar_not_an_error() -> None:
    assert run(D.load_calendar(FakeYF(), [], AS_OF)) == {}
    payload = D.build_payload([], as_of=AS_OF)
    assert payload["items"] == []
    assert payload["count"] == 0
    assert payload["upcoming_count"] == 0


def test_the_payload_carries_its_as_of_and_shape_version() -> None:
    payload = D.build_payload([], as_of=AS_OF)
    assert payload["as_of"] == "2026-10-04"
    assert payload["shape_version"] == D.SHAPE_VERSION


def test_every_item_has_the_same_keys_whatever_its_state() -> None:
    out = run(D.load_calendar(FakeYF(raises={"RIO": TickerNotFoundError()}), LINES, AS_OF))
    assert len({frozenset(i) for i in out.values()}) == 1


def test_no_missing_source_ever_raises_out_of_the_loader() -> None:
    yf = FakeYF(raises={q: RuntimeError("inattendu") for _, q in LINES})
    out = run(D.load_calendar(yf, LINES, AS_OF))
    assert all(i["unavailable_reason"] == D.REASON_SOURCE_SILENT for i in out.values())


def test_the_statuses_are_a_closed_set() -> None:
    out = run(D.load_calendar(FakeYF(), LINES, AS_OF))
    assert {i["status"] for i in out.values()} <= set(D.STATUSES) | {None}


def test_no_item_carries_an_earnings_date() -> None:
    """Le calendrier de dividendes ne sert PAS de date de résultats : elle vit
    sur la fiche, avec son avertissement d'indépendance. La répéter ici sans
    l'avertissement la ferait passer pour une donnée recoupée."""
    item = D.build_item("EOG", "EOG", {**CALENDARS["EOG"], "Earnings Date": ["2026-11-05"]}, today=AS_OF)
    assert "earnings_dates" not in item
    assert "next_earnings_date" not in item


# --- La route ----------------------------------------------------------------


def _tx(ticker, kind, qty, price, day="2026-03-03"):
    return {
        "id": 1,
        "ticker": ticker,
        "transaction_type": kind,
        "quantity": qty,
        "price_native": price,
        "currency": "USD",
        "date": day,
        "company": ticker,
        "isin": None,
        "fees_native": 0,
        "fx_rate_to_eur": 1.0,
    }


@pytest.fixture
def client(monkeypatch):
    """Une `FastAPI()` nue : les transactions sont injectées, pas lues en base."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db.database import get_db
    from app.routes import portfolio as routes

    state: dict = {"transactions": [], "yf": FakeYF()}

    class _Scalars:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return self._rows

    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return _Scalars(self._rows)

    class _Row:
        def __init__(self, d):
            self._d = d

        def to_dict(self):
            return self._d

    class _DB:
        async def execute(self, *a, **k):
            return _Result([_Row(t) for t in state["transactions"]])

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_db] = lambda: _DB()
    app.state.yfinance = state["yf"]
    client = TestClient(app)
    client.state = state  # type: ignore[attr-defined]
    return client


PATH = "/api/v1/portfolio/dividends/calendar"


def test_an_empty_portfolio_answers_200_with_an_empty_calendar(client) -> None:
    """Pas de 404, contrairement à `/risk` : un portefeuille sans ligne a bien
    un calendrier, il est vide."""
    r = client.get(PATH)
    assert r.status_code == 200
    assert r.json()["items"] == []
    assert r.json()["upcoming_count"] == 0


def test_the_route_serves_one_item_per_OPEN_line(client) -> None:
    client.state["transactions"] = [
        _tx("EOG", "BUY", 1, 100),
        _tx("RIO", "BUY", 1, 100),
        _tx("CRWD", "BUY", 1, 100),
        _tx("CRWD", "SELL", 1, 110, "2026-04-04"),
    ]
    body = client.get(PATH).json()
    assert {i["ticker"] for i in body["items"]} == {"EOG", "RIO"}
    assert body["count"] == 2


def test_a_closed_line_is_absent_because_its_dividend_will_not_be_received(client) -> None:
    client.state["transactions"] = [
        _tx("CRWD", "BUY", 1, 100),
        _tx("CRWD", "SELL", 1, 110, "2026-04-04"),
    ]
    assert client.get(PATH).json()["items"] == []


def test_a_deposit_never_becomes_a_calendar_line(client) -> None:
    """`transactions.ticker` est NOT NULL, donc un versement porte `CASH`."""
    client.state["transactions"] = [_tx("CASH", "DEPOSIT", 0, 0)]
    assert client.get(PATH).json()["items"] == []


def test_the_portfolio_ticker_is_resolved_to_its_quotation_symbol(client) -> None:
    """`AIXA` est coté `AIXA.DE` : c'est ce symbole qui est interrogé."""
    client.state["transactions"] = [_tx("AIXA", "BUY", 1, 30)]
    body = client.get(PATH).json()
    assert body["items"][0]["ticker"] == "AIXA"
    assert body["items"][0]["quote_symbol"] == "AIXA.DE"
    assert client.state["yf"].calls == ["AIXA.DE"]


def test_both_lines_of_the_same_issuer_are_served_and_fetched_once(client) -> None:
    client.state["transactions"] = [
        _tx("AIXA", "BUY", 1, 30),
        _tx("AIXA.DE", "BUY", 1, 36),
    ]
    body = client.get(PATH).json()
    assert {i["ticker"] for i in body["items"]} == {"AIXA", "AIXA.DE"}
    assert client.state["yf"].calls.count("AIXA.DE") == 1


def test_the_route_never_500s_when_every_source_is_silent(client) -> None:
    client.state["transactions"] = [_tx("EOG", "BUY", 1, 100)]
    client.state["yf"].raises["EOG"] = SourceUnavailableError("yfinance", "boom")
    r = client.get(PATH)
    assert r.status_code == 200
    assert r.json()["items"][0]["unavailable_reason"] == D.REASON_SOURCE_SILENT


def test_a_past_detachment_is_served_but_NOT_counted_as_upcoming(client) -> None:
    """Le défaut à ne pas livrer, vérifié de bout en bout sur la route."""
    client.state["transactions"] = [_tx("RIO", "BUY", 1, 100)]
    body = client.get(PATH).json()
    assert body["items"][0]["ex_dividend"]["date"] == "2026-08-14"
    assert body["items"][0]["status"] == D.STATUS_PAST
    assert body["upcoming_count"] == 0

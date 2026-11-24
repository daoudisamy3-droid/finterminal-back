"""R30-1b — la place SEC sur chaque cotation US de `/search`, HORS RÉSEAU.

Fixtures RÉELLES : les recherches Yahoo figées de `tests/fixtures/discovery/`
et un extrait de `company_tickers_exchange.json` (lu le 2026-11-24 par R30-1a,
extrait par `python -m scripts.extract_sec_exchange_fixtures`). Les décisions
protégées sont celles de `docs/phase0/place-cotation-sec.md` §4 et §5.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from app.exceptions import SourceUnavailableError
from app.services import sec_exchange, yahoo_discovery
from app.services.edgar import EDGARService

FIXTURES = Path(__file__).parent / "fixtures" / "discovery"


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def table():
    return sec_exchange.parse_table(load("sec_company_tickers_exchange_extract.json"))


def search_payload(fixture: str) -> dict:
    return {
        "query": fixture,
        "by_name": yahoo_discovery.shape_search_quotes(load(fixture)["quotes"]),
        "by_symbol": [],
        "n_by_symbol": 0,
    }


def listings(payload: dict) -> dict[str, dict]:
    return {
        l["symbol"]: l
        for m in payload["by_name"]["matches"]
        for l in m["listings"]
    }


def test_the_table_is_read_by_field_name_not_by_position():
    t = table()
    assert t["RIO"] == "NYSE"
    assert t["BRK-B"] == "NYSE", "la classe à tiret est dans la table (D19)"
    assert t["CORE"] is None, "une place absente reste absente"


def test_an_unexpected_shape_is_refused_not_guessed():
    with pytest.raises(ValueError):
        sec_exchange.parse_table({"data": [[1, "X", "X", "NYSE"]]})
    with pytest.raises(ValueError):
        sec_exchange.parse_table({"fields": ["cik", "name"], "data": []})


def test_each_us_listing_gets_the_sec_label_as_served():
    """C1 de R30-0 : 23 accords sur 23 — RIO au NYSE, RTNTF à l'OTC."""
    payload = search_payload("search_rio_tinto.json")
    block = sec_exchange.annotate(payload, table())
    rows = listings(payload)
    assert rows["RIO"]["sec_exchange"] == "NYSE"
    assert rows["RTNTF"]["sec_exchange"] == "OTC"
    assert rows["RIO"]["sec_exchange_unavailable_reason"] is None
    assert block["source"] == sec_exchange.SOURCE
    assert block["unavailable_reason"] is None


def test_a_line_the_sec_ignores_is_kept_and_named():
    """C2 de R30-0 : AIXXF et AIIXY existent, la SEC ne les porte pas."""
    payload = search_payload("search_aixtron.json")
    n_before = payload["by_name"]["n_listings"]
    sec_exchange.annotate(payload, table())
    rows = listings(payload)
    assert len(rows) == n_before, "la ligne n'est jamais retirée"
    for symbol in ("AIXXF", "AIIXY"):
        assert rows[symbol]["sec_exchange"] is None
        assert rows[symbol]["sec_exchange_unavailable_reason"] == "not_in_sec_ticker_table"


def test_a_non_us_listing_is_never_looked_up():
    payload = search_payload("search_rio_tinto.json")
    sec_exchange.annotate(payload, table())
    row = listings(payload)["RIO.L"]
    assert row["sec_exchange"] is None
    assert row["sec_exchange_unavailable_reason"] == "not_a_us_listing"


def test_a_null_exchange_is_served_null_with_its_reason():
    """157 lignes de la table portent `exchange: null` (R30-1a)."""
    payload = {"by_name": {"matches": []}, "by_symbol": [
        {"symbol": "CORE", "is_us_listing": True},
        {"symbol": "ET", "is_us_listing": True},
    ]}
    sec_exchange.annotate(payload, table())
    core, et = payload["by_symbol"]
    assert core["sec_exchange"] is None
    assert core["sec_exchange_unavailable_reason"] == "exchange_not_reported"
    # Libellé hors de la correspondance du §2 : servi tel que la SEC l'écrit.
    assert et["sec_exchange"] == "TXSE"


def test_an_unreachable_table_names_its_reason_on_every_us_line():
    payload = search_payload("search_sanofi.json")
    block = sec_exchange.annotate(payload, None, "sec_table_unreachable")
    rows = listings(payload)
    assert rows["SNY"]["sec_exchange"] is None
    assert rows["SNY"]["sec_exchange_unavailable_reason"] == "sec_table_unreachable"
    assert rows["SAN.PA"]["sec_exchange_unavailable_reason"] == "not_a_us_listing"
    assert block["unavailable_reason"] == "sec_table_unreachable"
    assert block["n_tickers"] is None


def test_annotating_twice_gives_the_same_payload():
    """La réponse Yahoo est cachée 7 jours ; la table, un jour. Annoter une
    réponse déjà annotée (cache) ne doit rien empiler."""
    payload = search_payload("search_santander.json")
    sec_exchange.annotate(payload, table())
    once = json.dumps(payload, sort_keys=True)
    sec_exchange.annotate(payload, table())
    assert json.dumps(payload, sort_keys=True) == once


class _Cache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value


class _Limiter:
    async def acquire(self):
        return None


def test_without_user_agent_the_service_refuses_instead_of_guessing():
    svc = EDGARService(None, _Cache(), limiter=_Limiter())
    with pytest.raises(SourceUnavailableError):
        asyncio.run(svc.get_ticker_exchanges())


def test_a_cached_table_is_served_without_any_call():
    cache = _Cache()
    svc = EDGARService("test-agent", cache, limiter=_Limiter())
    cache.store[sec_exchange.CACHE_KEY] = table()
    try:
        assert asyncio.run(svc.get_ticker_exchanges())["RIO"] == "NYSE"
    finally:
        asyncio.run(svc.close())


# --- la route : une table illisible ne fait jamais tomber la recherche -----


def _request(edgar):
    from types import SimpleNamespace

    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(edgar=edgar)))


class _DownEdgar:
    user_agent = "test-agent"

    async def get_ticker_exchanges(self):
        raise SourceUnavailableError("edgar", "HTTP 503")


class _UpEdgar:
    user_agent = "test-agent"

    async def get_ticker_exchanges(self):
        return table()


def test_the_route_keeps_yahoo_when_the_sec_table_is_down():
    from app.routes.discovery import _attach_sec_exchange

    payload = search_payload("search_rio_tinto.json")
    block = asyncio.run(_attach_sec_exchange(_request(_DownEdgar()), payload))
    assert block["unavailable_reason"] == "sec_table_unreachable"
    assert listings(payload)["RIO"]["sec_exchange_unavailable_reason"] == "sec_table_unreachable"
    assert payload["by_name"]["n_listings"] == len(listings(payload))


def test_the_route_without_edgar_names_it():
    from app.routes.discovery import _attach_sec_exchange

    payload = search_payload("search_rio_tinto.json")
    block = asyncio.run(_attach_sec_exchange(_request(None), payload))
    assert block["unavailable_reason"] == "edgar_not_configured"


def test_the_route_serves_the_sec_label():
    from app.routes.discovery import _attach_sec_exchange

    payload = search_payload("search_apple.json")
    asyncio.run(_attach_sec_exchange(_request(_UpEdgar()), payload))
    rows = listings(payload)
    assert rows["AAPL"]["sec_exchange"] == "Nasdaq"
    assert rows["APLE"]["sec_exchange"] == "NYSE"
    assert rows["SAAPL=F"]["sec_exchange_unavailable_reason"] == "not_a_us_listing"

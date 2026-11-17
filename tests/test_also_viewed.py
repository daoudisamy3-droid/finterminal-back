"""R37-1 — « consultés aussi par les lecteurs de Yahoo » : lecture, forme, route.

Les réponses de Yahoo viennent du gel de la Phase 0
(`docs/phase0/pairs-alternatifs-brut.json`, 18 titres lus depuis le poste le
2026-11-17), jamais écrites à la main. La route est exercée sur une doublure du
service et de la session : aucun réseau, aucun Postgres.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.main import app
from app.services import also_viewed

FROZEN = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "pairs-alternatifs-brut.json")
    .read_text(encoding="utf-8")
)
PANEL = FROZEN["panel"]


def _body(symbol: str) -> dict:
    return FROZEN["first"][symbol]["body"]


# ---------------------------------------------------------------------------
# `parse` : la forme mesurée, et seulement elle
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("symbol", PANEL)
def test_parse_keeps_yahoo_order_and_drops_the_score(symbol):
    out = also_viewed.parse(symbol, _body(symbol))
    served = [r["symbol"] for r in _body(symbol)["finance"]["result"][0]["recommendedSymbols"]]
    assert out == {"kind": also_viewed.KIND_OK, "symbols": served}
    assert len(out["symbols"]) == 5  # 18 titres sur 18, toujours 5 (Phase 0, C2)


def test_empty_result_is_an_unknown_symbol_not_an_empty_list():
    """C7 : `ZZQXJWV.XX` rend 200 et `result: []` — c'est l'inconnu, pas « rien »."""
    out = also_viewed.parse("ZZQXJWV.XX", FROZEN["unknown"]["body"])
    assert out == {"kind": also_viewed.KIND_UNKNOWN, "symbols": []}


def test_known_symbol_with_no_recommendation_is_kept_apart_from_unknown():
    body = {"finance": {"result": [{"symbol": "EOG", "recommendedSymbols": []}], "error": None}}
    assert also_viewed.parse("EOG", body) == {"kind": also_viewed.KIND_OK, "symbols": []}


def test_a_response_for_another_symbol_is_not_served():
    assert also_viewed.parse("XOM", _body("EOG")) is None


@pytest.mark.parametrize("body", [
    None,
    {},
    {"finance": None},
    {"finance": {"result": None}},
    {"finance": {"result": ["EOG"]}},
    {"finance": {"result": [{"symbol": "EOG"}]}},
    {"finance": {"result": [{"symbol": "EOG", "recommendedSymbols": [{"score": 0.1}]}]}},
    {"finance": {"result": [{"symbol": "EOG", "recommendedSymbols": [{"symbol": ""}]}]}},
])
def test_unexpected_shape_is_none_never_a_partial_list(body):
    assert also_viewed.parse("EOG", body) is None


def test_symbol_comparison_ignores_case():
    assert also_viewed.parse("eog", _body("EOG"))["kind"] == also_viewed.KIND_OK


# ---------------------------------------------------------------------------
# `shape` : rang, rapprochement de `universe`, absence nommée
# ---------------------------------------------------------------------------


def test_shape_ranks_from_one_and_names_symbols_outside_universe():
    rows = {"DVN": {"symbol": "DVN", "name": "Devon Energy", "sector": "Energy",
                    "industry": "Oil, Gas & Consumable Fuels", "country": "United States"}}
    out = also_viewed.shape(["DVN", "APA"], rows)
    assert out[0] == {"rank": 1, "symbol": "DVN", "name": "Devon Energy", "sector": "Energy",
                      "industry": "Oil, Gas & Consumable Fuels", "country": "United States",
                      "in_universe": True}
    assert out[1] == {"rank": 2, "symbol": "APA", "name": None, "sector": None,
                      "industry": None, "country": None, "in_universe": False}


# ---------------------------------------------------------------------------
# Le service : cache, panne, forme inattendue
# ---------------------------------------------------------------------------


class _MemCache:
    def __init__(self):
        self.store, self.ttls = {}, {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key], self.ttls[key] = value, ttl


def _service(responses):
    from app.services.yahoo_discovery import YahooDiscoveryService

    svc = YahooDiscoveryService(cache=_MemCache())
    calls = []

    def _sync(symbol):
        calls.append(symbol)
        r = responses[len(calls) - 1]
        if isinstance(r, Exception):
            raise r
        return r

    svc._also_viewed_sync = _sync
    return svc, calls


def test_service_reads_once_then_serves_the_cache_for_an_hour():
    svc, calls = _service([(200, _body("AIXA.DE"))])
    first = asyncio.run(svc.also_viewed("aixa.de"))
    second = asyncio.run(svc.also_viewed("AIXA.DE"))
    assert calls == ["AIXA.DE"]
    assert first == second
    assert first["symbols"] == ["WAF.DE", "EVT.DE", "JEN.DE", "NDX1.DE", "IFX.DE"]
    assert first["read_at"].endswith("Z")
    assert list(svc.cache.ttls.values()) == [3600]


@pytest.mark.parametrize("response", [
    (403, None), (200, None), (200, {"finance": {"result": [{"symbol": "EOG"}]}}),
    ConnectionError("refus"),
])
def test_service_failure_is_none_and_never_cached(response):
    svc, _ = _service([response])
    assert asyncio.run(svc.also_viewed("EOG")) is None
    assert svc.cache.store == {}


# ---------------------------------------------------------------------------
# La route
# ---------------------------------------------------------------------------


class _FakeYahoo:
    def __init__(self, read):
        self.read, self.calls = read, []

    async def also_viewed(self, symbol):
        self.calls.append(symbol)
        return self.read

    async def close(self):
        return None


class _Result:
    def __init__(self, rows=None, first=None):
        self._rows, self._first = rows or [], first

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._first


class _Session:
    def __init__(self, rows):
        self.rows, self.statements = rows, []

    async def execute(self, statement):  # noqa: ANN001, ANN201
        sql = str(statement)
        self.statements.append(sql)
        if "universe.symbol IN" in sql:
            return _Result(rows=self.rows)
        return _Result(first=(date(2026, 11, 1), "github_commit"))


def _call(symbol, read, rows=()):
    session = _Session(list(rows))

    async def _fake_db():
        yield session

    app.dependency_overrides[get_db] = _fake_db
    try:
        with TestClient(app) as client:
            fake = _FakeYahoo(read)
            client.app.state.yahoo_discovery = fake
            response = client.get(f"/api/v1/ticker/{symbol}/also-viewed")
    finally:
        app.dependency_overrides.pop(get_db, None)
    return response, session, fake


def _read(symbol):
    out = also_viewed.parse(symbol, _body(symbol))
    return dict(out, read_at="2026-11-17T11:25:17Z")


def test_route_serves_rank_label_and_universe_match_never_the_score():
    rows = [{"symbol": "DVN", "name": "Devon Energy Corporation", "sector": "Energy",
             "industry": "Oil, Gas & Consumable Fuels", "country": "United States"}]
    response, session, fake = _call("eog", _read("EOG"), rows)
    assert response.status_code == 200
    body = response.json()
    assert fake.calls == ["EOG"]
    assert body["symbol"] == "EOG" and body["source"] == "yahoo"
    assert body["label"] == "consultés aussi par les lecteurs de Yahoo"
    assert body["read_at"] == "2026-11-17T11:25:17Z"
    assert [r["symbol"] for r in body["data"]] == ["DVN", "APA", "FANG", "SLB", "COP"]
    assert [r["rank"] for r in body["data"]] == [1, 2, 3, 4, 5]
    assert body["data"][0]["in_universe"] is True and body["data"][0]["sector"] == "Energy"
    assert body["data"][1]["in_universe"] is False and body["data"][1]["name"] is None
    assert body["reason"] is None
    assert "score" not in response.text
    assert body["universe_snapshot_date"] == "2026-11-01"
    assert any("universe.symbol IN" in s for s in session.statements)


def test_route_never_calls_them_competitors():
    response, _, _ = _call("XOM", _read("XOM"))
    text = response.text.lower()
    assert "concurrent" not in text and "competitor" not in text and "peer" not in text


def test_unknown_symbol_is_404_never_an_empty_list():
    read = dict(also_viewed.parse("ZZQXJWV.XX", FROZEN["unknown"]["body"]), read_at="x")
    response, session, _ = _call("ZZQXJWV.XX", read)
    assert response.status_code == 404
    assert response.json()["error"] == "data_unavailable"
    assert "inconnu de Yahoo" in response.json()["detail"]
    assert session.statements == []


def test_known_symbol_without_recommendation_is_named():
    response, session, _ = _call("EOG", {"kind": also_viewed.KIND_OK, "symbols": [],
                                         "read_at": "2026-11-17T11:25:17Z"})
    assert response.status_code == 200
    assert response.json()["data"] == []
    assert response.json()["reason"] == "no_recommendation"
    assert not any("universe.symbol IN" in s for s in session.statements)


def test_silent_yahoo_is_503():
    response, _, _ = _call("EOG", None)
    assert response.status_code == 503
    assert response.json()["error"] == "source_unavailable"


def test_heaviest_panel_payload_stays_under_two_kilobytes():
    """C5 de la Phase 0 bornait la réponse de Yahoo (275 o) ; ici le payload SERVI,
    au format compact, avec chaque symbole rapproché de `universe` (le pire cas)."""
    sizes = []
    for s in PANEL:
        read = _read(s)
        rows = [{"symbol": r, "name": "N" * 60, "sector": "Information Technology",
                 "industry": "Semiconductors & Semiconductor Equipment",
                 "country": "United States"} for r in read["symbols"]]
        response, _, _ = _call(s, read, rows)
        sizes.append(len(json.dumps(response.json(), ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8")))
    assert max(sizes) <= 2_000

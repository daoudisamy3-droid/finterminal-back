"""Volumes hors bourse FINRA (R41-1) — module pur, client, route, outil.

Fixtures RÉELLES : `tests/fixtures/finra_weekly_crwd.json` et `_nvo.json` sont
les réponses de `weeklySummary` (lignes totales seules, filtre
`summaryTypeCode`) lues le 2026-11-17 depuis le poste ; `_firms_aapl.json` le
détail par participant d'AAPL pour la semaine du 2026-10-26. Le dénominateur
est le gel Yahoo de la Phase 0 (`docs/phase0/volumes-hors-bourse-yahoo.json`,
relu au MCP). Mesures : `docs/phase0/volumes-hors-bourse.md`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import OutOfCoverageError
from app.main import out_of_coverage_handler
from app.routes.ticker import get_services, router
from app.services import off_exchange as oe
from app.services.finra import FinraService
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache

ROOT = Path(__file__).parent
TODAY = date(2026, 11, 17)


def _load(name: str) -> Any:
    return json.loads((ROOT / "fixtures" / name).read_text(encoding="utf-8"))


CRWD = _load("finra_weekly_crwd.json")
NVO = _load("finra_weekly_nvo.json")
FIRMS = _load("finra_weekly_firms_aapl.json")
YAHOO = json.loads(
    (ROOT.parent / "docs" / "phase0" / "volumes-hors-bourse-yahoo.json").read_text(
        encoding="utf-8"
    )
)["weekly_volume"]
WINDOW = {"from": "2026-05-04", "to": "2026-11-17"}
CRWD_SPLIT = ["2026-07-02"]  # `ticker_dividends_splits("CRWD")`, 4:1


def build(rows, *, weeks=26, consolidated=None, splits=None, **kw):
    return oe.build_off_exchange(
        rows,
        weeks=weeks,
        window=WINDOW,
        consolidated=consolidated,
        splits=splits,
        today=TODAY,
        **kw,
    )


def week(payload, wk):
    return next(w for w in payload["series"] if w["week_start"] == wk)


# --- module pur --------------------------------------------------------------


def test_published_totals_are_served_as_published_never_recomputed():
    payload = build(CRWD, consolidated=YAHOO["CRWD"], splits=CRWD_SPLIT)
    raw = {
        (r["weekStartDate"], r["summaryTypeCode"]): r for r in CRWD
    }
    for w in payload["series"]:
        ats = raw[(w["week_start"], "ATS_W_SMBL")]
        assert w["ats"]["shares"] == ats["totalWeeklyShareQuantity"]
        assert w["ats"]["trades"] == ats["totalWeeklyTradeCount"]
        assert w["ats"]["notional_usd"] == ats["totalNotionalSum"]
        assert w["ats"]["published_on"] == ats["initialPublishedDate"]
        assert w["ats"]["updated_on"] == ats["lastUpdateDate"]


def test_a_week_started_before_a_split_has_no_share_and_says_why():
    """CRWD 4:1 du jeudi 2026-07-02 : FINRA non ajusté, Yahoo ajusté.

    Servie, la part de la semaine du 2026-06-22 aurait valu ~5 % au lieu de
    ~20 % — un facteur 4 qui n'a rien à voir avec le marché.
    """
    payload = build(CRWD, consolidated=YAHOO["CRWD"], splits=CRWD_SPLIT)
    for wk in ("2026-06-22", "2026-06-29"):  # la semaine du split est mêlée
        w = week(payload, wk)
        assert w["share_of_consolidated"] is None
        assert w["share_unavailable_reason"] == "split_in_window"
        assert w["ats"]["shares"] > 0  # le volume, lui, reste servi
    before = week(payload, "2026-06-22")
    assert before["ats"]["shares"] / before["consolidated_volume"] < 0.07

    after = week(payload, "2026-07-06")
    assert after["share_unavailable_reason"] is None
    assert 0.20 <= after["share_of_consolidated"]["ats"] <= 0.24
    assert payload["coverage"]["splits_in_window"] == CRWD_SPLIT


def test_share_is_the_published_total_over_the_consolidated_volume():
    payload = build(CRWD, consolidated=YAHOO["CRWD"], splits=CRWD_SPLIT)
    w = week(payload, "2026-07-06")
    assert w["consolidated_volume"] == YAHOO["CRWD"]["2026-07-06"]
    assert w["share_of_consolidated"]["otc"] == round(
        w["otc"]["shares"] / YAHOO["CRWD"]["2026-07-06"], 4
    )
    assert "yfinance" in payload["sources"]["consolidated_volume"]
    assert "FINRA" in payload["sources"]["volumes"]


def test_tier_one_and_tier_two_carry_their_measured_lag():
    crwd = build(CRWD, consolidated=YAHOO["CRWD"], splits=CRWD_SPLIT)
    nvo = build(NVO, consolidated=YAHOO["NVO"], splits=[])
    assert crwd["tier"]["code"] == "T1"
    assert crwd["tier"]["measured_publication_lag_days"] == 17
    assert nvo["tier"]["code"] == "T2"
    assert nvo["tier"]["measured_publication_lag_days"] == 31
    # Le Tier 2 s'arrête deux semaines plus tôt : un calendrier, pas une panne.
    assert crwd["latest"]["week_start"] == "2026-10-26"
    assert nvo["latest"]["week_start"] == "2026-10-12"
    assert nvo["latest"]["age_days"] == (
        TODAY - date.fromisoformat(nvo["latest"]["published_on"])
    ).days


def test_weeks_keeps_the_most_recent_published_weeks():
    payload = build(CRWD, weeks=5, consolidated=YAHOO["CRWD"], splits=CRWD_SPLIT)
    served = [w["week_start"] for w in payload["series"]]
    assert len(served) == 5
    assert served == sorted(served)
    assert served[-1] == "2026-10-26"
    assert payload["coverage"]["weeks_served"] == 5


def test_no_rows_is_named_never_a_zero():
    payload = build([], consolidated=YAHOO["CRWD"], splits=[])
    assert payload["status"] == "no_rows"
    assert payload["series"] == []
    assert payload["latest"] is None and payload["tier"] is None


def test_yahoo_down_keeps_the_volumes_and_names_the_missing_share():
    payload = build(CRWD, consolidated=None, splits=CRWD_SPLIT)
    w = week(payload, "2026-07-06")
    assert w["ats"]["shares"] > 0
    assert w["share_of_consolidated"] is None
    assert w["share_unavailable_reason"] == "consolidated_unavailable"


def test_unknown_splits_never_read_as_no_split():
    payload = build(CRWD, consolidated=YAHOO["CRWD"], splits=None)
    assert {w["share_unavailable_reason"] for w in payload["series"]} <= {
        "splits_unavailable",
        "consolidated_missing_for_week",
    }


def test_a_week_absent_from_yahoo_is_named():
    cons = dict(YAHOO["CRWD"])
    del cons["2026-07-06"]
    w = week(build(CRWD, consolidated=cons, splits=CRWD_SPLIT), "2026-07-06")
    assert w["share_unavailable_reason"] == "consolidated_missing_for_week"


def test_a_numerator_above_the_consolidated_volume_is_not_served_as_a_share():
    cons = {k: 1.0 for k in YAHOO["CRWD"]}
    w = week(build(CRWD, consolidated=cons, splits=[]), "2026-07-06")
    assert w["share_of_consolidated"] is None
    assert w["share_unavailable_reason"] == "exceeds_consolidated"


def test_participants_are_the_last_week_sorted_with_the_de_minimis_line():
    payload = build(
        CRWD, consolidated=YAHOO["CRWD"], splits=CRWD_SPLIT, participant_rows=FIRMS
    )
    p = payload["participants"]
    assert p["week_start"] == "2026-10-26"
    assert len(p["ats"]) == 33 and len(p["otc"]) == 26
    shares = [x["shares"] for x in p["otc"]]
    assert shares == sorted(shares, reverse=True)
    assert "De Minimis Firms" in {x["name"] for x in p["otc"]}


def test_participants_not_requested_is_none_requested_and_empty_is_empty():
    assert build(CRWD, splits=[])["participants"] is None
    assert build([], splits=[], participant_rows=[])["participants"] == {
        "week_start": None,
        "ats": [],
        "otc": [],
    }


def test_no_buy_sell_or_smart_money_vocabulary_is_served():
    """FINRA ne publie pas le sens : aucune clé ni libellé de ce registre."""
    payload = build(
        CRWD, consolidated=YAHOO["CRWD"], splits=CRWD_SPLIT, participant_rows=FIRMS
    )
    keys = json.dumps(payload).lower()
    for word in ("buy", "sell", "smart money", "achats", "ventes"):
        assert word not in keys.replace("ni achat ni vente", "")
    assert payload["label"] == "volume échangé hors bourse, déclaré à FINRA"


def test_served_size_of_the_default_window_stays_under_twenty_kilobytes():
    """C7 de R41-0 : la forme SERVIE, au format compact, sous 20 000 octets."""
    payload = build(
        CRWD, weeks=oe.DEFAULT_WEEKS, consolidated=YAHOO["CRWD"], splits=CRWD_SPLIT
    )
    size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())
    assert size < 20_000


def test_yahoo_weekly_records_and_split_keys_are_read():
    recs = [
        {"Date": "2026-07-06T00:00:00-04:00", "Volume": 43275100},
        {"Date": "2026-07-13T00:00:00-04:00", "Volume": 0},
        {"Date": "2026-07-20T00:00:00-04:00", "Volume": None},
    ]
    assert oe.weekly_volumes(recs) == {"2026-07-06": 43275100.0}
    assert oe.split_dates({"2026-07-02 00:00:00-04:00": 4, "2001-01-01 00:00:00": 1}) == [
        "2026-07-02"
    ]


# --- client FINRA ------------------------------------------------------------


def make_service(handler) -> FinraService:
    svc = FinraService(cache=FakeCache())
    svc.limiter = RateLimiter(rate_per_sec=10_000)
    svc.client = httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=15.0)
    return svc


def test_client_asks_only_the_two_total_lines_then_the_last_week_detail():
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        codes = body["domainFilters"][0]["values"]
        return httpx.Response(200, json=CRWD if "ATS_W_SMBL" in codes else FIRMS)

    svc = make_service(handler)
    raw = asyncio.run(svc.get_off_exchange_rows("crwd", weeks=18, detail=True, today=TODAY))
    asyncio.run(svc.close())

    assert bodies[0]["domainFilters"] == [
        {"fieldName": "summaryTypeCode", "values": ["ATS_W_SMBL", "OTC_W_SMBL"]}
    ]
    assert bodies[0]["compareFilters"][0]["fieldValue"] == "CRWD"
    assert bodies[0]["dateRangeFilters"][0]["startDate"] == "2026-06-02"  # 18 + 6 semaines
    assert {"fieldName": "weekStartDate", "fieldValue": "2026-10-26", "compareType": "equal"} in bodies[1]["compareFilters"]
    assert bodies[1]["domainFilters"][0]["values"] == ["ATS_W_SMBL_FIRM", "OTC_W_SMBL_FIRM"]
    assert len(raw["rows"]) == len(CRWD) and len(raw["participants"]) == len(FIRMS)


def test_client_204_is_rows_empty_and_a_failure_is_none():
    svc = make_service(lambda r: httpx.Response(204))
    raw = asyncio.run(svc.get_off_exchange_rows("ZZQXJWV", today=TODAY))
    assert raw["rows"] == [] and raw["participants"] is None

    svc = make_service(lambda r: httpx.Response(500, text="panne"))
    assert asyncio.run(svc.get_off_exchange_rows("CRWD", today=TODAY)) is None


# --- route -------------------------------------------------------------------


class StubFinra:
    def __init__(self, raw):
        self.raw = raw
        self.calls = []

    async def get_off_exchange_rows(self, symbol, weeks=18, detail=False, today=None):
        self.calls.append((symbol, weeks, detail))
        return self.raw


class StubYF:
    def __init__(self, history=None, splits=None):
        self.history = history
        self.splits = splits

    async def get_history(self, symbol, period="max", interval="1d", **kw):
        if isinstance(self.history, Exception):
            raise self.history
        return self.history

    async def get_splits(self, symbol):
        if isinstance(self.splits, Exception):
            raise self.splits
        return self.splits


def client(finra, yf) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.finra = finra
    app.dependency_overrides[get_services] = lambda: (None, None, yf)
    return TestClient(app)


RAW = {"rows": CRWD, "participants": None, "window": WINDOW}
HISTORY = [
    {"Date": f"{d}T00:00:00-04:00", "Volume": v} for d, v in YAHOO["CRWD"].items()
]


def test_route_serves_the_envelope_and_forwards_parameters():
    finra = StubFinra(RAW)
    resp = client(finra, StubYF(HISTORY, {"2026-07-02 00:00:00-04:00": 4})).get(
        "/api/v1/ticker/CRWD/off-exchange", params={"weeks": 10, "detail": "true"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert (body["source"], body["family"]) == ("finra", "off_exchange")
    assert finra.calls == [("CRWD", 10, True)]
    assert len(body["data"]["series"]) == 10
    assert body["data"]["series"][-1]["share_of_consolidated"]["ats"] is not None


def test_route_yahoo_down_still_serves_finra():
    resp = client(StubFinra(RAW), StubYF(RuntimeError("yahoo"), RuntimeError("yahoo"))).get(
        "/api/v1/ticker/CRWD/off-exchange"
    )
    data = resp.json()["data"]
    assert resp.status_code == 200 and data["series"]
    assert {w["share_unavailable_reason"] for w in data["series"]} == {
        "consolidated_unavailable"
    }


def test_route_finra_down_is_source_none_with_the_full_shape():
    resp = client(StubFinra(None), StubYF(HISTORY, {})).get("/api/v1/ticker/CRWD/off-exchange")
    body = resp.json()
    assert body["source"] == "none"
    assert body["data"]["series"] == [] and body["data"]["latest"] is None


def test_route_refuses_non_us_and_bounds_weeks():
    c = client(StubFinra(RAW), StubYF(HISTORY, {}))
    resp = c.get("/api/v1/ticker/AIXA.DE/off-exchange")
    assert resp.status_code == 404 and resp.json()["error"] == "out_of_coverage"
    assert c.get("/api/v1/ticker/CRWD/off-exchange", params={"weeks": 27}).status_code == 422
    assert c.get("/api/v1/ticker/CRWD/off-exchange", params={"weeks": 0}).status_code == 422


# --- outil MCP ---------------------------------------------------------------


def test_mcp_tool_relays_the_route_with_its_parameters(monkeypatch):
    from app import mcp_tools_ticker

    seen = {}

    async def fake_relay(path, params=None):
        seen["path"], seen["params"] = path, params
        return {"http_status": 200}

    monkeypatch.setattr(mcp_tools_ticker, "relay_get", fake_relay)
    from app.mcp_server import build_server

    server = build_server()
    asyncio.run(
        server.call_tool("ticker_off_exchange_volume", {"symbol": "EOG", "weeks": 6})
    )
    assert seen == {
        "path": "/api/v1/ticker/EOG/off-exchange",
        "params": {"weeks": 6, "detail": False},
    }

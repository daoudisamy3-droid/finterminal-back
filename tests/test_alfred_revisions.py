"""Valeurs telles que publiées (R61-1) : logique pure, client FRED, route, outil MCP.

Hors réseau : le gel RÉEL de R61-0 (`docs/phase0/alfred-revisions-brut.json`,
lu le 2026-11-18 à 02:37 UTC par l'export public d'ALFRED), retraduit en lignes
`series/observations` temps réel — la forme que rend l'API avec clé que lit
la production. Les nombres attendus sont ceux de `docs/phase0/alfred-revisions.json`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.macro import router
from app.services import alfred_revisions as ar
from app.services.fred import FRED_MAX_LIMIT, FredClient
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
BRUT = json.loads((PHASE0 / "alfred-revisions-brut.json").read_text(encoding="utf-8"))
RESULT = json.loads((PHASE0 / "alfred-revisions.json").read_text(encoding="utf-8"))
TODAY = date(2026, 11, 18)


def run(coro):
    return asyncio.run(coro)


def api_rows(history: dict[str, list[list[Any]]]) -> list[dict[str, Any]]:
    """Le triangle figé, en lignes temps réel FRED (un intervalle par valeur)."""
    rows = []
    for d, h in history.items():
        for i, (v, x) in enumerate(h):
            end = (date.fromisoformat(h[i + 1][0]) - timedelta(days=1)).isoformat() if i + 1 < len(h) else "9999-12-31"
            rows.append({"realtime_start": v, "realtime_end": end, "date": d, "value": repr(x)})
    return rows


class FredReplay:
    """Répond à `series/observations` temps réel depuis le gel ; note chaque requête."""

    def __init__(self, status: int = 200, count_extra: int = 0, rows: list[dict[str, Any]] | None = None) -> None:
        self.status, self.count_extra, self.rows = status, count_extra, rows
        self.calls: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        q = {k: v[0] for k, v in parse_qs(urlparse(str(request.url)).query).items()}
        self.calls.append(q)
        if self.status != 200:
            return httpx.Response(self.status)
        if self.rows is not None:
            rows = self.rows
        else:
            key = next(k for k, s in ar.PANEL.items() if s.series_id == q["series_id"])
            rows = api_rows(BRUT["series"][key]["history"])
        return httpx.Response(200, json={"count": len(rows) + self.count_extra, "observations": rows})


def make_client(handler) -> FredClient:
    c = FredClient(api_key="test", cache=FakeCache(), limiter=RateLimiter(10_000, capacity=10_000))
    attach_mock(c, handler)
    return c


def make_app(client: FredClient | None, monkeypatch) -> TestClient:
    import app.routes.macro as macro

    monkeypatch.setattr(macro, "today_local", lambda: TODAY)
    app = FastAPI()
    app.include_router(router)
    app.state.cache = FakeCache()
    app.state.fred = client
    return TestClient(app)


# --- Le gel de R61-0, rejoué au chiffre à travers la route -------------------------


@pytest.mark.parametrize("key", list(ar.PANEL))
def test_the_route_replays_the_r61_0_freeze_to_the_figure(key, monkeypatch):
    body = make_app(make_client(FredReplay()), monkeypatch).get(f"/api/v1/macro/us/revisions/{key}").json()
    assert body["source"] == "fred"
    d, ref = body["data"], RESULT["series"][key]
    assert d["series_id"] == ref["series_id"]
    assert d["stats"] == ref["S3"]
    assert d["stats_without_2020"] == ref["S5_without_2020"]
    assert (d["window"]["from"], d["window"]["to"], d["window"]["first_release_cutoff"]) == (
        ref["window"]["from"], ref["window"]["to"], ref["window"]["cutoff"],
    )
    assert (d["window"]["observations"], d["window"]["complete"], d["window"]["missing"]) == (
        ref["C2"]["window"], ref["C2"]["complete"], ref["C2"]["missing"],
    )
    # Le dernier millésime vu est le dernier millésime lu par la Phase 0.
    assert d["latest_vintage"] == ref["S1"]["vintages_last"]
    # C4 : les 120 plus récentes, au format servi, pèsent exactement ce que la Phase 0 a pesé.
    top = d["observations"][:120]
    assert len(json.dumps(top, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) == ref["C4"]["bytes"]


def test_the_independent_first_releases_of_r61_0_are_served(monkeypatch):
    """R61-0 §5.4 : trois premières publications relues une à une, hors sonde."""
    tc = make_app(make_client(FredReplay()), monkeypatch)

    def obs(key, day):
        data = tc.get(f"/api/v1/macro/us/revisions/{key}").json()["data"]
        return next(o for o in data["observations"] if o["date"] == day)

    jobs = obs("NONFARM_PAYROLLS", "2026-07-01")
    assert (jobs["first_release_date"], jobs["first"], jobs["latest"]) == ("2026-08-07", -23.0, -10.0)
    gdp = obs("GDP", "2026-04-01")
    assert (gdp["first_release_date"], gdp["first"], gdp["latest"]) == ("2026-07-30", 1.5, 2.2)
    retail = obs("RETAIL_SALES", "2025-09-01")
    assert retail["first_release_date"] == "2025-11-25"
    assert (round(retail["first"], 2), round(retail["latest"], 2)) == (0.16, 0.03)


def test_the_payload_stays_far_under_the_mcp_ceiling(monkeypatch):
    tc = make_app(make_client(FredReplay()), monkeypatch)
    for key in ar.PANEL:
        raw = tc.get(f"/api/v1/macro/us/revisions/{key}").content
        assert len(raw) < 25 * 1024, key


# --- La lecture FRED ------------------------------------------------------------------


def test_one_call_per_key_with_the_realtime_bounds_of_the_protocol(monkeypatch):
    replay = FredReplay()
    make_app(make_client(replay), monkeypatch).get("/api/v1/macro/us/revisions/gdp")
    assert len(replay.calls) == 1
    q = replay.calls[0]
    assert q["series_id"] == "A191RL1Q225SBEA"
    assert (q["realtime_start"], q["realtime_end"], q["observation_start"]) == ("2016-01-01", "9999-12-31", "2015-10-01")
    assert int(q["limit"]) == FRED_MAX_LIMIT


def test_a_truncated_answer_is_refused_never_served_in_part(monkeypatch):
    body = make_app(make_client(FredReplay(count_extra=1)), monkeypatch).get("/api/v1/macro/us/revisions/CPI").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "truncated"}


def test_an_outage_and_a_missing_key_degrade_to_source_none(monkeypatch):
    down = make_app(make_client(FredReplay(status=503)), monkeypatch).get("/api/v1/macro/us/revisions/CPI").json()
    assert down == {"source": "none", "data": None, "unavailable_reason": "fred_unavailable"}
    replay = FredReplay()
    keyless = make_client(replay)
    keyless.api_key = None
    body = make_app(keyless, monkeypatch).get("/api/v1/macro/us/revisions/CPI").json()
    assert body["unavailable_reason"] == "fred_key_missing" and replay.calls == []


def test_an_unknown_key_is_422_before_any_call(monkeypatch):
    replay = FredReplay()
    r = make_app(make_client(replay), monkeypatch).get("/api/v1/macro/us/revisions/M2")
    assert r.status_code == 422 and "NONFARM_PAYROLLS" in r.json()["detail"]
    assert replay.calls == []


# --- Logique pure ---------------------------------------------------------------------


def _row(d, v, x):
    return {"realtime_start": v, "realtime_end": "9999-12-31", "date": d, "value": x}


def test_a_monthly_change_is_read_inside_one_vintage():
    """Février publié le 03-07 (100 → 103) ; janvier révisé à 101 le 04-04."""
    rows = [
        _row("2015-12-01", "2016-01-01", "90"),
        _row("2016-01-01", "2016-02-05", "100"),
        _row("2016-02-01", "2016-03-07", "103"),
        _row("2016-01-01", "2016-04-04", "101"),
    ]
    d = ar.build_revisions("NONFARM_PAYROLLS", ar.history_from_rows(rows), TODAY)
    feb = next(o for o in d["observations"] if o["date"] == "2016-02-01")
    # Première : 103 − 100 dans le millésime du 03-07 ; dernière : 103 − 101.
    assert (feb["first"], feb["latest"], feb["revision"]) == (3.0, 2.0, -1.0)


def test_a_dot_is_an_absence_never_a_zero():
    rows = [_row("2016-01-01", "2016-02-05", "4.9"), _row("2016-01-01", "2016-03-04", ".")]
    hist = ar.history_from_rows(rows)
    assert hist == {"2016-01-01": [["2016-02-05", 4.9]]}


def test_an_observation_younger_than_90_days_is_outside_the_window():
    rows = [_row("2016-01-01", "2016-02-05", "4.9"), _row("2026-10-01", "2026-11-06", "4.4")]
    d = ar.build_revisions("UNEMPLOYMENT", ar.history_from_rows(rows), TODAY)
    assert [o["date"] for o in d["observations"]] == ["2016-01-01"]
    assert d["window"]["first_release_cutoff"] == "2026-08-20"
    # Le chômage est toujours positif : pas de changement de signe compté.
    assert d["stats"]["sign_flips"] is None


def test_no_vintage_read_is_no_payload():
    assert ar.build_revisions("CPI", {}, TODAY) is None


# --- Outil MCP ------------------------------------------------------------------------


def test_the_mcp_tool_is_read_only_and_its_keys_are_the_panel():
    from typing import get_args

    from app.mcp_server import build_server
    from app.mcp_tools_data import RevisionSeriesKey

    assert set(get_args(RevisionSeriesKey)) == set(ar.PANEL)
    tools = {t.name: t for t in run(build_server().list_tools())}
    tool = tools["macro_us_revisions"]
    assert set(tool.inputSchema["properties"]) == {"series_key"}
    assert "TELLES QUE PUBLIÉES" in tool.description and "ni le" in tool.description

"""F12-1 : performances sectorielles — rejouées sur le gel de la Phase 0 F12-0.

Mesures : `docs/phase0/performances-sectorielles.md`. Le gel porte les onze
séries `1y` lues au MCP le 2026-11-18 et les `top_etfs` des onze secteurs ;
`performances-sectorielles.json` porte les horizons calculés par la sonde. Le
module de l'application doit rendre les mêmes nombres, aux mêmes dates.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.services import sector_performance as S
from app.services import yahoo_discovery

DOCS = Path(__file__).resolve().parent.parent / "docs" / "phase0"
GEL = json.loads((DOCS / "performances-sectorielles-gel.json").read_text(encoding="utf-8"))
MESURE = json.loads((DOCS / "performances-sectorielles.json").read_text(encoding="utf-8"))


def _bars(sym: str) -> list[dict[str, Any]]:
    """Les lignes gelées sous la forme que yfinance SERT (`Date`, `Close`)."""
    return [{"Date": d + "T00:00:00-05:00", "Close": c} for d, c in GEL["etfs"][sym]["rows"]]


def _series() -> dict[str, dict[str, Any]]:
    return {
        s: {"rows": _bars(s), "partial_last": GEL["etfs"][s]["partial_last"]}
        for s in S.PANEL
    }


def _sectors() -> dict[str, dict[str, Any]]:
    """Les secteurs sous la forme que `get_sector` SERT (`top_etfs` en dicts)."""
    return {
        k: {
            "key": k,
            "name": v["name"],
            "overview": {"market_weight": v["market_weight"]},
            "top_etfs": [{"symbol": e, "name": None, "kind": "etf"} for e in v["top_etfs"]],
        }
        for k, v in GEL["sectors"].items()
    }


def _row(data: dict[str, Any], sym: str) -> dict[str, Any]:
    return next(r for r in data["sectors"] if r["symbol"] == sym)


def test_the_panel_and_the_sector_keys_are_the_phase0_ones() -> None:
    from scripts import measure_performances_sectorielles as m

    assert tuple(S.PANEL) == m.PANEL
    assert set(GEL["sectors"]) == set(yahoo_discovery.SECTOR_KEYS)


@pytest.mark.parametrize("sym", list(S.PANEL))
def test_the_module_returns_the_phase0_horizons(sym: str) -> None:
    data = S.build(_series(), _sectors(), "source_adj_close")
    row = _row(data, sym)
    expected = MESURE["etfs"][sym]
    assert row["d"] == expected["d"]
    assert row["excluded_partial"] == expected["partial_last"]
    for h in ("day", "week", "month"):
        assert row["horizons"][h]["value"] == expected["perf"][h]["value"], (sym, h)
        assert row["horizons"][h]["ref_date"] == expected["perf"][h]["ref_date"]
    # Le gel est en `1y` : la borne d'un an manque, et c'est dit, pas raccourci.
    year = row["horizons"]["year"]
    assert year["value"] is None
    assert year["unavailable_reason"] == "window_starts_after_bound"
    assert year["missing_days"] == 2


def test_the_year_horizon_is_served_on_a_two_year_series() -> None:
    # Ce que `period="2y"` apporte : une séance au plus tard à la borne.
    series = _series()
    rows = series["XLK"]["rows"]
    series["XLK"]["rows"] = [{"Date": "2025-11-14T00:00:00-05:00", "Close": 100.0},
                             {"Date": "2025-11-17T00:00:00-05:00", "Close": 125.0}] + rows
    row = _row(S.build(series, _sectors(), "source_adj_close"), "XLK")
    year = row["horizons"]["year"]
    assert year["ref_date"] == "2025-11-17"
    d_close = next(c for d, c in GEL["etfs"]["XLK"]["rows"] if d == "2026-11-17")
    assert year["value"] == round(d_close / 125.0 - 1, 6)


def test_the_bijection_pairs_the_eleven_weights() -> None:
    data = S.build(_series(), _sectors(), "source_adj_close")
    assert data["pairing"]["unmatched_etfs"] == []
    assert data["pairing"]["unmatched_sectors"] == []
    for sym, key in MESURE["c4"]["pairs"].items():
        row = _row(data, sym)
        assert row["yahoo_sector_key"] == key
        assert row["yahoo_market_weight"] == GEL["sectors"][key]["market_weight"]
        assert row["yahoo_market_weight_unavailable_reason"] is None
    assert data["as_of"] == "2026-11-17"
    assert data["basis"] == S.BASIS and data["served"] == 11


def test_an_etf_listed_by_two_sectors_loses_its_weight_never_guessed() -> None:
    sectors = _sectors()
    sectors["energy"]["top_etfs"].append({"symbol": "XLK", "name": None, "kind": "etf"})
    data = S.build(_series(), sectors, "source_adj_close")
    xlk, xle = _row(data, "XLK"), _row(data, "XLE")
    assert xlk["yahoo_market_weight"] is None
    assert xlk["yahoo_market_weight_unavailable_reason"] == "not_in_a_single_yahoo_sector"
    # L'énergie liste désormais deux ETF du panel : XLE perd son poids aussi.
    assert xle["yahoo_market_weight"] is None
    assert "energy" in data["pairing"]["unmatched_sectors"]
    # La performance, elle, ne dépend pas de l'appariement.
    assert xlk["horizons"]["week"]["value"] is not None


def test_one_unreachable_sector_withholds_every_weight() -> None:
    sectors: dict[str, Any] = _sectors()
    sectors["utilities"] = None
    data = S.build(_series(), sectors, "source_adj_close")
    assert data["pairing"]["unreachable_sectors"] == ["utilities"]
    assert all(r["yahoo_market_weight"] is None for r in data["sectors"])
    assert {r["yahoo_market_weight_unavailable_reason"] for r in data["sectors"]} == {
        "yahoo_sector_unreachable"
    }


def test_a_missing_series_is_a_named_line_and_breaks_no_other() -> None:
    series = _series()
    series["XLRE"] = {"unavailable_reason": "yfinance_unreachable"}
    data = S.build(series, _sectors(), "source_adj_close")
    xlre = _row(data, "XLRE")
    assert xlre["served"] is False and xlre["unavailable_reason"] == "yfinance_unreachable"
    assert all(h["value"] is None for h in xlre["horizons"].values())
    assert data["served"] == 10 and data["as_of"] == "2026-11-17"


def test_different_d_dates_withhold_the_common_as_of() -> None:
    series = _series()
    series["XLE"]["rows"] = series["XLE"]["rows"][:-3]
    series["XLE"]["partial_last"] = None
    data = S.build(series, _sectors(), "source_adj_close")
    assert data["as_of"] is None
    assert data["as_of_unavailable_reason"] == "d_differs_between_etfs"


def test_an_unadjusted_close_withholds_the_return_label() -> None:
    data = S.build(_series(), _sectors(), "raw_close")
    assert data["basis"] is None
    assert data["basis_unavailable_reason"] == "close_basis_not_adjusted:raw_close"


def test_a_null_close_is_dropped_and_counted_never_zero() -> None:
    series = _series()
    series["XLB"]["rows"] = series["XLB"]["rows"] + [
        {"Date": "2026-11-19T00:00:00-05:00", "Close": None}
    ]
    row = _row(S.build(series, _sectors(), "source_adj_close"), "XLB")
    assert row["dropped_rows"] == 1


def test_month_bound_is_clamped_to_the_end_of_month() -> None:
    assert S.minus_months(date(2026, 3, 31), 1) == date(2026, 2, 28)
    assert S.minus_months(date(2024, 2, 29), 12) == date(2023, 2, 28)


def test_the_payload_stays_under_the_phase0_bound() -> None:
    data = S.build(_series(), _sectors(), "source_adj_close")
    size = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
    # C5 a borné à 8 Ko le bloc minimal ; les définitions servies ajoutent
    # moins d'un Ko et demi. Le plafond MCP est à 200 Ko.
    assert size < 12 * 1024, size


def test_no_judgement_word_enters_the_payload() -> None:
    text = json.dumps(S.build(_series(), _sectors(), "source_adj_close"), ensure_ascii=False).lower()
    for word in ("surperform", "sous-perform", "attractif", "cher", "surpond", "opportunit"):
        assert word not in text


# --- La route -----------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import SourceUnavailableError
    from app.routes import discovery as routes

    state: dict[str, Any] = {
        "asked": [], "down": set(), "in_flight": 0, "max_in_flight": 0,
    }
    sectors = _sectors()

    class _YF:
        async def get_history(self, symbol: str, period: str = "max", interval: str = "1d",
                              *, settled_day: date | None = None):
            state["asked"].append((symbol, period))
            if symbol in state["down"]:
                raise SourceUnavailableError("yfinance", "panne simulee")
            return _bars(symbol)

    class _Disc:
        async def get_sector(self, key: str):
            state["in_flight"] += 1
            state["max_in_flight"] = max(state["max_in_flight"], state["in_flight"])
            await asyncio.sleep(0)  # cède la main : deux appels en parallèle se chevaucheraient
            state["in_flight"] -= 1
            return sectors.get(key)

    app = FastAPI()
    app.include_router(routes.router)
    app.state.yfinance = _YF()
    app.state.yahoo_discovery = _Disc()
    c = TestClient(app)
    c.state = state  # type: ignore[attr-defined]
    return c


def test_the_route_reads_two_years_for_the_eleven_etfs(client) -> None:
    body = client.get("/api/v1/markets/sector-performance").json()
    assert body["source"] == "yfinance" and body["weight_source"] == "yahoo"
    assert sorted(client.state["asked"]) == sorted((s, "2y") for s in S.PANEL)
    assert body["adjustment_rule"]["default"] == "source_adj_close"
    assert body["data"]["basis"] == S.BASIS
    assert body["data"]["served"] == 11


def test_the_route_reads_the_yahoo_sectors_one_at_a_time(client) -> None:
    # D22-0 : à froid, onze lectures simultanées rendent 1 à 9 secteurs sur 11
    # (401), un par un 11 sur 11 cinq manches sur cinq.
    client.get("/api/v1/markets/sector-performance")
    assert client.state["max_in_flight"] == 1


def test_the_route_does_not_collide_with_a_sector_key(client) -> None:
    # `/markets/sectors/{key}` existe : la route vit à côté, pas dessous.
    assert client.get("/api/v1/markets/sectors/performance").status_code == 422


def test_the_route_names_a_silent_source(client) -> None:
    client.state["down"] = set(S.PANEL)
    body = client.get("/api/v1/markets/sector-performance").json()
    assert body["source"] == "none"
    assert body["unavailable_reason"] == "no_etf_series_served"
    assert body["data"]["served"] == 0

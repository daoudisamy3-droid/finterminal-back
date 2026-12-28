"""Lot 3-1b — les ratios MSCI et S&P servis : la lecture Yahoo, la route, l'outil.

Les entrées sont celles du gel du lot 3-0 (`docs/phase0/filtre-sectoriel.json`),
remises dans la forme que rend `YFinanceService` : états `{ligne: {période: v}}`,
bougies mensuelles `{"Date", "Close"}`, divisions datées à minuit à la place.
Attendu (`docs/phase0/filtre-sectoriel.md` §2.1) : TMDX 48,60 % de l'actif,
14,84 % de la capitalisation moyenne.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import shariah_ratios as SR

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
GEL = json.loads((PHASE0 / "filtre-sectoriel.json").read_text(encoding="utf-8"))
TODAY = date(2026, 12, 28)  # décembre n'est pas clos : fenêtre déc. 2023 - nov. 2026


def _statement(lines: dict, period: str) -> dict:
    """Une colonne du gel dans la forme `_df_to_dict` (lignes en index)."""
    return {line: {f"{period} 00:00:00": v} for line, v in lines.items()}


def _sources(symbol: str) -> dict:
    row = GEL["rows"][symbol]
    return {
        "balance": _statement(row["balance"], row["period"]),
        "income": _statement(row["income"], row["income_period"]),
        "history": [
            {"Date": f"{m}-01T00:00:00-05:00", "Close": c} for m, c in sorted(row["monthly_close"].items())
        ],
        "splits": {f"{d} 00:00:00-04:00": r for d, r in row["splits"].items()},
        "shares": row["shares"],
        "info": {"currency": row["currency"], "financialCurrency": row["info"]["financialCurrency"]},
    }


def _from_sources(symbol: str, **over) -> dict:
    kwargs = dict(_sources(symbol), today=TODAY)
    kwargs.update(over)
    return SR.from_sources(**kwargs)


# ------------------------------------------------------------ les conversions


def test_last_closed_month_steps_back_over_new_year():
    assert SR.last_closed_month(date(2026, 12, 28)) == "2026-11"
    assert SR.last_closed_month(date(2027, 1, 1)) == "2026-12"


def test_latest_period_is_the_last_one_carrying_a_value():
    statement = {
        "Total Debt": {"2025-12-31 00:00:00": 5.0, "2026-12-31 00:00:00": None},
        "Total Assets": {"2024-12-31 00:00:00": 9.0, "2026-12-31 00:00:00": float("nan")},
    }
    assert SR.latest_period(statement) == "2025-12-31 00:00:00"
    assert SR.latest_period({}) is None


def test_tmdx_redoes_the_phase0_table():
    out = _from_sources("TMDX")
    assert out["msci"]["ratios"]["total_debt"]["value_pct"] == pytest.approx(48.60, abs=0.005)
    assert out["sp"]["ratios"]["leverage"]["value_pct"] == pytest.approx(14.84, abs=0.005)
    assert out["fiscal_period"] == GEL["rows"]["TMDX"]["period"]
    assert out["sp"]["denominator"]["window_end"] == "2026-11"


@pytest.mark.parametrize("symbol", ["RIO", "EOG", "BSX", "MPWR"])
def test_the_served_shape_matches_the_pure_module_on_the_gel(symbol):
    row = GEL["rows"][symbol]
    expected = SR.shariah_ratios(
        balance=row["balance"], fiscal_period=row["period"], income=row["income"],
        income_period=row["income_period"], monthly_close=row["monthly_close"],
        shares=row["shares"], splits=row["splits"], quote_currency=row["currency"],
        financial_currency=row["info"]["financialCurrency"], last_closed_month="2026-11",
    )
    assert _from_sources(symbol) == expected


def test_a_split_dated_at_local_midnight_scales_like_its_day():
    # Une division du 10/06/2024 : les relevés d'actions du même jour sont déjà
    # à la nouvelle échelle, comme dans la sonde (jour `AAAA-MM-JJ` des deux côtés).
    src = _sources("TMDX")
    src["splits"] = {"2024-06-10 00:00:00-04:00": 2.0}
    pure = SR.shariah_ratios(
        balance=GEL["rows"]["TMDX"]["balance"], fiscal_period=GEL["rows"]["TMDX"]["period"],
        income=GEL["rows"]["TMDX"]["income"], income_period=GEL["rows"]["TMDX"]["income_period"],
        monthly_close=GEL["rows"]["TMDX"]["monthly_close"], shares=GEL["rows"]["TMDX"]["shares"],
        splits={"2024-06-10": 2.0}, quote_currency="USD", financial_currency="USD",
        last_closed_month="2026-11",
    )
    assert SR.from_sources(**src, today=TODAY) == pure


def test_income_falls_back_to_its_own_latest_year():
    src = _sources("EOG")
    src["income"] = _statement(GEL["rows"]["EOG"]["income"], "2024-12-31")
    out = SR.from_sources(**src, today=TODAY)
    assert out["interest_income_share"]["income_period"] == "2024-12-31"


def test_no_statement_is_null_with_the_lines_named_never_a_status():
    src = _sources("EOG")
    src["balance"], src["income"] = {}, {}
    out = SR.from_sources(**src, today=TODAY)
    assert out["fiscal_period"] is None
    assert out["msci"]["missing_inputs"] == ["Total Debt", SR.LINE_CASH, "Accounts Receivable", "Total Assets"]
    assert all(r["value_pct"] is None and r["reason"] == SR.INPUT_NOT_SERVED for r in out["msci"]["ratios"].values())
    assert out["interest_income_share"]["reason"] == SR.INTEREST_INCOME_NOT_SERVED


def test_a_missing_currency_names_itself():
    out = _from_sources("EOG", info={})
    assert out["sp"]["ratios"]["leverage"]["reason"] == SR.CURRENCY_UNKNOWN


# ------------------------------------------------------- la lecture des actions


class _NoCache:
    enabled = False

    def __init__(self):
        self.ttls = []

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        self.ttls.append((key, ttl))


def _shares_service(monkeypatch, series):
    from app.services import yfinance_service as yfs

    calls = {}

    class _T:
        def get_shares_full(self, start=None, end=None):
            calls["start"] = start
            return series

    monkeypatch.setattr(yfs.yf, "Ticker", lambda s, session=None: _T())
    cache = _NoCache()
    return yfs.YFinanceService(cache=cache), cache, calls


def test_get_shares_full_keeps_one_count_per_day_and_drops_nan(monkeypatch):
    import pandas as pd

    from app.config import CACHE_TTL

    series = pd.Series(
        [100.0, 101.0, float("nan"), 0.0, 102.0],
        index=pd.to_datetime(
            ["2023-01-04 05:00", "2023-01-04 21:00", "2023-02-01 05:00", "2023-02-15 05:00", "2023-03-02 05:00"]
        ).tz_localize("America/New_York"),
    )
    service, cache, calls = _shares_service(monkeypatch, series)
    out = asyncio.run(service.get_shares_full("TMDX"))
    assert out == {"2023-01-04": 101.0, "2023-03-02": 102.0}
    # 36 mois de fenêtre et le relevé qui la précède : au moins 48 mois lus.
    assert date.fromisoformat(calls["start"]) <= date.today().replace(year=date.today().year - 4)
    assert cache.ttls[0][0].endswith("TMDX") and cache.ttls[0][1] == CACHE_TTL["fundamentals"]


def test_no_shares_series_is_kept_ten_minutes_not_a_week(monkeypatch):
    from app.config import CACHE_TTL

    service, cache, _ = _shares_service(monkeypatch, None)
    assert asyncio.run(service.get_shares_full("TMDX")) == {}
    assert cache.ttls[0][1] == CACHE_TTL["input_unavailable"]


# ------------------------------------------------------------------ la route


class _Yahoo:
    def __init__(self, symbol):
        self.src = _sources(symbol)
        self.history_args = None

    async def get_balance_sheet(self, symbol, period="annual"):
        return self.src["balance"]

    async def get_financials(self, symbol, period="annual"):
        return self.src["income"]

    async def get_history(self, symbol, period="max", interval="1d", *, auto_adjust=True):
        self.history_args = (period, interval, auto_adjust)
        return self.src["history"]

    async def get_splits(self, symbol):
        return self.src["splits"]

    async def get_shares_full(self, symbol):
        return self.src["shares"]

    async def get_info(self, symbol):
        return self.src["info"]

    async def close(self):
        pass


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as test_client:
        yield test_client


def test_the_route_serves_tmdx(client, monkeypatch):
    import app.main as main_module
    from app.routes import shariah_ratios as route

    yahoo = _Yahoo("TMDX")
    main_module.app.state.yfinance = yahoo
    monkeypatch.setattr(route, "_today", lambda: TODAY)
    r = client.get("/api/v1/ticker/tmdx/shariah-ratios")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "yfinance" and body["family"] == "shariah_ratios" and body["symbol"] == "TMDX"
    assert body["data"]["msci"]["ratios"]["total_debt"]["value_pct"] == pytest.approx(48.60, abs=0.005)
    assert body["data"]["sp"]["ratios"]["leverage"]["value_pct"] == pytest.approx(14.84, abs=0.005)
    # Clôtures COTÉES (non ajustées des dividendes), mensuelles, assez loin pour 36 mois.
    assert yahoo.history_args == ("5y", "1mo", False)


def test_a_silent_yahoo_is_503_never_a_ratio(client):
    import app.main as main_module
    from app.exceptions import SourceUnavailableError

    class _Down(_Yahoo):
        async def get_balance_sheet(self, symbol, period="annual"):
            raise SourceUnavailableError("yfinance", "HTTP 503")

    main_module.app.state.yfinance = _Down("TMDX")
    assert client.get("/api/v1/ticker/TMDX/shariah-ratios").status_code == 503


def test_the_mcp_tool_relays_the_route():
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    tool = tools["ticker_shariah_ratios"]
    assert set(tool.inputSchema["properties"]) == {"symbol"}
    assert "MSCI" in tool.description and "S&P" in tool.description

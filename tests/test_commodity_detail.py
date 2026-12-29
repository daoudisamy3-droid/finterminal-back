"""R89-3b : la vue détaillée d'une matière première, quatre contrats sur neuf.

Mesures : `docs/phase0/detail-matiere.md` (R89-3). Les séances et le classeur
sont écrits ici à la main, en petit nombre, parce que chaque test vise UNE
règle : le panel épinglé, les cinq refus nommés sans lecture Yahoo, la base qui
nomme le contrat, la référence mensuelle servie comme un niveau et jamais comme
un rendement. La relecture sur les vraies séries est dans la PR.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest

from app.services import commodity_detail as D
from app.services import fx_detail, index_detail


def _bars(n: int = 400, start: date = date(2015, 1, 1)) -> list[dict[str, Any]]:
    out, day, i = [], start, 0
    while len(out) < n:
        if day.weekday() < 5:
            out.append({"date": day.isoformat(), "close": 60.0 + 0.05 * i})
            i += 1
        day += timedelta(days=1)
    return out


def _parsed() -> dict[str, Any]:
    """La forme de `pink_sheet.parse_workbook`, réduite aux neuf séries appariées."""
    def s(key: str, unit: str, first_year: int = 1960) -> dict[str, Any]:
        points = [{"period": f"{y}M{m:02d}", "value": 10.0 + y - first_year}
                  for y in range(first_year, 1963) for m in range(1, 13)]
        return {"key": key, "label": key.replace("_", " ").title(), "unit": unit, "points": points}

    keys = {v["pink_key"]: "($/mt)" for v in D.PANEL.values()}
    return {
        "updated_on": "December 02, 2026",
        "source_url": "https://example.invalid/CMO-Historical-Data-Monthly.xlsx",
        "series": {k: s(k, u) for k, u in keys.items()},
    }


# --- Le panel -------------------------------------------------------------------


def test_the_panel_is_the_nine_yahoo_contracts() -> None:
    """Épinglé à `YAHOO_COMMODITIES` : un contrat ajouté là doit casser ici, pas entrer en silence."""
    from app.services.yfinance_service import YFinanceService

    assert set(D.PANEL) == set(YFinanceService.YAHOO_COMMODITIES.values())


def test_four_are_served_five_are_refused_and_none_is_both() -> None:
    """R89-3 : Brent, cuivre, blé, maïs passent C0, C3, C6, C8 ; les cinq autres non."""
    assert set(D.SERVED) == {"BZ=F", "HG=F", "ZW=F", "ZC=F"}
    assert set(D.REFUSED) == {"CL=F", "NG=F", "GC=F", "SI=F", "PL=F"}
    assert set(D.SERVED) | set(D.REFUSED) == set(D.PANEL)


def test_the_pink_sheet_pairing_is_the_one_fixed_before_reading() -> None:
    from scripts.measure_detail_matiere import PANEL as MESURE

    assert {s: v["pink_key"] for s, v in D.PANEL.items()} == {s: k for s, (k, _) in MESURE.items()}


@pytest.mark.parametrize("ecrit, attendu", [
    ("BZ=F", "BZ=F"), ("bz", "BZ=F"), ("BRENT", "BZ=F"), (" corn ", "ZC=F"), ("pl=f", "PL=F"),
])
def test_a_symbol_is_read_in_its_usual_spellings(ecrit: str, attendu: str) -> None:
    assert D.normalise(ecrit) == attendu


def test_a_symbol_outside_the_nine_is_none() -> None:
    assert D.normalise("KC=F") is None and D.normalise("") is None


# --- Les refus -----------------------------------------------------------------------


def test_a_refused_contract_names_its_reasons_and_serves_no_daily_block() -> None:
    data = D.build("CL=F", None, None, D.reference_block("CL=F", _parsed()))
    assert data["detail_unavailable_reason"] == "refused_by_measure"
    assert data["refusal"]["reasons"] == ["round_trips", "non_positive_close"]
    assert "2008-09-22" in data["refusal"]["detail"] and "2020-04-20" in data["refusal"]["detail"]
    for key in ("level", "monthly_returns", "drawdown", "rolling_returns", "basis"):
        assert key not in data


def test_a_refused_contract_is_refused_even_when_bars_are_handed_over() -> None:
    """La règle de R89-3 ne cède pas à une série lisible : servir l'or serait servir C6 manqué."""
    data = D.build("GC=F", _bars(), None, D.reference_block("GC=F", _parsed()))
    assert data["refusal"]["reasons"] == ["no_trade_sessions"]
    assert "level" not in data


def test_round_trips_are_stated_never_explained() -> None:
    """Deux dates sur cinq ressemblent à des fins d'échéance, rapprochées de mémoire : rien ne les qualifie."""
    corps = json.dumps(D.REFUSED, ensure_ascii=False).lower()
    assert "échéance" not in corps and "expiry" not in corps


# --- La vue servie ---------------------------------------------------------------------


def test_the_basis_names_the_nearest_contract_without_splice() -> None:
    data = D.build("BZ=F", _bars(), None, D.reference_block("BZ=F", _parsed()))
    assert data["detail_unavailable_reason"] is None
    assert data["basis"] == D.BASIS_NEAREST
    assert "sans raccord" in data["basis"] and "roule ses contrats" in data["basis"]
    assert data["contract"] == "Brent, ICE"


@pytest.mark.parametrize("symbol", ["ZW=F", "ZC=F"])
def test_wheat_and_corn_say_chicago_never_the_export_price(symbol: str) -> None:
    """C4 : Chicago sous la référence à l'export de 9,2 et 11,5 % en médiane."""
    data = D.build(symbol, _bars(), None, D.reference_block(symbol, _parsed()))
    assert "Chicago" in data["basis"] and "ni le prix à l'export" in data["basis"]
    assert "golfe du Mexique" in data["reference_monthly_level"]["price"]


def test_the_daily_blocks_are_the_shared_engine_untouched() -> None:
    from app.services import market_detail

    data = D.build("HG=F", _bars(), None, D.reference_block("HG=F", _parsed()))
    c = market_detail.compute("HG=F", _bars(), None, D.SEASONALITY_NOTE)
    for key in ("level", "monthly_returns", "rolling_returns", "drawdown", "distribution"):
        assert data[key] == c[key]
    assert data["level"]["source"] == "yfinance"


def test_seasonality_cites_the_nine_contracts_actually_measured() -> None:
    note = D.build("BZ=F", _bars(), None, D.reference_block("BZ=F", _parsed()))["seasonality"]["note"]
    assert "neuf contrats" in note and "gaz naturel et le maïs" in note
    assert note not in (index_detail.SEASONALITY_NOTE, fx_detail.SEASONALITY_NOTE)


def test_a_silent_yahoo_keeps_the_reference_and_names_why() -> None:
    data = D.build("ZC=F", None, None, D.reference_block("ZC=F", _parsed()), "yfinance_unreachable")
    assert data["detail_unavailable_reason"] == "yfinance_unreachable"
    assert data["reference_monthly_level"]["unavailable_reason"] is None
    assert "level" not in data


# --- La référence mensuelle -------------------------------------------------------------


def test_the_reference_is_a_level_never_a_return_nor_a_drawdown() -> None:
    """C5 : une moyenne mensuelle lisse les rendements ; elle ne sert donc qu'un niveau."""
    block = D.reference_block("BZ=F", _parsed())
    assert block["source"] == "world_bank" and block["frequency"] == "monthly"
    assert block["points"][0] == ["1960-01", 10.0]
    assert block["n"] == 36 and block["unit"] == "($/mt)"
    assert block["vintage"] == "December 02, 2026"
    assert "ni rendement ni baisse" in block["definition"]
    for key in ("returns", "monthly_returns", "drawdown", "rolling_returns"):
        assert key not in block


def test_the_reference_is_never_spliced_into_the_daily_series() -> None:
    data = D.build("BZ=F", _bars(), None, D.reference_block("BZ=F", _parsed()))
    assert data["level"]["first"] == "2015-01-30"
    assert "jamais raccordée" in data["reference_monthly_level"]["definition"]


def test_a_silent_world_bank_is_named_not_filled() -> None:
    block = D.reference_block("GC=F", None, "http_503")
    assert block["points"] == [] and block["unavailable_reason"] == "http_503"
    assert D.reference_block("GC=F", {"series": {}})["unavailable_reason"] == "series_missing"


def test_no_judgement_word_enters_the_payload() -> None:
    for symbol in D.PANEL:
        corps = json.dumps(
            D.build(symbol, _bars(), None, D.reference_block(symbol, _parsed())), ensure_ascii=False
        ).lower()
        for mot in ("acheter", "vendre", "recommand", "surperform", "sous-évalu",
                    "opportunit", "extrême", "signal"):
            assert mot not in corps, (symbol, mot)


# --- La route -----------------------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes import discovery as routes

    state: dict[str, Any] = {"asked": [], "yahoo_down": False, "pink_down": False}

    class _Yf:
        async def get_history(self, symbol, period="max", **_):
            state["asked"].append(symbol)
            if state["yahoo_down"]:
                from app.exceptions import SourceUnavailableError
                raise SourceUnavailableError("yfinance", "muet")
            return _bars()

    class _Wb:
        async def get_pink_sheet(self):
            return (None, "http_503") if state["pink_down"] else (_parsed(), None)

    app = FastAPI()
    app.include_router(routes.router)
    app.state.yfinance = _Yf()
    app.state.worldbank = _Wb()
    c = TestClient(app)
    c.state = state  # type: ignore[attr-defined]
    return c


def test_a_served_contract_says_yfinance_and_carries_the_reference(client) -> None:
    body = client.get("/api/v1/markets/commodities/BZ").json()
    assert body["source"] == "yfinance"
    assert body["data"]["symbol"] == "BZ=F"
    assert body["data"]["reference_monthly_level"]["source"] == "world_bank"
    assert client.state["asked"] == ["BZ=F"]


def test_a_refused_contract_never_reads_yahoo_and_says_world_bank(client) -> None:
    body = client.get("/api/v1/markets/commodities/NG=F").json()
    assert body["source"] == "world_bank"
    assert body["data"]["refusal"]["reasons"] == ["round_trips"]
    assert client.state["asked"] == []


def test_a_silent_yahoo_on_a_served_contract_falls_back_to_the_reference_named(client) -> None:
    client.state["yahoo_down"] = True
    body = client.get("/api/v1/markets/commodities/HG=F").json()
    assert body["source"] == "world_bank"
    assert body["data"]["detail_unavailable_reason"] == "yfinance_unreachable"


def test_both_silent_is_none_with_both_reasons(client) -> None:
    client.state["yahoo_down"] = client.state["pink_down"] = True
    body = client.get("/api/v1/markets/commodities/ZW=F").json()
    assert body["source"] == "none" and body["data"] is None
    assert body["unavailable_reason"] == "yfinance_unreachable"
    assert body["reference_unavailable_reason"] == "http_503"


def test_a_contract_outside_the_nine_is_refused_before_any_read(client) -> None:
    response = client.get("/api/v1/markets/commodities/KC=F")
    assert response.status_code == 422
    assert response.json()["detail"]["error"] == "unknown_commodity"
    assert response.json()["detail"]["valid_symbols"] == list(D.PANEL)
    assert client.state["asked"] == []


# --- L'outil MCP ---------------------------------------------------------------------------


def _tool():
    import asyncio

    from app.mcp_server import build_server

    return {t.name: t for t in asyncio.run(build_server().list_tools())}["markets_commodity_detail"]


def test_the_mcp_enum_is_the_panel_itself() -> None:
    assert set(_tool().inputSchema["properties"]["symbol"]["enum"]) == set(D.PANEL)


def test_the_mcp_description_names_the_basis_the_refusals_and_the_level_only_reference() -> None:
    d = _tool().description
    assert "sans raccord" in d and "Chicago" in d
    assert "refused_by_measure" in d and "refusal" in d
    assert "Un niveau seulement" in d and "jamais raccordée" in d

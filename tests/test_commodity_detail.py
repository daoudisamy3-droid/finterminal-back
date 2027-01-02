"""R89-3b puis R89-3d : la vue détaillée d'une matière première, les neuf contrats.

Mesures : `docs/phase0/detail-matiere.md` (R89-3) et
`docs/phase0/echeances-seances-sans-echange.md` (R89-3c). Les séances et le
classeur sont écrits ici à la main, en petit nombre, parce que chaque test vise
UNE règle : le panel épinglé, la base qui nomme le contrat, les allers-retours
nommés et qualifiés seulement là où le règlement le dit, la clôture négative
nommée, les séances sans échange servies comme une information, la référence
mensuelle servie comme un niveau et jamais comme un rendement. La relecture sur
les vraies séries est dans la PR.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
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


def _ohlc(bars: list[dict[str, Any]], flat_every: int = 0) -> list[dict[str, Any]]:
    """La forme servie par `get_history` (clés en capitales), une barre plate toutes les `flat_every`."""
    out = []
    for k, b in enumerate(bars):
        c = b["close"]
        flat = flat_every and k % flat_every == 0
        out.append({
            "Date": b["date"], "Open": c if flat else c - 0.5, "High": c if flat else c + 1.0,
            "Low": c if flat else c - 1.0, "Close": c, "Volume": 0 if flat else 100,
        })
    return out


def _with_jump(symbol_day: str, up: float, back: float, n: int = 400) -> list[dict[str, Any]]:
    """Des séances dont celle de `symbol_day` saute de `up` puis la suivante de `back` (fractions)."""
    bars = _bars(n, start=date.fromisoformat(symbol_day) - timedelta(days=200))
    k = next(i for i, b in enumerate(bars) if b["date"] == symbol_day)
    before = bars[k - 1]["close"]
    bars[k]["close"] = before * (1 + up)
    bars[k + 1]["close"] = bars[k]["close"] * (1 + back)
    for b in bars[k + 2:]:
        b["close"] = bars[k + 1]["close"]
    return bars


def _parsed() -> dict[str, Any]:
    """La forme de `pink_sheet.parse_workbook`, réduite aux neuf séries appariées."""
    def s(key: str, unit: str, first_year: int = 1960) -> dict[str, Any]:
        points = [{"period": f"{y}M{m:02d}", "value": 10.0 + y - first_year}
                  for y in range(first_year, 1963) for m in range(1, 13)]
        return {"key": key, "label": key.replace("_", " ").title(), "unit": unit, "points": points}

    keys = {v["pink_key"]: "($/mt)" for v in D.PANEL.values() if v["pink_key"]}
    return {
        "updated_on": "December 02, 2026",
        "source_url": "https://example.invalid/CMO-Historical-Data-Monthly.xlsx",
        "series": {k: s(k, u) for k, u in keys.items()},
    }


# --- Le panel -------------------------------------------------------------------


def test_the_first_nine_are_the_yahoo_cards() -> None:
    """Épinglé à `YAHOO_COMMODITIES` : un contrat ajouté là doit casser ici, pas entrer en silence."""
    from app.services.yfinance_service import YFinanceService

    assert set(D.FIRST_NINE) == set(YFinanceService.YAHOO_COMMODITIES.values())


def _r159() -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    return json.loads((root / "docs/phase0/p22-contrats-yahoo.json").read_text("utf-8"))


def test_the_others_are_exactly_the_contracts_r159_read() -> None:
    """R164 : les symboles continus retenus par R159, les bovins d'engraissement lus à côté, cacao et coton."""
    lus = {c["symbole"] for m in _r159()["matieres"] for c in m["candidats"]}
    assert set(D.PANEL) - set(D.FIRST_NINE) == lus


def test_every_contract_is_served_or_named_without_continuous_series() -> None:
    """R89-3c : les cinq refus de R89-3 tombent ; R164 : cacao et coton sans série continue, nommés."""
    assert set(D.SERVED) | set(D.NO_CONTINUOUS) == set(D.PANEL)
    assert not set(D.SERVED) & set(D.NO_CONTINUOUS)
    gel = {m["symbole_retenu"] for m in _r159()["matieres"] if m["symbole_retenu"]}
    assert gel <= set(D.SERVED) and not gel & set(D.NO_CONTINUOUS)
    assert not hasattr(D, "REFUSED")


def test_the_pink_sheet_pairing_is_the_one_fixed_before_reading() -> None:
    from scripts.measure_detail_matiere import PANEL as MESURE

    assert {s: D.PANEL[s]["pink_key"] for s in D.FIRST_NINE} == {s: k for s, (k, _) in MESURE.items()}


def test_an_unpaired_contract_says_why_and_never_borrows_a_neighbour() -> None:
    assert {s for s, v in D.PANEL.items() if v["pink_key"] is None} == set(D.NOT_PAIRED)
    block = D.reference_block("LE=F", _parsed())
    assert block["key"] is None and block["points"] == []
    assert block["unavailable_reason"] == "not_paired" and "animal vivant" in block["not_paired"]


def test_a_new_pairing_names_where_the_price_is_and_that_the_gap_is_not_measured() -> None:
    nouveaux = [s for s in D.PANEL if s not in D.FIRST_NINE and D.PANEL[s]["pink_key"]]
    for s in nouveaux:
        assert "écart au contrat non mesuré" in D.reference_block(s, _parsed())["price"], s
    assert "LME" in D.reference_block("ALI=F", _parsed())["price"]


@pytest.mark.parametrize("ecrit, attendu", [
    ("BZ=F", "BZ=F"), ("bz", "BZ=F"), ("BRENT", "BZ=F"), (" corn ", "ZC=F"), ("pl=f", "PL=F"),
])
def test_a_symbol_is_read_in_its_usual_spellings(ecrit: str, attendu: str) -> None:
    assert D.normalise(ecrit) == attendu


def test_a_symbol_outside_the_panel_is_none() -> None:
    assert D.normalise("OJ=F") is None and D.normalise("") is None
    assert D.normalise("ali") == "ALI=F" and D.normalise("TTF") == "TTF=F" and D.normalise("cocoa") == "CC=F"


# --- Les allers-retours (R89-3c, E1 à E4) ------------------------------------------------


def _trips(symbol: str, bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    data = D.build(symbol, bars, None, D.reference_block(symbol, _parsed()))
    return data["round_trips"]["events"]


def test_a_round_trip_is_named_with_its_date_and_both_moves_and_never_cut() -> None:
    bars = _with_jump("2019-06-12", 0.20, -0.16)
    data = D.build("BZ=F", bars, None, D.reference_block("BZ=F", _parsed()))
    (event,) = data["round_trips"]["events"]
    assert event["date"] == "2019-06-12"
    assert event["move_pct"] == 20.0 and event["next_move_pct"] == -16.0
    assert event["expiry"] is None
    # Servi tel quel : la séance du saut reste dans le moteur.
    assert data["sessions"] == len(bars) and data["dropped_rows"] == 0


def test_a_jump_that_stays_is_not_a_round_trip() -> None:
    """Seuils de R89-3 : au-delà de 15 %, et la séance suivante en efface au moins 80 %."""
    assert _trips("BZ=F", _with_jump("2019-06-12", 0.20, -0.05)) == []
    assert _trips("BZ=F", _with_jump("2019-06-12", 0.14, -0.12)) == []


@pytest.mark.parametrize("symbol, day, rule", [
    ("CL=F", "2008-09-22", "200102.F"),
    ("NG=F", "2022-01-27", "220102.F"),
])
def test_only_the_two_measured_on_the_last_trading_day_are_qualified(symbol: str, day: str, rule: str) -> None:
    (event,) = _trips(symbol, _with_jump(day, 0.30, -0.22))
    assert event["expiry"]["qualification"] == "fin d'échéance"
    assert rule in event["expiry"]["rule"]
    assert event["expiry"]["source"] == "docs/sources/cme-fin-de-cotation-2026-12-29.md"


@pytest.mark.parametrize("symbol, day", [
    ("NG=F", "2018-11-14"), ("NG=F", "2022-02-02"), ("PL=F", "2000-04-25"),
])
def test_the_three_unexplained_round_trips_are_named_without_qualification(symbol: str, day: str) -> None:
    (event,) = _trips(symbol, _with_jump(day, 0.30, -0.22))
    assert event["expiry"] is None
    assert "non qualifié" in event["note"]


def test_the_same_date_on_another_contract_is_not_qualified() -> None:
    """La qualification est un couple (contrat, date) lu dans un règlement, pas une date."""
    (event,) = _trips("BZ=F", _with_jump("2008-09-22", 0.30, -0.22))
    assert event["expiry"] is None and event["note"] is None


def test_the_qualified_dates_are_exactly_those_measured_at_distance_zero() -> None:
    """E1 : « fin d'échéance » si et seulement si le saut tombe LE jour de la fin de cotation."""
    gel = json.loads(
        (Path(__file__).resolve().parents[1] / "docs/phase0/echeances-sans-echange-gel.json").read_text("utf-8")
    )
    zero = {(s, t["date"]) for s, v in gel["symbols"].items() for t in v["round_trips"] if t["sessions_from_it"] == 0}
    other = {(s, t["date"]) for s, v in gel["symbols"].items() for t in v["round_trips"] if t["sessions_from_it"] != 0}
    assert set(D.EXPIRY) == zero
    assert set(D.UNQUALIFIED) == other


# --- La clôture négative, les séances sans échange ---------------------------------------


def test_a_negative_close_is_named_and_the_drawdown_is_computed_without_it() -> None:
    from app.services import market_detail

    bars = _bars()
    bars[200]["close"] = -37.63
    data = D.build("CL=F", bars, None, D.reference_block("CL=F", _parsed()))
    assert data["non_positive_closes"]["sessions"] == [{"date": bars[200]["date"], "close": -37.63}]
    assert "sans elle" in data["non_positive_closes"]["rule"]
    assert data["dropped_rows"] == 1
    sans = market_detail.compute("CL=F", bars[:200] + bars[201:], None, D.SEASONALITY_NOTE)
    assert data["drawdown"] == sans["drawdown"]


def test_no_negative_close_is_an_empty_list() -> None:
    data = D.build("CL=F", _bars(), None, D.reference_block("CL=F", _parsed()))
    assert data["non_positive_closes"]["sessions"] == []


@pytest.mark.parametrize("symbol", ["GC=F", "SI=F", "PL=F"])
def test_the_metals_serve_their_no_trade_share_by_year_as_information(symbol: str) -> None:
    bars = _ohlc(_bars(), flat_every=4)
    data = D.build(symbol, bars, None, D.reference_block(symbol, _parsed()))
    block = data["no_trade_sessions"]
    assert block["unavailable_reason"] is None
    years = {r["year"]: r for r in block["by_year"]}
    assert sum(r["sessions"] for r in years.values()) == len(bars)
    assert sum(r["flat"] for r in years.values()) == 100
    assert years[2015]["share_pct"] == round(years[2015]["flat"] / years[2015]["sessions"] * 100, 2)
    assert "pas un refus" in block["definition"]
    assert "répètent la clôture de la veille" in block["measured"]
    # Une information : le moteur garde chaque séance.
    assert data["sessions"] == len(bars)


def test_the_no_trade_block_names_missing_bars_rather_than_counting_zero() -> None:
    """Sans ouverture ni extrêmes, compter 0 barre plate serait fabriquer une mesure."""
    block = D.build("GC=F", _bars(), None, D.reference_block("GC=F", _parsed()))["no_trade_sessions"]
    assert block["by_year"] == [] and block["unavailable_reason"] == "ohlc_missing"


@pytest.mark.parametrize("symbol", ["BZ=F", "HG=F", "ZW=F", "ZC=F", "CL=F", "NG=F"])
def test_the_no_trade_share_is_only_served_where_it_was_measured(symbol: str) -> None:
    data = D.build(symbol, _ohlc(_bars(), 4), None, D.reference_block(symbol, _parsed()))
    assert data["no_trade_sessions"] is None


def test_the_gas_basis_weighs_the_contract_changes() -> None:
    """E2 : 20 des 35 sauts au-delà de 15 % sont des changements de contrat, ×6 leur part."""
    basis = D.build("NG=F", _bars(), None, D.reference_block("NG=F", _parsed()))["basis"]
    assert "20 des 35" in basis and "sans raccord" in basis


@pytest.mark.parametrize("symbol, exchange", [
    ("CL=F", "NYMEX"), ("NG=F", "NYMEX"), ("PL=F", "NYMEX"), ("GC=F", "COMEX"), ("SI=F", "COMEX"),
])
def test_the_five_reopened_name_their_contract(symbol: str, exchange: str) -> None:
    data = D.build(symbol, _bars(), None, D.reference_block(symbol, _parsed()))
    assert data["detail_unavailable_reason"] is None
    assert exchange in data["contract"]
    assert "refusal" not in data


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


@pytest.mark.parametrize("symbol", ["NG=F", "CL", "GOLD", "SI=F", "platinum"])
def test_the_five_reopened_now_read_yahoo_and_say_yfinance(client, symbol: str) -> None:
    body = client.get(f"/api/v1/markets/commodities/{symbol}").json()
    assert body["source"] == "yfinance"
    assert body["data"]["detail_unavailable_reason"] is None
    assert client.state["asked"] == [D.normalise(symbol)]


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
    response = client.get("/api/v1/markets/commodities/OJ=F")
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


def test_the_mcp_description_names_the_basis_the_new_mentions_and_the_level_only_reference() -> None:
    d = _tool().description
    assert "sans raccord" in d and "Chicago" in d
    assert "refused_by_measure" not in d and "refusés" not in d
    assert "round_trips" in d and "fin d'échéance" in d
    assert "non_positive_closes" in d and "no_trade_sessions" in d
    assert "Un niveau seulement" in d and "jamais raccordée" in d


def test_the_mcp_symbol_field_no_longer_announces_refusals() -> None:
    field = _tool().inputSchema["properties"]["symbol"]["description"]
    assert "refus" not in field


# --- R164 : les douze contrats de R159 ------------------------------------------------------


@pytest.mark.parametrize("symbol", ["CC=F", "CT=F"])
def test_cocoa_and_cotton_read_nothing_from_yahoo_and_serve_the_reference_alone(client, symbol: str) -> None:
    """R159 : aucune série continue ; une série fabriquée d'échéances enchaînées n'est pas servie."""
    body = client.get(f"/api/v1/markets/commodities/{symbol.removesuffix('=F')}").json()
    assert client.state["asked"] == []
    assert body["source"] == "world_bank"
    data = body["data"]
    assert data["detail_unavailable_reason"] == "no_continuous_series"
    assert "level" not in data and "round_trips" not in data
    assert "échéances datées servent" in data["dated_contracts"]["measured"]
    assert data["reference_monthly_level"]["unavailable_reason"] is None


@pytest.mark.parametrize("symbol", ["TTF=F", "PA=F", "ALI=F", "ZS=F", "ZR=F", "SB=F", "KC=F",
                                    "ZL=F", "LE=F", "GF=F", "HE=F"])
def test_the_eleven_continuous_are_read_from_yahoo_and_served(client, symbol: str) -> None:
    body = client.get(f"/api/v1/markets/commodities/{symbol}").json()
    assert body["source"] == "yfinance" and client.state["asked"] == [symbol]
    assert body["data"]["detail_unavailable_reason"] is None
    assert body["data"]["no_trade_sessions"] is None


def test_an_unpaired_contract_with_yahoo_silent_is_none_with_both_reasons(client) -> None:
    client.state["yahoo_down"] = True
    body = client.get("/api/v1/markets/commodities/HE=F").json()
    assert body["source"] == "none"
    assert body["reference_unavailable_reason"] == "not_paired"


def test_the_jump_count_in_each_new_basis_is_the_one_r159_measured() -> None:
    sauts = {c["symbole"]: len(c["sauts_10_pct_5_ans"]) for m in _r159()["matieres"] for c in m["candidats"]}
    for s in set(D.SERVED) - set(D.FIRST_NINE):
        assert f"Mesuré le 2027-01-02 : {sauts[s]} séance" in D.SERVED[s]["basis"], s
        assert "sans raccord" in D.SERVED[s]["basis"]


def test_a_round_trip_on_a_new_contract_is_named_unqualified_never_silent() -> None:
    (event,) = _trips("HE=F", _with_jump("2019-06-12", 0.30, -0.22))
    assert event["expiry"] is None and event["note"] == D.ROUND_TRIP_UNREAD


def test_a_new_contract_does_not_borrow_the_seasonality_test_of_the_nine() -> None:
    note = D.build("SB=F", _bars(), None, D.reference_block("SB=F", _parsed()))["seasonality"]["note"]
    assert note == D.SEASONALITY_NOTE_UNTESTED and "neuf contrats" not in note


def test_the_r164_measure_passed_on_the_real_series_under_the_cap() -> None:
    """Gel de `python -m scripts.measure_r164_contrats_servis --freeze` : C1 à C5, au format servi."""
    gel = json.loads(
        (Path(__file__).resolve().parents[1] / "docs/phase0/r164-contrats-servis.json").read_text("utf-8")
    )
    assert gel["passe"] is True
    assert {s["symbol"] for s in gel["symboles"]} == set(D.PANEL) - set(D.FIRST_NINE)
    assert max(s.get("bytes", 0) for s in gel["symboles"]) <= gel["plafond_octets"] == 204_800

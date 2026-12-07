"""R31-1 — la fiche synthèse : 26 chiffres choisis, jamais recalculés.

Les corps ci-dessous ont la FORME des réponses relevées au MCP de production
le 2026-11-17 (`ticker_quality('TTAN', years=1)`, `ticker_ratios('NVO')`,
`ticker_volatility('TTAN')`) et les VALEURS du gel de la Phase 0
(`docs/phase0/fiche-synthese-gel.json`). Aucun réseau.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import tear_sheet
from app.services.tear_sheet import RUBRICS, compose

GEL = json.loads(
    (Path(__file__).resolve().parents[1] / "docs/phase0/fiche-synthese-gel.json")
    .read_text(encoding="utf-8")
)["rows"]


def ok(body):
    return {"http_status": 200, "body": body}


def scored(value, status="computed", reason=None, missing=()):
    return {"value": value, "status": status, "reason": reason,
            "missing_inputs": list(missing)}


def eog() -> dict:
    """EOG : profil FMP (liste), ratios yfinance, régression quotidienne."""
    return {
        "ticker_profile": ok({"source": "fmp", "data": [{
            "companyName": "EOG Resources, Inc.", "sector": "Energy",
            "country": "US", "currency": "USD", "exchange": "NYSE",
            "price": 158.32, "mktCap": 82086422344, "beta": 0.269,
        }]}),
        "ticker_quote": ok({"source": "yfinance", "data": [{
            "price": 155.47, "marketCap": 80608739328, "yearHigh": 165.93,
            "yearLow": 101.59, "priced_at": "2026-11-16T21:00:00Z",
            "market_state": "CLOSED",
        }]}),
        "ticker_ratios": ok({"source": "yfinance", "data": {
            "trailingPE": 10.221565, "forwardPE": 9.180618,
            "priceToBook": 2.4420395, "enterpriseToEbitda": 5.176,
            "dividendYield": 2.83, "beta": 0.269,
        }}),
        "ticker_quality": ok({"source": "edgar", "data": {
            "currency": "USD",
            "years": [{
                "fiscal_year": 2025,
                "roic": scored(0.14540493330226098),
                "piotroski": {**scored(3, "partial"), "score": 3,
                              "criteria_evaluated": 7, "criteria_total": 9},
                "altman": {"z": scored(None, "not_applicable", "x"),
                           "z_double_prime": scored(None, "missing_inputs", None,
                                                    ["liabilities[2025]"])},
                "solvency": {
                    "interest_coverage": scored(27.170212765957448),
                    "net_debt_to_ebitda": scored(0.41858749769500275),
                },
            }],
        }}),
        "ticker_volatility": ok({"source": "yfinance", "data": {
            "currency": "USD",
            "garch": {"volatility": {"annualized_pct": 32.32426668789421},
                      "degraded_reason": None},
        }}),
        "ticker_risk_metrics": ok({"source": "yfinance", "data": {
            "benchmark": {"symbol": "^GSPC", "close_time_mismatch": False},
            "drawdown": {"max_drawdown_pct": -77.1317198791789,
                         "unavailable_reason": None},
            "regression": {
                "daily": {"beta": {"value": 0.5270692029392497,
                                   "unavailable_reason": None}},
                "weekly": {"beta": {"value": 0.61, "unavailable_reason": None}},
                "unavailable_reason": None,
            },
        }}),
        "ticker_price_target": ok({"source": "yfinance", "data": [{
            "targetConsensus": 168.17241, "numberOfAnalystOpinions": 29,
        }]}),
        "ticker_holders": ok({"source": "sec_bulk", "data": {
            "aggregate": {"institutional_ownership_pct": 97.773004,
                          # D97 : relevé Yahoo du 2026-12-05.
                          "insiders_ownership_pct": 0.285,
                          "insiders_ownership_unavailable_reason": None,
                          "sources": {"institutional_ownership_pct": "yfinance",
                                      "insiders_ownership_pct": "yfinance"}},
        }}),
    }


def concept(sheet, name):
    for rubric in sheet["rubrics"].values():
        if name in rubric:
            return rubric[name]
    raise KeyError(name)


def test_the_sheet_has_six_rubrics_and_the_26_concepts_of_the_protocol():
    sheet = compose("EOG", eog())
    assert list(sheet["rubrics"]) == list(RUBRICS)
    assert sum(len(r) for r in sheet["rubrics"].values()) == 26
    assert sheet["coverage"] == {"concepts": 26, "served": 25, "null": 1}


def test_eog_values_are_the_frozen_phase0_values_with_their_paths():
    """Rejoue le gel : même valeur, même outil, même chemin, concept par concept."""
    sheet = compose("EOG", eog())
    gel = GEL["EOG"]["concepts"]
    renamed = {"volatility": "volatility_1y"}
    for rubric in sheet["rubrics"].values():
        for name, entry in rubric.items():
            if name == "insiders_pct":
                # D97 : le gel de R31-0 le lisait dans le profil, où FMP ne le
                # sert pas (null sur 9 titres américains sur 9). Il vient
                # désormais de `ticker_holders` : décision, pas un compteur.
                continue
            frozen = gel[renamed.get(name, name)]
            assert entry["value"] == frozen["value"], name
            assert entry["tool"] == frozen["tool"], name
            if frozen["value"] is not None:
                assert entry["path"] == frozen["path"], name


def test_price_and_market_cap_come_from_the_quote_never_from_the_profile():
    sheet = compose("EOG", eog())
    price = concept(sheet, "price")
    assert price["value"] == 155.47  # le profil FMP sert 158,32 (+1,83 %)
    assert price["tool"] == "ticker_quote"
    assert price["priced_at"] == "2026-11-16T21:00:00Z"
    assert concept(sheet, "market_cap")["value"] == 80608739328


def test_beta_comes_from_risk_metrics_with_its_index_never_from_ratios():
    beta = concept(compose("EOG", eog()), "beta")
    assert beta["value"] == 0.5270692029392497  # ratios et profil : 0,269
    assert (beta["benchmark"], beta["frequency"]) == ("^GSPC", "daily")


def test_beta_switches_to_weekly_when_closes_are_not_synchronous():
    relayed = eog()
    relayed["ticker_risk_metrics"]["body"]["data"]["benchmark"] = {
        "symbol": "^FTSE", "close_time_mismatch": True,
    }
    beta = concept(compose("RIO", relayed), "beta")
    assert beta["value"] == 0.61
    assert beta["frequency"] == "weekly"
    assert beta["path"] == "data.regression.weekly.beta.value"


def test_the_volatility_says_it_is_a_garch_not_a_realised_year():
    vol = concept(compose("EOG", eog()), "volatility")
    assert vol["nature"] == "garch_1_1_one_day_annualized"
    assert vol["value"] == pytest.approx(32.32426668789421)


def test_a_null_quality_score_relays_the_reason_of_the_tool():
    sheet = compose("EOG", eog())
    z = concept(sheet, "altman_z")
    assert z["value"] is None
    assert z["unavailable_reason"] == "missing_inputs"
    assert z["missing_inputs"] == ["liabilities[2025]"]
    assert z["variant"] == "z_double_prime"
    piotroski = concept(sheet, "piotroski")
    assert (piotroski["value"], piotroski["criteria_evaluated"]) == (3, 7)


def test_zero_is_a_value_not_an_absence():
    relayed = eog()
    relayed["ticker_ratios"]["body"]["data"]["dividendYield"] = 0  # TTAN
    dy = concept(compose("TTAN", relayed), "dividend_yield")
    assert dy["value"] == 0
    assert dy["unavailable_reason"] is None


def test_nvo_ratios_withheld_by_the_currency_guard_say_why():
    relayed = eog()
    relayed["ticker_ratios"] = ok({"source": "yfinance", "data": {
        "trailingPE": None, "forwardPE": None, "priceToBook": None,
        "enterpriseToEbitda": None, "dividendYield": None, "beta": 0.368,
        "currency_check": {
            "withheld": ["trailingPE", "forwardPE", "priceToBook",
                         "enterpriseToEbitda", "dividendYield"],
            "reason": "quote_and_financial_currency_differ",
        },
    }})
    sheet = compose("NVO", relayed)
    for name in RUBRICS["valuation"]:
        entry = concept(sheet, name)
        assert entry["value"] is None
        assert entry["unavailable_reason"] == "quote_and_financial_currency_differ"


@pytest.mark.parametrize("ebitda", [-57_892_000, 0])
def test_d93_a_multiple_on_a_non_positive_ebitda_is_withheld(ebitda):
    """TTAN au 05/12 : -121,06 servi pour un EBITDA de -57,9 M $."""
    relayed = eog()
    data = relayed["ticker_ratios"]["body"]["data"]
    data["enterpriseToEbitda"] = -121.06
    data["amounts"] = {"ebitda": ebitda}
    sheet = compose("TTAN", relayed)
    entry = concept(sheet, "ev_ebitda")
    assert entry["value"] is None
    assert entry["unavailable_reason"] == "non_positive_ebitda"
    assert sheet["shape_version"] == 6  # D133 : base du plus haut / bas d'un an
    # La réponse relayée n'est pas réécrite.
    assert data["enterpriseToEbitda"] == -121.06


@pytest.mark.parametrize("amounts", [None, {"ebitda": None}, {"ebitda": 5_000}])
def test_d93_without_a_served_negative_ebitda_the_multiple_stays(amounts):
    relayed = eog()
    data = relayed["ticker_ratios"]["body"]["data"]
    data["enterpriseToEbitda"] = -3.2
    if amounts is not None:
        data["amounts"] = amounts
    assert concept(compose("EOG", relayed), "ev_ebitda")["value"] == -3.2


def test_d93_the_currency_guard_keeps_its_own_reason():
    relayed = eog()
    data = relayed["ticker_ratios"]["body"]["data"]
    data["enterpriseToEbitda"] = None
    data["amounts"] = {"ebitda": -1}
    data["currency_check"] = {"withheld": ["enterpriseToEbitda"],
                              "reason": "quote_and_financial_currency_differ"}
    entry = concept(compose("X", relayed), "ev_ebitda")
    assert entry["unavailable_reason"] == "quote_and_financial_currency_differ"


def _without_pe(**fields):
    relayed = eog()
    data = relayed["ticker_ratios"]["body"]["data"]
    del data["trailingPE"]  # yfinance n'envoie pas la clé (TTAN au 05/12)
    data.update(fields)
    return concept(compose("TTAN", relayed), "pe_trailing")


@pytest.mark.parametrize("margin", [-0.1108, 0])
def test_d95_an_absent_pe_on_a_non_positive_margin_says_so(margin):
    entry = _without_pe(profitMargins=margin)
    assert entry["value"] is None
    assert entry["unavailable_reason"] == "non_positive_earnings"


@pytest.mark.parametrize("fields", [{}, {"profitMargins": None}, {"profitMargins": 0.2}])
def test_d95_without_a_proven_loss_the_reason_does_not_change(fields):
    assert _without_pe(**fields)["unavailable_reason"] == "not_served_by_source"


def test_d95_a_served_pe_stays_and_the_other_multiples_are_not_explained_by_it():
    relayed = eog()
    data = relayed["ticker_ratios"]["body"]["data"]
    data["profitMargins"] = -0.1
    del data["forwardPE"]
    sheet = compose("EOG", relayed)
    assert concept(sheet, "pe_trailing")["value"] == 10.221565
    assert concept(sheet, "pe_forward")["unavailable_reason"] == "not_served_by_source"


def test_d95_the_currency_guard_keeps_its_own_reason():
    entry = _without_pe(profitMargins=-0.1, currency_check={
        "withheld": ["trailingPE"], "reason": "quote_and_financial_currency_differ"})
    assert entry["unavailable_reason"] == "quote_and_financial_currency_differ"


def test_d95_on_the_frozen_panel_every_absent_pe_is_a_loss():
    rows = json.loads(
        (Path(__file__).resolve().parents[1] / "docs/phase0/fiche-pe-perte.json")
        .read_text(encoding="utf-8")
    )["rows"]
    assert len(rows) == 22
    for row in rows:
        relayed = eog()
        relayed["ticker_ratios"] = ok({"source": "yfinance", "data": {
            "trailingPE": row["pe"], "profitMargins": row["margin"]}})
        entry = concept(compose(row["symbol"], relayed), "pe_trailing")
        assert entry["value"] == row["pe"], row["symbol"]
        expected = None if row["pe"] is not None else "non_positive_earnings"
        assert entry["unavailable_reason"] == expected, row["symbol"]


def test_a_named_404_is_an_answer_not_a_silent_tool():
    """D40 : les trois refus du panel (§9) sont des 404 étiquetés et durables."""
    frozen = json.loads(
        (Path(__file__).resolve().parents[1] / "docs/phase0/fiche-synthese-refus.json")
        .read_text(encoding="utf-8")
    )["non_200"]
    for row in frozen:
        relayed = eog()
        relayed[row["tool"]] = {k: row[k] for k in ("http_status", "error", "detail")}
        sheet = compose(row["symbol"], relayed)
        vol = concept(sheet, "volatility")
        assert vol["value"] is None
        assert vol["unavailable_reason"] == "out_of_coverage"
        assert sheet["tools_unavailable"] == []
        assert sheet["tools"]["ticker_volatility"]["detail"] == row["detail"]
        assert concept(sheet, "beta")["value"] is not None
        assert sheet["coverage"]["served"] == 24  # D97 : insiders_pct servi par ticker_holders


@pytest.mark.parametrize("failure", [
    {"http_status": 503, "detail": "sources indisponibles"},
    {"http_status": 503, "error": "data_unavailable", "detail": "x"},
    {"http_status": 404, "detail": "Ticker ZZZZ introuvable"},
    {"http_status": 401, "error": "unauthorized"},
    {},
])
def test_a_failing_tool_only_drops_its_own_concepts_and_is_named(failure):
    relayed = eog()
    relayed["ticker_volatility"] = failure
    sheet = compose("TTAN", relayed)
    vol = concept(sheet, "volatility")
    assert vol["value"] is None
    assert vol["unavailable_reason"] == "tool_unavailable"
    assert sheet["tools_unavailable"] == ["ticker_volatility"]
    assert concept(sheet, "beta")["value"] is not None
    assert sheet["coverage"]["served"] == 24


def test_an_empty_200_is_no_source_answered_never_a_value():
    relayed = eog()
    relayed["ticker_price_target"] = ok({"source": "none", "data": []})
    sheet = compose("EOG", relayed)
    target = concept(sheet, "target_mean")
    assert target["value"] is None
    assert target["unavailable_reason"] == "no_source_answered"
    assert sheet["tools_unavailable"] == []


def test_yfinance_profile_reads_info_keys():
    relayed = eog()
    relayed["ticker_profile"] = ok({"source": "yfinance", "data": {
        "longName": "AIXTRON SE", "sector": "Technology", "country": "Germany",
        "currency": "EUR", "fullExchangeName": "XETRA",
        "heldPercentInsiders": 0.01598,
    }})
    sheet = compose("AIXA.DE", relayed)
    assert concept(sheet, "name")["path"] == "data.longName"
    assert concept(sheet, "exchange")["value"] == "XETRA"
    # Le profil Yahoo porte encore le chiffre : la fiche ne le lit plus là.
    assert concept(sheet, "insiders_pct")["tool"] == "ticker_holders"


def test_insiders_come_from_holders_whatever_source_served_the_profile():
    """D97 : FMP sert le profil des titres américains et n'a pas ce chiffre
    (`null` sur 9 sur 9 au 2026-12-05) ; `ticker_holders` le sert sur les 21
    titres du panel, dans la même unité que les institutions."""
    insiders = concept(compose("EOG", eog()), "insiders_pct")
    assert insiders["value"] == 0.285
    assert insiders["unit"] == "percent"
    assert (insiders["tool"], insiders["source"]) == ("ticker_holders", "yfinance")
    assert insiders["path"] == "data.aggregate.insiders_ownership_pct"
    assert insiders["unavailable_reason"] is None


@pytest.mark.parametrize("name", ["institutions_pct", "insiders_pct"])
def test_d98_an_ownership_share_carries_the_source_of_its_field(name):
    """L'enveloppe `sec_bulk` est celle du signal 13F, pas des deux parts
    (4 cases fausses sur 6, `docs/phase0/source-actionnaires.md`)."""
    sheet = compose("EOG", eog())
    assert concept(sheet, name)["source"] == "yfinance"
    assert sheet["tools"]["ticker_holders"]["source"] == "sec_bulk"


@pytest.mark.parametrize("name", ["institutions_pct", "insiders_pct"])
def test_d98_an_absent_share_has_no_source(name):
    relayed = eog()
    relayed["ticker_holders"]["body"]["data"]["aggregate"] = {
        "institutional_ownership_pct": None, "insiders_ownership_pct": None,
        "insiders_ownership_unavailable_reason": "not_published_by_source",
        "sources": {"institutional_ownership_pct": None, "insiders_ownership_pct": None},
    }
    assert concept(compose("EOG", relayed), name)["source"] is None


def test_insiders_nature_says_large_holders_can_be_counted():
    """Contre-témoin OXY : 26,8 % servis, 4 926 491 actions pour tout le groupe
    des dirigeants (≈ 0,5 %) et 32,43 % à Berkshire dans le même proxy. Le
    chiffre n'est donc pas « les dirigeants » seuls, et la fiche le dit."""
    insiders = concept(compose("EOG", eog()), "insiders_pct")
    assert insiders["nature"] == "insiders_incl_large_holders"


def test_insiders_reason_from_holders_is_relayed():
    relayed = eog()
    relayed["ticker_holders"]["body"]["data"]["aggregate"].update(
        insiders_ownership_pct=None, insiders_ownership_unavailable_reason="out_of_bounds")
    insiders = concept(compose("EOG", relayed), "insiders_pct")
    assert insiders["value"] is None
    assert insiders["unavailable_reason"] == "out_of_bounds"


def test_shape_version_moved_with_the_52w_basis():
    """5 (D97) déplaçait `insiders_pct` ; 6 (D133) ajoute deux clés à deux concepts."""
    assert tear_sheet.TEAR_SHEET_SHAPE_VERSION == 6


def test_fmp_annual_ratios_are_not_read_as_current_ratios():
    relayed = eog()
    relayed["ticker_ratios"] = ok({"source": "fmp", "data": [
        {"priceToEarningsRatio": 11.0},
    ]})
    pe = concept(compose("EOG", relayed), "pe_trailing")
    assert pe["value"] is None
    assert pe["unavailable_reason"] == "source_shape_not_mapped"


def test_institutions_above_100_percent_are_served_as_is():
    relayed = eog()
    relayed["ticker_holders"]["body"]["data"]["aggregate"][
        "institutional_ownership_pct"] = 106.598
    assert concept(compose("TTAN", relayed), "institutions_pct")["value"] == 106.598


def test_the_sheet_weighs_what_phase0_measured():
    """C2 : la sélection pesait 2 424 à 2 470 octets ; plafond 10 240."""
    size = len(json.dumps(compose("EOG", eog()), ensure_ascii=False,
                          separators=(",", ":")).encode())
    assert size <= 10_240


# --- La route -----------------------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    from app.main import app
    from app.routes import ticker as ticker_routes

    calls: list[tuple[str, dict | None]] = []
    by_route = {route: eog()[tool] for tool, (route, _) in tear_sheet.TOOLS.items()}

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params))
        return by_route[path.rsplit("/", 1)[1]]

    monkeypatch.setattr(ticker_routes, "relay_get", fake_relay)
    with TestClient(app) as c:
        c.calls = calls
        c.by_route = by_route
        yield c


def test_the_route_reads_the_eight_routes_once_each(client):
    r = client.get("/api/v1/ticker/eog/tear-sheet")
    assert r.status_code == 200
    body = r.json()
    assert (body["source"], body["family"], body["symbol"]) == (
        "composition", "tear_sheet", "EOG")
    assert sorted(p for p, _ in client.calls) == sorted(
        f"/api/v1/ticker/EOG/{route}" for route, _ in tear_sheet.TOOLS.values())
    assert ("/api/v1/ticker/EOG/quality", {"years": 1}) in client.calls
    assert body["data"]["coverage"]["served"] == 25


def test_the_route_is_a_404_when_the_profile_does_not_know_the_symbol(client):
    client.by_route["profile"] = {"http_status": 404, "detail": "Ticker ZZZZ introuvable"}
    assert client.get("/api/v1/ticker/ZZZZ/tear-sheet").status_code == 404


def test_a_profile_out_of_coverage_is_not_a_missing_symbol(client):
    client.by_route["profile"] = {"http_status": 503, "error": "x", "detail": "y"}
    r = client.get("/api/v1/ticker/EOG/tear-sheet")
    assert r.status_code == 200
    assert r.json()["data"]["tools_unavailable"] == ["ticker_profile"]

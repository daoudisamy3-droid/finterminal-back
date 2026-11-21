"""R36-1 — DDM et residual income : le module rejoue la Phase 0, la route sert.

Les valeurs de référence sont celles de `docs/phase0/ddm-residual-income.json`,
calculées par `scripts/measure_ddm_residual_income.py` sur le gel
`ddm-residual-income-brut.json` (13 titres lus au MCP le 2026-11-17). Le
module de l'application doit retrouver les mêmes nombres sur les mêmes
entrées : deux calculs du même modèle qui divergeraient sans qu'aucun test ne
casse est ce que le module unique interdit.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import OutOfCoverageError
from app.main import out_of_coverage_handler
from app.routes.ticker import router
from app.services import dcf
from app.services import equity_models as em
from tests.conftest import FakeCache

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
BRUT = json.loads((PHASE0 / "ddm-residual-income-brut.json").read_text(encoding="utf-8"))
RESULT = json.loads((PHASE0 / "ddm-residual-income.json").read_text(encoding="utf-8"))
READ_AT = date.fromisoformat(BRUT["read_at"])


def _fundamentals(symbol: str) -> dict[str, Any]:
    fu = BRUT["symbols"][symbol]["fundamentals"]
    return {
        "currency": fu["currency"],
        "taxonomy": fu["taxonomy"],
        "concepts": {
            name: {"series": [
                {"year": int(y), "value": v[0], "tag_used": v[1], "form": v[2]}
                for y, v in points.items()
            ]}
            for name, points in fu["concepts"].items()
        },
    }


def _estimates(symbol: str) -> dict[str, Any]:
    est = BRUT["symbols"][symbol]["estimates"]
    return {"status": "loaded", "source": est["source"], "rows": [
        {"date": d, "eps_avg": eps, "currency": ccy} for d, eps, ccy in est["rows"]
    ]}


def _rows(symbol: str) -> list[tuple[date, float]]:
    return [(date.fromisoformat(d), float(a))
            for d, a in BRUT["symbols"][symbol]["dividends"]["rows"]]


def _r(symbol: str) -> float | None:
    """r NON arrondi, tel que figé : le JSON de résultats l'arrondit à 1e-6."""
    coe = BRUT["symbols"][symbol]["cost_of_equity"]
    return coe.get("value") if coe.get("http_status") == 200 else None


PAYERS = RESULT["decision"]["payers"]
SERVABLE = RESULT["decision"]["c1"]["servable"]
RI_COMPUTED = RESULT["decision"]["c5"]["computed"]


# --- Les versements -----------------------------------------------------------


@pytest.mark.parametrize("symbol", sorted(BRUT["symbols"]))
def test_d0_on_both_bases_and_the_5y_growth_match_the_phase0(symbol: str) -> None:
    ref = RESULT["rows"][symbol]["dividends"]
    if ref.get("history_empty"):
        got = em.dividends_block([], READ_AT, source="fmp")
        assert got["status"] == em.NO_DIVIDEND_ROWS and got["d0_ttm"] is None
        return
    if not _rows(symbol):
        # KEX : le gel ne garde que les lignes depuis 2020, ses deux versements
        # de 1988-1989 n'y sont pas. Couvert par le test `no_payment_in_window`.
        assert ref["status"] == "no_payment_in_window"
        return
    got = em.dividends_block(_rows(symbol), READ_AT, source=ref["source"])
    assert got["status"] == ref["status"]
    assert got["future_rows_excluded"] == ref["future_rows_excluded"]
    assert got["d0_ttm"] == pytest.approx(ref["d0_ttm"], abs=1e-9)
    assert got["n_ttm"] == ref["n_ttm"]
    assert got["frequency"] == ref["frequency"]
    if ref["d0_regular"] is None:
        assert got["d0_regular"] is None
    else:
        assert got["d0_regular"] == pytest.approx(ref["d0_regular"], abs=1e-9)
    if ref["dps_cagr_5y"] is None:
        assert got["dps_growth_5y"] is None
    else:
        assert got["dps_growth_5y"] == pytest.approx(ref["dps_cagr_5y"], abs=1e-6)
    assert got["dps_growth_5y_years"] == [2020, 2025]


def test_an_announced_dividend_is_excluded_and_counted() -> None:
    """KO : le 0,53 $ du 2026-12-01 était servi par FMP dès le 17 novembre."""
    got = em.dividends_block(_rows("KO"), READ_AT, source="fmp")
    assert got["future_rows_excluded"] == 1
    assert got["d0_ttm"] == pytest.approx(0.51 + 0.53 * 3)


def test_an_empty_history_is_never_a_zero_dividend() -> None:
    got = em.dividends_block([], READ_AT, source="yfinance")
    assert got["status"] == "no_dividend_rows"
    assert got["d0_ttm"] is None and got["d0_regular"] is None


def test_old_payments_only_are_no_payment_in_window() -> None:
    """KEX : deux versements en 1988-1989, aucun dans l'année."""
    rows = [(date(1988, 6, 1), 0.1), (date(1989, 6, 1), 0.1)]
    got = em.dividends_block(rows, READ_AT, source="yfinance")
    assert got["status"] == "no_payment_in_window" and got["d0_ttm"] == 0.0


def test_both_sources_parse_to_the_same_rows() -> None:
    fmp = em.parse_dividend_rows("fmp", [
        {"date": "2026-09-15", "adjDividend": 0.53, "dividend": 0.53},
        {"date": "2026-06-15", "dividend": 0.53},
        {"date": "illisible", "adjDividend": 1.0},
        {"date": "2026-03-13", "adjDividend": None},
    ])
    yf = em.parse_dividend_rows("yfinance", {
        "2026-09-15 00:00:00-04:00": 0.53, "2026-06-15 00:00:00-04:00": 0.53,
    })
    assert fmp == yf == [(date(2026, 6, 15), 0.53), (date(2026, 9, 15), 0.53)]


# --- Le Gordon ----------------------------------------------------------------


@pytest.mark.parametrize("symbol", SERVABLE)
def test_reverse_gordon_and_the_grid_match_the_phase0(symbol: str) -> None:
    ref = RESULT["rows"][symbol]
    price, r, d0 = ref["price"], _r(symbol), ref["dividends"]["d0_ttm"]
    assert em.implied_growth(price, d0, r) == pytest.approx(ref["gordon"]["g_implied"], abs=1e-6)
    grid = em.gordon_grid(d0, r, price)
    assert grid["swing"] == pytest.approx(ref["gordon"]["swing"], abs=1e-4)
    for k, v in ref["gordon"]["grid"].items():
        assert grid["values"][k] == pytest.approx(v, abs=1e-4)


def test_the_median_swing_still_puts_the_reverse_gordon_first() -> None:
    """C2 : 34,6 % de médiane, au-dessus du seuil de 25 % écrit d'avance."""
    import statistics

    swings = [
        em.gordon_grid(RESULT["rows"][s]["dividends"]["d0_ttm"],
                       _r(s),
                       RESULT["rows"][s]["price"])["swing"]
        for s in SERVABLE
    ]
    assert statistics.median(swings) == pytest.approx(0.3456, abs=1e-3)


def test_the_grid_is_refused_when_r_is_at_or_below_its_top() -> None:
    got = em.gordon_grid(1.0, 0.03, 50.0)
    assert got["value"] is None and got["reason"] == "cost_of_equity_at_or_below_grid"


def test_two_stage_matches_its_closed_form_and_refuses_g2_at_r() -> None:
    d0, r, g1, n, g2 = 2.0, 0.08, 0.10, 5, 0.02
    expected = sum(d0 * 1.1 ** t / 1.08 ** t for t in range(1, 6))
    expected += d0 * 1.1 ** 5 * 1.02 / 0.06 / 1.08 ** 5
    got = em.two_stage(d0, r, g1, n, g2)
    assert got["value"] == pytest.approx(expected, abs=1e-4)
    assert got["present_value_stage_one"] + got["present_value_terminal"] == pytest.approx(
        got["value"], abs=1e-3)
    # g1 au-dessus de r est admis sur n années finies (EOG, MPWR) ; g2 jamais.
    assert em.two_stage(d0, r, 0.25, n, g2)["value"] is not None
    refused = em.two_stage(d0, r, g1, n, 0.08)
    assert refused["value"] is None and refused["reason"] == em.REASON_G2_OVER_R


# --- Le residual income -------------------------------------------------------


@pytest.mark.parametrize("symbol", sorted(BRUT["symbols"]))
def test_residual_income_matches_the_phase0(symbol: str) -> None:
    ref = RESULT["rows"][symbol]["residual_income"]
    price = RESULT["rows"][symbol]["price"]
    quote_ccy = RESULT["rows"][symbol]["quote_currency"]
    if BRUT["symbols"][symbol]["fundamentals"]["http_status"] != 200:
        pytest.skip("hors couverture SEC : la route sort en 404 avant le module")
    got = em.residual_income_block(_fundamentals(symbol), _estimates(symbol), _r(symbol),
                                   price, quote_ccy, [])
    if symbol in RI_COMPUTED:
        assert got["status"] == "computed"
        assert got["value"] == pytest.approx(ref["value"], abs=1e-3)
        assert got["book_weight"] == pytest.approx(ref["book_weight"], abs=1e-3)
        assert got["eps_next_period_end"] == ref["eps1_period"][:10]
    else:
        assert got["status"] != "computed" and got["value"] is None


def test_a_negative_residual_income_value_keeps_its_sign() -> None:
    """ARDX : BPA prévu −0,20 $, valeur −2,01 $ pour un cours de 3,07 $."""
    ref = RESULT["rows"]["ARDX"]
    got = em.residual_income_block(_fundamentals("ARDX"), _estimates("ARDX"), _r("ARDX"),
                                   ref["price"], "USD", [])
    assert got["value"] < 0 and got["negative_value"] is True


def test_a_20f_filer_is_named_never_valued() -> None:
    ref = RESULT["rows"]["RIO"]
    got = em.residual_income_block(_fundamentals("RIO"), _estimates("RIO"), _r("RIO"),
                                   ref["price"], "USD", [])
    assert got["status"] == "undefined"
    assert got["reason"] == "foreign_private_issuer_adr_ratio_unknown"


def test_a_split_after_filing_brings_book_value_into_todays_base() -> None:
    fu = {"currency": "USD", "concepts": {
        "stockholders_equity": {"series": [{"year": 2025, "value": 1000.0, "form": "10-K"}]},
        "shares_outstanding_end": {"series": [
            {"year": 2025, "value": 100.0, "form": "10-K", "filed": "2026-02-01"}]},
    }}
    est = {"status": "loaded", "source": "fmp",
           "rows": [{"date": "2026-12-31", "eps_avg": 1.0, "currency": None}]}
    got = em.residual_income_block(fu, est, 0.08, 10.0, "USD",
                                   [(date(2026, 6, 1), em.Decimal(2))])
    assert got["book_value_per_share"] == 5.0
    assert got["split_factor_since_filing"] == 2.0
    assert got["currency_unverified"] is True


def test_estimates_in_another_currency_are_refused_by_name() -> None:
    fu = _fundamentals("KO")
    est = {"status": "loaded", "source": "yfinance",
           "rows": [{"date": "2026-12-31", "eps_avg": 3.0, "currency": "EUR"}]}
    got = em.residual_income_block(fu, est, 0.07, 99.0, "USD", [])
    assert got["status"] == "undefined" and got["reason"] == "currency_mismatch"


# --- Le contrôle de rendement -------------------------------------------------


def test_the_yield_check_compares_like_with_like() -> None:
    """6525.T : 1,21 % servi = dernier versement annualisé (64 / 5 294).

    Contre le TTM (0,96 %) l'écart est de −20,7 % et le titre tomberait pour
    une question de base ; contre la base `regular`, il passe.
    """
    div = em.dividends_block(_rows("6525.T"), READ_AT, source="yfinance")
    got = em.yield_check(div, 5294.0, 1.21)
    assert got["check"] == "passes"
    assert abs(got["computed_ttm"] / got["served"] - 1.0) > em.YIELD_CHECK_MAX


def test_a_yield_far_from_the_served_one_withholds_the_ddm() -> None:
    div = em.dividends_block(_rows("KO"), READ_AT, source="fmp")
    ylds = em.yield_check(div, 99.48, 21.3)  # un rendement servi dix fois trop haut
    g2 = {"value": 0.02}
    got = em.ddm_block(div, ylds, 99.48, 0.0716, currency_reason=None, d0_basis="ttm",
                       stage_one_growth=None, stage_one_years=5, terminal_growth=g2)
    assert got["status"] == "undefined" and got["reason"] == "dividend_yield_check_failed"
    assert "reverse_gordon" not in got


# --- Le payload complet -------------------------------------------------------


def _beta_block(value: float = 1.0) -> dict[str, Any]:
    return {"value": value, "status": "computed", "reason": None}


RATES = {"DGS10": {"value": 4.0, "date": "2026-11-16"}}


def _payload(symbol: str, **kw: Any) -> dict[str, Any]:
    ref = RESULT["rows"][symbol]
    return em.build_equity_valuation(
        symbol, _fundamentals(symbol),
        {"status": "loaded", "price": ref["price"], "quote_currency": "USD",
         "price_date": "2026-11-16", "splits": []},
        RATES, _beta_block(),
        {"status": "loaded", "source": "fmp", "rows": _rows(symbol)},
        _estimates(symbol), BRUT["symbols"][symbol]["ratios"]["dividendYield"],
        today=READ_AT, **kw,
    )


def test_a_bank_gets_a_cost_of_equity_and_a_ddm() -> None:
    """JPM : `/cost-of-capital` sort `not_applicable` ; le MEDAF, lui, est servi."""
    got = _payload("JPM")
    assert got["balance_sheet"] == "unclassified"
    # La prime est la constante MENSUELLE de `dcf` (mise à jour par
    # `scripts.measure_equity_risk_premium`) : le test porte la formule du
    # MEDAF, pas le mois de la prime — épinglée en dur, elle cassait à D23.
    erp = dcf.EQUITY_RISK_PREMIUM["value"]
    assert got["cost_of_equity"]["value"] == pytest.approx(0.04 + erp)
    assert got["cost_of_equity"]["balance_sheet_note"]
    assert got["ddm"]["status"] == "computed"
    assert any("préférence" in line for line in got["limits"])


def test_the_reading_order_puts_the_reverse_gordon_first() -> None:
    ddm = _payload("KO")["ddm"]
    assert list(ddm).index("reverse_gordon") < list(ddm).index("gordon_grid") < list(
        ddm).index("two_stage")
    assert ddm["two_stage"]["stage_one_growth_source"] == "dps_growth_5y"


def test_the_regular_basis_and_a_caller_growth_are_honoured() -> None:
    got = _payload("RIO", d0_basis="regular", stage_one_growth=0.03, stage_one_years=10)
    assert got["ddm"]["d0"] == got["dividends"]["d0_regular"]
    assert got["ddm"]["two_stage"]["stage_one_growth_source"] == "caller"
    assert got["ddm"]["two_stage"]["stage_one_years"] == 10


def test_a_quote_in_another_currency_withholds_the_ddm() -> None:
    ref = RESULT["rows"]["KO"]
    got = em.build_equity_valuation(
        "KO", _fundamentals("KO"),
        {"status": "loaded", "price": ref["price"], "quote_currency": "EUR", "splits": []},
        RATES, _beta_block(), {"status": "loaded", "source": "fmp", "rows": _rows("KO")},
        _estimates("KO"), None, today=READ_AT,
    )
    assert got["ddm"]["reason"] == "quote_currency_differs_from_presentation_currency"


def test_a_dividend_source_outage_is_not_a_non_payer() -> None:
    got = em.build_equity_valuation(
        "KO", _fundamentals("KO"), {"status": "loaded", "price": 99.0,
                                    "quote_currency": "USD", "splits": []},
        RATES, _beta_block(), {"status": "unavailable", "source": None, "rows": []},
        _estimates("KO"), None, today=READ_AT,
    )
    assert got["ddm"]["reason"] == "dividend_source_unavailable"
    assert got["ddm"]["status"] == "missing_inputs"


def test_no_recommendation_word_is_served() -> None:
    text = json.dumps(_payload("KO"), ensure_ascii=False).lower()
    for word in ("acheter", "vendre", "buy", "sell", "sous-évalué", "surévalué",
                 "undervalued", "overvalued", "objectif de cours", "target"):
        assert word not in text, word


def test_the_payload_weight_at_the_served_format() -> None:
    """Le plus lourd des 13 titres de la Phase 0, au JSON compact servi."""
    sizes = {
        s: len(json.dumps(_payload(s), separators=(",", ":"), ensure_ascii=False).encode())
        for s in BRUT["symbols"] if BRUT["symbols"][s]["fundamentals"]["http_status"] == 200
    }
    assert max(sizes.values()) < 20_000, sizes


# --- La route -----------------------------------------------------------------


class _Edgar:
    def __init__(self, symbol: str) -> None:
        self.cache = FakeCache()
        self.symbol = symbol

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        return _fundamentals(self.symbol)


class _YF:
    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        return {"regularMarketPrice": RESULT["rows"]["JPM"]["price"], "currency": "USD",
                "dividendYield": 1.95, "regularMarketTime": 1763326800}

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        return {}

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        return {d: a for d, a in BRUT["symbols"]["JPM"]["dividends"]["rows"]}

    async def get_analyst_estimates(self, symbol: str) -> dict[str, Any]:
        return {}


class _Risk:
    async def compute_ticker_risk_metrics(self, symbol: str, benchmark=None):
        return {"regression": {"daily": {"beta": {"value": 1.1}, "beta_blume": {"value": 1.0},
                                         "observations": 1200}},
                "benchmark": {"symbol": "^GSPC"}}


class _Fred:
    api_key = "test"

    async def get_series_latest(self, series_id: str):
        return RATES.get(series_id)


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.edgar = _Edgar("JPM")
    app.state.yfinance = _YF()
    app.state.fmp = None
    app.state.risk = _Risk()
    app.state.fred = _Fred()
    return TestClient(app)


def test_the_route_serves_a_bank_with_its_cost_of_equity(client: TestClient) -> None:
    response = client.get("/api/v1/ticker/jpm/equity-valuation")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["family"] == "equity_valuation" and body["symbol"] == "JPM"
    data = body["data"]
    # 4 % de taux sans risque + prime mensuelle de `dcf` à bêta 1 (cf. D23).
    assert data["cost_of_equity"]["value"] == pytest.approx(
        0.04 + dcf.EQUITY_RISK_PREMIUM["value"]
    )
    assert data["dividends"]["source"] == "yfinance"
    assert data["ddm"]["reverse_gordon"]["value"] is not None
    # Aucune prévision servie : le residual income le dit, il ne s'invente pas.
    assert data["residual_income"]["value"] is None
    assert "eps_next" in data["residual_income"]["missing_inputs"]


def test_the_route_refuses_a_stage_one_outside_5_or_10(client: TestClient) -> None:
    assert client.get("/api/v1/ticker/JPM/equity-valuation?stage_one_years=7").status_code == 422
    assert client.get("/api/v1/ticker/JPM/equity-valuation?d0_basis=mean").status_code == 422


def test_the_route_is_us_only(client: TestClient) -> None:
    response = client.get("/api/v1/ticker/AIXA.DE/equity-valuation")
    assert response.status_code == 404
    assert response.json()["error"] == "out_of_coverage"

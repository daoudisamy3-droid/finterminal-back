"""Scores de qualité (`/ticker/{symbol}/quality`) — hors réseau, fixtures réelles.

Trois sortes d'entrées :

- des companyfacts RÉELS réduits (`tests/fixtures/quality/` pour AAPL, CAT,
  JPM ; `tests/fixtures/xbrl/RIO.json`), figés par
  `python -m scripts.extract_xbrl_fixtures` depuis le bulk SEC du 2026-09-16 ;
- les clôtures et splits yfinance RÉELS autour des fins d'exercice
  (`tests/fixtures/quality/market.json`, `scripts.extract_quality_fixtures`) ;
- quelques payloads minimaux écrits à la main, quand une garde se lit mieux
  sur trois lignes que sur un dépôt entier.

Les valeurs de référence sont RECALCULÉES À LA MAIN dans les tests, depuis les
montants des 10-K / 20-F recopiés en clair — pas relues dans le module testé.
`rel=1e-12` : identités arithmétiques, qui ne dépendent que du flottant.
"""

from __future__ import annotations

import asyncio
import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import OutOfCoverageError, SourceUnavailableError
from app.main import out_of_coverage_handler
from app.routes.ticker import router
from app.services import (
    financial_metrics,
    quality,
    quality_scores,
    xbrl_facts,
    yf_fundamentals,
)
from app.services.quality_scores import (
    BENEISH_THRESHOLD,
    NOT_APPLICABLE,
    UNCLASSIFIED,
    compute_quality,
)
from tests.conftest import FakeCache

ROOT = Path(__file__).parent / "fixtures"
REL = 1e-12


@lru_cache(maxsize=None)
def _fundamentals(path: str) -> dict[str, Any]:
    facts = json.loads((ROOT / f"{path}.json").read_text(encoding="utf-8"))
    return xbrl_facts.extract_fundamentals(facts)


@lru_cache(maxsize=None)
def _market_raw() -> dict[str, Any]:
    return json.loads((ROOT / "quality" / "market.json").read_text(encoding="utf-8"))


def market(symbol: str) -> dict[str, Any]:
    raw = _market_raw()[symbol]
    return {
        "status": "loaded",
        "reason": None,
        "source": "yfinance",
        "price_series": quality.PRICE_SERIES,
        "quote_currency": raw["currency"],
        "closes": quality._closes(raw["history"]),
        "splits": quality._splits(raw["splits"]),
    }


SIC = {"AAPL": 3571, "CAT": 3531, "JPM": 6021, "RIO": 1000}
PATHS = {"AAPL": "quality/AAPL", "CAT": "quality/CAT", "JPM": "quality/JPM",
         "RIO": "xbrl/RIO"}


@lru_cache(maxsize=None)
def _served(symbol: str) -> dict[str, Any]:
    f = _fundamentals(PATHS[symbol])
    m = market(symbol) if symbol in ("AAPL", "CAT") else {
        "status": "not_requested", "reason": "no_domestic_share_count"}
    return compute_quality(f, m, {"sic": SIC[symbol], "sic_description": None})


def year(symbol: str, fy: int) -> dict[str, Any]:
    return next(r for r in _served(symbol)["years"] if r["fiscal_year"] == fy)


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# AAPL FY2025 (10-K déposé le 2025-10-31), montants en M$
# ---------------------------------------------------------------------------

AAPL = {
    2025: dict(rev=416161, ni=112010, ta=359241, eq=73733, ebt=132729, ebit=133050,
               tax=20719, ltd=78328, ltdc=12350, cash=35934, cfo=111482,
               ca=147957, cl=165631, re=-14264, tl=285508, gp=195201, ar=39777,
               ppe=49834, dep=11698, sga=27601, tp=13016, shares=14773260000),
    2024: dict(rev=391035, ni=93736, ta=364980, eq=56950, ltd=85750, ltdc=10912,
               cash=29943, ca=152987, cl=176392, gp=180683, ar=33410, ppe=45680,
               dep=11445, sga=26097, tp=26601, shares=15116786000),
    2023: dict(ta=352583),
}


def test_aapl_dupont_three_and_five_factors_by_hand():
    a = AAPL[2025]
    d = year("AAPL", 2025)["dupont"]
    three, five = d["three_factor"], d["five_factor"]

    assert three["status"] == "computed"
    assert three["value"] == pytest.approx(a["ni"] / a["eq"], rel=REL)
    assert three["net_margin"] == pytest.approx(a["ni"] / a["rev"], rel=REL)
    assert three["asset_turnover"] == pytest.approx(a["rev"] / a["ta"], rel=REL)
    assert three["equity_multiplier"] == pytest.approx(a["ta"] / a["eq"], rel=REL)

    assert five["tax_burden"] == pytest.approx(a["ni"] / a["ebt"], rel=REL)
    assert five["interest_burden"] == pytest.approx(a["ebt"] / a["ebit"], rel=REL)
    assert five["operating_margin"] == pytest.approx(a["ebit"] / a["rev"], rel=REL)
    assert three["value"] == pytest.approx(1.51913, abs=1e-5)  # 151,9 %


@pytest.mark.parametrize("symbol", ["AAPL", "CAT", "RIO", "JPM"])
def test_dupont_recomposes_exactly_to_the_served_roe_on_every_year(symbol):
    """Le produit des facteurs SERVIS est le ROE SERVI, exercice par exercice."""
    checked = 0
    for row in _served(symbol)["years"]:
        three, five = row["dupont"]["three_factor"], row["dupont"]["five_factor"]
        if three["value"] is not None:
            product = three["net_margin"] * three["asset_turnover"] * three["equity_multiplier"]
            assert product == pytest.approx(three["value"], rel=REL)
            checked += 1
        if five["value"] is not None:
            product = (five["tax_burden"] * five["interest_burden"]
                       * five["operating_margin"] * five["asset_turnover"]
                       * five["equity_multiplier"])
            assert product == pytest.approx(five["value"], rel=REL)
            assert five["value"] == three["value"]
    assert checked >= 10


@pytest.mark.parametrize("symbol", ["AAPL", "CAT", "RIO", "JPM"])
def test_dupont_roe_is_the_screener_roe(symbol):
    """Même ROE que `financial_metrics` (en %), à l'exercice de référence."""
    f = _fundamentals(PATHS[symbol])
    metrics = financial_metrics.compute_metrics(f)
    row = year(symbol, metrics["fiscal_year"])
    assert row["dupont"]["three_factor"]["value"] * 100 == pytest.approx(metrics["roe"], rel=REL)


def test_aapl_roic_by_hand_with_its_current_debt_basis():
    a = AAPL[2025]
    r = year("AAPL", 2025)["roic"]
    rate = a["tax"] / a["ebt"]
    invested = a["eq"] + a["ltd"] + a["ltdc"] - a["cash"]

    assert r["status"] == "computed"
    assert r["tax_rate_effective"] == pytest.approx(rate, rel=REL)
    assert r["tax_rate_applied"] == pytest.approx(rate, rel=REL)
    assert r["tax_rate_bounded"] is False
    # Apple ne publie pas `DebtCurrent` : la composante seule est servie, et
    # la base le dit (son papier commercial vit sous un tag écarté).
    assert r["current_debt_basis"] == "long_term_debt_current_only"
    assert r["invested_capital"] == pytest.approx(invested * 1e6, rel=REL)
    assert r["value"] == pytest.approx(a["ebit"] * (1 - rate) / invested, rel=REL)


def test_aapl_piotroski_nine_criteria_by_hand():
    a, b, c = AAPL[2025], AAPL[2024], AAPL[2023]
    p = year("AAPL", 2025)["piotroski"]
    crit = p["criteria"]

    roa = a["ni"] / b["ta"]
    assert crit["roa_positive"]["value"] == pytest.approx(roa, rel=REL)
    assert crit["cfo_positive"]["value"] == pytest.approx(a["cfo"] / b["ta"], rel=REL)
    assert crit["roa_improving"]["value"] == pytest.approx(roa - b["ni"] / c["ta"], rel=REL)
    assert crit["cfo_exceeds_net_income"]["value"] == pytest.approx(
        (a["cfo"] - a["ni"]) / b["ta"], rel=REL)
    assert crit["cfo_exceeds_net_income"]["passed"] is False  # CFO 111,5 < NI 112,0 Md$
    assert crit["leverage_not_increasing"]["value"] == pytest.approx(
        a["ltd"] / ((a["ta"] + b["ta"]) / 2) - b["ltd"] / ((b["ta"] + c["ta"]) / 2), rel=REL)
    assert crit["current_ratio_improving"]["value"] == pytest.approx(
        a["ca"] / a["cl"] - b["ca"] / b["cl"], rel=REL)
    assert crit["no_share_issuance"]["value"] == pytest.approx(
        a["shares"] / b["shares"] - 1, rel=REL)
    assert crit["gross_margin_improving"]["value"] == pytest.approx(
        a["gp"] / a["rev"] - b["gp"] / b["rev"], rel=REL)

    assert p["criteria_evaluated"] == 9
    assert p["complete"] is True
    assert p["score"] == p["value"] == 8
    assert sum(1 for x in crit.values() if x["passed"]) == 8


def test_aapl_altman_z_and_z_double_prime_by_hand():
    a = AAPL[2025]
    z = year("AAPL", 2025)["altman"]
    x1 = (a["ca"] - a["cl"]) / a["ta"]
    x2 = a["re"] / a["ta"]  # déficit accumulé : X2 négatif, et c'est un fait
    x3 = a["ebit"] / a["ta"]
    z2 = 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * (a["eq"] / a["tl"])
    assert z["z_double_prime"]["value"] == pytest.approx(z2, rel=1e-9)
    assert z["z_double_prime"]["position"] == "between_reference_thresholds"

    # Clôture du vendredi 2025-09-26, l'exercice finissant le samedi 27.
    price = 255.4600067138672
    mve = price * a["shares"]
    zz = z["z"]
    assert zz["market_value_of_equity"]["price_date"] == "2025-09-26"
    assert zz["market_value_of_equity"]["split_factor_since_filing"] == 1.0
    assert zz["market_value_of_equity"]["price_source"] == "yfinance"
    assert zz["market_value_of_equity"]["price_series"] == "close_split_adjusted_only"
    assert zz["market_value_of_equity"]["value"] == pytest.approx(mve, rel=1e-12)
    expected = (1.2 * x1 + 1.4 * x2 + 3.3 * x3
                + 0.6 * (mve / (a["tl"] * 1e6)) + 1.0 * (a["rev"] / a["ta"]))
    assert zz["value"] == pytest.approx(expected, rel=1e-9)
    assert zz["position"] == "above_upper_reference_threshold"


def test_split_between_filing_and_today_is_applied_to_the_price_not_the_shares():
    """AAPL 2013 : 6 294 M d'actions (base post-split 7:1, déposées le
    2014-10-27), clôture yfinance rétro-ajustée des splits 7:1 ET 4:1. Seul le
    4:1 de 2020, postérieur au dépôt, remonte le prix : 17,24 × 4 = 68,96 $,
    le cours de 2013 exprimé en base 2014 — capitalisation 434 Md$."""
    mve = year("AAPL", 2013)["altman"]["z"]["market_value_of_equity"]
    assert mve["shares_filed"] == "2014-10-27"
    assert mve["split_factor_since_filing"] == 4.0
    assert mve["price"] == pytest.approx(mve["price_close_split_adjusted"] * 4, rel=REL)
    assert mve["price"] == pytest.approx(68.96, abs=0.01)
    assert mve["value"] / 1e9 == pytest.approx(434.1, abs=0.1)
    # 2012 : actions déposées en 2013, avant les deux splits → facteur 28.
    assert year("AAPL", 2012)["altman"]["z"]["market_value_of_equity"][
        "split_factor_since_filing"] == 28.0


def test_share_issuance_criterion_puts_both_counts_in_the_same_basis():
    """2013 contre 2012 : 6 294 M (après 7:1) contre 939 M (avant). Sans le
    plan de splits, +570 % d'« émission » ; avec, −4,3 %."""
    crit = year("AAPL", 2013)["piotroski"]["criteria"]["no_share_issuance"]
    assert crit["value"] == pytest.approx(6294494000 / (939208000 * 7) - 1, rel=REL)
    assert crit["passed"] is True


def test_aapl_beneish_eight_variables_by_hand():
    a, b = AAPL[2025], AAPL[2024]
    ben = year("AAPL", 2025)["beneish"]
    v = ben["variables"]
    dsri = (a["ar"] / a["rev"]) / (b["ar"] / b["rev"])
    gmi = (b["gp"] / b["rev"]) / (a["gp"] / a["rev"])
    aqi = (1 - (a["ca"] + a["ppe"]) / a["ta"]) / (1 - (b["ca"] + b["ppe"]) / b["ta"])
    sgi = a["rev"] / b["rev"]
    depi = (b["dep"] / (b["dep"] + b["ppe"])) / (a["dep"] / (a["dep"] + a["ppe"]))
    sgai = (a["sga"] / a["rev"]) / (b["sga"] / b["rev"])
    lvgi = ((a["cl"] + a["ltd"]) / a["ta"]) / ((b["cl"] + b["ltd"]) / b["ta"])
    tata = (a["ni"] - a["cfo"]) / a["ta"]
    for name, expected in dict(dsri=dsri, gmi=gmi, aqi=aqi, sgi=sgi, depi=depi,
                               sgai=sgai, lvgi=lvgi, tata=tata).items():
        assert v[name] == pytest.approx(expected, rel=REL), name
    m = (-4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi
         + 0.115 * depi - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)
    assert ben["value"] == pytest.approx(m, rel=1e-9)
    assert ben["missing_variables"] == []
    assert ben["position"] == "at_or_below_reference_threshold"


def test_aapl_sloan_accruals_both_methods_by_hand():
    a, b = AAPL[2025], AAPL[2024]
    s = year("AAPL", 2025)["sloan"]
    average = (a["ta"] + b["ta"]) / 2
    assert s["cash_flow"]["value"] == pytest.approx((a["ni"] - a["cfo"]) / average, rel=REL)
    accruals = (((a["ca"] - b["ca"]) - (a["cash"] - b["cash"]))
                - ((a["cl"] - b["cl"]) - (a["ltdc"] - b["ltdc"]) - (a["tp"] - b["tp"]))
                - a["dep"])
    assert s["balance_sheet"]["value"] == pytest.approx(accruals / average, rel=REL)
    assert s["balance_sheet"]["current_debt_basis"] == "long_term_debt_current_only"


# ---------------------------------------------------------------------------
# CAT — l'industriel du jeu
# ---------------------------------------------------------------------------


def test_cat_altman_z_by_hand():
    """CAT FY2025 : clôture du 2025-12-31, 465,3 M d'actions."""
    ta, ca, cl, re, ebit, tl, rev = 98585, 52485, 36558, 65448, 11151, 77267, 67589
    mve = 572.8699951171875 * 465300000
    expected = (1.2 * (ca - cl) / ta + 1.4 * re / ta + 3.3 * ebit / ta
                + 0.6 * mve / (tl * 1e6) + 1.0 * rev / ta)
    z = year("CAT", 2025)["altman"]["z"]
    assert z["status"] == "computed"
    assert z["value"] == pytest.approx(expected, rel=1e-9)
    assert z["market_value_of_equity"]["price_date"] == "2025-12-31"
    assert z["position"] == "above_upper_reference_threshold"


def test_cat_without_gross_profit_serves_eight_criteria_and_no_beneish():
    """CAT ne publie pas de marge brute : le Piotroski dit 8 évalués, jamais
    un score sur 9 où le critère absent compterait zéro."""
    row = year("CAT", 2025)
    p = row["piotroski"]
    assert p["criteria_evaluated"] == 8
    assert p["complete"] is False
    assert p["status"] == "partial"
    assert p["criteria"]["gross_margin_improving"]["passed"] is None
    assert p["criteria"]["gross_margin_improving"]["missing_inputs"] == [
        "gross_profit[2025]", "gross_profit[2024]"]
    assert p["score"] == sum(1 for c in p["criteria"].values() if c["passed"])

    ben = row["beneish"]
    assert ben["value"] is None
    assert ben["missing_variables"] == ["gmi"]
    assert ben["status"] == "missing_inputs"
    assert ben["position"] is None


def test_cat_roic_uses_its_only_current_debt_component():
    r = year("CAT", 2025)["roic"]
    assert r["current_debt_basis"] == "short_term_borrowings_only"
    invested = 21318 + 30696 + 5514 - 9980
    rate = 2768 / 11541
    assert r["value"] == pytest.approx(11151 * (1 - rate) / invested, rel=REL)


# ---------------------------------------------------------------------------
# RIO — IFRS, déposant 20-F
# ---------------------------------------------------------------------------


def test_rio_ifrs_scores_by_hand():
    q = _served("RIO")
    assert q["taxonomy"] == "ifrs-full"
    assert q["currency"] == "USD"
    row = year("RIO", 2025)
    ta, ca, cl, re, ebit, eq, tl = 128102, 21569, 14930, 46581, 14936, 62203, 61078
    z2 = 6.56 * (ca - cl) / ta + 3.26 * re / ta + 6.72 * ebit / ta + 1.05 * eq / tl
    assert row["altman"]["z_double_prime"]["value"] == pytest.approx(z2, rel=1e-9)

    # SIC 1000 (mines) : hors de la population du Z d'origine.
    z = row["altman"]["z"]
    assert z["value"] is None
    assert z["status"] == NOT_APPLICABLE
    assert z["reason"] == "outside_calibration_population_use_z_double_prime"

    roic = row["roic"]
    assert roic["current_debt_basis"] == "short_term_borrowings_only"
    rate = 4319 / 14568
    assert roic["value"] == pytest.approx(
        14936 * (1 - rate) / (62203 + 21198 + 733 - 8872), rel=REL)

    crit = row["piotroski"]["criteria"]["no_share_issuance"]
    assert crit["passed"] is None
    assert crit["missing_inputs"] == ["shares_outstanding_end[2025]", "shares_outstanding_end[2024]"]


def test_a_20f_filer_never_gets_a_market_value_even_if_manufacturing():
    """Même avec un SIC industriel et des prix, un 20-F cote en ADR."""
    f = json.loads(json.dumps(_fundamentals("xbrl/RIO")))
    f["concepts"]["shares_outstanding_end"]["series"] = [
        {"year": 2025, "value": 1.6e9, "end": "2025-12-31", "filed": "2026-02-20",
         "form": "20-F", "tag_used": "NumberOfSharesOutstanding", "taxonomy": "ifrs-full"}]
    m = {"status": "loaded", "quote_currency": "USD", "closes": [("2025-12-31", 80.0)],
         "splits": []}
    z = compute_quality(f, m, {"sic": 3334})["years"][0]["altman"]["z"]
    assert z["value"] is None
    assert z["reason"] == "foreign_private_issuer_adr_ratio_unknown"


# ---------------------------------------------------------------------------
# JPM — bilan non classé
# ---------------------------------------------------------------------------


def test_bank_gets_only_dupont_three_and_explicit_not_applicable_elsewhere():
    q = _served("JPM")
    assert q["balance_sheet"] == "unclassified"
    row = year("JPM", 2025)
    assert row["dupont"]["three_factor"]["value"] == pytest.approx(57048 / 362438, rel=REL)
    blocks = {
        "dupont_5": row["dupont"]["five_factor"],
        "roic": row["roic"],
        "piotroski": row["piotroski"],
        "altman_z": row["altman"]["z"],
        "altman_z2": row["altman"]["z_double_prime"],
        "beneish": row["beneish"],
        "sloan_cash_flow": row["sloan"]["cash_flow"],
        "sloan_balance_sheet": row["sloan"]["balance_sheet"],
    }
    for name, block in blocks.items():
        assert block["value"] is None, name
        assert block["status"] == NOT_APPLICABLE, name
        assert block["reason"] == UNCLASSIFIED == "not_applicable_to_unclassified_balance_sheet", name
    assert row["piotroski"]["criteria_evaluated"] == 0
    assert row["piotroski"]["score"] is None
    counts = q["coverage"]["scores_computed"]
    assert counts["dupont_3"] > 0
    assert all(v == 0 for k, v in counts.items() if k != "dupont_3")


# ---------------------------------------------------------------------------
# Gardes, sur des payloads minimaux
# ---------------------------------------------------------------------------


def _payload(values: dict[str, dict[int, float]], forms: str = "10-K") -> dict[str, Any]:
    concepts = {}
    for name in xbrl_facts.CONCEPTS:
        series = [
            {"year": y, "value": v, "end": f"{y}-12-31", "filed": f"{y + 1}-02-15",
             "form": forms, "tag_used": name, "taxonomy": "us-gaap"}
            for y, v in sorted((values.get(name) or {}).items(), reverse=True)
        ]
        concepts[name] = {"unit": "USD", "period_type": "x", "series": series}
    return {"entity_name": "Test", "cik": "1", "taxonomy": "us-gaap",
            "currency": "USD", "concepts": concepts}


BASE = {
    "net_income": {2025: 10.0, 2024: 8.0, 2023: 6.0},
    "revenues": {2025: 100.0, 2024: 90.0},
    "assets": {2025: 200.0, 2024: 180.0, 2023: 170.0},
    "stockholders_equity": {2025: 50.0, 2024: 45.0},
    "pretax_income": {2025: 12.0},
    "operating_income": {2025: 14.0},
    "income_tax": {2025: 3.0},
    "long_term_debt": {2025: 40.0},
    "debt_current": {2025: 5.0},
    "cash_and_equivalents": {2025: 20.0},
    "assets_current": {2025: 60.0, 2024: 55.0},
    "liabilities_current": {2025: 30.0, 2024: 30.0},
}


def _q(values, **kw):
    return compute_quality(_payload(values), **kw)["years"][0]


def test_non_positive_equity_nulls_dupont_with_its_reason():
    """Perte sur fonds propres négatifs : un ROE « positif » serait faux."""
    row = _q({**BASE, "net_income": {2025: -10.0}, "stockholders_equity": {2025: -5.0}})
    for block in row["dupont"].values():
        assert block["value"] is None
        assert block["status"] == "undefined"
        assert block["reason"] == "non_positive_equity"


def test_losses_keep_dupont_three_but_null_dupont_five():
    row = _q({**BASE, "net_income": {2025: -4.0}, "pretax_income": {2025: -3.0},
              "operating_income": {2025: -2.0}})
    assert row["dupont"]["three_factor"]["value"] == pytest.approx(-4 / 50)
    five = row["dupont"]["five_factor"]
    assert five["value"] is None
    assert five["reason"] == "non_positive_pretax_or_operating_income"


def test_tax_rate_is_bounded_and_says_so():
    high = _q({**BASE, "income_tax": {2025: 9.0}})["roic"]
    assert high["tax_rate_effective"] == pytest.approx(0.75)
    assert high["tax_rate_applied"] == 0.5
    assert high["tax_rate_bounded"] is True
    assert high["value"] == pytest.approx(14 * 0.5 / (50 + 40 + 5 - 20))

    benefit = _q({**BASE, "income_tax": {2025: -2.0}})["roic"]
    assert benefit["tax_rate_applied"] == 0.0
    assert benefit["tax_rate_bounded"] is True
    assert benefit["value"] == pytest.approx(14 / 75)


def test_roic_needs_a_positive_pretax_income_and_invested_capital():
    loss = _q({**BASE, "pretax_income": {2025: -1.0}})["roic"]
    assert loss["value"] is None
    assert loss["reason"] == "tax_rate_undefined_non_positive_pretax_income"

    cash_rich = _q({**BASE, "cash_and_equivalents": {2025: 500.0}})["roic"]
    assert cash_rich["value"] is None
    assert cash_rich["reason"] == "non_positive_invested_capital"
    assert cash_rich["invested_capital"] == pytest.approx(50 + 40 + 5 - 500)


def test_current_debt_components_are_never_summed():
    """Deux composantes sans total : null, pas leur somme."""
    values = {k: v for k, v in BASE.items() if k != "debt_current"}
    both = _q({**values, "long_term_debt_current": {2025: 2.0},
               "short_term_borrowings": {2025: 3.0}})["roic"]
    assert both["value"] is None
    assert both["reason"] == "current_debt_components_without_total"
    assert "current_debt[2025]" in both["missing_inputs"]

    none = _q(values)["roic"]
    assert none["value"] is None
    assert none["reason"] == "current_debt_not_reported"

    total_wins = _q({**BASE, "long_term_debt_current": {2025: 2.0}})["roic"]
    assert total_wins["current_debt_basis"] == "debt_current"


def test_missing_debt_is_not_zero_debt():
    values = {k: v for k, v in BASE.items() if k != "long_term_debt"}
    roic = _q(values)["roic"]
    assert roic["value"] is None
    assert roic["status"] == "missing_inputs"
    assert roic["missing_inputs"] == ["long_term_debt[2025]"]


def test_piotroski_never_counts_a_missing_criterion_as_zero():
    row = _q(BASE)
    p = row["piotroski"]
    evaluated = [c for c in p["criteria"].values() if c["passed"] is not None]
    assert p["criteria_evaluated"] == len(evaluated) < 9
    assert p["score"] == sum(1 for c in evaluated if c["passed"])
    for c in p["criteria"].values():
        if c["passed"] is None:
            assert c["value"] is None
            assert c["missing_inputs"] or c["reason"]


def test_share_criterion_without_a_split_plan_is_null():
    values = {**BASE, "shares_outstanding_end": {2025: 100.0, 2024: 100.0}}
    crit = _q(values)["piotroski"]["criteria"]["no_share_issuance"]
    assert crit["passed"] is None
    assert crit["reason"] == "split_plan_unavailable"


def test_altman_z_reasons_are_explicit():
    values = {**BASE, "retained_earnings": {2025: 30.0}, "liabilities": {2025: 150.0},
              "shares_outstanding_end": {2025: 10.0}}
    usd = {"status": "loaded", "quote_currency": "USD",
           "closes": [("2025-12-24", 7.0)], "splits": []}

    def z(**kw):
        return _q(values, **kw)["altman"]["z"]

    ok = z(market=usd, issuer={"sic": 3000})
    assert ok["status"] == "computed"
    assert ok["market_value_of_equity"]["value"] == 70.0
    assert ok["market_value_of_equity"]["price_date"] == "2025-12-24"

    assert z(market={**usd, "closes": [("2025-12-20", 7.0)]},
             issuer={"sic": 3000})["reason"] == "no_close_near_fiscal_year_end"
    assert z(market={**usd, "quote_currency": "EUR"},
             issuer={"sic": 3000})["reason"] == "quote_currency_differs_from_presentation_currency"
    assert z(market={"status": "unavailable", "reason": "price_source_unavailable"},
             issuer={"sic": 3000})["reason"] == "price_source_unavailable"
    assert z(market=usd, issuer={"sic": None})["reason"] == "sic_unavailable"
    services = z(market=usd, issuer={"sic": 7372})
    assert services["status"] == NOT_APPLICABLE
    assert services["reason"] == "outside_calibration_population_use_z_double_prime"
    z2 = _q(values, market=usd, issuer={"sic": 7372})["altman"]["z_double_prime"]
    assert z2["status"] == "computed"


def test_missing_total_liabilities_is_never_rebuilt():
    """EOG et KO ne taguent pas `Liabilities` : pas d'actif − fonds propres.

    D33 (option A) n'y change rien : le seul passif reconstruit lu est celui du
    bloc `liabilities_reconstructed`, nommé (`test_passif_reconstruit.py`) ;
    `/quality` ne le fabrique jamais à partir des concepts."""
    values = {**BASE, "retained_earnings": {2025: 30.0}}
    z2 = _q(values)["altman"]["z_double_prime"]
    assert z2["value"] is None
    assert z2["missing_inputs"] == ["liabilities[2025]"]


def test_beneish_reports_non_positive_denominators():
    values = {
        **BASE,
        "accounts_receivable": {2025: 10.0, 2024: 0.0},
        "gross_profit": {2025: 40.0, 2024: 35.0},
        "ppe_net": {2025: 50.0, 2024: 45.0},
        "depreciation_amortization": {2025: 5.0, 2024: 4.0},
        "sga": {2025: 10.0, 2024: 9.0},
        "long_term_debt": {2025: 40.0, 2024: 35.0},
        "operating_cash_flow": {2025: 12.0},
    }
    ben = _q(values)["beneish"]
    assert ben["value"] is None
    assert ben["missing_variables"] == ["dsri"]
    assert ben["reason"] == "non_positive_denominator:dsri"
    assert ben["status"] == "undefined"


def test_sloan_balance_sheet_refuses_a_changing_debt_basis():
    values = {
        **BASE,
        "debt_current": {2025: 5.0},
        "long_term_debt_current": {2024: 4.0},
        "cash_and_equivalents": {2025: 20.0, 2024: 18.0},
        "income_taxes_payable": {2025: 1.0, 2024: 1.0},
        "depreciation_amortization": {2025: 3.0},
        "operating_cash_flow": {2025: 9.0},
    }
    s = _q(values)["sloan"]
    assert s["balance_sheet"]["value"] is None
    assert s["balance_sheet"]["reason"] == "current_debt_basis_changed"
    assert s["cash_flow"]["value"] == pytest.approx((10 - 9) / 190)


def test_scores_are_literature_references_never_verdicts():
    """Aucun mot de verdict dans le payload, jamais."""
    text = json.dumps([_served(s) for s in SIC]).lower()
    for word in ("manipulat", "fraud", "faillite", "bankrupt", "distress",
                 "safe zone", "grey zone", "halal", "aaoifi"):
        assert word not in text, word
    beneish = quality_scores.DEFINITIONS["beneish"]
    assert beneish["reference_thresholds"] == [BENEISH_THRESHOLD] == [-1.78]
    assert quality_scores.DEFINITIONS["altman_z"]["reference_thresholds"] == [1.81, 2.99]
    assert quality_scores.DEFINITIONS["altman_z2"]["reference_thresholds"] == [1.10, 2.60]


def test_every_block_names_its_definition_and_every_definition_its_doc():
    doc = (Path(__file__).parents[1] / "docs" / "quality-scores.md").read_text(encoding="utf-8")
    for name, definition in quality_scores.DEFINITIONS.items():
        anchor = definition["doc"].split("#")[1]
        assert f'id="{anchor}"' in doc, anchor
        assert definition["inputs"] and definition["formula"] and definition["reference"]
    row = year("AAPL", 2025)
    for block in (row["dupont"]["three_factor"], row["roic"], row["piotroski"],
                  row["altman"]["z"], row["beneish"], row["sloan"]["cash_flow"]):
        assert block["definition"] in quality_scores.DEFINITIONS


def test_input_tags_are_served_as_year_ranges():
    tags = _served("AAPL")["input_tags"]["revenues"]
    assert tags[-1]["tag"] == "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"
    assert tags[-1]["to"] == 2025
    assert all(r["from"] <= r["to"] for r in tags)


@pytest.mark.parametrize("symbol", ["AAPL", "CAT", "RIO", "JPM"])
def test_payload_stays_under_the_mcp_ceiling(symbol):
    envelope = {"source": "edgar", "data": _served(symbol), "symbol": symbol,
                "family": "quality"}
    assert len(json.dumps(envelope).encode()) < 200_000


# ---------------------------------------------------------------------------
# Concepts v5 de `xbrl_facts`
# ---------------------------------------------------------------------------

NEW_CONCEPTS = ("retained_earnings", "ppe_net", "sga", "income_taxes_payable",
                "shares_outstanding_end")


def test_v5_appends_five_concepts_without_touching_the_thirty_others():
    names = list(xbrl_facts.CONCEPTS)
    # `share_issuance_proceeds` (v6) s'est inséré AVANT ces cinq-là, dans la
    # section des flux où il a sa place sémantique : on vérifie donc
    # l'ensemble, pas la queue de la liste. Le compteur, lui, reste épinglé.
    assert tuple(names[-5:]) == NEW_CONCEPTS
    assert len(names) == 37
    other_tags = {
        tag for name, c in xbrl_facts.CONCEPTS.items() if name not in NEW_CONCEPTS
        for tag in c.usgaap + c.ifrs
    }
    for name in NEW_CONCEPTS:
        concept = xbrl_facts.CONCEPTS[name]
        # Un tag par chaîne, et aucun ne concurrence un concept existant.
        assert len(concept.usgaap) == 1 and len(concept.ifrs) == 1, name
        assert not set(concept.usgaap + concept.ifrs) & other_tags, name


def test_v5_leaves_the_thirty_v4_series_unchanged():
    """Chaque concept se construit seul : retirer les cinq nouveaux ne change
    aucune des trente autres séries (contrôle complet sur le bulk :
    `docs/phase0/quality-scores.md` §1)."""
    for path in ("quality/AAPL", "xbrl/RIO", "xbrl/TM", "xbrl/SAP"):
        facts = json.loads((ROOT / f"{path}.json").read_text(encoding="utf-8"))
        full = xbrl_facts.extract_fundamentals(facts)
        taxonomy, currency = xbrl_facts.profile(facts)
        order = xbrl_facts.taxonomy_order(taxonomy)
        # Dette D73 : les instants se filtrent sur les clôtures de l'émetteur,
        # lues sur TOUS ses faits ; un concept seul les reçoit donc d'en haut
        # (sans elles, TM 2019 reprend son bilan d'ouverture du 2019-04-01).
        closings = xbrl_facts.fiscal_year_ends(facts)
        for name, concept in xbrl_facts.CONCEPTS.items():
            if name in NEW_CONCEPTS:
                continue
            alone, _ = xbrl_facts.build_concept(facts, concept, currency, order, closings)
            # Dette D12 : la garde d'échelle retire du BPA les exercices
            # déposés en cents (RIO 2015-2017) et les NOMME. Seuls ceux-là
            # peuvent manquer, et un BPA retiré sans être nommé ferait rougir.
            rejected = {
                r["year"]
                for r in full["coverage"]["per_share_scale_check"]["rejected"]
                if r["concept"] == name
            }
            alone = [row for row in alone if row["year"] not in rejected]
            assert full["concepts"][name]["series"] == alone, (path, name)


def test_retained_earnings_can_be_negative_and_is_served_as_is():
    series = _fundamentals("quality/AAPL")["concepts"]["retained_earnings"]["series"]
    assert series[0]["value"] == -14_264_000_000.0
    assert series[0]["tag_used"] == "RetainedEarningsAccumulatedDeficit"


# ---------------------------------------------------------------------------
# Service : cache, marché, SIC
# ---------------------------------------------------------------------------


class _Recorder(FakeCache):
    def __init__(self, primed: dict | None = None) -> None:
        self.primed = primed or {}
        self.written: dict[str, Any] = {}

    async def get(self, key):
        return self.primed.get(key)

    async def set(self, key, value, ttl):
        self.written[key] = (value, ttl)


class _Edgar:
    def __init__(self, fundamentals, cache=None, submissions=None, error=None):
        self.fundamentals = fundamentals
        self.cache = cache or _Recorder()
        self.submissions = submissions
        self.error = error
        self.calls = 0

    async def get_fundamentals_long(self, symbol):
        self.calls += 1
        if self.error:
            raise self.error
        return self.fundamentals

    async def get_submissions(self, symbol):
        if isinstance(self.submissions, Exception):
            raise self.submissions
        return self.submissions

    async def get_submissions_resolved(self, symbol):
        # R13-1a : la route lit aussi l'index résolu pour `shelf_registration`
        return await self.get_submissions(symbol), {"merged": False}


class _Yf:
    def __init__(self, symbol="AAPL", fail=False):
        self.raw = _market_raw()[symbol]
        self.fail = fail
        self.calls: list[str] = []

    async def get_info(self, symbol):
        self.calls.append("info")
        if self.fail:
            raise SourceUnavailableError("yfinance", "boom")
        return {"currency": self.raw["currency"]}

    async def get_history(self, symbol, period="max", interval="1d", *, auto_adjust=True):
        self.calls.append(f"history:{period}:{auto_adjust}")
        # Toute ligne yfinance porte `Stock Splits`, d'où le plan se lit (D136).
        return [{**row, "Stock Splits": 0.0} for row in self.raw["history"]] + [
            {"Date": when, "Close": None, "Stock Splits": ratio}
            for when, ratio in self.raw["splits"].items()
        ]


class _YfFundamentals:
    """Service yfinance doublé pour le chemin HORS SEC.

    Il sert le payload que `yf_fundamentals` bâtit depuis une fixture d'états
    réels (`tests/fixtures/yf_fundamentals/AIXA.DE.json`, figée par
    `scripts.extract_yf_fundamentals_fixtures`). Le détail de ce chemin est
    testé dans `tests/test_yf_fundamentals.py` ; ici on vérifie seulement que
    la ROUTE y mène.
    """

    def __init__(self) -> None:
        self.cache = FakeCache()

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        raw = json.loads(
            (ROOT / "yf_fundamentals" / "AIXA.DE.json").read_text(encoding="utf-8")
        )
        return yf_fundamentals.build_fundamentals_long(
            raw["income"], raw["balance"], raw["cashflow"], raw["info"]
        )


def test_service_caches_the_full_payload_under_a_versioned_key():
    edgar = _Edgar(_fundamentals("quality/AAPL"),
                   submissions={"sic": "3571", "sicDescription": "Electronic Computers"})
    yf = _Yf()
    out = run(quality.get_quality("aapl", edgar, yf, years=2))

    assert len(out["years"]) == 2
    assert out["coverage"]["years_served"] == 2
    assert out["coverage"]["years_available"] == 19
    # D138 : `status` et `reason` séparent un SIC lu d'une panne de la SEC.
    assert out["issuer"] == {"status": "loaded", "reason": None,
                             "sic": 3571, "sic_description": "Electronic Computers"}
    assert out["market_data"]["status"] == "loaded"
    assert "closes" not in out["market_data"]
    # Prix coté, pas rendement total : `auto_adjust=False`.
    assert "history:max:False" in yf.calls

    (key, (payload, ttl)), = edgar.cache.written.items()
    assert key == "quality:AAPL:" + quality.QUALITY_CACHE_VERSION.upper()
    assert ttl == 86400
    assert len(payload["years"]) == 19, "le payload caché est complet"

    hit = _Edgar(None, cache=_Recorder({key: payload}))
    again = run(quality.get_quality("AAPL", hit, None))
    assert hit.calls == 0
    assert len(again["years"]) == 19


def test_service_never_asks_prices_for_a_20f_filer():
    yf = _Yf()
    edgar = _Edgar(_fundamentals("xbrl/RIO"), submissions={"sic": "1000"})
    out = run(quality.get_quality("RIO", edgar, yf))
    assert yf.calls == []
    assert out["market_data"] == {"status": "not_requested",
                                  "reason": "no_domestic_share_count",
                                  "source": "yfinance"}


@pytest.mark.parametrize("withheld, reason", [
    # D169 : TTAN et V (aucun point déposé), BA (retiré par D160) : des 10-K,
    # qui recevaient la raison des 20-F.
    ([], "no_period_end_share_count"),
    ([{"year": 2025}], "share_count_filed_is_issued_shares"),
])
def test_a_10k_filer_without_a_closing_count_is_not_called_foreign(withheld, reason):
    fundamentals = copy.deepcopy(_fundamentals("quality/AAPL"))
    fundamentals["concepts"]["shares_outstanding_end"]["series"] = []
    fundamentals["coverage"]["issued_shares_check"] = {"withheld": withheld}
    yf = _Yf()
    market_data = run(quality.load_market("X", fundamentals, yf))
    assert yf.calls == []
    assert market_data == {"status": "not_requested", "reason": reason,
                           "source": "yfinance"}


def test_service_never_asks_prices_for_a_bank():
    yf = _Yf()
    edgar = _Edgar(_fundamentals("quality/JPM"), submissions={"sic": "6021"})
    out = run(quality.get_quality("JPM", edgar, yf))
    assert yf.calls == []
    assert out["market_data"]["reason"] == "unclassified_balance_sheet"


def test_service_degrades_when_prices_or_sic_fail():
    edgar = _Edgar(_fundamentals("quality/AAPL"),
                   submissions=SourceUnavailableError("edgar", "HTTP 503"))
    out = run(quality.get_quality("AAPL", edgar, _Yf(fail=True)))
    assert out["market_data"]["status"] == "unavailable"
    assert out["issuer"]["sic"] is None
    row = out["years"][0]
    assert row["altman"]["z"]["value"] is None
    assert row["altman"]["z"]["reason"] == "sic_unavailable"
    assert row["altman"]["z_double_prime"]["value"] is not None
    assert row["piotroski"]["criteria"]["no_share_issuance"]["reason"] == "split_plan_unavailable"


def test_service_lets_the_coverage_gate_through():
    edgar = _Edgar(None, error=OutOfCoverageError("VTI", "ffd"))
    with pytest.raises(OutOfCoverageError):
        run(quality.get_quality("VTI", edgar, None))


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------


def make_client(edgar, yf=None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = None
    app.state.edgar = edgar
    app.state.yfinance = yf
    return TestClient(app)


def test_route_serves_the_edgar_envelope():
    edgar = _Edgar(_fundamentals("quality/AAPL"), submissions={"sic": "3571"})
    r = make_client(edgar, _Yf()).get("/api/v1/ticker/AAPL/quality?years=3")
    assert r.status_code == 200
    body = r.json()
    assert (body["source"], body["family"], body["symbol"]) == ("edgar", "quality", "AAPL")
    assert [y["fiscal_year"] for y in body["data"]["years"]] == [2025, 2024, 2023]
    # index sans aucun dépôt : liste vide servie, jamais une raison d'absence
    assert body["shelf_registration"]["registrations"] == []
    assert body["shelf_registration_unavailable_reason"] is None


def test_route_serves_a_non_us_listing_from_yfinance_without_touching_edgar():
    """Le 2026-09-18, cette famille est SORTIE de la gate US.

    Elle y était parce que sa seule source était la SEC ; les états normalisés
    de Yahoo en fournissent une seconde, mesurée sur 31 cotations locales. Ce
    qui ne change pas : EDGAR n'est pas appelé pour une cotation non US — le
    plan de routing la mène directement à yfinance, sans un aller-retour
    inutile chez une source qui n'a rien.
    """
    edgar = _Edgar(None)
    r = make_client(edgar, _YfFundamentals()).get("/api/v1/ticker/AIXA.DE/quality")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "yfinance"
    assert edgar.calls == 0
    assert body["data"]["taxonomy"] == yf_fundamentals.YF_TAXONOMY
    # Huit familles sur neuf : le Z d'ORIGINE est le seul refusé, et sa raison
    # nomme le code SIC — pas un « ratio ADR inconnu », qui serait faux ici.
    row = body["data"]["years"][0]
    assert row["altman"]["z"]["reason"] == "sic_unavailable"
    assert row["altman"]["z_double_prime"]["value"] is not None
    assert row["dupont"]["three_factor"]["value"] is not None
    assert (
        body["data"]["market_data"]["reason"] == "altman_z_requires_a_sec_sic_code"
    )


def test_a_non_us_listing_without_a_wired_yfinance_service_degrades_to_503():
    """Dégradation gracieuse : source non câblée ⇒ 503, jamais un 500.

    C'est la règle transverse du dépôt appliquée au chemin neuf : l'app doit
    démarrer sans aucune variable d'environnement, donc `app.state.yfinance`
    peut valoir `None`.
    """
    r = make_client(_Edgar(None), None).get("/api/v1/ticker/AIXA.DE/quality")
    assert r.status_code == 503


def test_route_turns_the_post_fetch_gate_into_a_404():
    edgar = _Edgar(None, error=OutOfCoverageError("VTI", "ffd"))
    r = make_client(edgar).get("/api/v1/ticker/VTI/quality")
    assert r.status_code == 404
    assert r.json()["error"] == "out_of_coverage"


def test_route_rejects_a_nonsense_years_bound():
    r = make_client(_Edgar(None)).get("/api/v1/ticker/AAPL/quality?years=0")
    assert r.status_code == 422

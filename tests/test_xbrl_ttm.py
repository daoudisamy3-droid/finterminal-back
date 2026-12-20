"""D228 — douze mois glissants depuis les dépôts SEC, et le multiple qui en sort.

`GOOGL.json` : companyfacts réels (archive SEC du 2026-11-23), réduits aux balises
lues. Mesure et critères : `docs/phase0/multiple-douze-mois.md`.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.services import relative_valuation as rv, xbrl_facts, xbrl_ttm

FIXTURE = Path(__file__).parent / "fixtures" / "xbrl_ttm" / "GOOGL.json"
NI = "NetIncomeLoss"
UNTIL = date(2026, 12, 18)


@pytest.fixture
def facts() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def parsed(facts: dict[str, Any]) -> dict[str, Any]:
    data = xbrl_facts.extract_fundamentals(facts)
    data["trailing_twelve_months"] = xbrl_ttm.extract_trailing(
        facts, data["taxonomy"], data["currency"], data["concepts"]
    )
    return data


def net_income(facts: dict[str, Any]) -> dict[str, Any]:
    return parsed(facts)["trailing_twelve_months"]["concepts"]["net_income"]


def rows(facts: dict[str, Any]) -> list[dict[str, Any]]:
    return facts["facts"]["us-gaap"][NI]["units"]["USD"]


def ytd(facts: dict[str, Any], year: int) -> list[dict[str, Any]]:
    return [r for r in rows(facts)
            if r.get("start") == f"{year}-01-01" and r["end"] == f"{year}-09-30"]


def bands(data: dict[str, Any], until: date = UNTIL) -> dict[str, Any]:
    market = {"status": "loaded", "reason": None, "source": "t", "price_series": "t",
              "quote_currency": "USD", "splits": [],
              "closes": [("2024-12-31", 190.0), ("2025-12-31", 310.0), ("2026-12-18", 280.0)]}
    return rv.compute_valuation_bands(data, market, until=until)


def test_the_window_is_the_year_plus_this_year_minus_last_year(facts):
    cell = net_income(facts)
    assert cell["value"] == 235_694_000_000
    assert cell["value"] == (
        cell["fiscal_year_value"] + cell["year_to_date"] - cell["prior_year_to_date"])
    assert (cell["end"], cell["basis"]) == ("2026-09-30", xbrl_ttm.ROLLED)


def test_without_a_10q_since_the_close_the_year_is_the_window(facts):
    for node in facts["facts"]["us-gaap"].values():
        for unit, kept in node["units"].items():
            node["units"][unit] = [r for r in kept if r["end"] <= "2025-12-31"]
    cell = net_income(facts)
    assert (cell["value"], cell["basis"]) == (132_170_000_000, xbrl_ttm.FISCAL_YEAR)


def test_a_restated_comparative_is_refused(facts):
    latest = max(ytd(facts, 2025), key=lambda r: r["filed"])
    latest["val"] *= 1.1
    assert net_income(facts)["value"] is None
    assert net_income(facts)["reason"] == xbrl_ttm.COMPARATIVE_RESTATED


def test_a_comparative_from_another_filing_is_not_borrowed(facts):
    accn = ytd(facts, 2026)[0]["accn"]
    rows(facts)[:] = [r for r in rows(facts)
                      if not (r["accn"] == accn and r["end"] == "2025-09-30")]
    assert net_income(facts)["reason"] == xbrl_ttm.COMPARATIVE_MISSING


def test_a_tag_silent_in_the_latest_quarter_is_refused_not_stopped_earlier(facts):
    """Le semestre existe, mais d'autres postes vont jusqu'à septembre : deux
    arrêtés dans un même multiple compareraient deux périodes."""
    rows(facts)[:] = [r for r in rows(facts) if r["end"] != "2026-09-30"]
    cell = net_income(facts)
    assert (cell["value"], cell["reason"]) == (None, xbrl_ttm.INTERIM_MISSING)


def test_a_year_to_date_in_thousands_is_refused(facts):
    for r in ytd(facts, 2026):
        r["val"] = r["val"] / 2000
    assert net_income(facts)["reason"] == xbrl_ttm.SCALE


def test_a_non_us_gaap_issuer_has_no_window():
    out = xbrl_ttm.extract_trailing({}, "ifrs-full", "USD", {})
    assert out == {"end": None, "reason": xbrl_ttm.NOT_US_GAAP_USD, "concepts": {}}


def test_both_multiples_are_served_each_with_its_percentile(facts):
    out = bands(parsed(facts))
    pe = out["bands"]["pe"]
    cap = out["current"]["market_value_of_equity"]["value"]
    assert pe["current"] == pytest.approx(cap / 132_170e6)
    assert pe["ttm"] == pytest.approx(cap / 235_694e6)
    assert pe["current_basis"] == "last_fiscal_year"
    assert pe["ttm_reason"] is None
    assert out["current_ttm"]["window_end"] == "2026-09-30"
    # La lecture s'inverse : c'est tout l'objet de D228.
    assert pe["distribution"]["ttm_percentile"] == 0.0
    assert pe["distribution"]["current_percentile"] > 0.0


def test_the_fiscal_year_multiple_does_not_move(facts):
    data = parsed(facts)
    without = copy.deepcopy(data)
    del without["trailing_twelve_months"]
    a, b = bands(data), bands(without)
    assert a["current"] == b["current"] and a["history"] == b["history"]
    assert b["bands"]["pe"]["ttm"] is None
    assert b["bands"]["pe"]["ttm_reason"] == rv.TTM_NOT_LOADED


def test_a_refusal_reaches_the_band_by_name(facts):
    out = bands(parsed(facts))["bands"]
    assert out["pb"]["ttm"] is None and out["pb"]["ttm_reason"] == rv.TTM_BALANCE_SHEET
    # La fixture ne porte aucune dotation : le poste absent est nommé.
    assert out["ev_ebitda"]["ttm_reason"] == xbrl_ttm.NO_FISCAL_YEAR


def test_a_negative_twelve_months_is_not_a_missing_one(facts):
    data = parsed(facts)
    data["trailing_twelve_months"]["concepts"]["net_income"]["value"] = -1.0
    assert bands(data)["bands"]["pe"]["ttm_reason"] == "non_positive_earnings"


def test_a_stale_window_is_refused(facts):
    out = bands(parsed(facts), until=date(2027, 6, 1))
    assert out["bands"]["pe"]["ttm"] is None
    assert out["bands"]["pe"]["ttm_reason"] == rv.TTM_TOO_OLD
    assert out["bands"]["pe"]["current"] is not None


# --- D234 : les trimestres de 12 et 16 semaines (`PEP.json`, même archive). ---


@pytest.fixture
def pepsi() -> dict[str, Any]:
    return json.loads(FIXTURE.with_name("PEP.json").read_text(encoding="utf-8"))


def keep_rows(facts: dict[str, Any], wanted: Any) -> dict[str, Any]:
    for node in facts["facts"]["us-gaap"].values():
        for unit, kept in node["units"].items():
            node["units"][unit] = [r for r in kept if wanted(r)]
    return facts


def test_a_36_week_year_to_date_is_read(pepsi):
    """252 jours, sous les 260 des neuf mois : la fenêtre s'arrêtait en mars."""
    cell = net_income(pepsi)
    assert (cell["value"], cell["end"]) == (10_896_000_000, "2026-09-05")


def test_a_24_week_year_to_date_replaces_the_march_window(pepsi):
    """Fin juillet, la fenêtre de mars était encore servie comme la dernière."""
    cell = net_income(keep_rows(pepsi, lambda r: r["filed"] <= "2026-08-31"))
    assert (cell["end"], cell["basis"]) == ("2026-06-13", xbrl_ttm.ROLLED)


def test_a_16_week_first_quarter_is_not_taken_for_a_silent_year(facts):
    """Sans lui, l'exercice clos sortait « dernier rapport déposé »."""
    keep_rows(facts, lambda r: r["end"] <= "2025-12-31")
    source = next(r for r in rows(facts) if r["form"] == "10-K" and r["end"] == "2025-12-31")
    for year, val in ((2026, 50e9), (2025, 40e9)):
        rows(facts).append({
            **source, "start": f"{year}-01-01", "end": f"{year}-04-22", "val": val,
            "form": "10-Q", "accn": "x", "filed": "2026-05-20",
        })
    cell = net_income(facts)
    assert (cell["value"], cell["basis"]) == (142_170_000_000, xbrl_ttm.ROLLED)


def test_an_unproven_newer_year_to_date_refuses_the_older_window(pepsi):
    accns = {r["accn"] for r in rows(pepsi) if r["end"] == "2026-09-05"}
    rows(pepsi)[:] = [r for r in rows(pepsi)
                      if r["accn"] not in accns or r["end"] >= "2026-01-01"]
    cell = net_income(pepsi)
    assert (cell["value"], cell["reason"]) == (None, xbrl_ttm.COMPARATIVE_MISSING)

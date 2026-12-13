"""Dette D160 : des actions ÉMISES déposées sous le tag des actions en circulation.

Mesure : `docs/phase0/actions-emises.md`. Boeing sert 1 012 261 159 actions fin
2025 quand la page de garde du même 10-K en porte 785 347 096. La valeur est
retirée, jamais remplacée par la soustraction (critère K2 non tenu).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.services import quality_scores
from app.services import relative_valuation as rv
from app.services.xbrl_facts import extract_fundamentals

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"
END = "shares_outstanding_end"


def _facts(years: dict[int, dict[str, Any]]) -> dict[str, Any]:
    """Un 10-K par exercice ; `C` peut porter plusieurs nombres (classes)."""
    gaap: dict[str, list[dict[str, Any]]] = {}
    dei: list[dict[str, Any]] = []
    tags = {"T": "CommonStockSharesOutstanding", "I": "CommonStockSharesIssued",
            "N": "TreasuryStockCommonShares"}
    money: list[dict[str, Any]] = []
    for year, v in years.items():
        base = {"end": f"{year}-12-31", "filed": f"{year + 1}-02-01", "accn": str(year), "form": "10-K"}
        money.append({**base, "start": f"{year}-01-01", "val": 1})
        for key, tag in tags.items():
            if v.get(key) is not None:
                gaap.setdefault(tag, []).append({**base, "val": v[key]})
        for count in v.get("C", ()):
            dei.append({**base, "end": f"{year + 1}-01-20", "val": count})
    return {"entityName": "X", "cik": 1, "facts": {
        "us-gaap": {"Revenues": {"units": {"USD": money}},
                    **{t: {"units": {"shares": rows}} for t, rows in gaap.items()}},
        "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": dei}}}}}


def _served(years: dict[int, dict[str, Any]]) -> tuple[dict[int, float], dict[int, str]]:
    data = extract_fundamentals(_facts(years))
    check = data["coverage"]["issued_shares_check"]
    return ({r["year"]: r["value"] for r in data["concepts"][END]["series"]},
            {w["year"]: w["basis"] for w in check["withheld"]})


def test_boeing_is_withheld_and_the_filed_figure_is_named():
    data = extract_fundamentals(json.loads((FIXTURES / "BA.json").read_text(encoding="utf-8")))
    # 2008 et 2009 compris, sans page de garde propre : le même nombre d'actions émises.
    assert data["concepts"][END]["series"] == []
    assert END in data["coverage"]["missing_concepts"]
    latest = data["coverage"]["issued_shares_check"]["withheld"][0]
    assert latest["year"] == 2025 and latest["basis"] == "cover_page_contradicts"
    assert latest["value_filed"] == 1_012_261_159 and latest["cover_page"] == 785_347_096


def test_a_tag_the_cover_page_confirms_is_kept():
    """Diodes, W. R. Berkley : le tag est juste, la soustraction fausse."""
    assert _served({2025: {"T": 100, "I": 100, "N": 20, "C": [100]}}) == ({2025: 100.0}, {})


def test_what_the_cover_page_cannot_settle_is_kept():
    for cover in ([80, 5], [], [140]):  # deux classes, rien, division
        assert _served({2025: {"T": 100, "I": 100, "N": 20, "C": cover}}) == ({2025: 100.0}, {})
    # Aucune action propre déposée : jamais zéro supposé, jamais de soupçon.
    assert _served({2025: {"T": 100, "I": 100, "C": [80]}}) == ({2025: 100.0}, {})
    # Le tag n'est pas les actions émises.
    assert _served({2025: {"T": 90, "I": 100, "N": 20, "C": [80]}}) == ({2025: 90.0}, {})


def test_an_unsettled_year_goes_with_its_contradicted_neighbour():
    """Sinon le changement de définition se lirait comme un rachat d'actions."""
    served, withheld = _served({
        2023: {"T": 100, "I": 100, "N": 3, "C": [97]},   # 3 % : C ne départage pas
        2024: {"T": 100, "I": 100, "N": 20, "C": [80]},
        2025: {"T": 100, "I": 100, "N": 20, "C": [100]},  # confirmé : gardé
    })
    assert served == {2025: 100.0}
    assert withheld == {2024: "cover_page_contradicts", 2023: "unsettled_beside_contradicted"}


def test_a_value_corrected_by_a_later_filing_is_kept():
    facts = _facts({2024: {"T": 100, "I": 100, "N": 20, "C": [80]},
                    2025: {"T": 79, "I": 100, "N": 21, "C": [79]}})
    rows = facts["facts"]["us-gaap"]["CommonStockSharesOutstanding"]["units"]["shares"]
    rows.append({**rows[1], "end": "2024-12-31", "val": 80})
    data = extract_fundamentals(facts)
    assert {r["year"]: r["value"] for r in data["concepts"][END]["series"]} == {2025: 79.0, 2024: 80.0}
    assert data["coverage"]["issued_shares_check"]["withheld"] == []


def _payload(withheld: list[int]) -> dict[str, Any]:
    def rows(years, value):
        return {"series": [{"year": y, "value": value, "form": "10-K", "filed": f"{y + 1}-02-01",
                            "end": f"{y}-12-31"} for y in years]}
    return {"currency": "USD", "concepts": {
        END: rows([y for y in range(2016, 2026) if y not in withheld], 100.0),
        "shares_outstanding_diluted": rows(range(2016, 2026), 80.0)},
        "coverage": {"issued_shares_check": {"withheld": [{"year": y} for y in withheld]}}}


def test_the_market_value_falls_back_when_the_latest_year_is_withheld():
    """Rester sur la clôture rendrait le multiple courant `null` quand la
    moyenne diluée est publiée. Un trou plus ancien (IQVIA 2016) ne change rien."""
    series = quality_scores._Series(_payload([2024, 2025]))
    assert rv.share_count_concept(series) == (rv.SHARES_DILUTED, "period_end_share_count_is_issued_shares")
    for withheld in ([], [2017]):
        series = quality_scores._Series(_payload(withheld))
        assert rv.share_count_concept(series) == (rv.SHARES_END, None)


def test_the_two_scores_say_why():
    data = _payload([2025])
    for name, value in (("assets_current", 5.0), ("liabilities_current", 2.0), ("assets", 10.0),
                        ("liabilities", 6.0), ("retained_earnings", 1.0), ("operating_income", 1.0),
                        ("revenues", 9.0), ("net_income", 1.0), ("stockholders_equity", 4.0)):
        data["concepts"][name] = {"series": [
            {"year": y, "value": value, "form": "10-K", "filed": f"{y + 1}-02-01", "end": f"{y}-12-31"}
            for y in (2024, 2025)]}
    year = quality_scores.compute_quality(
        data, {"status": "not_requested", "reason": "no_domestic_share_count"},
        {"sic": 3721, "status": "loaded"})["years"][0]
    reason = "share_count_filed_is_issued_shares"
    assert year["altman"]["z"]["reason"] == reason and year["altman"]["z"]["value"] is None
    assert year["altman"]["z_double_prime"]["value"] is not None
    criteria = year["piotroski"]["criteria"]
    assert [c["reason"] for c in criteria.values() if c.get("reason")].count(reason) == 1

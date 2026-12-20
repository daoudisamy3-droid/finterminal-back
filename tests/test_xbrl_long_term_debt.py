"""Dette D224 : `LongTermDebt` est un total, une part non courante ou un reste.

Mesure : `docs/phase0/dette-postes.md`. Les montants sont ceux des 10-K, en
millions de dollars.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.services import dcf
from app.services import quality_scores as qs
from app.services.xbrl_facts import extract_fundamentals

TAGS = {
    "NC": "LongTermDebtNoncurrent",
    "T": "LongTermDebt",
    "CL": "LongTermDebtAndCapitalLeaseObligations",
    "C": "LongTermDebtCurrent",
    "CLC": "LongTermDebtAndCapitalLeaseObligationsCurrent",
    "DC": "DebtCurrent",
    "ST": "ShortTermBorrowings",
    "INT": "InterestExpense",
}


def _data(years: dict[int, dict[str, float]]) -> dict[str, Any]:
    gaap: dict[str, list[dict[str, Any]]] = {}
    for year, values in years.items():
        base = {"end": f"{year}-12-31", "filed": f"{year + 1}-02-01", "accn": str(year), "form": "10-K"}
        flow = {**base, "start": f"{year}-01-01"}
        gaap.setdefault("Revenues", []).append({**flow, "val": 1})
        for key, value in values.items():
            gaap.setdefault(TAGS[key], []).append({**(flow if key == "INT" else base), "val": value})
    return extract_fundamentals({"entityName": "X", "cik": 1, "facts": {
        "us-gaap": {tag: {"units": {"USD": rows}} for tag, rows in gaap.items()}}})


def _served(**values: float) -> tuple[float, str, float | None]:
    """(dette à long terme, balise, dette totale) de l'exercice 2025."""
    data = _data({2025: values})
    point = data["concepts"]["long_term_debt"]["series"][0]
    return point["value"], point["tag_used"], dcf.total_debt(qs._Series(data), 2025)[0]


def test_a_residual_line_gives_way_to_the_balance_sheet_line():
    """Marriott : 23 M$ servis pour 14 995 au bilan."""
    assert _served(T=23, CL=14_995, CLC=1_209) == (14_995, TAGS["CL"], 16_204)


def test_a_total_gives_way_and_the_current_part_is_counted_once():
    """Boeing : 53 848 + 8 461 = 62 309 servis, 54 098 déposés."""
    assert _served(T=53_848, CL=45_637, DC=8_461) == (45_637, TAGS["CL"], 54_098)


def test_the_current_part_follows_the_perimeter_of_the_line_served():
    """Domino's 2024 : 0,1 M$ sous la balise stricte, 1 149,7 au bilan."""
    data = _data({2024: {"T": 14.7, "CL": 3_825.7, "C": 0.1, "CLC": 1_149.7}})
    current = data["concepts"]["long_term_debt_current"]["series"][0]
    assert (current["value"], current["tag_used"]) == (1_149.7, TAGS["CLC"])
    assert dcf.total_debt(qs._Series(data), 2024)[0] == pytest.approx(4_975.4)


@pytest.mark.parametrize("values", [
    {"T": 383.4, "CL": 16.5, "CLC": 16.5},                  # Vivid Seats : CL est le reste
    {"T": 10.0, "CL": 0.0, "CLC": 0.0},                     # CPI Aerostructures
    {"T": 17_043, "CL": 15_842, "CLC": 1_201, "ST": 1_800},  # Vistra : part courante non résolue
    {"T": 45.0, "CL": 27.5},                                # Aquestive : aucune part courante
])
def test_the_line_that_does_not_cover_the_total_is_not_served(values):
    data = _data({2025: values})
    point = data["concepts"]["long_term_debt"]["series"][0]
    assert (point["value"], point["tag_used"]) == (values["T"], TAGS["T"])
    assert data["coverage"]["long_term_debt_check"]["replaced"] == []


def test_the_noncurrent_tag_stays_first():
    """Imperial Oil : 3 447 hors locations, 3 978 avec ; Yahoo suit la première."""
    assert _served(NC=3_447, T=3_466, CL=3_978, DC=19) == (3_447, TAGS["NC"], 3_466)


def test_the_discarded_figure_is_named():
    check = _data({2025: {"T": 23, "CL": 14_995, "CLC": 1_209}})["coverage"]["long_term_debt_check"]
    assert check["replaced"] == [{
        "year": 2025, "end": "2025-12-31", "value_filed": 23.0, "value_served": 14_995.0,
        "current_debt": 1_209.0}]


def test_a_rate_no_lender_charges_is_refused_and_named():
    """Elbit 2025 : 146,4 M$ de charges pour 102 M$ de dette lue."""
    data = _data({y: {"NC": 18, "C": 84, "INT": 146.4} for y in (2024, 2025)})
    out = dcf.cost_of_debt_effective(qs._Series(data), 2025)
    assert out["value"] is None and out["status"] == dcf.UNDEFINED
    assert out["reason"] == "cost_of_debt_above_ceiling"
    assert out["rejected_rate"] == pytest.approx(146.4 / 102)
    assert out["ceiling"] == dcf.COST_OF_DEBT_CEILING == 0.50


def test_a_refused_older_year_keeps_its_reason():
    """Charge non taguée en 2025, taux absurde en 2024 : pas « jamais publiée »."""
    data = _data({2024: {"NC": 18, "C": 84, "INT": 146.4}, 2025: {"NC": 18, "C": 84}})
    data["concepts"]["net_income"]["series"] = []
    out = dcf.cost_of_debt_effective(qs._Series(data), 2025)
    assert out["value"] is None and out["reason"] == "cost_of_debt_above_ceiling"


def test_a_high_but_real_rate_is_still_served():
    data = _data({y: {"NC": 80, "C": 20, "INT": 24} for y in (2024, 2025)})
    assert dcf.cost_of_debt_effective(qs._Series(data), 2025)["value"] == pytest.approx(0.24)

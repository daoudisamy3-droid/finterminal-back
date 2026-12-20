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
    "A": "Assets", "L": "Liabilities", "LC": "LiabilitiesCurrent", "SE": "StockholdersEquity",
    **{f"M{i + 1}": "LongTermDebtMaturitiesRepaymentsOfPrincipal" + suffix for i, suffix in enumerate(
        ("InNextTwelveMonths", "InYearTwo", "InYearThree", "InYearFour", "InYearFive", "AfterYearFive"))},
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


# --- D224-2 : `LongTermDebt` seul à côté d'une part courante ------------------


def _removed(**values: float) -> list[tuple[float, float, str]]:
    check = _data({2025: values})["coverage"]["long_term_debt_check"]
    return [(r["value_served"], r["current_portion"], r["proof"]) for r in check["current_portion_removed"]]


def test_a_debt_that_is_all_current_is_not_counted_twice():
    """Wolfspeed 2025 : 6 538 M$ sous les deux balises, 13 076 servis."""
    assert _served(T=6_538, C=6_538) == (0, TAGS["T"], 6_538)
    assert _removed(T=6_538, C=6_538) == [(0, 6_538, "equals_current_portion")]


def test_a_schedule_that_sums_to_the_line_proves_a_total():
    """Exelon 2025 (49 428, dont 1 665 courants), sans ses emprunts courts."""
    plan = {"M1": 1_665, "M2": 7_763, "M6": 40_000}
    assert _served(T=49_428, C=1_665, **plan) == (47_763, TAGS["T"], 49_428)
    assert _removed(T=49_428, C=1_665, **plan)[0][2] == "schedule_sums_to_line"


def test_a_line_above_the_noncurrent_liabilities_proves_a_total():
    """Une dette non courante ne dépasse pas le passif non courant."""
    assert _removed(T=100, C=40, L=180, LC=100) == [(60, 40, "exceeds_noncurrent_liabilities")]


def test_the_ceiling_is_read_from_the_balance_sheet_when_liabilities_are_not_filed():
    """Sans `Liabilities` : actif moins capitaux propres moins passif courant."""
    assert _removed(T=100, C=40, A=300, SE=120, LC=100) == [(60, 40, "exceeds_noncurrent_liabilities")]


@pytest.mark.parametrize("values", [
    {"T": 6_584, "DC": 1_569, "L": 54_941, "LC": 31_714},                     # Tesla
    {"T": 4_016, "C": 231, "M1": 236, "M2": 4_110, "L": 9_150, "LC": 3_222},  # Xerox : somme à T + C
    {"T": 1_000, "C": 100, "M2": 400, "M3": 600},                             # sans première année
    {"T": 29.5, "DC": 29.5},                                                  # Magyar : DebtCurrent
    {"T": 100, "C": 140, "L": 180, "LC": 150},                                # part courante plus grande
])
def test_without_proof_the_line_stays_and_the_doubt_is_named(values):
    data = _data({2025: values})
    point = data["concepts"]["long_term_debt"]["series"][0]
    check = data["coverage"]["long_term_debt_check"]
    assert (point["value"], check["current_portion_removed"]) == (values["T"], [])
    assert check["undetermined"] == [{"year": 2025, "end": "2025-12-31"}]


@pytest.mark.parametrize("values", [
    {"NC": 900, "T": 1_000, "C": 100},  # la part non courante est déposée
    {"T": 1_000},                       # rien à compter deux fois
    {"T": 1_000, "C": 0},
    {"T": 1_000, "CL": 1_000, "C": 100},  # la ligne du bilan dit la même chose
])
def test_no_doubt_is_raised_where_nothing_can_be_counted_twice(values):
    check = _data({2025: values})["coverage"]["long_term_debt_check"]
    assert (check["current_portion_removed"], check["undetermined"]) == ([], [])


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

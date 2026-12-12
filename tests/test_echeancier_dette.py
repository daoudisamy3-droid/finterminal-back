"""R65 : l'echeancier de remboursement de la dette sur `/fundamentals/long`.

Regle et mesures : `docs/phase0/parallele-echeancier-dette.md`.
"""
from __future__ import annotations

import pytest

from app.services import xbrl_facts, yf_fundamentals

PREFIX = "LongTermDebtMaturitiesRepaymentsOfPrincipal"
FIXED = ["InNextTwelveMonths", "InYearTwo", "InYearThree", "InYearFour", "InYearFive", "AfterYearFive"]
ROLLING = [
    "InNextRollingTwelveMonths", "InRollingYearTwo", "InRollingYearThree",
    "InRollingYearFour", "InRollingYearFive", "InRollingAfterYearFive",
]
KEYS = ["next_12_months", "year_2", "year_3", "year_4", "year_5", "after_year_5"]


def _instant(end, val, form="10-K", filed=None):
    return {"end": end, "val": val, "form": form, "filed": filed or f"{int(end[:4]) + 1}-02-20", "accn": "a"}


def _facts(tags, years=(2024, 2025), taxonomy="us-gaap"):
    revenue = [
        {"start": f"{y}-01-01", "end": f"{y}-12-31", "val": 100.0, "form": "10-K",
         "filed": f"{y + 1}-02-20", "accn": "a"}
        for y in years
    ]
    nodes = {("Revenues" if taxonomy == "us-gaap" else "Revenue"): {"units": {"USD": revenue}}}
    nodes.update({PREFIX + suffix: {"units": {"USD": rows}} for suffix, rows in tags.items()})
    return {"entityName": "X", "cik": 1, "facts": {taxonomy: nodes}}


def _block(facts):
    return xbrl_facts.extract_fundamentals(facts)["debt_maturities"]


def test_six_tranches_of_the_latest_exercise_are_served_and_dated():
    tags = {s: [_instant("2025-12-31", 10.0 * (i + 1))] for i, s in enumerate(FIXED)}

    block = _block(_facts(tags))

    assert block["tranches"] == dict(zip(KEYS, [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]))
    assert block["fiscal_period_end"] == "2025-12-31"
    assert block["latest_fiscal_year_end"] == "2025-12-31"
    assert (block["family"], block["unit"], block["taxonomy"]) == ("fixed", "USD", "us-gaap")
    assert (block["form"], block["filed"], block["reason"]) == ("10-K", "2026-02-20", None)


def test_a_tranche_is_never_borrowed_from_another_exercise():
    tags = {
        "InYearTwo": [_instant("2024-12-31", 7.0), _instant("2025-12-31", 8.0)],
        "InNextTwelveMonths": [_instant("2024-12-31", 5.0), _instant("2025-12-31", 6.0)],
        "AfterYearFive": [_instant("2018-12-31", 99.0)],
    }

    block = _block(_facts(tags))

    assert block["fiscal_period_end"] == "2025-12-31"
    assert block["tranches"] == {**dict.fromkeys(KEYS), "next_12_months": 6.0, "year_2": 8.0}


def test_the_fresher_family_wins_and_is_named():
    tags = {s: [_instant("2022-12-31", 1.0)] for s in FIXED}
    tags.update({s: [_instant("2025-12-31", 2.0)] for s in ROLLING})

    block = _block(_facts(tags, years=(2022, 2025)))

    assert block["family"] == "rolling"
    assert block["tranches"] == dict.fromkeys(KEYS, 2.0)


def test_families_are_never_mixed_on_the_same_date():
    tags = {s: [_instant("2025-12-31", 1.0)] for s in FIXED}
    tags["InRollingYearTwo"] = [_instant("2025-12-31", 2.0)]

    block = _block(_facts(tags))

    assert block["family"] == "fixed"
    assert block["tranches"] == dict.fromkeys(KEYS, 1.0)


def test_only_annual_reports_and_the_latest_filing_count():
    tags = {
        "InNextTwelveMonths": [_instant("2025-12-31", 1.0)],
        "InYearTwo": [
            _instant("2025-12-31", 3.0),
            _instant("2025-12-31", 4.0, form="10-K/A", filed="2026-05-01"),
            _instant("2025-12-31", 9.0, form="10-Q", filed="2026-08-01"),
        ],
    }

    block = _block(_facts(tags))

    assert block["tranches"]["year_2"] == 4.0
    assert (block["form"], block["filed"]) == ("10-K/A", "2026-05-01")


def test_a_date_that_is_not_a_fiscal_year_end_is_ignored():
    tags = {
        "InNextTwelveMonths": [_instant("2024-12-31", 6.0)],
        "InYearTwo": [_instant("2025-03-31", 3.0)],
    }

    block = _block(_facts(tags))

    assert block["fiscal_period_end"] == "2024-12-31"
    assert block["latest_fiscal_year_end"] == "2025-12-31"
    assert block["tranches"]["next_12_months"] == 6.0


def test_a_schedule_without_its_first_year_is_not_served():
    """EOG 2025 : ses balises sont decalees d'un an, et la premiere annee est
    ce qui manque."""
    tags = {s: [_instant("2025-12-31", 640.0)] for s in FIXED[1:5]}
    tags["InNextTwelveMonths"] = [_instant("2024-12-31", 1.0)]

    block = _block(_facts(tags))

    assert block["tranches"] == dict.fromkeys(KEYS)
    assert block["reason"] == "first_year_not_filed"
    assert block["fiscal_period_end"] is None
    assert block["last_schedule_end"] == "2025-12-31"


def test_a_zero_is_a_value_and_no_total_is_built():
    block = _block(_facts({"InNextTwelveMonths": [_instant("2025-12-31", 0)]}))

    assert block["tranches"]["next_12_months"] == 0
    assert block["tranches"]["year_3"] is None
    assert not {"total", "sum"} & set(block)


def test_a_schedule_whose_five_years_have_passed_is_not_served():
    tags = {s: [_instant("2012-12-31", 1.0)] for s in FIXED}

    block = _block(_facts(tags, years=(2012, 2025)))

    assert block["tranches"] == dict.fromkeys(KEYS)
    assert block["reason"] == "schedule_elapsed"
    assert block["fiscal_period_end"] is None
    assert block["last_schedule_end"] == "2012-12-31"


def _stale_with_balance(balance):
    """Echeancier de 2024, comptes clos 2025 portant `balance` (tag -> montant)."""
    facts = _facts({"InNextTwelveMonths": [_instant("2024-12-31", 6.0)]})
    facts["facts"]["us-gaap"].update(
        {tag: {"units": {"USD": [_instant("2025-12-31", val)]}} for tag, val in balance.items()}
    )
    return facts


def test_a_past_schedule_is_not_served_once_the_latest_balance_carries_no_debt():
    """R66, TTAN : 0 $ au 31/01/2026, 105 M$ « a rembourser » au 31/01/2025."""
    block = _block(_stale_with_balance({"LongTermDebt": 0}))

    assert block["tranches"] == dict.fromkeys(KEYS)
    assert block["reason"] == "long_term_debt_zero_at_latest_close"
    assert block["fiscal_period_end"] is None
    assert block["last_schedule_end"] == "2024-12-31"
    assert block["latest_fiscal_year_end"] == "2025-12-31"


@pytest.mark.parametrize("balance", [
    {},  # dette absente des comptes : pas un zero
    {"LongTermDebtNoncurrent": 50.0},
    {"LongTermDebtNoncurrent": 0, "LongTermDebtCurrent": 10.0},  # tout est devenu exigible
    {"LongTermDebtNoncurrent": 0, "DebtCurrent": 10.0},
])
def test_a_past_schedule_stays_when_debt_is_not_a_published_zero(balance):
    block = _block(_stale_with_balance(balance))

    assert block["reason"] is None
    assert block["tranches"]["next_12_months"] == 6.0


def test_a_current_schedule_is_served_as_filed_even_with_no_long_term_debt():
    facts = _stale_with_balance({"LongTermDebtNoncurrent": 0})
    facts["facts"]["us-gaap"][PREFIX + "InNextTwelveMonths"] = {
        "units": {"USD": [_instant("2025-12-31", 6.0)]}
    }

    assert _block(facts)["reason"] is None


def test_no_tag_is_a_named_null():
    block = _block(_facts({}))

    assert block["tranches"] == dict.fromkeys(KEYS)
    assert block["reason"] == "no_schedule_filed"
    assert block["family"] is None and block["unit"] is None


def test_an_ifrs_filer_says_the_schedule_is_not_read():
    block = _block(_facts({}, taxonomy="ifrs-full"))

    assert block["reason"] == "ifrs_schedule_not_read"


def test_the_yahoo_path_keeps_the_shape():
    block = yf_fundamentals.build_fundamentals_long({}, {}, {}, {})["debt_maturities"]

    assert block["tranches"] == dict.fromkeys(KEYS)
    assert block["reason"] == "source_without_schedule"
    assert set(block) == set(_block(_facts({})))

"""Lot 27-0 : la sonde de la fiche fiscale du compte, hors réseau."""

import json
from datetime import date

import pytest

from scripts import measure_fiche_fiscale as m


@pytest.fixture(scope="module")
def result():
    spec = json.loads(m.SERVED.read_text(encoding="utf-8"))
    return m.measure(spec)


def test_deposited_sources_are_unchanged():
    assert m.check_deposited() == []


def test_a_changed_source_is_named(tmp_path):
    (tmp_path / "impots-brochure-ir-2026-rcm.pdf").write_bytes(b"autre")
    assert set(m.check_deposited(tmp_path)) == set(m.DEPOSITED)


def test_the_pfu_is_the_sum_of_its_two_published_parts():
    pfu = next(s for s in m.SHEET if s["item"] == "pfu_rate")
    assert round(pfu["parts"]["income_tax"] + pfu["parts"]["social"], 3) == pfu["value"]


def test_every_established_item_names_its_source_and_every_open_one_has_no_value():
    for s in m.SHEET:
        if s["status"] == "established":
            assert s["source"] and s["value"] is not None
        else:
            assert s["status"] == "to_verify" and s["value"] is None


def test_every_cited_source_file_exists():
    for s in m.SHEET:
        if s["source"]:
            name = s["source"].split()[0]
            assert (m.SOURCES / name).is_file(), name


def test_the_15th_of_the_next_month_rolls_over_the_year():
    assert m.next_month_15(date(2026, 4, 16)) == date(2026, 5, 15)
    assert m.next_month_15(date(2026, 12, 31)) == date(2027, 1, 15)


def test_a_ratio_below_the_social_levy_line_proves_nothing():
    lines = [{"isin": "X", "ex_date": "2026-01-01", "received_over_gross": 0.70}]
    assert m.french_levy(lines)["verdict"] == "undecided"


def test_rio_and_eog_prove_that_no_french_levy_was_withheld(result):
    levy = result["french_levy"]
    assert levy["verdict"] == "no_french_levy_observed"
    proving = sorted(j["isin"] for j in levy["judged"] if j["proves_no_french_levy"])
    assert proving == ["US26875P1012", "US7672041008"]


def test_an_unentered_dividend_has_no_due_date_and_says_why(result):
    missing = [e for e in result["schedule_2778_div"] if e["paid_on"] is None]
    assert {(e["isin"], e["ex_date"]) for e in missing} == {
        ("US26875P1012", "2026-10-16"),
        ("US7672041008", "2026-08-14"),
    }
    assert all(e["due_on"] is None and e["due_unavailable_reason"] for e in missing)


def test_the_served_results_match_the_probe(result):
    served = json.loads(m.RESULTS.read_text(encoding="utf-8"))
    assert served == json.loads(json.dumps(result, ensure_ascii=False))

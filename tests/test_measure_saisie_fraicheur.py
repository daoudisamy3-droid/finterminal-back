"""Lot 26-0 : la sonde de fraîcheur de la saisie et du surveillant, hors réseau."""

import json
from datetime import date

import pytest

from scripts import measure_saisie_fraicheur as m


def _row(i, d):
    return {"id": i, "date": d}


@pytest.fixture(scope="module")
def result():
    spec = json.loads(m.SERVED.read_text(encoding="utf-8"))
    gel = json.loads(m.GEL.read_text(encoding="utf-8"))
    return m.measure(spec, gel)


def test_an_operation_entered_within_the_grace_is_not_late():
    rows = [_row(1, "2026-01-01")]
    created = {1: date(2026, 1, 8)}
    assert not m.late_on(date(2026, 1, 7), rows, created, [])


def test_an_operation_older_than_the_grace_and_not_yet_written_is_late():
    rows = [_row(1, "2026-01-01")]
    created = {1: date(2026, 1, 20)}
    assert m.late_on(date(2026, 1, 8), rows, created, [])
    assert not m.late_on(date(2026, 1, 20), rows, created, [])


def test_a_dividend_surely_paid_and_never_entered_is_late_after_the_grace():
    missing = [{"surely_paid_by": "2026-02-01"}]
    assert not m.late_on(date(2026, 2, 7), [], {}, missing)
    assert m.late_on(date(2026, 2, 8), [], {}, missing)


def test_ages_only_see_what_was_written_that_day():
    rows = [_row(1, "2026-01-01"), _row(2, "2026-01-10")]
    created = {1: date(2026, 1, 2), 2: date(2026, 1, 30)}
    assert m.ages_on(date(2026, 1, 1), rows, created) == (None, None)
    assert m.ages_on(date(2026, 1, 20), rows, created) == (18, 19)
    assert m.ages_on(date(2026, 1, 30), rows, created) == (0, 20)


def test_the_freeze_reads_78_days_since_the_last_entry(result):
    entry = result["entry"]
    assert entry["last_written_on"] == "2026-09-13"
    assert entry["last_written_age_days"] == 78
    assert entry["last_operation_age_days"] == 82


def test_two_dividends_are_due_and_missing(result):
    missing = result["dividends"]["missing"]
    assert [(x["isin"], x["ex_date"], x["due_at_read"]) for x in missing] == [
        ("US26875P1012", "2026-10-16", True),
        ("US7672041008", "2026-08-14", True),
    ]


def test_the_entry_was_up_to_date_only_eighteen_days(result):
    replay = result["replay"]
    assert (replay["days"], replay["late_days"]) == (187, 169)
    assert replay["late_episodes"][-1]["start"] == "2026-10-01"


def test_the_criterion_retains_21_days_on_both_ages(result):
    retained = result["replay"]["retained"]
    assert retained["last_written"]["threshold_days"] == 21
    assert retained["last_operation"]["threshold_days"] == 21


def test_the_watchdog_is_red_and_leaves_no_trace_in_health(result):
    w = result["watchdog"]
    assert w["exit_code"] == 1
    assert len(w["alerts"]) == 7
    assert w["watchdog_trace_in_health"] == []

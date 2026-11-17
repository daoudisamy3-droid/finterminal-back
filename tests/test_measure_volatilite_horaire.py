"""La sonde de R48-0 : le profil de volatilité intrajournalier.

Hors réseau, sans aléa : relit le gel de R48-0 et retrouve les nombres de
`docs/phase0/volatilite-horaire.md` §5 à l'identique.
"""

from __future__ import annotations

import json
import math

import pytest

from scripts import measure_volatilite_horaire as m


@pytest.fixture(scope="module")
def result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_criteria_written_before_reading(result):
    assert (result["C1_count"], result["C2_count"], result["C3_count"]) == (10, 10, 10)
    assert result["C1"] and result["C2"] and result["C3"] and result["C5"]
    assert result["C5_max_block_bytes"] == 562
    assert result["C6_stat"] == "A"
    assert (result["C6_median_rho_A"], result["C6_median_rho_B"]) == (0.8452, 0.7416)


def test_direction_does_not_hold(result):
    assert result["C4_signed_count"] == 1
    assert result["C4_direction_holds"] is False
    assert result["signed_rho_median"] == 0.0179


def test_the_opening_bucket_is_the_most_agitated_everywhere(result):
    tops = {s: p["top_bucket"] for s, p in result["per_symbol"].items()}
    assert tops == {
        "MPWR": "09:30", "AAPL": "09:30", "RIO.L": "08:00", "BHP.AX": "10:00", "6525.T": "09:00",
        "AIXA.DE": "09:00", "EOG": "09:30", "CRWD": "09:30", "NVO": "09:30", "TMDX": "09:30",
    }
    assert all(p["top_first_half_in_top2_second_A"] for p in result["per_symbol"].values())


def test_utc_buckets_add_a_phantom_case_where_the_clock_changes(result):
    got = {s: (p["buckets_local"], p["buckets_utc"]) for s, p in result["per_symbol"].items()}
    assert got["EOG"] == (7, 8) and got["AIXA.DE"] == (9, 10) and got["6525.T"] == (7, 7)


def test_bar_returns_open_close_first_then_close_close_and_gap_aside():
    rows = [
        ["2026-11-16T09:30:00-05:00", 100.0, 101.0],
        ["2026-11-16T10:30:00-05:00", 101.0, 102.0],
        ["2026-11-17T09:30:00-05:00", 104.0, 103.0],
        ["2026-11-17T10:30:00-05:00", 103.0, 103.5],
    ]
    br = m.bar_returns(rows, partial_ts="2026-11-17T10:30:00-05:00")
    assert br["dropped_partial"] == 1
    assert [b for _, b, _ in br["bars"]] == ["09:30", "10:30", "09:30"]
    assert br["bars"][0][2] == pytest.approx(math.log(101 / 100))
    assert br["bars"][1][2] == pytest.approx(math.log(102 / 101))
    # Première barre de la séance : clôture sur OUVERTURE, la nuit n'y entre pas.
    assert br["bars"][2][2] == pytest.approx(math.log(103 / 104))
    assert br["gaps"] == [pytest.approx(abs(math.log(104 / 102)))]

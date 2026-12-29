"""Le jugement de la sonde R72-1, hors réseau."""
from __future__ import annotations

from scripts import measure_indice_couverture as probe


def _sessions(coverages):
    return [{"date": f"2026-12-{14 + i:02d}", "coverage": c} for i, c in enumerate(coverages)]


def test_ten_sessions_all_above_threshold_pass():
    assert all(probe.judge(_sessions([0.99] * 10)).values())


def test_one_session_below_threshold_fails_the_whole():
    verdict = probe.judge(_sessions([1.0] * 9 + [0.9799]))
    assert verdict["chaque_seance_a_98_pour_cent"] is False


def test_threshold_is_inclusive():
    assert probe.judge(_sessions([0.98] * 10))["chaque_seance_a_98_pour_cent"] is True


def test_fewer_than_ten_sessions_do_not_pass():
    assert probe.judge(_sessions([1.0] * 9))["dix_seances"] is False
    assert probe.judge([])["chaque_seance_a_98_pour_cent"] is False

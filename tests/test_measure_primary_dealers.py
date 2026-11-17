"""La sonde de R55-0 : les positions des primary dealers se servent-elles à la requête ?

Hors réseau, sans aléa : relit le gel de R55-0 et retrouve les nombres de
`docs/phase0/primary-dealers.md` §5 à l'identique.
"""

from __future__ import annotations

import json

import pytest

from scripts import measure_primary_dealers as m


@pytest.fixture(scope="module")
def result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_every_series_has_123_weekly_wednesdays_in_the_2024_break(result):
    for k, p in result["per_series"].items():
        assert (p["observations"], p["first"], p["last"]) == (123, "2024-07-03", "2026-11-04"), k
        assert p["regular_share"] == 1.0 and p["non_numeric"] == 0, k
    assert result["descriptive"]["weekdays"] == ["Wednesday"]


def test_written_hypotheses_fail_but_the_total_includes_tips_exactly(result):
    assert result["criteria"]["C5_identity"] is False
    assert result["identity_retained"] is None
    hc = result["identity_off_protocol"]["Hc_bills_coupons_frn_tips"]
    assert (hc["weeks"], hc["exact_weeks"], hc["max_abs_diff_m"]) == (123, 123, 0.0)


def test_decision_is_an_on_request_route(result):
    c = result["criteria"]
    assert all(c[k] for k in ("C1_on_request", "C2_depth", "C3_regular", "C4_fresh", "C6_values", "C7_size"))
    assert result["block_bytes_compact"] == 4735
    assert tuple(result["descriptive"]["treasury_total_last"]) == ("2026-11-04", 467271.0)
    assert result["descriptive"]["treasury_total_last_percentile"] == 75.6
    assert result["decision"] == "R55-1_on_request_route"


def test_a_non_numeric_value_is_none_never_zero():
    assert m._num("*") is None and m._num("") is None and m._num(None) is None
    assert m._num("0") == 0.0 and m._num("1,234") == 1234.0


def test_thresholds_are_the_ones_written_before_reading():
    assert (m.LATENCY_MAX_S, m.MIN_OBS, m.REGULAR_MIN, m.FRESH_MAX_DAYS) == (2.0, 100, 0.98, 14)
    assert (m.IDENTITY_TOL_M, m.IDENTITY_MIN, m.NON_NUMERIC_MAX, m.SIZE_MAX_BYTES) == (2.0, 0.98, 0.02, 30_000)


def test_missing_freeze_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()

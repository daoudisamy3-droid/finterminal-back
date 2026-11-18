"""La sonde de R59-0 : le portefeuille de titres de la Fed (SOMA) se sert-il à la requête ?

Hors réseau, sans aléa : relit le gel de R59-0 et retrouve les nombres de
`docs/phase0/soma.md` §5 à l'identique — y compris les deux critères qui
tombent, et la décision de blocage que le §3 en tire.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from scripts import measure_soma as m


@pytest.fixture(scope="module")
def result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_summary_is_deep_regular_and_fresh(result):
    assert (result["summary_dates"], result["first_date"], result["last_date"]) == (1219, "2003-07-09", "2026-11-10")
    assert result["regular_share"] == 1.0 and result["gaps_outside_6_8"] == []
    assert result["freshness_days"] == 8
    assert result["descriptive"]["weekdays"] == {"Wednesday": 1204, "Tuesday": 13, "Thursday": 2}


def test_c7_falls_on_empty_fields_before_the_first_holding(result):
    nn = result["non_numeric"]
    assert (nn["count"], nn["values"]) == (815, 10971)
    assert nn["by_field"]["frn"] == 567 and nn["by_field"]["agencies"] == 248
    assert result["criteria"]["C7_values"] is False


def test_c5_read_over_all_dates_falls_and_h2_never_holds(result):
    h1, h2 = result["identity_summary"]["H1"], result["identity_summary"]["H2"]
    assert (h1["dates_checked"], h1["share_within_tol"], h1["share_within_tol_among_checked"]) == (652, 0.5349, 1.0)
    assert h2["share_within_tol_among_checked"] == 0.0
    assert result["criteria"]["C5_identity"] is False and result["identity_retained"] is None


def test_off_protocol_every_empty_is_before_the_window_where_all_fields_exist(result):
    off = result["identity_off_protocol"]
    assert off["H1_empty_read_as_no_holding"] == {"dates": 1219, "within_tol": 1219}
    assert off["last_empty_by_field"]["frn"] == "2014-05-14"
    assert off["last_empty_by_field"]["agencies"] == "2008-09-17"
    assert (off["dates_after_last_empty"], off["first_date_after_last_empty"]) == (652, "2014-05-21")
    assert off["non_numeric_after_last_empty"] == 0


def test_detail_matches_summary_to_the_dollar(result):
    assert result["criteria"]["C6_detail"] is True
    assert result["detail_rows"] == 434 and result["detail_unknown_types"] == []
    assert all(v["rel_diff"] == 0.0 for v in result["detail_vs_summary"].values())


def test_decision_follows_the_written_rule(result):
    c = result["criteria"]
    assert all(c[k] for k in ("C1_on_request", "C2_depth", "C3_regular", "C4_fresh", "C8_size"))
    assert result["block_bytes_compact"] == 4341
    assert result["decision"] == "R59_blocked_on_source"


def test_maturity_buckets_upper_bound_inclusive():
    d = date(2026, 11, 10)
    assert m._bucket(d, d) == "le_1y"
    assert m._bucket(d, date(2027, 11, 10)) == "le_1y"
    assert m._bucket(d, date(2027, 11, 12)) == "1y_2y"
    assert m._bucket(d, date(2040, 1, 1)) == "gt_10y"


def test_a_non_numeric_value_is_none_never_zero():
    assert m._num("") is None and m._num("*") is None and m._num(None) is None
    assert m._num("0.00") == 0.0


def test_thresholds_are_the_ones_written_before_reading():
    assert (m.LATENCY_MAX_S, m.MIN_DATES, m.REGULAR_MIN, m.FRESH_MAX_DAYS) == (2.0, 520, 0.98, 10)
    assert (m.IDENTITY_TOL, m.IDENTITY_MIN, m.DETAIL_TOL) == (1e-5, 0.98, 1e-4)
    assert (m.NON_NUMERIC_MAX, m.SIZE_MAX_BYTES) == (0.02, 30_000)


def test_missing_freeze_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()

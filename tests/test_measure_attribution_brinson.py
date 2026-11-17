"""La sonde de R51-0 : peut-on recomposer ISDW secteur par secteur ?

Hors réseau, sans aléa : relit le gel de R51-0 et retrouve les nombres de
`docs/phase0/attribution-brinson.md` §5 à l'identique.
"""

from __future__ import annotations

import json

import pytest

from scripts import measure_attribution_brinson as m


@pytest.fixture(scope="module")
def result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_window_is_104_weekly_returns(result):
    assert result["window"] == {
        "first_close": "2024-11-15", "last_close": "2026-11-13", "weekly_returns": 104,
    }


def test_no_family_passes_so_no_brinson_effect_is_served(result):
    p1 = result["families"]["P1_msci_world_xtrackers"]
    p2 = result["families"]["P2_sp500_select_sector"]
    assert (p1["te_annualized_pct"], p2["te_annualized_pct"]) == (6.776, 7.928)
    assert (p1["residual_sum_last52_pt"], p2["residual_sum_last52_pt"]) == (3.38, -4.111)
    for fam in (p1, p2):
        assert fam["criteria"] == {
            "C1_coverage": True, "C2_te_104w": False,
            "C3_te_each_half": False, "C4_drift_52w": False,
        }
    assert result["decision"] == "none_passes_no_brinson_effect_served"


def test_thresholds_are_the_ones_written_before_reading():
    assert (m.COVERAGE_MIN, m.TE_MAX_PCT, m.DRIFT_MAX_PT, m.WEEKS) == (0.95, 3.0, 2.0, 104)


def test_missing_freeze_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()

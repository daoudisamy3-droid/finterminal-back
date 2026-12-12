"""Les calculs de la sonde R72, hors réseau."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from scripts import measure_indice_hors_bourse as probe


def test_weighting_is_in_dollars_not_in_shares():
    rows = {"AAA": (90.0, 100.0), "BBB": (10.0, 100.0)}
    result = probe.dollar_weighted(rows, {"AAA": 9.0, "BBB": 1.0}, {"AAA", "BBB"})
    # (90×9 + 10×1) / (100×9 + 100×1) ; en actions ce serait 0,5.
    assert result["value"] == pytest.approx(0.82)


def test_missing_symbol_is_named_and_lowers_coverage():
    result = probe.dollar_weighted({"AAA": (1.0, 2.0)}, {"AAA": 5.0}, {"AAA", "BRK.B"})
    assert result["missing"] == ["BRK.B"]
    assert result["coverage"] == 0.5
    assert result["value"] == 0.5


def test_no_total_gives_null_not_zero():
    assert probe.dollar_weighted({}, {}, {"AAA"})["value"] is None


def test_composition_is_rolled_back_session_by_session():
    changes = [
        {"date": "2026-09-22", "added": "NEW", "removed": "OLD"},
        {"date": "2026-03-01", "added": "MID", "removed": None},
    ]
    current = {"KEEP", "NEW", "MID"}
    assert probe.members_on("2026-09-22", current, changes) == {"KEEP", "NEW", "MID"}
    assert probe.members_on("2026-09-21", current, changes) == {"KEEP", "OLD", "MID"}
    assert probe.members_on("2026-02-28", current, changes) == {"KEEP", "OLD"}


def test_split_is_undone_before_its_date_only():
    index = pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07"])
    raw = probe.unadjusted(
        pd.Series([10.0, 11.0, 12.0], index=index), pd.Series([0.0, 4.0, 0.0], index=index)
    )
    assert list(raw) == [40.0, 11.0, 12.0]


def test_compare_separates_level_from_shape():
    published = {"d1": 0.40, "d2": 0.42, "d3": 0.41, "d4": 0.45}
    shifted = {d: v + 0.02 for d, v in published.items()}
    gap = probe.compare(shifted, published)
    assert gap["mean_signed_gap_pts"] == pytest.approx(2.0)
    assert gap["level_correlation"] == pytest.approx(1.0)


def test_freeze_carries_no_published_value():
    """Les conditions de SqueezeMetrics : des écarts agrégés, jamais leur série."""
    freeze = json.loads(probe.FREEZE.read_text(encoding="utf-8"))
    assert set(freeze["published"]) == {"url", "rows", "first", "last"}
    assert set(freeze["sessions"][0]) == {"date", "value", "members", "missing", "coverage"}


def test_freeze_missing_exits_3(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "FREEZE", tmp_path / "absent.json")
    monkeypatch.setattr("sys.argv", ["probe"])
    assert probe.main() == 3

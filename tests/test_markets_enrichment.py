"""Tests des helpers purs d'enrichissement marchés."""

import pytest

from app.services.markets_enrichment import (
    build_enriched_quote,
    compute_52w_position,
    compute_perf_n_back,
    compute_perf_ytd,
)


def test_compute_perf_n_back_simple():
    closes = [100.0, 102.0, 104.0, 106.0, 108.0, 110.0]
    # 5 closes back -> base = closes[-6] = 100
    assert compute_perf_n_back(closes, 5) == pytest.approx(10.0, abs=1e-9)


def test_compute_perf_n_back_short_history_uses_oldest():
    closes = [100.0, 110.0]
    # n=5 mais on n'a que 2 closes : base = oldest = 100
    assert compute_perf_n_back(closes, 5) == pytest.approx(10.0, abs=1e-9)


def test_compute_perf_n_back_insufficient_data():
    assert compute_perf_n_back([], 5) is None
    assert compute_perf_n_back([100.0], 5) is None


def test_compute_perf_n_back_zero_base():
    assert compute_perf_n_back([0.0, 100.0], 1) is None


def test_compute_perf_ytd_finds_first_obs_of_year():
    closes = [
        ("2025-06-15", 90.0),
        ("2025-12-31", 95.0),
        ("2026-01-02", 100.0),  # 1er close de 2026
        ("2026-06-15", 110.0),
        ("2026-12-30", 120.0),  # close courant
    ]
    # YTD = (120 - 100) / 100 * 100 = 20.0
    assert compute_perf_ytd(closes) == pytest.approx(20.0, abs=1e-9)


def test_compute_perf_ytd_single_obs_in_year():
    closes = [("2025-12-31", 95.0), ("2026-01-02", 100.0)]
    assert compute_perf_ytd(closes) == pytest.approx(0.0, abs=1e-9)


def test_compute_perf_ytd_empty():
    assert compute_perf_ytd([]) is None


def test_compute_52w_position():
    assert compute_52w_position(50.0, 100.0, 0.0) == pytest.approx(50.0)
    assert compute_52w_position(0.0, 100.0, 0.0) == pytest.approx(0.0)
    assert compute_52w_position(100.0, 100.0, 0.0) == pytest.approx(100.0)
    # high == low -> indéfini
    assert compute_52w_position(100.0, 100.0, 100.0) is None


def test_build_enriched_quote_full():
    closes = [(f"2026-{m:02d}-15", float(100 + m)) for m in range(1, 13)]
    # closes : 12 valeurs ASC 101..112
    out = build_enriched_quote("^GSPC", closes, "USD")
    assert out is not None
    assert out["symbol"] == "^GSPC"
    assert out["price"] == 112.0
    assert out["previous_close"] == 111.0
    assert out["change"] == pytest.approx(1.0)
    assert out["percent_change"] == pytest.approx(1.0 / 111.0 * 100.0)
    assert out["high_52w"] == 112.0
    assert out["low_52w"] == 101.0
    assert out["position_in_52w_pct"] == pytest.approx(100.0)
    assert out["currency"] == "USD"
    assert len(out["sparkline_30d"]) == 12  # tout l'historique car < 30
    # YTD : base = première obs 2026 = 101 ; perf = (112-101)/101 = ~10.89
    assert out["perf_ytd_pct"] == pytest.approx((112 - 101) / 101 * 100.0)


def test_build_enriched_quote_empty():
    assert build_enriched_quote("X", [], None) is None


def test_build_enriched_quote_sparkline_capped_to_30():
    closes = [(f"2026-01-{i+1:02d}", float(i)) for i in range(40)]
    out = build_enriched_quote("X", closes, "USD")
    assert len(out["sparkline_30d"]) == 30
    # 30 dernières valeurs
    assert out["sparkline_30d"][0] == 10.0
    assert out["sparkline_30d"][-1] == 39.0

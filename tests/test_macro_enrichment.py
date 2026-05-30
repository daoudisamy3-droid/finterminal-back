"""Tests des helpers purs d'enrichissement macro (FRED / ECB)."""

from datetime import date

import pytest

from app.services.macro_enrichment import (
    build_enriched_indicator,
    find_value_at_or_before,
    parse_ecb_period,
    parse_iso_date,
    shift_months,
)


def test_parse_ecb_period_daily():
    assert parse_ecb_period("2026-05-15") == date(2026, 5, 15)


def test_parse_ecb_period_monthly():
    assert parse_ecb_period("2026-05") == date(2026, 5, 1)


def test_parse_ecb_period_quarterly():
    assert parse_ecb_period("2026-Q1") == date(2026, 1, 1)
    assert parse_ecb_period("2026-Q3") == date(2026, 7, 1)
    assert parse_ecb_period("2026-Q4") == date(2026, 10, 1)


def test_parse_ecb_period_annual():
    assert parse_ecb_period("2026") == date(2026, 1, 1)


def test_parse_ecb_period_invalid():
    assert parse_ecb_period("") is None
    assert parse_ecb_period(None) is None
    assert parse_ecb_period("invalid") is None


def test_parse_iso_date_strips_time():
    assert parse_iso_date("2026-05-15T12:34:56") == date(2026, 5, 15)
    assert parse_iso_date("2026-05-15") == date(2026, 5, 15)


def test_shift_months_basic():
    assert shift_months(date(2026, 6, 15), 3) == date(2026, 3, 15)
    assert shift_months(date(2026, 1, 15), 3) == date(2025, 10, 15)
    assert shift_months(date(2026, 6, 15), 12) == date(2025, 6, 15)


def test_shift_months_end_of_month_clipping():
    # 31 mai recule de 3 mois -> 28/29 février
    assert shift_months(date(2024, 5, 31), 3) == date(2024, 2, 29)
    assert shift_months(date(2025, 5, 31), 3) == date(2025, 2, 28)


def test_find_value_at_or_before():
    history = [
        (date(2025, 1, 1), 1.0),
        (date(2025, 3, 1), 3.0),
        (date(2025, 5, 1), 5.0),
        (date(2025, 7, 1), 7.0),
    ]
    assert find_value_at_or_before(history, date(2025, 4, 15)) == (
        date(2025, 3, 1),
        3.0,
    )
    assert find_value_at_or_before(history, date(2025, 7, 1)) == (
        date(2025, 7, 1),
        7.0,
    )
    assert find_value_at_or_before(history, date(2024, 12, 1)) is None


def test_build_enriched_indicator_rate_like_no_pct():
    # 13 mois de données mensuelles
    history = [(date(2025 + (m - 1) // 12, ((m - 1) % 12) + 1, 1), 4.0 + m * 0.1) for m in range(1, 14)]
    # last: 2026-01-01 = 4.0 + 13*0.1 = 5.3
    out = build_enriched_indicator(history, is_rate_like=True)
    assert out["value"] == pytest.approx(5.3, abs=1e-9)
    assert out["date"] == "2026-01-01"
    # -3 mois -> 2025-10-01, valeur = 4.0 + 10*0.1 = 5.0
    assert out["value_3mo_ago"] == pytest.approx(5.0, abs=1e-9)
    assert out["change_3mo_abs"] == pytest.approx(0.3, abs=1e-9)
    assert out["change_3mo_pct"] is None  # rate-like
    # -1 an -> 2025-01-01, valeur = 4.0 + 1*0.1 = 4.1
    assert out["value_1y_ago"] == pytest.approx(4.1, abs=1e-9)
    assert out["change_1y_pct"] is None
    # history_12mo : 13 points (2025-01 inclus car >= 1 an avant 2026-01)
    assert len(out["history_12mo"]) == 13


def test_build_enriched_indicator_pct_for_non_rate():
    history = [
        (date(2025, 1, 1), 100.0),
        (date(2025, 6, 1), 105.0),
        (date(2025, 10, 1), 108.0),
        (date(2026, 1, 1), 110.0),
    ]
    out = build_enriched_indicator(history, is_rate_like=False)
    assert out["value"] == 110.0
    # -1 an -> 2025-01-01, valeur 100. pct = (110-100)/100*100 = 10.0
    assert out["change_1y_pct"] == pytest.approx(10.0)


def test_build_enriched_indicator_missing_reference():
    history = [(date(2026, 1, 1), 100.0)]  # un seul point
    out = build_enriched_indicator(history, is_rate_like=False)
    assert out["value_3mo_ago"] is None
    assert out["change_3mo_abs"] is None
    assert out["change_3mo_pct"] is None


def test_build_enriched_indicator_empty():
    assert build_enriched_indicator([], is_rate_like=True) is None

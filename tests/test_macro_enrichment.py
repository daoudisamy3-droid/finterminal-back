"""Tests des helpers purs d'enrichissement macro (FRED / ECB)."""

from datetime import date, timedelta

import pytest

from app.services.macro_enrichment import (
    MOMENTUM_SERIES,
    build_enriched_indicator,
    build_momentum,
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


# --- Lot 10b-1 : l'élan 3 mois contre 12 mois -------------------------------


def _monthly(values, start=(2025, 10)):
    y, m = start
    out = []
    for v in values:
        out.append({"date": date(y, m, 1).isoformat(), "value": v})
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return out


def test_momentum_on_a_known_series():
    # 13 niveaux, 100 à 112 : moyenne 3 mois 111, moyenne 12 mois 106,5.
    out = build_momentum(_monthly([100.0 + k for k in range(13)]), "INDPRO")
    assert out["unavailable_reason"] is None
    assert out["window_start"] == "2025-10-01"
    assert out["window_end"] == "2026-10-01"
    assert out["level_avg_3m"] == pytest.approx(111.0)
    assert out["level_avg_12m"] == pytest.approx(106.5)
    assert out["level_avg_gap_pct"] == pytest.approx((111.0 / 106.5 - 1) * 100)
    monthly = [(101.0 + k) / (100.0 + k) - 1 for k in range(12)]
    assert out["monthly_change_avg_3m_pct"] == pytest.approx(100 * sum(monthly[-3:]) / 3)
    assert out["monthly_change_avg_12m_pct"] == pytest.approx(100 * sum(monthly) / 12)
    assert "note" not in out


def test_momentum_reads_only_the_last_13_months():
    # Un 14e point plus ancien ne change rien : la fenêtre est les 13 derniers.
    longer = _monthly([50.0] + [100.0 + k for k in range(13)], start=(2025, 9))
    assert build_momentum(longer, "INDPRO") == build_momentum(
        _monthly([100.0 + k for k in range(13)]), "INDPRO"
    )


def test_momentum_with_a_missing_month_is_null_with_its_reason():
    # Octobre 2025 absent du CPI (10c-0) : une moyenne sur une fenêtre trouée
    # mélangerait des mois non consécutifs. Rien n'est servi, la raison l'est.
    # Par le vrai chemin : `history_12mo` coupe à un an, le trou y laisse 12
    # points, qu'il ne faut pas nommer « moins de 13 mois ».
    raw = _monthly([100.0 + k for k in range(14)], start=(2025, 9))
    del raw[2]
    indicator = build_enriched_indicator(
        [(date.fromisoformat(p["date"]), p["value"]) for p in raw], is_rate_like=False
    )
    assert len(indicator["history_12mo"]) == 12
    out = build_momentum(indicator["history_12mo"], "PAYEMS")
    assert out["unavailable_reason"] == "month_missing_in_window"
    for key in (
        "level_avg_3m", "level_avg_12m", "level_avg_gap_pct",
        "monthly_change_avg_3m_pct", "monthly_change_avg_12m_pct",
    ):
        assert out[key] is None


def test_momentum_with_fewer_than_13_months_is_null():
    out = build_momentum(_monthly([100.0 + k for k in range(12)]), "PAYEMS")
    assert out["unavailable_reason"] == "fewer_than_13_months"
    assert out["level_avg_3m"] is None


def test_momentum_on_retail_sales_says_current_dollars():
    out = build_momentum(_monthly([100.0 + k for k in range(13)]), "RSAFS")
    assert "dollars courants" in out["note"]
    assert "92,86 %" in out["note"]


def test_momentum_is_reserved_to_the_three_measured_series():
    assert MOMENTUM_SERIES == frozenset({"PAYEMS", "INDPRO", "RSAFS"})


# D231 : « 1 an » d'une série hebdomadaire remontait à 53 semaines (371 jours),
# l'observation « à ou avant » la cible tombant toujours la semaine d'avant.
def _weekly(start: date, n: int, base: float = 100.0):
    return [(start + timedelta(days=7 * k), base + k) for k in range(n)]


def test_weekly_one_year_is_52_weeks_not_53():
    # Mercredis du 2025-12-10 au 2026-12-16 (WALCL) : 2026-12-16 -> 2025-12-17.
    items = _weekly(date(2025, 12, 10), 54)
    out = build_enriched_indicator(items, is_rate_like=False)
    assert items[-1][0] == date(2026, 12, 16)
    assert out["ref_date_1y"] == "2025-12-17"
    assert out["value_1y_ago"] == pytest.approx(101.0)


def test_weekly_six_months_is_nearest_week():
    items = _weekly(date(2025, 12, 10), 54)
    out = build_enriched_indicator(items, is_rate_like=False)
    # cible 2026-06-16 : le mercredi le plus proche est le 2026-06-17.
    assert out["ref_date_6mo"] == "2026-06-17"


def test_daily_series_keeps_the_at_or_before_rule():
    # Quotidien ouvré : cible un dimanche -> le vendredi d'avant, pas le lundi.
    days, d = [], date(2025, 11, 1)
    while d <= date(2026, 12, 20):
        if d.weekday() < 5:
            days.append((d, 1.0 + len(days) * 0.001))
        d += timedelta(days=1)
    out = build_enriched_indicator(days, is_rate_like=False)
    assert days[-1][0] == date(2026, 12, 18)  # vendredi ; cible 2025-12-18 (jeudi)
    assert out["ref_date_1y"] == "2025-12-18"
    out2 = build_enriched_indicator(days[:-1], is_rate_like=False)  # jeudi 17 -> 2025-12-17
    assert out2["ref_date_1y"] == "2025-12-17"
    sunday_target = [p for p in days if p[0] <= date(2026, 12, 14)]  # lundi 14 -> 2025-12-14, dimanche
    out3 = build_enriched_indicator(sunday_target, is_rate_like=False)
    assert out3["ref_date_1y"] == "2025-12-12"


def test_monthly_series_is_unchanged_and_names_its_reference():
    items = [(date(2025 + (m // 12), m % 12 + 1, 1), float(m)) for m in range(13)]
    out = build_enriched_indicator(items, is_rate_like=False)
    assert out["ref_date_1y"] == "2025-01-01"
    assert out["value_1y_ago"] == 0.0


def test_missing_reference_has_no_ref_date():
    out = build_enriched_indicator([(date(2026, 5, 1), 1.0)], is_rate_like=False)
    assert out["ref_date_1y"] is None

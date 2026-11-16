"""R11-0 — la sonde du taux sans risque euro, sur des séries à valeur connue."""

from datetime import date

from scripts import measure_taux_sans_risque_euro as m


def _monthly(values: dict[str, float]) -> list[tuple[date, float]]:
    return [(date.fromisoformat(k + "-01"), v) for k, v in sorted(values.items())]


def test_series_a_stays_the_series_measured_on_2026_11_16():
    """Lue dans le module jusqu'à R11-1b, qui l'a remplacée par C : figée
    depuis, sinon la sonde rejouerait C contre elle-même."""
    assert m.SERIES_A == "IRLTLT01DEM156N"


def test_m1_counts_age_from_observation_date_and_from_month_end():
    a = _monthly({"2026-08": 3.5, "2026-09": 3.47})
    out = m.m1_age(a, date(2026, 11, 16))
    assert out["age_days_from_observation_date"] == 76
    assert out["age_days_from_month_end"] == 47


def test_m2_compares_the_calendar_month_mean_of_b_to_a():
    a = _monthly({"2026-01": 3.00, "2026-02": 3.00})
    b = [(date(2026, 1, 5), 3.10), (date(2026, 1, 6), 3.20),  # moyenne 3,15
         (date(2026, 2, 2), 2.95)]
    out = m.m2_same_instrument(a, b)
    assert out["months"] == 2
    assert out["max_abs_bp"] == 15.0 and out["max_abs_month"] == "2026-01"
    assert out["mean_signed_bp"] == 5.0  # (+15 − 5) / 2


def test_m2_skips_a_month_without_any_b_session():
    a = _monthly({"2026-01": 3.0, "2026-02": 3.0})
    out = m.m2_same_instrument(a, [(date(2026, 2, 3), 3.0)])
    assert out["months"] == 1 and out["first_month"] == "2026-02"


def test_m3_serves_the_month_two_months_before_the_session():
    # Le 16 novembre sert septembre : c'est le décalage observé au §0.
    a = _monthly({"2026-09": 3.47, "2026-10": 9.99})
    b = [(date(2026, 11, 16), 3.45)]
    out = m.m3_staleness(a, b)
    assert out["sessions"] == 1
    assert out["max_abs_bp"] == 2.0


def test_m3_counts_a_session_whose_served_month_is_missing():
    a = _monthly({"2026-09": 3.47})
    b = [(date(2026, 11, 16), 3.45), (date(2026, 12, 1), 3.40)]
    out = m.m3_staleness(a, b)
    assert out["sessions"] == 1 and out["sessions_without_served_month"] == 1


def test_c1_needs_both_the_median_and_the_p95():
    assert m.verdict({"median_abs_bp": 5.0, "p95_abs_bp": 15.0})["c1_passes"]
    assert not m.verdict({"median_abs_bp": 5.01, "p95_abs_bp": 1.0})["c1_passes"]
    assert not m.verdict({"median_abs_bp": 1.0, "p95_abs_bp": 15.01})["c1_passes"]

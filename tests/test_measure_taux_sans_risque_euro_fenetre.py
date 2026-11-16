"""R11-1b — la sonde de la fenêtre de lecture, sur des séances à valeur connue."""

from datetime import date

from app.services import dcf
from scripts import measure_taux_sans_risque_euro_fenetre as m


def test_m7_sorts_calendar_gaps_largest_first():
    c = [(date(2001, 12, 20), 1.0), (date(2001, 12, 21), 1.0),
         (date(2001, 12, 27), 1.0), (date(2001, 12, 28), 1.0)]
    gaps = m.m7_gaps(c)
    assert gaps[0] == {"after": "2001-12-21", "before": "2001-12-27", "days": 6}
    assert [g["days"] for g in gaps] == [6, 1, 1]


def test_the_window_is_the_smallest_candidate_strictly_above_the_max_gap():
    assert m.choose_window(6) == {"window_days": 7, "longer_gaps_named": False}
    assert m.choose_window(7) == {"window_days": 10, "longer_gaps_named": False}
    assert m.choose_window(30) == {"window_days": 21, "longer_gaps_named": True}


def test_the_served_window_is_the_measured_one():
    """Mesuré le 2026-11-16 : 6 jours au plus depuis 2000, donc 7."""
    assert dcf.RISK_FREE_EUR_WINDOW_DAYS == m.choose_window(6)["window_days"]

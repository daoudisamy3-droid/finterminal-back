"""R89-2b — la sonde BCE contre Yahoo : ce qu'elle calcule elle-même, hors réseau.

Les règles de saut, d'aller-retour et de suite figée sont celles de R89-2,
importées : seuls les calculs propres à cette sonde sont épinglés ici.
"""

from datetime import date

import pytest

from scripts import measure_detail_devise_bce as probe


@pytest.mark.parametrize(
    "year, sunday",
    [(2008, date(2008, 3, 23)), (2015, date(2015, 4, 5)), (2016, date(2016, 3, 27)), (2026, date(2026, 4, 5))],
)
def test_easter_matches_published_dates(year, sunday):
    assert probe.easter(year) == sunday


def test_target_closures_are_the_six_listed_days():
    closed = [date(2016, 1, 1), date(2016, 3, 25), date(2016, 3, 28), date(2016, 5, 1),
              date(2016, 12, 25), date(2016, 12, 26)]
    assert all(probe.target_closed(d) for d in closed)
    # 1999-12-31 et 2001-12-31 : fermetures exceptionnelles, hors liste, donc nommées en trous.
    assert not probe.target_closed(date(1999, 12, 31))
    assert not probe.target_closed(date(2016, 3, 29))


def test_holes_skip_weekends_and_closures_but_name_the_rest():
    rows = [(date(2016, 3, 23), 1.0), (date(2016, 3, 24), 1.0), (date(2016, 3, 30), 1.0)]
    # 25 et 28 : Vendredi saint et lundi de Pâques ; 26-27 : week-end ; 29 : trou.
    assert probe.holes(rows, date(2016, 3, 30)) == ["2016-03-29"]


def test_cross_divides_the_two_legs_against_the_euro_on_common_dates_only():
    series = {
        "USD": {date(2020, 1, 2): 1.2, date(2020, 1, 3): 1.1},
        "JPY": {date(2020, 1, 2): 132.0},
    }
    rows, one_leg = probe.cross(series, "USD/JPY")
    assert rows == [(date(2020, 1, 2), pytest.approx(110.0))]
    assert one_leg == 1
    direct, none = probe.cross(series, "EUR/USD")
    assert direct == [(date(2020, 1, 2), 1.2), (date(2020, 1, 3), 1.1)] and none == 0


def test_shock_window_names_the_day_of_the_largest_move():
    days = [date(2015, 1, d) for d in (8, 9, 12, 13, 14, 15, 16, 19)]
    values = [1.2010, 1.2010, 1.2010, 1.2010, 1.2010, 1.0280, 1.0128, 1.0300]
    window = probe.shock_window(list(zip(days, values)), "2015-01-15")
    assert window["largest_on"] == "2015-01-15"
    assert window["on_day_pct"] == pytest.approx(-14.405, abs=1e-3)
    assert probe.shock_window(list(zip(days, values)), "2015-01-17") == {"present": False}


def test_replaying_the_frozen_reading_decides_without_network(capsys):
    assert probe.main() == 0
    out = capsys.readouterr().out
    assert "la BCE sert la vue : False" in out
    assert "B3: 1 aller(s)-retour(s)" in out

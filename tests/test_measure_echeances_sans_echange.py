"""R89-3c — fins d'échéance et séances sans échange : ce que la sonde calcule, hors réseau."""

from datetime import date, timedelta

import pandas as pd

from scripts import measure_echeances_sans_echange as probe


def _weekdays(y, m, holidays=()):
    d, out = date(y, m, 1), []
    while d.month == m:
        if d.weekday() < 5 and d not in holidays:
            out.append(d)
        d += timedelta(days=1)
    return out


def test_wti_stops_three_business_days_before_the_25th():
    # 200102.F : le 25/09/2008 est un jeudi ouvré, fin le lundi 22 — l'aller-retour de R89-3.
    assert probe.last_trading_day("wti", _weekdays(2008, 9)) == date(2008, 9, 22)
    # Le 25/11/2026 est un mercredi : fin le vendredi 20, D118 a vu le changement le lundi 23.
    assert probe.last_trading_day("wti", _weekdays(2026, 11, {date(2026, 11, 26)})) == date(2026, 11, 20)


def test_wti_counts_from_the_last_business_day_when_the_25th_is_not_one():
    # Le 25/05/2025 est un dimanche : dernier jour ouvré avant, le vendredi 23 ; trois avant, le 20.
    assert probe.last_trading_day("wti", _weekdays(2025, 5)) == date(2025, 5, 20)


def test_gas_and_metals_stop_on_the_third_last_business_day():
    # 220102.F : Thanksgiving le 26/11/2026 n'est pas ouvré, fin le 25 (D118 : changement le 27).
    nov = _weekdays(2026, 11, {date(2026, 11, 26)})
    assert probe.last_trading_day("gas", nov) == date(2026, 11, 25)
    assert probe.last_trading_day("metal", _weekdays(2000, 4, {date(2000, 4, 21)})) == date(2000, 4, 26)


def test_the_calendar_skips_the_first_and_last_months_which_may_be_partial():
    sessions = _weekdays(2008, 8)[10:] + _weekdays(2008, 9) + _weekdays(2008, 10)[:5]
    assert probe.calendar("wti", sessions) == [date(2008, 9, 22)]


def test_distance_is_counted_in_sessions_and_signed():
    sessions = _weekdays(2000, 4, {date(2000, 4, 21)})
    out = probe.distance(sessions, date(2000, 4, 25), [date(2000, 4, 26)])
    assert out == {"nearest_last_trading_day": "2000-04-26", "sessions_from_it": -1}


def test_a_flat_bar_with_a_new_close_is_not_a_repeated_one():
    idx = pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07"])
    daily = pd.DataFrame({
        "Open": [10.0, 11.0, 11.0, 12.0], "High": [10.5, 11.0, 11.0, 12.5],
        "Low": [9.5, 11.0, 11.0, 11.5], "Close": [10.0, 11.0, 11.0, 12.0], "Volume": [5, 0, 0, 7],
    }, index=idx)
    out = probe.flat_sessions(daily, None)
    assert out["flat"] == 2 and out["flat_no_volume"] == 2
    # Le 03/01 porte un cours neuf (11 contre 10) ; le 06/01 répète la veille.
    assert out["flat_repeating_previous_close"] == 1


def test_replaying_the_frozen_reading_decides_without_network(capsys):
    # Gel du 2026-12-29 : deux allers-retours en fin d'échéance, trois inexpliqués sans poids,
    # barres plates à cours neuf qui suivent leur fonds sur les trois métaux.
    assert probe.main() == 0
    out = capsys.readouterr().out
    assert out.count("-> fin d'echeance") == 2
    assert out.count("non expliquee par E1") == 3
    assert out.count("E4 tenu") == 3 and "E4 MANQUE" not in out
    assert out.count("(tenu)") == 3 and out.count("-> tenu") == 3
    assert "57.1% contre 9.5% des seances (au-dela de x3)" in out

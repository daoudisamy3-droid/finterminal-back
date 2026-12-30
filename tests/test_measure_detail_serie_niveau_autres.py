"""R89-5 — calculs purs de la sonde `measure_detail_serie_niveau_autres` (hors réseau)."""

from datetime import date

from scripts.measure_detail_serie_niveau_autres import (
    changes_in_percent,
    parse_alfred,
    parse_ecb,
    rank_to_date,
    revision_stats,
    spread_rows,
    trend_year_ends,
)


def test_rank_to_date_reads_only_the_past():
    rows = [(date(2020, 1, 1), 1.0), (date(2021, 1, 1), 3.0), (date(2022, 1, 1), 2.0)]
    # Fin 2021 : 3 est le plus haut de {1, 3} ; la valeur de 2022 n'est pas connue.
    assert rank_to_date(rows, date(2021, 12, 31)) == 100.0
    assert rank_to_date(rows, date(2022, 12, 31)) == round(200 / 3, 2)
    assert rank_to_date(rows, date(2019, 12, 31)) is None


def test_a_growing_series_is_always_at_its_top():
    rows = [(date(2000 + i, 6, 1), float(i + 1)) for i in range(26)]
    ends = trend_year_ends(rows, 2025)
    assert [y for y, _ in ends] == list(range(2016, 2026))
    assert all(r == 100.0 for _, r in ends)


def test_no_percent_change_when_a_value_is_zero_or_below():
    rows = [(date(2020, 1, 1), 0.0), (date(2026, 1, 1), 5.0)]
    assert changes_in_percent(rows) is None
    rows = [(date(2025, 1, 1), 100.0), (date(2026, 1, 1), 110.0)]
    assert changes_in_percent(rows)["1y"] == ["2025-01-01", 10.0]


def test_alfred_columns_and_absences():
    header, rows = parse_alfred("observation_date,X_20251230,X_20261230\n2025-01-01,1.5,1.7\n2026-11-01,,2.0\n")
    assert header == ["observation_date", "X_20251230", "X_20261230"]
    assert rows["2026-11-01"] == [None, 2.0]


def test_revision_ratio_against_the_typical_step():
    old = {"2025-01-01": 100.0, "2025-02-01": 102.0}
    new = [(date(2015, 1, 1), 90.0), (date(2025, 1, 1), 101.0), (date(2025, 2, 1), 102.0)]
    stats = revision_stats(old, new)
    assert stats["common"] == 2 and stats["changed"] == 1
    assert stats["median_abs_revision"] == 0.5
    assert stats["median_abs_step"] == 6.0  # |101-90| et |102-101|
    assert stats["ratio"] == round(0.5 / 6.0, 4)


def test_ecb_csv_and_spread_on_common_dates_only():
    text = "KEY,TIME_PERIOD,OBS_VALUE\nk,2026-12-28,3.3\nk,2026-12-24,\nk,2026-12-23,3.1\n"
    rows = parse_ecb(text)
    assert rows == [(date(2026, 12, 23), 3.1), (date(2026, 12, 28), 3.3)]
    short = [(date(2026, 12, 28), 3.0)]
    assert spread_rows(rows, short) == [(date(2026, 12, 28), 0.3)]

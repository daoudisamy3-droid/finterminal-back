"""R89-4 : la sonde de la vue détaillée d'un taux (`docs/phase0/detail-serie-niveau.md`).

Hors réseau : les calculs purs sur des séries à valeur connue, puis le rejeu du
gel commité, qui doit redonner les décisions écrites dans la Phase 0.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from scripts import measure_detail_serie_niveau as m


def _days(values, start=date(2020, 1, 1)):
    return [(start + timedelta(days=i), v) for i, v in enumerate(values)]


def test_parse_csv_counts_empty_and_dot_as_missing_never_zero():
    rows, missing = m.parse_csv("observation_date,X\n2020-01-01,1.5\n2020-01-02,\n2020-01-03,.\n2020-01-06,0\n")
    assert rows == [(date(2020, 1, 1), 1.5), (date(2020, 1, 6), 0.0)]
    assert missing == 2


def test_native_frequency_reads_the_dates():
    assert m.native_frequency(_days([1, 2, 3, 4]))[1] == "daily"
    weekly = [(date(2020, 1, 1) + timedelta(weeks=i), 1.0) for i in range(5)]
    assert m.native_frequency(weekly)[1] == "weekly"
    quarterly = [(date(2020, mo, 1), 1.0) for mo in (1, 4, 7, 10)]
    assert m.native_frequency(quarterly)[1] == "quarterly"


def test_episodes_naive_then_merged_across_short_gaps():
    values = [1, -1, -1, 1, -1, 1, 1, 1, -1]
    naive = m.episodes_below_zero(_days(values), 0)
    assert [e[2] for e in naive] == [2, 1, 1]
    merged = m.episodes_below_zero(_days(values), 1)
    # 1 séance au-dessus entre les deux premières suites : fusionnées ; 3 ensuite : non.
    assert [e[2] for e in merged] == [3, 1]
    assert merged[0][0] == "2020-01-02" and merged[0][1] == "2020-01-05"


def test_zero_is_not_below_zero():
    assert m.episodes_below_zero(_days([0, 0, 0]), 0) == []


def test_next_recession_is_strictly_after_the_episode_month():
    starts = ["2001-04", "2008-01"]
    assert m.next_recession("2001-04-10", starts) == ["2008-01", 81]
    assert m.next_recession("2000-02-02", starts) == ["2001-04", 14]
    assert m.next_recession("2022-07-06", starts) is None


def test_recession_starts_reads_zero_to_one():
    usrec = [(date(2000, k, 1), v) for k, v in zip(range(1, 7), [0, 1, 1, 0, 0, 1])]
    assert m.recession_starts(usrec) == ["2000-02", "2000-06"]


def test_changes_are_in_points_and_null_when_history_is_short():
    rows = [(date(2020, 1, 1), 1.0), (date(2020, 12, 1), 1.5), (date(2021, 1, 4), 0.5)]
    out = m.changes_in_points(rows)
    assert out["1y"] == ["2020-01-01", -0.5]
    assert out["10y"] is None


def test_compare_monthly_drops_the_last_incomplete_month():
    daily = [(date(2020, 1, 2), 1.0), (date(2020, 1, 3), 3.0), (date(2020, 2, 3), 9.0)]
    monthly = [(date(2019, 12, 1), 5.0), (date(2020, 1, 1), 2.01), (date(2020, 2, 1), 1.0)]
    out = m.compare_monthly(daily, monthly)
    assert out["common_months"] == 1 and out["within_share"] == 1.0
    assert out["months_before_daily"] == 1


def test_percentile_rank():
    assert m.percentile_rank([1, 2, 3, 4], 3) == 75.0


def test_frozen_replays_the_decisions_written_in_phase0():
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    s = frozen["series"]
    assert len(s) == 37
    # C1 : 13 séries passent par zéro ou dessous -> variations en points.
    assert sum(e["min"][1] <= 0 for e in s.values()) == 13
    # C2 : 13 sur 26 séries de 20 ans et plus au-delà de 25 points -> deux rangs.
    long_ = [e for e in s.values() if e["years"] >= m.MIN_YEARS]
    wide = [e for e in long_ if abs(e["percentile_full"] - e["percentile_10y"]) > m.PERCENTILE_GAP]
    assert (len(wide), len(long_)) == (13, 26) and len(wide) > len(long_) / 3
    # C3 : naïf plus de deux fois le fusionné -> règle de fusion retenue.
    for key in ("SPREAD_10Y_2Y", "SPREAD_10Y_3M"):
        assert s[key]["episodes_naive_count"] > 2 * len(s[key]["episodes_merged"])
    # C4 : les trois séries mensuelles longues passent à 0,02 point.
    assert all(c["within_share"] >= m.MONTHLY_SHARE for c in frozen["c4"].values())
    # C5 : entre 0,5 et 1 point -> bloc à part, jamais « taux réel ».
    assert 0.5 < frozen["c5"]["median_abs_gap"] <= 1.0
    # C6 : la plus lourde tient sous le plafond à la semaine.
    assert max(e["size_native_or_weekly"] for e in s.values()) <= m.SIZE_LIMIT
    # C7 : 0 écart entre l'export public et le MCP.
    assert all(not c["differ"] for c in frozen["c7"].values())
    # C0 : les ICE commencent après la date que la note servie annonce.
    assert {e["first"] for k, e in s.items() if e["series_id"].startswith("BAML")} == {"2023-12-31"}


def test_report_replays_without_network():
    lines = m.report(json.loads(m.FROZEN.read_text(encoding="utf-8")))
    assert any(line.startswith("C7:") for line in lines)

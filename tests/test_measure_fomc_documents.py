"""La sonde de R63-0 : les documents du FOMC se servent-ils à la requête, depuis la page du calendrier ?

Hors réseau, sans aléa : relit le gel de R63-0 et retrouve les nombres de
`docs/phase0/fomc-documents.md` §5 à l'identique — y compris C4, qui tombe à la
lettre sur des communiqués de la Fed qui ne sont pas du FOMC.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from scripts import measure_fomc_documents as m


@pytest.fixture(scope="module")
def frozen():
    return json.loads(m.FROZEN.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def result(frozen):
    return m.measure(frozen)


def test_every_held_meeting_has_its_statement_and_minutes(result):
    assert result["meetings_by_year"] == {2021: 8, 2022: 8, 2023: 8, 2024: 8, 2025: 9, 2026: 8, 2027: 8}
    assert (result["meetings"], result["due_meetings"], result["holes"], result["unparsed_dates"]) == (57, 46, [], [])
    assert result["descriptive"]["unscheduled"] == [{"year": 2025, "month": "August", "days": "22 (notation vote)"}]


def test_dates_agree_and_minutes_come_three_weeks_later(result):
    assert result["statement_date_is_end_date"]["share"] == 1.0
    assert result["minutes_date_is_statement_date"] == {"n": 46, "match": 46, "share": 1.0}
    assert result["minutes_released_after_meeting"] == {"n": 46, "after": 46}
    assert result["descriptive"]["minutes_lag_days"] == {"n": 46, "min": 19, "median": 21.0, "max": 21}


def test_c4_falls_on_press_releases_that_are_not_fomc_documents(result):
    """Le lien `monetaryAAAAMMJJa.htm` du protocole est celui de TOUT communiqué de la
    politique monétaire : les neuf éléments absents de la page sont trois annonces de
    minutes (dont le document est sur la page), quatre minutes du taux d'escompte du
    Board, le calendrier 2027 et les groupes de travail. Aucun communiqué du FOMC."""
    assert result["criteria"]["C4_up_to_date"] is False
    missing = result["feed_missing_from_page"]
    assert len(missing) == 9 and result["E2_fomc_items"] == 13
    assert not [i for i in missing if i["title"] == "Federal Reserve issues FOMC statement"]
    fomc_minutes = [i for i in missing if i["title"].startswith("Minutes of the Federal Open Market Committee")]
    assert [i["path"] for i in fomc_minutes] == [
        "/newsevents/pressreleases/monetary20261007a.htm",
        "/newsevents/pressreleases/monetary20260819a.htm",
        "/newsevents/pressreleases/monetary20260708a.htm",
    ]


def test_the_minutes_announcement_date_is_the_release_date_on_the_page(frozen):
    meetings = {x["end_date"]: x for x in m.parse_calendar(frozen["E1"]["html"], date(2026, 11, 18))}
    assert [meetings[d]["minutes_released"] for d in ("2026-09-16", "2026-07-29", "2026-06-17")] == [
        "2026-10-07", "2026-08-19", "2026-07-08"]
    # La réunion du 2026-10-28 n'a pas encore ses minutes : 21 jours tombent le jour de la lecture.
    assert (meetings["2026-10-28"]["minutes_path"], meetings["2026-10-28"]["minutes_released"]) == (None, None)


def test_texts_extract_and_blocks_fit(result):
    d = result["descriptive"]
    assert result["empty_texts"] == [] and result["E3_documents"]["not_200"] == []
    assert d["statement_chars"] == {"n": 48, "min": 1039, "median": 2453.0, "max": 4124}
    assert (d["minutes_chars"]["max"], d["minutes_text_json_bytes_max"], d["minutes_over_mcp_ceiling"]) == (89836, 89932, 0)
    assert result["list_block_bytes_compact"] == 25022
    lat = result["latency_median_s"]
    assert lat["E1"] <= m.LAT_MAX_S and lat["E3"] <= m.LAT_MAX_S


def test_the_decision_follows_the_letter_of_section_3(result):
    c = result["criteria"]
    assert (c["C1_on_request"], c["C2_complete"], c["C3_dates"], c["C5_text_and_size"]) == (True, True, True, True)
    assert result["decision"] == "R63-1_reads_page_and_feed"


def test_a_meeting_spanning_two_months_takes_the_month_of_its_last_day():
    assert m._last_day(2024, "Apr/May", "30-1") == date(2024, 5, 1)
    assert m._last_day(2026, "December", "8-9*") == date(2026, 12, 9)
    assert m._last_day(2025, "August", "22 (notation vote)") == date(2025, 8, 22)
    assert m._last_day(2026, "Smarch", "1-2") is None


def test_no_frozen_file_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()

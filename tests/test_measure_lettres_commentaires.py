"""La sonde de R39-0 : les lettres de commentaires de la SEC, lues dans l'index.

Hors réseau, hors base, sans aléa : relit l'index figé et retrouve les nombres
de `docs/phase0/lettres-commentaires.md` §5 à l'identique.
"""

from __future__ import annotations

import json

from scripts import measure_lettres_commentaires as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def _row(form, filing, hour="12:00:00"):
    return {"form": form, "filingDate": filing, "acceptanceDateTime": f"{filing}T{hour}.000Z",
            "accessionNumber": f"{form}-{filing}", "size": 1, "primaryDocument": "f.htm",
            "core_type": "LETTER" if form == "UPLOAD" else "CORRESP"}


def _entry(rows, oldest="2020-01-01", files=0):
    return {"http_status": 200, "recent_rows": 10, "oldest_filing_date": oldest,
            "newest_filing_date": "2026-11-16", "files_pages": files, "rows": rows}


def test_a_gap_beyond_the_threshold_opens_a_new_thread():
    rows = [_row("UPLOAD", "2021-01-01"), _row("CORRESP", "2021-02-01"),
            _row("UPLOAD", "2021-09-01")]
    assert [len(t) for t in m.threads(rows, 180)] == [2, 1]
    assert [len(t) for t in m.threads(rows, 365)] == [3]


def test_threads_are_ordered_by_acceptance_time_not_input_order():
    rows = [_row("CORRESP", "2021-01-01", "15:00:00"), _row("UPLOAD", "2021-01-01", "09:00:00")]
    out = m.measure_symbol(_entry(rows))
    assert out["threads"][0]["first_form"] == "UPLOAD"
    assert out["threads"][0]["opens_and_closes_with_upload"] is False


def test_no_letter_in_the_window_is_not_a_zero_age():
    out = m.measure_symbol(_entry([], oldest="2019-12-17", files=2))
    assert out["last_letter"] is None
    assert "last_letter_age_days" not in out
    assert out["complete"] is False


def test_a_short_but_complete_index_passes_c1():
    frozen = {"symbols": {s: _entry([], oldest="2025-01-01", files=0) for s in m.PANEL}}
    assert m.measure(frozen)["verdict"]["C1_index_dates_enough"] is True
    frozen["symbols"]["EOG"] = _entry([], oldest="2025-01-01", files=1)
    assert m.measure(frozen)["verdict"]["C1_failing"] == ["EOG"]


def test_the_frozen_panel_replays_section_5():
    r = _result()
    v = r["verdict"]
    assert v["C1_index_dates_enough"] is True
    assert (v["C2_threads_readable"], v["C2_share"]) == (False, 0.5789)
    assert (v["C3_rule_stable"], v["C3_share"]) == (False, 0.1429)
    assert v["C4_block_fits"] is True
    p = r["panel"]
    assert (p["threads"], p["threads_opening_and_closing_with_upload"]) == (19, 11)
    assert (p["heaviest"], p["heaviest_bytes"]) == ("RIO", 3750)
    assert p["without_letters_in_window"] == ["MPWR"]
    s = r["symbols"]
    assert (s["RIO"]["uploads"], s["RIO"]["corresps"]) == (18, 20)
    assert s["RIO"]["thread_counts"] == {"90": 7, "180": 6, "365": 3}
    assert (s["TTAN"]["last_letter"], s["TTAN"]["last_letter_age_days"]) == ("2024-12-09", 708)
    assert sum(r["symbols"][x]["uploads"] for x in m.PANEL) == 47
    assert sum(r["symbols"][x]["corresps"] for x in m.PANEL) == 51

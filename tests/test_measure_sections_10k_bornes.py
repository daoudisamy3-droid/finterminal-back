"""Sonde de R47-0b (`docs/phase0/sections-10k.md` §7).

La règle de bornes se teste hors réseau, sur des 10-K fabriqués et sur le gel
de R47-0 (B1) ; la sortie 3 aussi (contact SEC absent, gel absent).
"""

from scripts import measure_sections_10k as r0
from scripts import measure_sections_10k_bornes as m

SUMMARY_HEAD = "This summary does not contain all of the information that may be important to you."


def _filing(chars_1a, heads, chars_1=50_000):
    items = {it: {"chars": None, "chars_reread": None, "error": None} for it in r0.ITEMS}
    items["1A"] = {"chars": chars_1a, "chars_reread": chars_1a, "error": None, "heads": heads}
    items["1"] = {"chars": chars_1, "chars_reread": chars_1, "error": None}
    return {"filing_date": "2026-02-20", "download_seconds": 1.0, "parse_seconds": 2.0,
            "items": items}


def test_a_short_1a_opening_on_a_summary_refuses_1a_and_1():
    f = _filing(6_812, ["Risk Factors", SUMMARY_HEAD])
    assert m.refusal(f) == {"1A": "summary_only", "1": "summary_only"}


def test_a_long_1a_opening_on_a_summary_is_the_real_section():
    # 229.105(b) : le résumé précède une discussion de plus de 15 pages.
    assert m.refusal(_filing(m.FLOOR_CHARS, ["Summary of Risk Factors"])) == {}


def test_a_short_1a_without_the_word_is_not_refused():
    # Ce que la règle ne voit pas : B3 le cherche à la main.
    assert m.refusal(_filing(8_000, ["Our business is subject to many risks."])) == {}


def test_the_marker_is_looked_for_in_the_first_five_paragraphs_only():
    heads = ["Risk factors relating to our business are described below."] * 5 + [SUMMARY_HEAD]
    assert m.refusal(_filing(8_000, heads)) == {}


def test_a_section_under_the_reading_threshold_is_absent_not_refused():
    assert m.refusal(_filing(400, ["Summary: not required for smaller reporting companies."])) == {}


def test_the_word_must_be_whole():
    assert m.refusal(_filing(8_000, ["Summarys of the summarized risks follow below here."])) == {}


def test_b1_replays_navn_on_the_r47_0_frozen_read():
    res = m.b1(_frozen())
    assert res["filings"] == 29
    assert res["navn_latest_refused"]


def test_the_review_list_names_short_1a_and_long_item_1():
    older = _filing(80_000, ["x"], chars_1=200_000)
    older["filing_date"] = "2025-02-20"
    raw = {"read_at": "x", "symbols": {
        "AAA": {"tenk_count": 2, "filings": [_filing(8_000, ["Our risks."]), older]},
        "BBB": {"tenk_count": 1, "filings": [_filing(80_000, ["x"])]},
    }}
    got = m.to_review(raw)
    assert got["AAA 2026-02-20"]["why"] == ["1A_under_floor"]
    assert got["AAA 2026-02-20"]["refused"] is None
    assert got["AAA 2025-02-20"]["why"] == ["1_over_150k"]
    assert "BBB 2026-02-20" not in got
    res = m.analyse(_frozen(), raw)
    assert res["B4_pass"] and res["filings"] == 3 and res["B5_median_seconds"] == 3.0


def test_an_unreadable_filing_is_a_named_line_not_a_lost_symbol():
    # NUE 2025 (0000950170-25-028427) : edgartools ne trouve pas son document
    # principal, trois lectures sur trois ; son 10-K 2026 se lit.
    bad = {"accession_no": "0000950170-25-028427", "filing_date": "2025-02-27",
           "_error": "AttributeError: 'NoneType' object has no attribute 'download'"}
    raw = {"read_at": "x", "symbols": {
        "NUE": {"tenk_count": 2, "filings": [_filing(80_000, ["x"]), bad]}}}
    assert m._incomplete(raw["symbols"]["NUE"])
    res = m.analyse(_frozen(), raw)
    assert res["filings"] == 1
    assert list(res["errors"]) == ["NUE 2025-02-27"]
    assert res["B2_refused"] == {} and res["B3_to_review"] == {}


def test_without_sec_contact_nothing_is_written(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_a_symbol_still_in_error_after_retries_writes_nothing(monkeypatch, tmp_path):
    # Le panel est fixé (§7.2) : un gel où il manque un titre ne s'écrit pas.
    monkeypatch.setenv("EDGAR_IDENTITY", "sonde hors reseau")
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    monkeypatch.setattr(m, "fetch", lambda: {"read_at": "x", "symbols": {
        "PG": {"_error": "AttributeError: 'NoneType' object has no attribute 'download'"}}})
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_without_the_frozen_read_the_probe_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    assert m.main([]) == 3


def _frozen():
    import json
    return json.loads(r0.RAW.read_text(encoding="utf-8"))

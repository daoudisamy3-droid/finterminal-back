"""Sonde de la Phase 0 de R57 (`docs/phase0/splits-a-venir.md`).

Épingle la lecture des lignes sur des cas à valeur connue, le refus franc
(code 3) quand il n'y a rien à mesurer, et le gel réel du 2026-11-17 rejoué
aux nombres du §5.
"""

import json

from scripts import measure_splits_a_venir as m

COLUMNS = [{"id": f} for f in m.FIELDS]


def _row(ticker, when="2026-10-19T04:00:00.000Z", old=1, new=2):
    return [ticker, "Co", when, False, old, new]


def _window(rows):
    return {"columns": COLUMNS, "rows": rows, "total": len(rows)}


def test_place_is_the_suffix_and_never_guessed():
    assert m.place("SNDK") == "US"
    assert m.place("9AM1.MU") == "MU"
    assert m.place("COL.XPHS") == "XPHS"
    assert m.place("") is None and m.place(None) is None


def test_ratio_refuses_zero_text_and_bool():
    assert m.ratio({"old_share_worth": 5, "share_worth": 1}) == 0.2
    assert m.ratio({"old_share_worth": 1, "share_worth": 0}) is None  # 0 est une valeur, et fausse
    assert m.ratio({"old_share_worth": "1", "share_worth": 2}) is None
    assert m.ratio({"old_share_worth": True, "share_worth": 2}) is None
    assert m.ratio({"old_share_worth": None, "share_worth": 2}) is None


def test_new_york_date_from_utc_midnight_of_new_york():
    # 04:00 UTC = minuit à New York en heure d'été : la date reste le 19.
    assert m.ny_date("2026-10-19T04:00:00.000Z") == "2026-10-19"
    assert m.ny_date("2026-10-19 04:00") is None  # sans fuseau


def test_witness_reads_both_forms_of_the_tool():
    fmp = {"splits": [{"date": "2024-06-10", "numerator": 10, "denominator": 1}]}
    yf = {"splits": [{"date": "2026-10-19", "ratio": 0.2}]}
    assert m.witness_splits(fmp) == [("2024-06-10", 10.0)]
    assert m.witness_splits(yf) == [("2026-10-19", 0.2)]


def test_check_tolerances_written_before_reading():
    row = {"startdatetime": "2026-10-19T04:00:00.000Z", "old_share_worth": 5, "share_worth": 1}
    assert m.check(row, {"splits": [{"date": "2026-10-22", "ratio": 0.2}]}) == "recoupé"
    assert m.check(row, {"splits": [{"date": "2026-11-02", "ratio": 0.2}]}) == "désaccord"  # Exem, 14 j
    assert m.check(row, {"splits": [{"date": "2026-10-19", "ratio": 0.21}]}) == "désaccord"
    assert m.check(row, {"splits": []}) == "muet"
    assert m.check(row, None) == "muet"


def test_duplicates_are_counted_then_dropped():
    rows, n = m.dedupe([{"ticker": "A", "startdatetime": "2026-10-19T04:00:00Z"}] * 2)
    assert len(rows) == 1 and n == 1


def test_panel_takes_ten_first_then_five_more_outside_us():
    past = [{"ticker": f"U{i}", "startdatetime": "2026-10-19T04:00:00Z"} for i in range(12)]
    past += [{"ticker": f"X{i}.F", "startdatetime": "2026-10-20T04:00:00Z"} for i in range(7)]
    got = [r["ticker"] for r in m.panel(past)]
    assert len(got) == 15
    assert got[:10] == sorted(f"U{i}" for i in range(12))[:10]
    assert got[10:] == [f"X{i}.F" for i in range(5)]


def test_mute_witness_never_counts_for_or_against():
    past = [_row("A"), _row("B"), _row("C")]
    frozen = {"windows": {"past": _window(past), "future": _window([_row("Z", "2026-12-10T05:00:00.000Z")])}}
    witness = {"symbols": [
        {"symbol": "A", "splits": [{"date": "2026-10-19", "ratio": 2}]},
        {"symbol": "B", "splits": [{"date": "2026-10-19", "ratio": 2}]},
        {"symbol": "C", "splits": []},
    ]}
    r = m.measure(frozen, witness)
    assert r["agreed"] == 2 and r["mute"] == 1
    assert r["C3_share"] == 1.0
    assert r["C3"]  # un tiers de muets : au seuil, admis

    witness["symbols"][1]["splits"] = []
    r = m.measure(frozen, witness)
    assert r["C3_share"] == 1.0 and r["mute"] == 2
    assert not r["C3"]  # deux muets sur trois : le témoin ne dit plus rien


def test_real_freeze_replays_the_numbers_of_section_5():
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    witness = json.loads(m.WITNESS.read_text(encoding="utf-8"))
    r = m.measure(frozen, witness)
    assert r["rows"] == {"past": 458, "future": 266}
    assert r["duplicates"] == {"past": 0, "future": 0}
    assert len(r["places"]) == 53
    assert (r["agreed"], r["mute"], r["panel_size"]) == (10, 3, 15)
    assert {c["ticker"] for c in r["panel"] if c["verdict"] == "désaccord"} == {"205100.KQ", "688610.SS"}
    assert r["C4_share"] == 0.983
    assert r["future_last"] == "2026-12-17"
    assert r["future_bytes_compact"] == 18_616
    assert all(r[c] for c in ("C1", "C2", "C3", "C4", "C5", "C6", "C7"))
    assert {e["source"] for e in witness["symbols"]} == {"yfinance"}  # la réserve du §5.2


def test_no_freeze_or_no_witness_exits_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3
    frozen = {"windows": {"past": _window([_row("A")]), "future": _window([_row("Z")])}}
    (tmp_path / "brut.json").write_text(json.dumps(frozen), encoding="utf-8")
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    monkeypatch.setattr(m, "WITNESS", tmp_path / "temoin-absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "out.json").exists()

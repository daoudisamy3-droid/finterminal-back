"""Sonde de la Phase 0 de R26 (`docs/phase0/consensus-macro.md`).

Le gel Yahoo n'existe pas encore : la lecture se lance sur le poste de Daoudi
(le cloud ne joint pas Yahoo). Ces tests épinglent la mesure sur des lignes
synthétiques à valeur connue, le témoin FRED figé, et le refus franc (code 3)
quand il n'y a rien à mesurer.
"""

import json

from scripts import measure_consensus_macro as m

COLUMNS = [{"id": f} for f in m.FIELDS]


def _row(name, when, country="US", actual=1.0, consensus=0.9, prior=0.8):
    return [name, country, when, "Oct", actual, consensus, prior, None]


def _window(rows, total="same"):
    return {"columns": COLUMNS, "rows": rows, "total": len(rows) if total == "same" else total}


def _fred(*pairs):
    return {"releases": [{"date": d, "key": k} for d, k in pairs]}


def test_fred_witness_is_the_frozen_mcp_payload():
    fred = json.loads(m.FRED.read_text(encoding="utf-8"))
    assert len(fred["releases"]) == 19
    assert fred["truncated"] is False
    assert {r["key"] for r in fred["releases"]} == set(m.PATTERNS)
    assert (fred["window"]["start"], fred["window"]["end"]) == m.WINDOWS["future"]


def test_new_york_date_from_milliseconds_and_iso():
    # 2026-11-18 03:00 UTC = 2026-11-17 22:00 à New York : la date FRED est le 17.
    ms = 1_794_970_800_000
    assert m.ny_date(ms) == "2026-11-17"
    assert m.ny_date("2026-11-17T13:30:00Z") == "2026-11-17"
    assert m.ny_date("2026-11-18T03:00:00+00:00") == "2026-11-17"


def test_unknown_time_form_is_never_guessed():
    assert m.ny_date("2026-11-17 08:30") is None  # sans fuseau
    assert m.ny_date("demain") is None
    assert m.ny_date(None) is None
    assert m.ny_date(True) is None


def test_patterns_written_before_reading():
    assert m.matches("EMPLOYMENT", "Non-Farm Payrolls")
    assert m.matches("EMPLOYMENT", "Nonfarm Payrolls")
    assert m.matches("CPI", "CPI MM, SA")
    assert not m.matches("CPI", "Core PCE Price Index")
    assert not m.matches("PPI", "CPI MM, SA")
    assert not m.matches("GDP", None)


def test_all_criteria_pass_on_a_clean_sample():
    past = [_row(f"Event {i}", "2026-11-05T13:30:00Z", country=c) for i, c in enumerate("ABCDEFGHIJ")]
    future = [_row("Retail Sales MM", "2026-11-17T13:30:00Z"), _row("Industrial Production MM", "2026-11-17T14:15:00Z")]
    frozen = {"windows": {"past": _window(past), "future": _window(future)}}
    r = m.measure(frozen, _fred(("2026-11-17", "RETAIL_SALES"), ("2026-11-17", "INDUSTRIAL_PRODUCTION")))
    assert all(r[c] for c in ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8"))
    assert r["C3_share"] == 1.0


def test_unmatched_release_keeps_the_names_of_that_day():
    future = [_row("Retail Sales Ex-Autos", "2026-11-17T13:30:00Z")]
    frozen = {"windows": {"past": _window([_row("X", "2026-11-05T13:30:00Z")]), "future": _window(future)}}
    r = m.measure(frozen, _fred(("2026-11-17", "INDUSTRIAL_PRODUCTION")))
    assert r["C3_share"] == 0.0 and not r["C3"]
    assert r["releases"][0]["us_names_that_day"] == ["Retail Sales Ex-Autos"]


def test_zero_is_a_value_and_empty_is_an_absence():
    past = [_row("A", "2026-11-05T13:30:00Z", actual=0, prior=0.0), _row("B", "2026-11-05T13:30:00Z", actual=None, prior="")]
    frozen = {"windows": {"past": _window(past), "future": _window([_row("X", "2026-11-20T13:30:00Z")])}}
    r = m.measure(frozen, _fred())
    assert r["past_actual_share"] == 0.5
    assert r["past_prior_share"] == 0.5
    assert not r["C5"]


def test_text_values_fail_c6_and_are_shown():
    past = [_row("CPI YY", "2026-11-05T13:30:00Z", actual="3.1%")]
    frozen = {"windows": {"past": _window(past), "future": _window([_row("X", "2026-11-20T13:30:00Z")])}}
    r = m.measure(frozen, _fred())
    assert not r["C6"]
    assert r["text_examples"] == [{"field": "after_release_actual", "value": "3.1%", "release": "CPI YY"}]


def test_truncated_or_undeclared_total_fails_c8():
    rows = [_row("X", "2026-11-20T13:30:00Z")]
    frozen = {"windows": {"past": _window(rows, total=250), "future": _window(rows, total=None)}}
    r = m.measure(frozen, _fred())
    assert r["complete"] == {"past": False, "future": False}
    assert not r["C8"]


def test_missing_column_fails_c1():
    w = _window([_row("X", "2026-11-20T13:30:00Z")])
    w["columns"] = [c for c in COLUMNS if c["id"] != "consensus_estimate"]
    frozen = {"windows": {"past": w, "future": w}}
    assert not m.measure(frozen, _fred())["C1"]


def test_request_body_bounds_the_window():
    b = m.body_for("2026-11-02", "2026-11-16", 200)
    assert b["entityIdType"] == "economic_event"
    assert b["offset"] == 200 and b["size"] == m.PAGE
    # Yahoo n'admet que `startdatetime` (400 sur `startDateTime`), et une date
    # nue y vaut minuit à New York : le dernier jour s'inclut par `lt` le lendemain.
    assert b["sortField"] == "startdatetime"
    assert b["query"]["operands"][0] == {"operator": "gte", "operands": ["startdatetime", "2026-11-02"]}
    assert b["query"]["operands"][1] == {"operator": "lt", "operands": ["startdatetime", "2026-11-17"]}
    assert b["includeFields"] == list(m.FIELDS)


def test_declared_total_is_read_beside_the_document():
    payload = {"finance": {"result": [{"total": 260, "documents": [{"columns": [], "rows": []}]}]}}
    assert m.result_of(payload)["total"] == 260
    assert m.result_of({"finance": {"result": [{"total": 1, "documents": []}]}}) is None
    assert m.result_of({"finance": {"result": None}}) is None


def test_no_frozen_file_exits_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "out.json").exists()

"""D14-b : la sonde des arrêts de queue, hors réseau."""

from __future__ import annotations

import json

from scripts import measure_trous_de_queue as m


def _row(form: str, end: str, val: float = 1.0, start: str | None = None) -> dict:
    return {"form": form, "end": end, "start": start, "val": val, "filed": end}


def test_trace_classes():
    assert m.classify_trace({"rows": 0, "annual_form_rows": 0}) == "silent"
    assert m.classify_trace({"rows": 3, "annual_form_rows": 0}) == "interim_only"
    assert m.classify_trace({"rows": 3, "annual_form_rows": 1}) == "annual_rows_filtered"


def test_trace_counts_chain_rows_after_last_year_only():
    tag = m.xbrl_facts.CONCEPTS["dividends_paid"].chain(m.xbrl_facts.USGAAP)[0]
    facts = {"facts": {"us-gaap": {tag: {"units": {"USD": [
        _row("10-K", "2014-12-31"), _row("10-Q", "2016-03-31"), _row("10-Q", "2017-06-30"),
    ]}}}}}
    trace = m._trace_after(facts, "dividends_paid", (m.xbrl_facts.USGAAP,), 2014)
    assert trace == {"rows": 2, "annual_form_rows": 0, "by_form": {"10-Q": 2},
                     "last_end": "2017-06-30"}


def _entity(symbol, years_max, concepts):
    return {"symbol": symbol, "years_max": years_max, "concepts": concepts}


def _concept(years, rows=0, annual=0):
    rec = {"years": years}
    if years:
        rec["trace_after_last"] = {"rows": rows, "annual_form_rows": annual, "by_form": {}, "last_end": None}
    return rec


def test_stop_needs_three_served_years_and_two_silent_ones():
    frozen = {"entities": [_entity("AAA", 2025, {
        "a": _concept([2015, 2016, 2017], rows=4),     # arrêt, interim_only
        "b": _concept([2016, 2017]),                   # deux années servies : ignoré
        "c": _concept([2021, 2022, 2024]),             # un an de retard : lag
        "d": _concept([2020, 2021, 2023]),             # L-2 : arrêt, silent
        "e": _concept([]),
    })]}
    out = m.measure(frozen)
    assert [(s["concept"], s["trace"]) for s in out["stops"]] == [("a", "interim_only"), ("d", "silent")]
    assert [r["concept"] for r in out["lag_one_year"]] == ["c"]
    assert out["verdict"] == "isolated"


def test_verdict_spread_from_two_tickers_and_not_measured_is_named():
    stop = {"x": _concept([2010, 2011, 2012])}
    frozen = {"entities": [_entity("AAA", 2025, stop), _entity("BBB", 2025, stop),
                           {"symbol": "CCC", "not_measured": "absent_from_company_tickers"}]}
    out = m.measure(frozen)
    assert out["verdict"] == "spread"
    assert out["tickers_with_stop"] == ["AAA", "BBB"]
    assert out["not_measured"] == [{"symbol": "CCC", "reason": "absent_from_company_tickers"}]
    assert out["measured"] == ["AAA", "BBB"]


def test_frozen_file_replays_to_committed_measure():
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    committed = json.loads(m.OUT.read_text(encoding="utf-8"))
    assert m.measure(frozen) == committed
    assert committed["verdict"] == "spread"
    assert len(committed["stops"]) == 35


def test_fetch_without_contact_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    target = tmp_path / "out.json"
    assert m.main(["--fetch", "--json", str(target)]) == 3
    assert not target.exists()

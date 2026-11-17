"""Sonde de la Phase 0 de R37 (`docs/phase0/pairs-alternatifs.md`).

Ces tests épinglent la mesure sur des réponses synthétiques à valeur connue,
le témoin `/peers` figé par le MCP, et le refus franc (code 3) quand il n'y a
rien à mesurer. Aucun appel réseau.
"""

import json

from scripts import measure_pairs_alternatifs as m


def _body(symbol, recs):
    return {"finance": {"result": [{"symbol": symbol, "recommendedSymbols": [
        {"symbol": r, "score": 0.1} for r in recs]}], "error": None}}


def _read(symbol, recs, elapsed=0.2):
    return {"status": 200, "elapsed_s": elapsed, "body": _body(symbol, recs)}


def _frozen(recs_by_symbol, second=None, types=None, unknown=None):
    second = second or recs_by_symbol
    every = {r for v in recs_by_symbol.values() for r in v}
    return {
        "first": {s: _read(s, recs_by_symbol.get(s, [])) for s in m.PANEL},
        "second": {s: _read(s, second.get(s, [])) for s in m.PANEL},
        "types": types if types is not None else {r: "EQUITY" for r in every},
        "unknown": unknown or {"status": 404, "elapsed_s": 0.1, "body": {"finance": {"result": None, "error": {"code": "Not Found"}}}},
    }


def _peers(by_symbol=None):
    by_symbol = by_symbol or {}
    return {s: {"symbols": by_symbol.get(s, [])} for s in m.PANEL}


def test_peers_witness_is_frozen_for_the_whole_panel():
    peers = json.loads(m.PEERS.read_text(encoding="utf-8"))["peers"]
    assert list(peers) == m.PANEL
    # Mesuré au MCP : NVO et AAPL n'ont aucun pair servi par `/peers`.
    assert peers["NVO"]["symbols"] == [] and peers["AAPL"]["symbols"] == []


def test_recommended_reads_order_and_rejects_other_shapes():
    assert m.recommended(_body("EOG", ["DVN", "APA"])) == ["DVN", "APA"]
    assert m.recommended({"finance": {"result": None}}) is None
    assert m.recommended({"finance": {"result": [{"symbol": "X"}]}}) is None


def test_well_formed_requires_the_requested_symbol():
    assert m.well_formed("EOG", _read("EOG", ["DVN"]))
    assert not m.well_formed("EOG", _read("XOM", ["DVN"]))
    assert not m.well_formed("EOG", {"status": 429, "body": None})


def test_all_criteria_pass_on_a_clean_panel():
    recs = {s: [f"{s}-A", f"{s}-B", f"{s}-C"] for s in m.PANEL}
    out = m.measure(_frozen(recs), _peers())
    assert out["C1"] and out["C2"] and out["C3"] and out["C4"] and out["C6"] and out["C7"]
    assert out["C4_median"] == 1.0
    assert out["count_min"] == out["count_max"] == 3


def test_c4_fails_when_yahoo_repeats_peers():
    recs = {s: ["P1", "P2", "P3"] for s in m.PANEL}
    out = m.measure(_frozen(recs), _peers({s: ["P1", "P2", "P3", "P4"] for s in m.PANEL}))
    assert out["C4_median"] == 0.0 and not out["C4"]


def test_c3_counts_distinct_symbols_and_names_the_funds():
    recs = {s: ["WAF.DE", "NDX1.DE"] for s in m.PANEL}
    out = m.measure(_frozen(recs, types={"WAF.DE": "EQUITY", "NDX1.DE": "ETF"}), _peers())
    assert out["distinct_recommended"] == 2
    assert out["C3_share"] == 0.5 and not out["C3"]
    assert out["non_equity"] == ["NDX1.DE"]


def test_c2_and_c6_count_titles():
    recs = {s: (["A"] if i < 13 else []) for i, s in enumerate(m.PANEL)}
    moved = {s: (["B"] if i < 4 else v) for i, (s, v) in enumerate(recs.items())}
    out = m.measure(_frozen(recs, second=moved), _peers())
    assert out["covered"] == 13 and not out["C2"]
    assert out["stable"] == 14 and not out["C6"]


def test_c7_fails_when_unknown_looks_like_an_empty_known_title():
    recs = {s: ["A"] for s in m.PANEL}
    unknown = {"status": 200, "elapsed_s": 0.1, "body": _body(m.UNKNOWN, [])}
    assert not m.measure(_frozen(recs, unknown=unknown), _peers())["C7"]


def test_no_freeze_exits_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "out.json").exists()

"""Phase 0 de R30 : la mesure se rejoue au bit près depuis les points figés."""

import json

from scripts import measure_place_cotation_sec as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_replay_matches_committed_result():
    assert _result() == json.loads(m.OUT.read_text(encoding="utf-8"))


def test_verdicts_that_decide_r30_1():
    r = _result()
    assert (r["queries"], r["us_listings"]) == (18, 32)
    # Là où les deux se lisent, Yahoo et la SEC disent la même place.
    assert r["C1"]["agree"] == 23
    assert r["C1"]["disagree"] == [] and r["C1"]["unmapped"] == []
    # Quatre lignes que la table de la SEC ne connaît pas…
    assert sorted(e["symbol"] for e in r["C2"]["sec_says_absent"]) == [
        "AIIXY", "AIXXF", "ASMG", "KOKSF",
    ]
    # …et cinq que le dépôt n'a jamais demandées à la SEC : jamais confondues.
    assert sorted(e["symbol"] for e in r["C2"]["sec_not_asked"]) == [
        "BRK-A", "BRK-B", "BRKB-USD", "BRKBB-USD", "XOM-USD",
    ]
    assert sorted(e["ticker"] for e in r["C3"]["sec_only"]) == [
        "ASMLF", "BCDRF", "GOOGM", "RTPPF", "TSMWF",
    ]
    assert r["C4"]["max_calls_one_query"] == 4
    assert r["decision"]["close_without_code"] is False


def test_an_absence_that_was_never_asked_is_not_an_absence():
    frozen = {
        "searches": {"q": [{"symbol": "BRK-B", "exchange_code": "NYSE",
                            "quote_type": "EQUITY", "match": "x"}]},
        "profiles": {"BRK-B": {"cik": None, "listings": None,
                               "reason": "out_of_coverage"}},
    }
    r = m.measure(frozen)
    assert r["C2"]["sec_says_absent"] == []
    assert r["decision"]["c2_empty"] is True


def test_a_code_outside_the_table_is_never_forced():
    frozen = {
        "searches": {"q": [{"symbol": "ABC", "exchange_code": "ASE",
                            "quote_type": "EQUITY", "match": "x"}]},
        "profiles": {"ABC": {"cik": "1", "listings": [
            {"ticker": "ABC", "exchange": "NYSE American"}], "reason": None}},
    }
    r = m.measure(frozen)
    assert r["C1"]["agree"] == 0 and r["C1"]["disagree"] == []
    assert r["C1"]["unmapped"] == [{"symbol": "ABC", "yahoo": "ASE", "sec": "NYSE American"}]

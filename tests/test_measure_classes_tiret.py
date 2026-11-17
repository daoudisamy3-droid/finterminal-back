"""Phase 0 de D19 : la sonde des classes à tiret, rejouée sur le gel."""

import json

from scripts import measure_classes_tiret as m


def test_census_separates_shapes_and_names_issuers_without_a_plain_ticker():
    rows = [
        ("BRK-A", "1"), ("BRK-B", "1"),
        ("HEI", "2"), ("HEI-A", "2"),
        ("BAC", "3"), ("BAC-PL", "3"),
    ]
    c = m.census(rows)
    assert c["panel"] == ["BRK-A", "BRK-B", "HEI-A"]
    assert c["dash_two_or_more"] == 1
    assert c["strict"] == 2
    assert c["ciks_without_strict_ticker"] == ["1"]


def test_classify_follows_the_written_rule_class_wins():
    assert m.classify({"quoteType": "EQUITY", "shortName": "Tri Continental PFD $2.50"}) == "preferred"
    assert m.classify({"quoteType": "EQUITY", "longName": "X Class B Series 1"}) == "common_class"
    assert m.classify({"quoteType": "EQUITY", "longName": None, "shortName": None}) == "common_class"
    assert m.classify({"quoteType": "ETF", "longName": "Fund"}) == "preferred"


def test_frozen_reading_gives_the_published_verdicts():
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    panel = sorted(p["symbol"] for p in frozen["profiles"])
    snap = {"panel": panel}
    r = m.measure(snap, frozen)
    assert r["C1_existence"]["served"] == 30
    c2 = r["C2_class_or_preferred"]
    assert c2["ending_p_preferred"] == ["ETI-P", "PHXE-P", "TY-P"]
    assert c2["others_preferred"] == ["UHAL-B"]
    assert c2["letter_rule_holds"] is False
    assert r["C3_out_of_coverage"]["count"] == 30
    assert set(r["C4_eps_ratio_brk_a_over_b_yahoo"].values()) == {1499.999}

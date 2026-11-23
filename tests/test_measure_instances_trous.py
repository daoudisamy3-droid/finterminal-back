"""D14-b-1 : la sonde qui lit les instances des rapports annuels, hors réseau."""

from __future__ import annotations

from scripts import measure_instances_trous as m

XML = """<xbrli:xbrl xmlns:us-gaap="http://fasb.org/us-gaap/2024" xmlns:rs="http://www.rsac.com/20241231">
<xbrli:context id="FY24"><xbrli:entity/><xbrli:period><xbrli:startDate>2024-01-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="FY23"><xbrli:entity/><xbrli:period><xbrli:startDate>2023-01-01</xbrli:startDate><xbrli:endDate>2023-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="Q4"><xbrli:entity/><xbrli:period><xbrli:startDate>2024-10-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="FY24dim"><xbrli:entity><xbrli:segment><xbrldi:explicitMember dimension="x">y</xbrldi:explicitMember></xbrli:segment></xbrli:entity><xbrli:period><xbrli:startDate>2024-01-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="I24"><xbrli:entity/><xbrli:period><xbrli:instant>2024-12-31</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:unit id="USD"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
<xbrli:unit id="shares"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
<rs:PaymentsOfDiv contextRef="FY24" unitRef="USD" decimals="-5">249700000</rs:PaymentsOfDiv>
<rs:PaymentsOfDiv contextRef="FY23" unitRef="USD" decimals="-5">238100000</rs:PaymentsOfDiv>
<rs:PaymentsOfDiv contextRef="Q4" unitRef="USD" decimals="-5">60000000</rs:PaymentsOfDiv>
<rs:PaymentsOfDiv contextRef="FY24dim" unitRef="USD" decimals="-5">1</rs:PaymentsOfDiv>
<us-gaap:Goodwill contextRef="I24" unitRef="USD">5</us-gaap:Goodwill>
<us-gaap:Note contextRef="FY24">texte</us-gaap:Note>
</xbrli:xbrl>"""


def test_parse_keeps_annual_undimensioned_numeric_facts_only():
    p = m.parse_instance(XML)
    assert p["facts"]["rs:PaymentsOfDiv"] == {
        "duration|iso4217:USD": {"2024": [249700000.0], "2023": [238100000.0]}}
    assert p["facts"]["us-gaap:Goodwill"] == {"instant|iso4217:USD": {"2024": [5.0]}}
    assert "us-gaap:Note" not in p["facts"]
    assert p["standard_prefixes"] == ["us-gaap"]


def test_instance_is_the_htm_extract_or_the_xml_named_like_the_xsd():
    # Le 10-K 2010 de GE : `defnref.xml` arrive avant l'instance dans l'index.
    ge_2010 = ["d10k.htm", "defnref.xml", "FilingSummary.xml", "ge-20101231.xml",
               "ge-20101231.xsd", "ge-20101231_cal.xml", "ge-20101231_lab.xml", "R1.xml"]
    assert m.pick_instance(ge_2010) == "ge-20101231.xml"
    assert m.pick_instance(["x_htm.xml", "x.xsd", "x.xml"]) == "x_htm.xml"
    assert m.pick_instance(["defnref.xml", "R1.xml", "FilingSummary.xml"]) is None


def test_tags_near_uses_the_freeze_net():
    p = m.parse_instance(XML)
    slot = "duration|iso4217:USD"
    assert m.tags_near(p, slot, {"2023": 240_000_000.0}, 0.05) == ["rs:PaymentsOfDiv"]
    assert m.tags_near(p, slot, {"2023": 300_000_000.0}, 0.05) == []


def _rec(near, served=None, b_report="2025-12-31", last=2023, chain=()):
    return {
        "symbol": "AAA", "concept": "dividends_paid", "last_served": last,
        "last_served_d14b0": last, "entity_last": 2025, "chain": list(chain),
        "served": {str(k): {"value": v, "end": f"{k}-12-31"}
                   for k, v in (served or {2022: 100.0, 2023: 110.0}).items()},
        "standard_prefixes": ["us-gaap"], "a": {"report_date": "2024-12-31"},
        "b": {"report_date": b_report}, "near_tags": near,
    }


def test_chained_through_needs_common_year_within_half_percent_and_a_later_year():
    near = {"aaa:Div": {"a": {"2023": [110.4], "2024": [120.0]}, "b": {"2025": [130.0]}}}
    r = m.classify(_rec(near))
    assert r["class"] == "chained_through"
    assert r["chained"][0]["origin"] == "custom"


def test_gap_above_half_percent_or_no_later_year_is_no_candidate():
    far = {"aaa:Div": {"a": {"2023": [111.0], "2024": [120.0]}, "b": {}}}
    assert m.classify(_rec(far))["class"] == "no_candidate"
    stale = {"aaa:Div": {"a": {"2022": [100.0], "2023": [110.0]}, "b": {}}}
    assert m.classify(_rec(stale))["class"] == "no_candidate"


def test_chain_tags_are_excluded_and_missing_in_b_is_lost():
    near = {"us-gaap:PaymentsOfDividends": {"a": {"2023": [110.0], "2024": [1.0]}, "b": {}},
            "us-gaap:OtherDiv": {"a": {"2023": [110.0], "2024": [120.0]}, "b": {"2024": [120.0]}}}
    r = m.classify(_rec(near, chain=("us-gaap:PaymentsOfDividends",)))
    assert [c["tag"] for c in r["chained"]] == ["us-gaap:OtherDiv"]
    assert r["chained"][0]["origin"] == "standard_off_chain"
    assert r["class"] == "chained_lost"


def test_diverging_extensions_are_ambiguous_and_two_values_inconsistent():
    near = {"aaa:X": {"a": {"2023": [110.0], "2024": [120.0]}, "b": {}},
            "aaa:Y": {"a": {"2023": [110.0], "2024": [150.0]}, "b": {}},
            "aaa:Z": {"a": {"2023": [110.0, 111.0], "2024": [120.0]}, "b": {}}}
    r = m.classify(_rec(near))
    assert r["class"] == "ambiguous"
    assert r["inconsistent"] == ["aaa:Z"]


def test_witness_failure_blocks_any_verdict():
    rec = _rec({}, last=2014)
    rec["symbol"] = "RS"
    out = m.measure({"stops": [rec]})
    assert out["verdict"] == "witness_failed"
    assert out["witness_ok"] is False


def test_frozen_file_replays_to_committed_measure():
    import json

    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    committed = json.loads(m.OUT.read_text(encoding="utf-8"))
    assert json.loads(json.dumps(m.measure(frozen))) == committed
    assert committed["verdict"] == "chain_found"
    assert committed["witness_ok"] is True
    assert len(committed["stops"]) == 35


def test_fetch_without_contact_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    target = tmp_path / "out.json"
    assert m.main(["--fetch", "--json", str(target)]) == 3
    assert not target.exists()

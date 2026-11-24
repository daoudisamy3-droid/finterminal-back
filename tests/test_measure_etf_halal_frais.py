"""La sonde de R52-0, hors réseau : résolution par classe, lecture XBRL `oef`, attribution des
indices par l'ordre du document, juge de marché, et relecture du gel commité."""

from __future__ import annotations

import json
from datetime import date

import pytest

from scripts import measure_etf_halal_frais as m

# Deux classes, un indice large chacune. L'indice NE porte PAS la classe (forme mesurée le
# 2026-11-24 sur les trois trusts) : seul l'ordre du document le rattache.
INSTANCE = b"""<?xml version="1.0"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
  xmlns:oef="http://xbrl.sec.gov/oef/2024" xmlns:dei="http://xbrl.sec.gov/dei/2024" xmlns:t="http://t">
 <xbrli:context id="cA"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="oef:ClassAxis">t:C000001Member</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:startDate>2025-06-01</xbrli:startDate><xbrli:endDate>2026-05-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="cA5"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="oef:ClassAxis">t:C000001Member</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:startDate>2021-06-01</xbrli:startDate><xbrli:endDate>2026-05-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="iA"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="oef:BroadBasedIndexAxis">t:IdxAMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:startDate>2025-06-01</xbrli:startDate><xbrli:endDate>2026-05-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="iA5"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="oef:BroadBasedIndexAxis">t:IdxAMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:startDate>2021-06-01</xbrli:startDate><xbrli:endDate>2026-05-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="cB"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="oef:ClassAxis">t:C000002Member</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:startDate>2025-06-01</xbrli:startDate><xbrli:endDate>2026-05-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="iB"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="oef:BroadBasedIndexAxis">t:IdxBMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:startDate>2019-07-15</xbrli:startDate><xbrli:endDate>2026-05-31</xbrli:endDate></xbrli:period></xbrli:context>
 <oef:ClassName contextRef="cA">A</oef:ClassName>
 <oef:ExpenseRatioPct contextRef="cA" unitRef="pure">0.0050</oef:ExpenseRatioPct>
 <oef:ExpenseRatioPct contextRef="cA" unitRef="pure">0.0050</oef:ExpenseRatioPct>
 <oef:ExpensesPaidAmt contextRef="cA" unitRef="usd">61</oef:ExpensesPaidAmt>
 <oef:AvgAnnlRtrPct contextRef="cA" unitRef="pure">0.4384</oef:AvgAnnlRtrPct>
 <oef:AvgAnnlRtrPct contextRef="cA5" unitRef="pure">0.1579</oef:AvgAnnlRtrPct>
 <oef:AccmVal contextRef="cA" unitRef="usd">10000</oef:AccmVal>
 <dei:DocumentType contextRef="cA">N-CSR</dei:DocumentType>
 <oef:AvgAnnlRtrPct contextRef="iA" unitRef="pure">0.2978</oef:AvgAnnlRtrPct>
 <oef:AvgAnnlRtrPct contextRef="iA5" unitRef="pure">0.1415</oef:AvgAnnlRtrPct>
 <oef:ClassName contextRef="cB">B</oef:ClassName>
 <oef:ExpenseRatioPct contextRef="cB" unitRef="pure">0.0065</oef:ExpenseRatioPct>
 <oef:ExpenseRatioPct contextRef="cB" unitRef="pure">0.0066</oef:ExpenseRatioPct>
 <oef:AvgAnnlRtrPct contextRef="cB" unitRef="pure">0.5140</oef:AvgAnnlRtrPct>
 <oef:AvgAnnlRtrPct contextRef="iB" unitRef="pure">0.1071</oef:AvgAnnlRtrPct>
</xbrli:xbrl>"""


def test_resolution_keeps_each_class_and_names_the_unresolved():
    mf = {"fields": ["cik", "seriesId", "classId", "symbol"],
          "data": [[11, "S1", "C1", "AMAGX"], [11, "S1", "C2", "AMIGX"], [22, "S2", "C3", "SPUS"]]}
    out = m.resolve_classes(mf)
    assert out["Amana"]["series"] == {"S1": {"cik": 11, "classes": {"C1": "AMAGX", "C2": "AMIGX"}}}
    assert "AMANX" in out["Amana"]["unresolved"]
    assert out["Wahed HLAL"] == {"series": {}, "unresolved": ["HLAL"]}
    with pytest.raises(m.ShapeError):
        m.resolve_classes({"fields": ["cik", "seriesId", "symbol"], "data": []})


def test_instance_name_reads_the_sec_extracted_instance_from_either_index_page():
    html = '<a href="/Archives/edgar/data/1/0001/spfunds-ncsr_113025_htm.xml">x</a> <a href="a.htm">'
    assert m.instance_name(html) == "spfunds-ncsr_113025_htm.xml"
    assert m.instance_name("<td>we-efp26371_ncsr_htm.xml</td>") == "we-efp26371_ncsr_htm.xml"
    assert m.instance_name("<td>497k.htm</td>") is None


def test_parse_keeps_only_the_concepts_read_and_drops_exact_duplicates():
    facts = m.parse_instance(INSTANCE)
    concepts = [f["concept"] for f in facts]
    assert "oef:AccmVal" not in concepts and "dei:DocumentType" not in concepts
    # Le doublon exact du ratio de A tombe ; les deux valeurs DISTINCTES de B restent.
    assert concepts.count("oef:ExpenseRatioPct") == 3
    with pytest.raises(m.ShapeError):
        m.parse_instance(b"<pas du xml")


def test_horizon_is_read_on_the_period_length():
    assert m.horizon("2025-06-01", "2026-05-31") == "1y"
    assert m.horizon("2021-06-01", "2026-05-31") == "5y"
    assert m.horizon("2016-06-01", "2026-05-31") == "10y"
    assert m.horizon("2019-07-15", "2026-05-31") == "other"
    assert m.horizon(None, "2026-05-31") == "other"


def test_class_block_attributes_indices_by_order_and_checks_their_periods():
    facts = m.parse_instance(INSTANCE)
    a = m.class_block(facts, "C000001")
    assert a["expense_ratio"] == {"status": "ok", "values": ["0.0050"]}
    assert a["expenses_paid_per_10k"] == ["61"] and a["class_name"] == "A"
    assert [i["index"] for i in a["index_returns_by_order"]] == ["t:IdxAMember", "t:IdxAMember"]
    assert a["order_rule"] == "holds" and a["one_year"]["value"] == 0.4384
    b = m.class_block(facts, "C000002")
    # Deux ratios distincts : la classe est ambiguë, jamais l'un des deux au hasard.
    assert b["expense_ratio"]["status"] == "ambiguous"
    # L'indice de B couvre une période que B ne publie pas : la règle d'ordre est rompue.
    assert b["order_rule"] == "broken"
    assert m.class_block(facts, "C000999")["expense_ratio"]["status"] == "missing"


def test_market_gap_compares_points_and_never_judges_without_a_series():
    cls = {"one_year": {"start": "2025-06-01", "end": "2026-05-31", "value": 0.3638}}
    ok = m.market_gap(cls, {"start": "2025-06-01", "end": "2026-05-31", "close_start": 79.0, "close_end": 107.74})
    assert ok["verdict"] == "passe" and ok["gap_pt"] == 0.0 and str(ok["gap_pt"]) == "0.0"
    far = m.market_gap(cls, {"start": "2025-06-01", "end": "2026-05-31", "close_start": 79.0, "close_end": 109.0})
    assert far["verdict"] == "tombe"
    assert m.market_gap(cls, None)["verdict"] == "not_judged"
    shifted = m.market_gap(cls, {"start": "2025-05-01", "end": "2026-05-31", "close_start": 1, "close_end": 2})
    assert shifted == {"verdict": "not_judged", "reason": "market_period_differs"}


def test_fetch_without_contact_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_no_freeze_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main([]) == 3


def test_committed_freeze_replays_the_written_verdicts():
    """§4 du protocole : le gel du 2026-11-24 rend C1 à C6 tels qu'écrits."""
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    market = json.loads(m.MARKET.read_text(encoding="utf-8"))["classes"]
    r = m.measure(frozen, market, date.fromisoformat(frozen["read_at"]))
    assert (r["C1"], r["C2"], r["C3"], r["C4"], r["C6"]) == ("passe",) * 5
    assert r["C5"]["decision"] == "request_time" and r["C5"]["bytes"] == 2_520_688
    assert r["order_rule_broken"] == [] and r["C6_not_judged"] == []
    classes = {c["symbol"]: c for f in r["families"].values() for s in f["series"] for c in s["classes"].values()}
    assert classes["SPUS"]["expense_ratio"]["values"] == ["0.0045"]
    assert classes["AMDWX"]["expense_ratio"]["values"] == ["0.0112"]
    assert max(abs(c["market_check"]["gap_pt"]) for c in classes.values()) == pytest.approx(0.619, abs=1e-3)

"""Sonde de R35-0b (`docs/phase0/segments-revenus.md` §6).

La règle amendée compte les découpages croisés ; ces tests l'épinglent sur un
gel synthétique, ainsi que le refus franc (code 3) quand la SEC ne peut pas
être lue ou qu'un gel manque.
"""

import json

from scripts import measure_segments_croises as m

FY = "2025-12-31"
SEG = "us-gaap:StatementBusinessSegmentsAxis"
GEO = "srt:StatementGeographicalAxis"
PROD = "srt:ProductOrServiceAxis"
CONS = "srt:ConsolidationItemsAxis"
REV = "us-gaap:Revenues"


def _f(value, dims=None, start="2025-01-01", end=FY, full=None, currency="USD"):
    return {"concept": REV, "start": start, "end": end, "value": value, "currency": currency,
            "dims": dims or {}, "member_label": None, "full_label": full}


def _row(*facts, fy=FY):
    return {"form": "10-K", "filing_date": "2026-02-20", "accession_no": "x",
            "period_of_report": fy, "facts": list(facts)}


def _raw(**rows):
    return {"read_at": "2026-11-24T00:00:00+00:00", "symbols": rows}


def test_crossed_facts_cover_when_two_members_of_a_standard_axis_appear():
    crossed = _row(_f(100), _f(60, {SEG: "a:Up", PROD: "a:Oil"}), _f(40, {SEG: "a:Down", PROD: "a:Oil"}))
    assert m.covered(crossed) is True
    # Deux membres d'un axe PRODUIT croisés avec un seul segment : pas un découpage standard.
    one_seg = _row(_f(100), _f(60, {SEG: "a:Up", PROD: "a:Oil"}), _f(40, {SEG: "a:Up", PROD: "a:Gas"}))
    assert m.covered(one_seg) is False


def test_two_members_on_two_different_standard_axes_do_not_cover():
    row = _row(_f(100), _f(90, {SEG: "a:Up"}), _f(80, {GEO: "srt:US"}))
    assert m.covered(row) is False


def test_only_the_current_fiscal_year_covers():
    old = dict(start="2024-01-01", end="2024-12-31")
    row = _row(_f(100), _f(60, {SEG: "a:Up", GEO: "c:US"}, **old), _f(40, {SEG: "a:Down", GEO: "c:US"}, **old))
    assert m.covered(row) is False
    assert len(m.served(row)) == 2  # l'exercice passé reste servi


def test_a_fact_repeated_by_the_instance_counts_once():
    up = _f(60, {SEG: "a:Up", PROD: "a:Oil"})
    assert m.covered(_row(_f(100), up, dict(up))) is False
    assert len(m.served(_row(up, dict(up)))) == 1


def test_label_parts_split_one_part_per_dimension():
    f = _f(1, {PROD: "x:SalesMember", GEO: "country:US", SEG: "x:UpMember"},
           full="Product and Service: Sales, other, Geographical: U.S., Segments: Upstream")
    assert m.label_parts(f) == ["Product and Service: Sales, other", "Geographical: U.S.", "Segments: Upstream"]
    assert m.label_readable(f) is True
    assert m.label_readable(dict(f, full_label="Segments: Upstream")) is False  # une partie pour trois
    tech = _f(1, {SEG: "x:UpMember"}, full="Segments: x:UpMember")
    assert m.label_readable(tech) is False
    assert m.label_readable(_f(1, {SEG: "x:UpMember"}, full="Segments: UpstreamMember")) is False


def _raw0(n_covered=12):
    rows = {}
    for i in range(n_covered):
        rows[f"T{i}"] = _row(_f(100), _f(60, {SEG: "a:Up", GEO: "c:US"}), _f(40, {SEG: "a:Down", GEO: "c:US"}))
    rows["VOXR"] = _row(_f(100))
    return _raw(**rows)


def test_k0_replays_the_rule_announced_on_519():
    raw = _raw(A=_row(_f(100)))
    assert m.analyse(raw, _raw0())["K0_pass"] is True
    assert m.analyse(raw, _raw0(11))["K0_pass"] is False


def test_analysis_names_crossed_only_reconciling_and_unstable_labels():
    up = "Segments: Upstream, Geographical: U.S."
    raw = _raw(
        X=_row(_f(100), _f(60, {SEG: "a:Up", GEO: "country:US"}, full=up),
               _f(40, {SEG: "a:Down", GEO: "country:US"}, full="Segments: Downstream, Geographical: Pension - U.S."),
               _f(-5, {SEG: "a:Up", CONS: "srt:IntersegmentEliminationMember"},
                  full="Segments: Upstream, Consolidation Items: Elim")),
        S=_row(_f(100), _f(60, {GEO: "c:A"}, full="Geographical: A"), _f(40, {GEO: "c:B"}, full="Geographical: B"),
               _f(1, {GEO: "c:A"}, start="2024-01-01", end="2024-12-31", full="Geographical: A", currency="EUR")),
        N=_row(_f(100)),
        E={"_error": "boom"},
    )
    res = m.analyse(raw, _raw0())
    assert res["K1_covered"] == "2/4"
    assert res["K1_uncovered"] == ["E", "N"]
    assert res["K2_crossed_only"] == ["X"]
    assert res["K6_reconciling"] == ["X"]
    assert res["K7_several_currencies"] == ["S"]
    # country:US porte deux libellés chez X : un couple instable sur six.
    assert res["K5_unstable_members"] == ["X srt:StatementGeographicalAxis=country:US"]
    assert res["K5_unstable"] == "1/6"
    assert res["K4_readable"] == "6/6"
    assert res["rows"]["S"]["worst_year_bytes"] < res["rows"]["S"]["bytes"]


def test_main_refuses_without_sec_contact(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_main_refuses_when_a_freeze_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()


def test_main_reads_both_freezes(monkeypatch, tmp_path):
    raw = tmp_path / "brut.json"
    raw.write_text(json.dumps(_raw(A=_row(_f(100)))), encoding="utf-8")
    raw0 = tmp_path / "brut0.json"
    raw0.write_text(json.dumps(_raw0()), encoding="utf-8")
    monkeypatch.setattr(m, "RAW", raw)
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(m.r0, "RAW", raw0)
    assert m.main([]) == 0
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["K0_pass"] is True

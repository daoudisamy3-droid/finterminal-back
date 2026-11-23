"""Sonde de la Phase 0 de R35 (`docs/phase0/segments-revenus.md`).

Le gel n'existe pas encore : la lecture de la SEC attend un contact déclaré
(ticket `#339`). Ces tests épinglent l'analyse sur un gel synthétique et le
refus franc (code 3) quand la SEC ne peut pas être lue.
"""

from scripts import measure_segments_revenus as m

FY = "2025-12-31"
SEG = "us-gaap:StatementBusinessSegmentsAxis"
GEO = "srt:StatementGeographicalAxis"
REV = "us-gaap:Revenues"


def _f(value, dims=None, start="2025-01-01", end=FY, concept=REV, label="lu"):
    return {"concept": concept, "start": start, "end": end, "value": value, "currency": "USD",
            "dims": dims or {}, "member_label": label}


def _row(*facts, fy=FY, form="10-K"):
    return {"form": form, "filing_date": "2026-02-20", "accession_no": "x",
            "period_of_report": fy, "facts": list(facts)}


def _raw(**rows):
    return {"read_at": "2026-11-17T00:00:00+00:00", "symbols": rows}


def test_qname_accepts_both_separators():
    assert m._qname("us-gaap_Revenues") == "us-gaap:Revenues"
    assert m._qname("ifrs-full:Revenue") == "ifrs-full:Revenue"
    # Seul le premier tiret bas sépare le préfixe : le nom local garde les siens.
    assert m._qname("eog_Oil_Member") == "eog:Oil_Member"


def test_covered_needs_two_single_dimension_members_on_a_standard_axis():
    raw = _raw(
        A=_row(_f(100), _f(60, {SEG: "a:Up"}), _f(40, {SEG: "a:Down"})),
        B=_row(_f(100), _f(100, {GEO: "srt:US"})),  # un seul membre : pas un découpage
        C=_row(_f(100), _f(70, {"c:OwnAxis": "c:X"}), _f(30, {"c:OwnAxis": "c:Y"})),
    )
    res = m.analyse(raw)
    assert [res["rows"][s]["covered"] for s in "ABC"] == [True, False, False]
    assert res["C1_covered"] == "1/3"
    assert res["C3_only_own_axis"] == ["C"]


def test_only_the_current_fiscal_year_counts_for_coverage():
    old = dict(start="2024-01-01", end="2024-12-31")
    raw = _raw(A=_row(_f(100), _f(60, {SEG: "a:Up"}, **old), _f(40, {SEG: "a:Down"}, **old)))
    row = m.analyse(raw)["rows"]["A"]
    assert row["covered"] is False
    assert row["years_split"] == 1  # l'exercice passé reste compté en profondeur


def test_quarter_is_not_an_annual_period():
    q = dict(start="2025-10-01", end=FY)
    raw = _raw(A=_row(_f(100), _f(60, {SEG: "a:Up"}, **q), _f(40, {SEG: "a:Down"}, **q)))
    assert m.analyse(raw)["rows"]["A"]["covered"] is False


def test_additivity_is_judged_against_the_consolidated_fact_and_never_invented():
    raw = _raw(
        A=_row(_f(100), _f(60, {SEG: "a:Up"}), _f(40, {SEG: "a:Down"})),
        B=_row(_f(100), _f(70, {SEG: "b:Up"}), _f(50, {SEG: "b:Down"})),  # éliminations : +20 %
        C=_row(_f(70, {SEG: "c:Up"}), _f(30, {SEG: "c:Down"})),  # pas de consolidé publié
    )
    res = m.analyse(raw)
    by = {p["symbol"]: p for p in res["C2_pairs"]}
    assert by["A"]["additive"] is True and by["A"]["gap"] == 0
    assert by["B"]["additive"] is False and by["B"]["gap"] == 0.2
    assert by["C"]["additive"] is None and by["C"]["total"] is None
    assert res["C2_additive"] == "1/2"
    assert res["C2_serve_sums"] is False


def test_crossed_facts_are_counted_and_flagged_when_they_carry_the_only_split():
    raw = _raw(A=_row(_f(100), _f(60, {SEG: "a:Up", GEO: "srt:US"}), _f(40, {SEG: "a:Down", GEO: "srt:US"})))
    row = m.analyse(raw)["rows"]["A"]
    assert row["crossed_facts"] == 2 and row["crossed_only"] is True
    assert row["covered"] is False


def test_crossed_split_counts_even_when_an_own_axis_carries_single_facts():
    # XOM au gel du 2026-11-23 : ses segments ne sont publiés que croisés avec la
    # zone, et ses seuls faits à une dimension sont sur `ConsolidationItemsAxis`
    # (total des segments, siège, éliminations) — pas un découpage standard.
    own = "srt:ConsolidationItemsAxis"
    raw = _raw(XOM=_row(_f(100), _f(120, {own: "us-gaap:OperatingSegmentsMember"}),
                        _f(-20, {own: "us-gaap:IntersegmentEliminationMember"}),
                        _f(70, {SEG: "x:Up", GEO: "srt:US"}), _f(50, {SEG: "x:Down", GEO: "srt:US"})))
    res = m.analyse(raw)
    assert res["rows"]["XOM"]["crossed_only"] is True
    assert res["C4_crossed_only"] == ["XOM"]
    # Un titre déjà couvert à une dimension n'est jamais « croisé seulement ».
    both = m.analyse(_raw(A=_row(_f(100), _f(60, {SEG: "a:Up"}), _f(40, {SEG: "a:Down"}),
                                 _f(60, {SEG: "a:Up", GEO: "srt:US"}))))
    assert both["rows"]["A"]["crossed_only"] is False


def test_labels_size_and_ifrs_watch():
    ifrs = "ifrs-full:SegmentsAxis"
    raw = _raw(
        RIO=_row(_f(10, concept="ifrs-full:Revenue"),
                 _f(6, {ifrs: "rio:Iron"}, concept="ifrs-full:Revenue"),
                 _f(4, {ifrs: "rio:Copper"}, concept="ifrs-full:Revenue", label=None), form="20-F"),
        NVO={"_error": "aucun depot annuel 10-K, 20-F ou 40-F"},
    )
    res = m.analyse(raw)
    assert res["C7_labelled"] == "1/2"
    assert res["C8_ifrs"]["RIO"] == {"covered": True, "axes": {"segment": [ifrs]}}
    assert res["C8_ifrs"]["NVO"] == {"covered": False, "axes": None}
    assert res["C6_worst"]["symbol"] == "RIO" and res["C6_worst"]["bytes"] > 0


def test_fetch_without_identity_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(m, "fetch", lambda: (_ for _ in ()).throw(AssertionError("réseau appelé")))
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists() and not (tmp_path / "out.json").exists()


def test_a_fact_repeated_by_the_instance_counts_once():
    # Relevé au gel du 2026-11-23 : edgartools rend un fait une fois par tableau
    # où il paraît. RS (un seul segment, rendu deux fois) passait « couvert », et
    # KEX (deux segments rendus deux fois) sortait non additif à +100 %.
    one = _f(100, {SEG: "a:Only"})
    two = [_f(60, {SEG: "a:Up"}), _f(40, {SEG: "a:Down"})]
    res = m.analyse(_raw(RS=_row(_f(100), _f(100), one, dict(one)),
                         KEX=_row(_f(100), *two, *[dict(f) for f in two])))
    assert res["rows"]["RS"]["covered"] is False
    assert res["rows"]["RS"]["members_standard"] == 1
    assert res["rows"]["KEX"]["covered"] is True
    assert [p["additive"] for p in res["C2_pairs"] if p["symbol"] == "KEX"] == [True]
    # Deux membres distincts de même valeur restent deux membres.
    same = m.analyse(_raw(A=_row(_f(100), _f(50, {SEG: "a:L"}), _f(50, {SEG: "a:R"}))))
    assert same["rows"]["A"]["members_standard"] == 2


def test_fetch_when_sec_answers_nothing_exits_3(monkeypatch, tmp_path):
    monkeypatch.setenv("EDGAR_IDENTITY", "test")
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(m, "fetch", lambda: _raw(A={"_error": "HTTPStatusError: 403"}))
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_measure_without_frozen_file_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()

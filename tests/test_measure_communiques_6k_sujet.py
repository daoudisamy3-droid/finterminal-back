"""Sonde de R45-0b (`docs/phase0/communiques-6k.md` §6 et §7).

La règle est épinglée telle qu'écrite avant la relecture, défauts compris :
le §7 les juge à la main, et R45-0c ne les corrige qu'avec une règle écrite
d'avance et rejouée sur un autre échantillon.
"""

import json

from scripts import measure_communiques_6k as r450
from scripts import measure_communiques_6k_sujet as m


def _rec(lines, is_exhibit=True, **kw):
    base = {"type": "EX-99.1" if is_exhibit else "6-K", "form": "6-K", "document": "ex991.htm",
            "index_description": "EX-99.1", "is_exhibit": is_exhibit, "lines": lines}
    return {**base, **kw}


def _frozen(sym, date):
    raw = json.loads(m.RAW.read_text(encoding="utf-8"))
    return next(d for d in raw["documents"] if d["symbol"] == sym and d["filing_date"] == date)


def test_lines_follow_html_blocks_not_inline_tags():
    html = b"<html><body><p>Titan <b>America</b> Announces</p><div>Norfolk,<br>Virginia</div>" \
           b"<table><tr><td>a</td><td>b</td></tr></table><script>x()</script></body></html>"
    assert m.text_lines(html, "x.htm") == ["Titan America Announces", "Norfolk,", "Virginia", "a b"]


def test_envelope_exhibit_mention_and_short_notice_are_skipped():
    rec = _rec(["EX-99.1", "2", "ex991.htm", "EX-99.1", "Document", "EXHIBIT 99.1",
                "Notice to LSE", "Total Voting Rights and Issued Capital", "1 October 2026"])
    assert m.extract_subject(rec, frozenset())["subject"] == "Total Voting Rights and Issued Capital"


def test_an_exhibit_prefix_is_removed_from_a_line_that_goes_on():
    rec = _rec(["Exhibit 99.1 Titan America Declares a Distribution"])
    assert m.extract_subject(rec, frozenset())["subject"] == "Titan America Declares a Distribution"


def test_the_cover_page_is_cut_only_without_an_exhibit():
    cover = ["FORM 6-K", "Indicate by check mark whether the registrant files annual reports",
             "cover of Form 20-F or Form 40-F", "Form 20-F x", "Form 40-F o", "Share repurchase programme"]
    assert m.extract_subject(_rec(cover, is_exhibit=False), frozenset())["subject"] == \
        "Share repurchase programme"
    # Avec une pièce 99, rien n'est coupé : la formule de la page de garde sort.
    assert m.extract_subject(_rec(cover), frozenset())["subject"].startswith("Indicate by check mark")


def test_first_sentence_then_200_characters_on_a_word_end():
    long = "Headline words here. " + "Second sentence " * 5
    assert m.extract_subject(_rec([long]), frozenset())["subject"] == "Headline words here."
    got = m.extract_subject(_rec(["word " * 80]), frozenset())
    assert got["truncated"] and len(got["subject"]) <= m.SUBJECT_CAP and got["subject"].endswith("word")


def test_no_telling_line_is_null_never_a_default():
    assert m.extract_subject(_rec(["EX-99.1", "1 October 2026", "Document"]), frozenset()) == \
        {"subject": None, "line_no": None, "truncated": False}


def test_frozen_nvo_cover_cut_finds_the_announcement_title():
    rec = _frozen("NVO", "2026-11-23")
    assert not rec["is_exhibit"]
    got = m.extract_subject(rec, r450.company_words("NOVO NORDISK A S"))
    assert got["subject"].startswith("Novo Nordisk A/S") and got["subject"].endswith("Share repurchase programme")


def test_frozen_defects_pinned_as_measured():
    # §7 : le titre de TM égale la description de l'index, l'étape 1 le prend
    # pour l'enveloppe ; la ligne suivante parlante est « Company name: ».
    tm = m.extract_subject(_frozen("TM", "2026-11-04"), r450.company_words("TOYOTA MOTOR CORP"))
    assert tm["subject"] == "Company name:"
    # Chez RIO, le titre, la date et le chapeau sont dans un même bloc, sans point.
    rio = m.extract_subject(_frozen("RIO", "2026-10-14"), r450.company_words("RIO TINTO PLC"))
    assert rio["truncated"] and rio["subject"].startswith("Rio Tinto releases third quarter 2026 production results 14 October")


def test_d2_sample_is_the_three_most_recent_per_issuer():
    res = m.analyse(json.loads(m.RAW.read_text(encoding="utf-8")),
                    json.loads(r450.RAW.read_text(encoding="utf-8")))
    by = {}
    for s in res["D2_sample"]:
        by.setdefault(s["symbol"], []).append(s["filing_date"])
    assert set(by) == set(r450.PANEL)
    assert all(len(v) == m.D2_SAMPLE and v == sorted(v, reverse=True) for v in by.values())
    assert res["D1_pass"] and res["document_errors"] == 0


# ----------------------------------------------------- R45-0c, la regle du §8


def test_c_envelope_is_consumed_once_so_a_title_equal_to_the_description_stays():
    title = "NOTICE CONCERNING THE STATUS OF THE REPURCHASE OF SHARES"
    rec = _rec(["EX-99.1", "2", "ex991.htm", title, title, "September 3, 2026"],
               index_description=title)
    assert m.extract_subject_c(rec, frozenset())["subject"] == title
    # Sans enveloppe consommée avant, la description n'est pas une enveloppe.
    assert m.extract_subject_c(_rec([title], index_description=title), frozenset())["subject"] == title


def test_c_if_yes_is_skipped_and_signature_stops_with_a_reason():
    rec = _rec(['If "Yes" is marked, indicate below the file number', "Exchange release",
                "SIGNATURES", "Pursuant to the requirements of the Securities Exchange Act"],
               is_exhibit=False)
    got = m.extract_subject_c(rec, frozenset())
    assert got["subject"] is None and got["reason"] == "signature_reached" and got["line_no"] == 2


def test_c_notice_prefix_and_cut_before_a_date_followed_by_text():
    rec = _rec(["Notice to LSE Total Voting Rights and Issued Capital 1 July 2026 In accordance with"])
    assert m.extract_subject_c(rec, frozenset())["subject"] == "Total Voting Rights and Issued Capital"
    # Une date en fin de sujet reste.
    rec = _rec(["Interim Financial Report", "for the six months ended 30 June 2026"])
    assert m.extract_subject_c(rec, frozenset())["subject"] == \
        "Interim Financial Report for the six months ended 30 June 2026"


def test_c_title_lines_joined_backward_on_company_words_and_forward_on_continuations():
    rec = _rec(["Novo", "Nordisk A/S – Share repurchase programme", "Bagsværd, Denmark"])
    assert m.extract_subject_c(rec, r450.company_words("NOVO NORDISK A S"))["subject"] == \
        "Novo Nordisk A/S – Share repurchase programme"
    rec = _rec(["Vox Royalty Provides Update", "& Timeline for Assets", "and Production", "and more"])
    assert m.extract_subject_c(rec, frozenset())["subject"] == \
        "Vox Royalty Provides Update & Timeline for Assets and Production"
    # §9 : un titre coupé dont la suite commence par une majuscule n'est pas joint.
    rec = _rec(["Vox to Acquire Silver Royalty over the", "Sorby Hills Project in Australia"])
    assert m.extract_subject_c(rec, frozenset())["subject"] == "Vox to Acquire Silver Royalty over the"


def test_c_frozen_d2c_sample_is_ranks_4_to_6_and_fails_as_judged():
    res = m.analyse(json.loads(m.RAW.read_text(encoding="utf-8")),
                    json.loads(r450.RAW.read_text(encoding="utf-8")), "c")
    ranks = {}
    for s in res["D2_sample"]:
        ranks.setdefault(s["symbol"], []).append(s["rank"])
    assert set(ranks) == set(r450.PANEL) and all(v == [4, 5, 6] for v in ranks.values())
    assert all(s["rank"] <= 3 for s in res["D2_replay_ranks_1_3"])
    assert res["null_reasons"] == {"no_telling_line": 1, "signature_reached": 16}
    assert res["D4_truncated"] == 5
    got = {(s["symbol"], s["rank"]): s["subject"] for s in res["D2_sample"]}
    assert got[("RIO", 5)] == "Total Voting Rights and Issued Capital"
    assert got[("ASML", 5)] == "pressrelease_asmlpublish"  # §9, compté faux
    assert got[("TSM", 4)] is None


def test_c_refuses_the_network(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    assert m.main(["--fetch", "--rule", "c"]) == 2
    assert not (tmp_path / "brut.json").exists()


def test_missing_gel_exits_3_without_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()


def test_fetch_without_identity_exits_3_without_writing(tmp_path, monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()

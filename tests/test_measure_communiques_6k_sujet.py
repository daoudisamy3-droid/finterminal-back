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

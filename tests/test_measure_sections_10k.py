"""Sonde de la Phase 0 de R47 (`docs/phase0/sections-10k.md`).

Les règles du §3 (paragraphe, repris, débordement, section lue) se testent
hors réseau, sur des 10-K fabriqués ; la sortie 3 aussi (gel absent, contact
SEC absent → rien d'écrit).
"""

from scripts import measure_sections_10k as m


def _cell(text):
    paras = m.paragraphs(text)
    return {"chars": len(text), "chars_reread": len(text), "error": None,
            "paragraphs": [[m.fingerprint(p), len(p)] for p in paras],
            "heads": [p[:m.HEAD_CHARS] for p in paras]}


def _filing(date, texts, text_chars=1_000_000):
    items = {it: ({"chars": None, "chars_reread": None, "error": None} if it not in texts
                  else _cell(texts[it])) for it in m.ITEMS}
    return {"cik": 1, "accession_no": f"0000000001-{date[2:4]}-000001", "filing_date": date,
            "period": date, "primary_document": "a.htm", "text_chars": text_chars,
            "download_seconds": 1.0, "parse_seconds": 1.0, "items": items}


P = "Our business depends on a small number of suppliers located abroad, number {}."
OLD = "\n".join(P.format(i) for i in range(30))
NEW = "\n".join(P.format(i) for i in range(5, 40))  # 25 repris, 10 nouveaux


def test_a_paragraph_is_a_line_of_forty_characters_or_more():
    text = "Item 1A. Risk Factors\n\n  " + P.format(1) + "  \n12\n" + P.format(2).replace(" ", "\xa0 ")
    assert m.paragraphs(text) == [P.format(1), P.format(2)]


def test_kept_and_new_are_counted_against_the_previous_year():
    n = _filing("2026-02-20", {"1A": NEW})
    n1 = _filing("2025-02-20", {"1A": OLD})
    c = m.compare(n, n1, "1A")
    assert (c["paragraphs"], c["kept"], c["new"]) == (35, 25, 10)
    assert c["new_index"] == list(range(25, 35))
    assert c["kept_share"] == round(25 / 35, 3)


def test_a_short_section_is_not_read_and_is_not_compared():
    # Un renvoi « non requis » d'une petite société n'est pas une section (§3).
    n = _filing("2026-02-20", {"1A": "Not required for smaller reporting companies, see Item 7."})
    n1 = _filing("2025-02-20", {"1A": OLD})
    assert m.compare(n, n1, "1A") is None


def test_a_section_longer_than_half_the_filing_overflows():
    f = _filing("2026-02-20", {"1A": NEW}, text_chars=len(NEW) + 10)
    assert "1A" in m._overflows(f)
    assert m._overflows(_filing("2026-02-20", {"1A": NEW})) == []


def test_analyse_reads_the_followed_and_names_the_missing_pair():
    raw = {"read_at": "2026-11-24T00:00:00+00:00", "edgartools": "5.49.0", "symbols": {
        "EOG": {"tenk_count": 2, "filings": [_filing("2026-02-20", {"1": NEW, "1A": NEW, "7": NEW}),
                                             _filing("2025-02-20", {"1": OLD, "1A": OLD, "7": OLD})]},
        "NAVN": {"tenk_count": 1, "filings": [_filing("2026-03-20", {"1": NEW, "1A": NEW, "7": NEW})]},
        "TMDX": {"_error": "HTTPError: 404"},
    }}
    res = m.analyse(raw)
    assert res["S1_cells"] == "6/27"
    assert res["S2_followed_pairs"] == "1/9" and "NAVN" in res["S2_missing"]
    assert res["S4_pass"] and res["S3_pass"]
    assert res["rows"]["EOG"]["new_heads_first3"] == [P.format(30), P.format(31), P.format(32)]
    assert res["rows"]["NAVN"]["compare"] == {}
    assert res["rows"]["TMDX"] == {"error": "HTTPError: 404"}


def test_a_length_that_changes_on_reread_fails_s4():
    f = _filing("2026-02-20", {"1A": NEW})
    f["items"]["1A"]["chars_reread"] = f["items"]["1A"]["chars"] + 1
    res = m.analyse({"read_at": "x", "symbols": {"EOG": {"tenk_count": 1, "filings": [f]}}})
    assert not res["S4_pass"]


def test_the_frozen_read_replays_the_2026_08_volume_figures():
    # Volet B de `phase0_10k_text.md`, non rejouable jusqu'ici : retrouvé au caractère.
    rows = m.analyse(_frozen())["rows"]
    assert rows["MSFT"]["compare"]["1A"]["chars"] == 81_066
    assert rows["MSFT"]["compare"]["1A"]["chars_previous"] == 68_824
    assert rows["RTX"]["compare"]["1A"]["chars_pct"] == -9.9


def test_navn_summary_taken_for_the_section_is_not_seen_by_s3():
    # §6 : le résumé des risques pris pour l'Item 1A, la vraie section dans
    # l'Item 1. Ni S1 ni S3 ne le voient : R47-0b doit fixer une règle de bornes.
    res = m.analyse(_frozen())
    navn = res["rows"]["NAVN"]["chars"]
    assert navn["1A"] < 10_000 < 300_000 < navn["1"]
    assert res["S3_pass"] and res["rows"]["NAVN"]["read_1_1A_7"] == 3


def _frozen():
    import json
    return json.loads(m.RAW.read_text(encoding="utf-8"))


def test_without_sec_contact_nothing_is_written(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_without_the_frozen_read_the_probe_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    assert m.main([]) == 3

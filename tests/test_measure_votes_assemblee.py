"""Sonde de la Phase 0 de R43 (`docs/phase0/votes-assemblee.md`).

Les formes de tableau trouvées en relisant le gel du 2026-11-24 sont épinglées
ici, chacune sur le titre qui l'a montrée : l'en-tête « Nominee for director »
de RS, les tableaux couchés de KEX, le « One Year » d'ARDX, le renvoi à
l'item 5.07 qui précède l'item chez KEX.
"""

import json

from scripts import measure_votes_assemblee as m


def _frozen():
    return json.loads(m.RAW.read_text(encoding="utf-8"))


def _results(sym, key="latest"):
    doc = _frozen()["symbols"][sym][key]
    return [r for p in (m.vote_results(t) for t in doc["tables"]) if p and p["kind"] == "votes"
            for r in p["results"]]


def test_a_label_header_containing_for_is_not_a_for_column():
    # RS : « Nominee for director | Votes For | … » décalait les neuf lignes.
    assert m._kind("Nominee for director") is None
    assert m._kind("Votes For") == "for"
    first = _results("RS")[0]
    assert first["label"] == "Lisa L. Baldwin"
    assert (first["for"], first["against"], first["abstain"], first["broker_non_votes"]) == (
        39_106_189, 1_744_012, 29_134, 5_114_413)


def test_a_transposed_table_is_one_result():
    # KEX : « For | 49,138,056 », une ligne par sorte de voix.
    rows = _results("KEX")
    assert len(rows) == 7
    auditor = rows[3]
    assert auditor["label"] is None
    assert (auditor["for"], auditor["against"], auditor["abstain"], auditor["broker_non_votes"]) == (
        49_138_056, 951_626, 69_094, 0)


def test_a_published_zero_stays_zero_and_a_dash_stays_null():
    # MPWR publie « - » sous Broker Non-Votes pour le commissaire aux comptes.
    auditor = _results("MPWR")[2]
    assert auditor["for"] == 45_354_955 and auditor["broker_non_votes"] is None
    assert _results("KEX")[3]["broker_non_votes"] == 0


def test_one_year_spelled_out_is_a_frequency_vote():
    assert m._is_frequency(["One Year", "Two Years", "Three Years", "Abstentions"])
    assert m.analyse(_frozen())["rows"]["ARDX"]["frequency_tables"] == 1


def test_the_item_starts_at_its_heading_not_at_a_cross_reference():
    text = m.item_text("<p>as described in Item 5.07 of this Current Report.</p>"
                       "<p>Item 5.07. Submission of Matters to a Vote of Security Holders. Votes.</p>")
    assert text.startswith("5.07. Submission")


def test_published_percent_is_kept_and_never_computed():
    eog = _results("EOG")
    assert eog[0]["pct_published"] == 99.42
    assert all(r["pct_published"] is None for r in _results("PSX"))


def test_the_contested_witness_reads_both_slates():
    w = m.analyse(_frozen())["contested_witness"]["PSX"]
    assert w["results"] == w["complete"] == 12
    assert "Brian S. Coffman" in w["labelled"] and "A. Nigel Hearne" in w["labelled"]


def test_foreign_issuers_file_no_item_507_and_stay_out_of_the_denominator():
    res = m.analyse(_frozen())
    assert res["C6_pass"] is True
    assert res["C1_fresh"].endswith("/11")


def test_fetch_without_identity_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(m, "fetch", lambda: (_ for _ in ()).throw(AssertionError("réseau appelé")))
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists() and not (tmp_path / "out.json").exists()


def test_fetch_when_sec_answers_nothing_exits_3(monkeypatch, tmp_path):
    monkeypatch.setenv("EDGAR_IDENTITY", "test")
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(m, "fetch", lambda: {"read_at": "x", "symbols": {"A": {"_error": "403"}}})
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_measure_without_frozen_file_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()

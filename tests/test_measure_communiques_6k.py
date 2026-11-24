"""Sonde de la Phase 0 de R45 (`docs/phase0/communiques-6k.md`).

Les deux défauts de comptage trouvés en relisant le gel du 2026-11-24 sont
épinglés ici : la ligne d'EDGAR « Complete submission text file », et
l'enveloppe et la page de garde qui rendent « parlant » un début de document
qui ne dit rien.
"""

import json

from scripts import measure_communiques_6k as m


def _frozen():
    return json.loads(m.RAW.read_text(encoding="utf-8"))


def _read(sym):
    return [f for f in _frozen()["symbols"][sym]["filings"] if "documents" in f]


def test_a_description_needs_two_words_outside_the_list():
    assert not m.is_telling("FORM 6-K")
    assert not m.is_telling("REPORT OF FOREIGN PRIVATE ISSUER")
    assert not m.is_telling("EX-99.1")
    assert not m.is_telling("GRAPHIC")
    assert m.is_telling("NOTICE OF ANNUAL GENERAL MEETING")
    # Le nom de la société ne compte pas.
    cw = m.company_words("VOX ROYALTY CORP.")
    assert not m.is_telling("Vox Royalty", cw)


def test_the_edgar_row_is_not_the_issuer_subject():
    # Chaque page d'index finit par cette ligne : comptée, C2 sortait à 303/303.
    rio = _read("RIO")
    assert all(any(d["description"] == "Complete submission text file" and not d["seq"]
                   for d in f["documents"]) for f in rio)
    cw = m.company_words("RIO TINTO PLC")
    assert [m._index_subject(f, cw) for f in rio] == [None] * len(rio)


def test_the_primary_description_never_names_the_subject():
    # C2a : 0 sur 324, sur les dix émetteurs.
    seen = {f["primary_doc_description"] for row in _frozen()["symbols"].values()
            for f in row["filings"]}
    assert seen == {"6-K", "FORM 6-K", "REPORT OF FOREIGN PRIVATE ISSUER"}


def test_the_cover_page_makes_the_head_look_telling():
    # Pourquoi C2b tel qu'écrit ne conclut pas : chez NVO, les 300 premiers
    # caractères sont l'enveloppe et la page de garde, et passent la règle.
    nvo = _read("NVO")
    head = nvo[0]["subject_document"]["head"]
    assert head.startswith("6-K 1 ")
    assert "UNITED STATES SECURITIES AND EXCHANGE COMMISSION" in head
    assert m.is_telling(head, m.company_words("NOVO NORDISK A S"))
    assert all((f["subject_document"] or {}).get("type") != "EX-99.1" for f in nvo)


def test_the_measure_replays_on_the_frozen_set():
    res = m.analyse(_frozen())
    assert res["C1_depositing"] == "4/4" and res["C1_pass"]
    assert res["C2_index_subject"] == "33/303" and not res["C2_pass"]
    assert res["C2a_primary_description"] == "0/324"
    assert res["C3_biggest_followed"] == {"symbol": "NVO", "in_window": 74}
    assert not res["C3_synchronous"]
    assert res["C4_heaviest_followed"] == {"symbol": "NVO", "bytes": 14801} and res["C4_pass"]


def test_no_identity_means_nothing_written(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_missing_freeze_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    assert m.main([]) == 3

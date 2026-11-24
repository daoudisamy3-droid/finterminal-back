"""Sonde de la Phase 0 de R42 (`docs/phase0/circulaire-gouvernance.md`).

Les trois défauts trouvés en relisant le gel du 2026-11-24 avant de conclure
sont épinglés ici, sur le gel réel quand il le permet : le CIK comparé en
chaîne, un dépôt de contestation sur une AUTRE société, et le champ 402(x)
qu'edgartools appelle « date » alors qu'il ne l'est pas partout.
"""

import json

from scripts import measure_circulaire_gouvernance as m


def _frozen():
    return json.loads(m.RAW.read_text(encoding="utf-8"))


def test_the_issuer_is_never_a_dissident_of_itself():
    # Gel du 2026-11-24 : l'en-tête écrit `0001534701`, Company rend `1534701`.
    # Comparés en chaîne, chaque dépôt de PSX lui-même passait pour un autre.
    assert m._cik("0001534701") == m._cik("1534701") == 1534701
    own = {"form": "DEFC14A", "filer_ciks": ["0001534701"], "subject_ciks": ["0001534701"]}
    raw = {"read_at": "x", "symbols": {"PSX": {"cik": "1534701", "proxy": None,
                                               "annual": None, "contests": [own]}}}
    row = m.analyse(raw)["rows"]["PSX"]
    assert row["contest_filings"] == 1 and row["contest_by_other_cik"] == 0


def test_a_contest_filed_by_the_issuer_about_another_company_is_not_its_contest():
    # JNJ porte 9 DFAN14A déposés PAR lui sur d'autres sociétés : ce n'est pas
    # une course aux procurations chez JNJ.
    row = m.analyse(_frozen())["rows"]["JNJ"]
    assert row["contest_about_other_company"] == 9
    assert row["contest_filings"] == 0


def test_the_two_contest_witnesses_hold_the_control():
    res = m.analyse(_frozen())
    assert res["C4_detection_holds"] is True
    assert all(v > 0 for v in res["C4_control"].values())
    assert res["C4_followed_touched"] == []


def test_awards_close_to_mnpi_keep_both_the_published_text_and_the_fact_date():
    # TMDX écrit le nom du dirigeant dans le champ et date le fait à
    # l'attribution ; JNJ y écrit la date en texte et date le fait à la fin
    # d'exercice. Aucune des deux lectures n'est « la date » chez les deux.
    shapes = m.analyse(_frozen())["C3_shapes"]
    assert shapes["TMDX"]["text_is_date"] == 0
    assert shapes["TMDX"]["fact_dates"] == ["2025-02-24", "2025-02-25"]
    assert shapes["JNJ"]["text_is_date"] == shapes["JNJ"]["rows"] == 5
    assert shapes["JNJ"]["fact_dates"] == ["2025-12-28"]


def test_a_missing_amount_stays_missing():
    rows = m._close_rows(_frozen()["symbols"]["TMDX"]["proxy"])
    missing = [r for r in rows if r["UndrlygSecurityMktPriceChngPct"] is None]
    assert len(rows) == 5 and len(missing) == 1


def test_the_peer_concept_named_by_the_protocol_does_not_exist():
    res = m.analyse(_frozen())
    assert res["C5_as_written"] == "0/11"
    assert res["C5_peers"] == "11/11"


def test_foreign_issuers_have_no_proxy_and_are_out_of_the_denominator():
    res = m.analyse(_frozen())
    assert all(v["proxy"] is None for v in res["foreign"].values())
    assert res["C1_policy"].endswith("/11")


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

"""Sonde de la Phase 0 du lot 13-1 (`docs/phase0/resultats-texte.md`).

Le fichier figé n'existe pas encore : la lecture de la SEC se lance sur le
poste de Daoudi. Ces tests épinglent la mesure sur des documents
synthétiques, le choix des documents sur l'index réel de 13-0, et le refus
franc (code 3) quand la SEC ne peut pas être lue.
"""

import json

from scripts import measure_resultats_texte as m


def _k(date, items="2.02,9.01", release=50_000, item_chars=900):
    rec = {"symbol": "EOG", "form": "8-K", "filingDate": date, "reportDate": date,
           "items": items, "accessionNumber": f"k-{date}",
           "attachments": [], "attachments_skipped": 0,
           "item_202": {"chars": item_chars, "bytes": item_chars + 2, "head": "Item 2.02"}}
    rec["release_exhibits"] = (
        [{"chars": release, "bytes": release, "head": "", "document_type": "EX-99.1"}]
        if release is not None else []
    )
    return rec


def _r(form, report_date, filing_date, mdna_chars=30_000):
    rec = {"symbol": "EOG", "form": form, "filingDate": filing_date, "reportDate": report_date,
           "items": "", "accessionNumber": f"r-{filing_date}"}
    rec["mdna"] = (None if mdna_chars is None
                   else {"chars": mdna_chars, "bytes": mdna_chars, "head": "", "tail": ""})
    return rec


def test_payload_limit_is_the_servers():
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    assert m.PAYLOAD_LIMIT_BYTES == PAYLOAD_LIMIT_BYTES == 204_800


def test_served_bytes_is_compact_utf8_json():
    # « é » pèse deux octets, les guillemets du JSON en ajoutent deux.
    assert m.served_bytes("é") == 4
    assert m.served_bytes('a"b') == 6  # le guillemet s'échappe


def test_documents_are_the_66_releases_and_56_reports_of_13_0():
    docs = m.documents(json.loads(m.INDEX.read_text(encoding="utf-8")))
    assert sum(d["form"] in m.PERIODIC for d in docs) == 56
    assert sum(d["form"] not in m.PERIODIC for d in docs) == 66
    assert {d["symbol"] for d in docs} == set(m.CIKS)


def test_pairing_skips_a_202_without_release_exhibit():
    # Le cas TMDX de 13-0 §5.2 : deux 2.02 dans la fenêtre, le plus tardif
    # sans pièce de communiqué. 13-0 prenait le 27, 13-1 prend le 24.
    recs = [_k("2026-02-24"), _k("2026-02-27", release=None), _r("10-K", "2025-12-31", "2026-02-27")]
    out = m.measure_symbol(recs)
    assert out["pairs"][0]["release_13_0"] == "2026-02-27"
    assert out["pairs"][0]["release_13_1"] == "2026-02-24"
    assert out["pairing_changed"] == 1
    assert out["exhibit_cross"]["9.01_without_release"] == 1
    assert out["without_release"][0]["item_202_chars"] == 900


def test_report_without_any_exhibit_release_is_unpaired():
    recs = [_k("2026-04-10", items="2.02", release=None), _r("10-Q", "2026-03-31", "2026-05-01")]
    out = m.measure_symbol(recs)
    assert out["paired_with_release"] == 0
    assert out["exhibit_cross"]["no_9.01_without_release"] == 1


def test_mdna_status_counts_each_cause():
    recs = [_r("10-Q", "2025-03-31", "2025-05-01"),
            _r("10-Q", "2025-06-30", "2025-08-01", mdna_chars=1_999),
            _r("10-Q", "2025-09-30", "2025-11-01", mdna_chars=None),
            {**_r("10-K", "2025-12-31", "2026-02-20"), "error": "HTTPError: 403"}]
    out = m.measure_symbol(recs)
    assert out["mdna_status"] == {"extracted": 1, "short": 1, "none": 1, "error": 1}
    assert out["mdna_bytes_values"] == [30_000]


def test_verdict_names_the_failing_title_and_the_heavy_documents():
    docs = [_k("2026-04-20", release=300_000), _r("10-Q", "2026-03-31", "2026-05-01")]
    frozen = {"edgartools": "5.49.0",
              "documents": docs + [{**_k("2026-04-20"), "symbol": s} for s in m.PANEL if s != "EOG"]}
    v = m.measure(frozen)["verdict"]
    # Les six autres titres n'ont aucun rapport : partage nul, nommés aussi.
    assert "EOG" not in v["K1_failing"] and "TMDX" in v["K1_failing"]
    assert v["K3_release_whole"] is False  # 300 000 octets > 204 800
    assert v["K3_mdna_whole"] is True


def test_fetch_without_agent_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    assert m.main(["--fetch", "--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "brut.json").exists()
    assert not (tmp_path / "out.json").exists()


def test_measure_without_frozen_file_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3

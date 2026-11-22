"""Sonde de la Phase 0 du lot 13-1 (`docs/phase0/resultats-texte.md`).

Le fichier figé est celui de la lecture du 2026-11-22 (23:26 heure de Paris,
`edgartools` 5.49.0). Ces tests épinglent la mesure sur des documents
synthétiques, le choix des documents sur l'index réel de 13-0, le verdict du
§5 sur le figé réel, et le refus franc (code 3) quand la SEC ne peut pas être
lue.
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


def test_the_frozen_reading_gives_the_verdict_of_section_5():
    r = m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))
    v = r["verdict"]
    assert v["K1_failing"] == []  # 56 rapports sur 56 ont un communiqué apparié
    assert v["K2_rule_with_exhibit"] is False  # aucun appariement ne change
    assert v["K3_release_whole"] is False and v["K3_mdna_whole"] is True
    assert v["K4_failing"] == ["EOG", "TTAN", "MPWR"]
    rel = r["panel"]["release_bytes"]
    assert (rel["n"], rel["under_limit"], rel["max"]) == (56, 48, 370_014)
    # Les 8 communiqués au-dessus du plafond sont les 8 d'EOG, et eux seuls.
    assert r["symbols"]["EOG"]["release_bytes"]["under_limit"] == 0
    assert r["panel"]["mdna_bytes"]["max"] == 76_056
    assert {s: r["symbols"][s]["mdna_status"]["none"] for s in ("TTAN", "MPWR")} == {"TTAN": 6, "MPWR": 4}
    # Le 2.02 de TMDX du 2026-02-27 suit le 10-K (déposé le 24) : hors fenêtre.
    assert [t["filingDate"] for t in r["tmdx_2026_02"]] == ["2026-02-27", "2026-02-24"]
    assert all(p["release_13_0"] == p["release_13_1"] for p in r["symbols"]["TMDX"]["pairs"])


def test_fetch_without_agent_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    assert m.main(["--fetch", "--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "brut.json").exists()
    assert not (tmp_path / "out.json").exists()


def _fake_edgar(monkeypatch):
    import edgar

    class _Filing:
        def __init__(self, **kw):
            self.attachments = []

    monkeypatch.setattr(edgar, "set_identity", lambda agent: None)
    monkeypatch.setattr(edgar, "Filing", _Filing)
    monkeypatch.setattr(m, "RETRY_PAUSE_S", 0)


_INDEX = {"symbols": {s: {"rows": []} for s in m.PANEL}}
_INDEX["symbols"]["EOG"]["rows"] = [
    {"form": "8-K", "filingDate": "2026-11-05", "reportDate": "2026-11-05",
     "items": "2.02,9.01", "accessionNumber": "a-1"},
    {"form": "10-Q", "filingDate": "2026-11-05", "reportDate": "2026-09-30",
     "items": "", "accessionNumber": "a-2"},
]


def test_network_error_that_persists_exits_3_and_freezes_nothing(monkeypatch):
    # Mesuré le 2026-11-22 vers 22:05 UTC : le contrôle est passé, puis le poste
    # a perdu le DNS — 119 `ConnectError` et un `ReadTimeout` figés comme des
    # documents illisibles. Une panne du poste n'est pas une mesure de la SEC.
    _fake_edgar(monkeypatch)
    calls = []

    def read_one(doc):
        calls.append(doc["accessionNumber"])
        raise OSError("[Errno 11001] getaddrinfo failed")

    monkeypatch.setattr(m, "read_one", read_one)
    code, frozen = m.fetch(_INDEX, "agent")
    assert (code, frozen) == (3, None)
    assert calls == ["a-1"] * m.NETWORK_ATTEMPTS  # on s'arrête au premier document perdu


def test_network_error_inside_a_record_counts_too(monkeypatch):
    # `read_one` nomme l'erreur d'un 10-Q dans le record au lieu de lever.
    _fake_edgar(monkeypatch)
    monkeypatch.setattr(m, "read_one", lambda doc: {**doc, "error": "ConnectError: [Errno 11001]"})
    assert m.fetch(_INDEX, "agent") == (3, None)


def test_network_error_recovered_on_retry_is_frozen(monkeypatch):
    _fake_edgar(monkeypatch)
    seen = {}

    def read_one(doc):
        seen[doc["accessionNumber"]] = seen.get(doc["accessionNumber"], 0) + 1
        if seen[doc["accessionNumber"]] == 1:
            return {**doc, "item_202": {"error": "ReadTimeout: The read operation timed out"}}
        return dict(doc)

    monkeypatch.setattr(m, "read_one", read_one)
    code, frozen = m.fetch(_INDEX, "agent")
    assert code == 0
    assert seen == {"a-1": 2, "a-2": 2}
    assert not any(m.network_errors(r) for r in frozen["documents"])


def test_document_error_is_frozen_with_its_index_fields(monkeypatch):
    # Une erreur qui n'est pas réseau (document illisible) se fige, et la
    # mesure la relit : le record garde `items` et `reportDate`.
    _fake_edgar(monkeypatch)

    def read_one(doc):
        raise ValueError("pas de rubrique")

    monkeypatch.setattr(m, "read_one", read_one)
    code, frozen = m.fetch(_INDEX, "agent")
    assert code == 0
    rec = frozen["documents"][0]
    assert rec["error"] == "ValueError: pas de rubrique"
    assert rec["items"] == "2.02,9.01" and rec["reportDate"] == "2026-11-05"
    frozen["documents"] += [{**rec, "symbol": s} for s in m.PANEL if s != "EOG"]
    m.measure(frozen)  # ne lève pas


def test_network_errors_reads_every_error_slot():
    assert m.network_errors({"error": "ConnectTimeout: x"}) == ["ConnectTimeout: x"]
    assert m.network_errors({"release_exhibits": [{"error": "RemoteProtocolError: y"}]})
    assert m.network_errors({"error": "HTTPError: 403"}) == []
    assert m.network_errors({"item_202": None}) == []


def test_measure_without_frozen_file_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3

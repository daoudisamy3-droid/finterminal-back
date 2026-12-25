"""Lot 24-1 : l'assembleur du dossier figé, sur une transcription `claude -p`.

La transcription est construite ligne à ligne dans la forme relevée sur le
poste (`type`, `timestamp`, `message.content` de `tool_use` / `tool_result`) ;
le texte de la réponse est celui que le connecteur a réellement rendu
(`docs/phase0/dossier-transport-temoin.json`).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from app.services.canonical_json import canonical_sha256
from scripts import report_dossier
from scripts.report_dossier import assemble, main

WITNESS = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "dossier-transport-temoin.json").read_text(
        encoding="utf-8"
    )
)
NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)
TOOL = "mcp__claude_ai_FinTerminal__"


def _use(tid: str, name: str, args: dict, ts: str) -> dict:
    return {"type": "assistant", "timestamp": ts, "message": {
        "model": "claude-opus-5-5",
        "content": [{"type": "tool_use", "id": tid, "name": TOOL + name, "input": args}],
    }}


def _result(tid: str, text: str, ts: str) -> dict:
    return {"type": "user", "timestamp": ts, "message": {
        "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}],
    }}


def _write(tmp_path: Path, events: list[dict]) -> Path:
    path = tmp_path / "session.jsonl"
    path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")
    return path


def _prompt(text: str) -> dict:
    return {"type": "user", "timestamp": "2026-12-01T05:59:00Z", "message": {"role": "user", "content": text}}


def test_un_appel_recu_garde_son_corps_et_son_empreinte_canonique(tmp_path):
    path = _write(tmp_path, [
        _prompt("note du matin"),
        _use("t1", "goal_simulator", WITNESS["arguments"], "2026-12-01T06:00:01Z"),
        _result("t1", WITNESS["text"], "2026-12-01T06:00:02Z"),
    ])
    dossier = assemble(path, "morning", None, NOW)
    (call,) = dossier["calls"]
    received = json.loads(WITNESS["text"])
    assert call["tool"] == "goal_simulator"
    assert call["arguments"] == WITNESS["arguments"]
    assert call["called_at"] == "2026-12-01T06:00:01Z"
    assert call["received_at"] == "2026-12-01T06:00:02Z"
    assert call["http_status"] == 200
    assert call["received"] == received
    # L'empreinte de 2200.0 servi : la même que celle de 2200 reçu.
    assert call["body_canonical_sha256"] == canonical_sha256(
        json.loads(json.dumps(received["body"]).replace(": 2200", ": 2200.0"))
    )
    assert call["unavailable_reason"] is None
    assert dossier["model"] == "claude-opus-5-5"
    assert dossier["report_type"] == "morning"
    assert dossier["template_version"] is None
    assert dossier["assembled_at"] == "2026-12-01T06:00:00+00:00"
    assert len(dossier["prompt_sha256"]) == 64


def test_le_prompt_n_est_pas_un_resultat_d_outil(tmp_path):
    a = assemble(_write(tmp_path, [_prompt("A"), _use("t", "health", {}, "x"), _result("t", "{}", "y")]),
                 "weekly", None, NOW)
    b = assemble(_write(tmp_path, [_prompt("B"), _use("t", "health", {}, "x"), _result("t", "{}", "y")]),
                 "weekly", None, NOW)
    assert a["prompt_sha256"] != b["prompt_sha256"]


def test_un_lot_de_symboles_a_une_empreinte_par_element(tmp_path):
    batch = {"tool": "ticker_quote", "count": 2, "max_symbols": 10, "http_statuses": {"200": 1, "404": 1},
             "results": [
                 {"symbol": "RIO", "response": {"http_status": 200, "body": {"data": [{"price": 77.29}]}}},
                 {"symbol": "XXX", "response": {"http_status": 404, "error": "not_found"}},
             ]}
    path = _write(tmp_path, [_use("b", "tickers_batch", {"tool": "ticker_quote", "symbols": "RIO,XXX"}, "t"),
                             _result("b", json.dumps(batch), "u")])
    (call,) = assemble(path, "morning", None, NOW)["calls"]
    assert call["items"] == [
        {"symbol": "RIO", "http_status": 200, "body_canonical_sha256": canonical_sha256({"data": [{"price": 77.29}]})},
        {"symbol": "XXX", "http_status": 404, "body_canonical_sha256": None},
    ]


def test_une_erreur_est_gardee_sans_empreinte(tmp_path):
    path = _write(tmp_path, [_use("e", "ticker_quote", {"symbol": "X"}, "t"),
                             _result("e", '{"http_status":503,"error":"upstream"}', "u")])
    (call,) = assemble(path, "morning", None, NOW)["calls"]
    assert call["http_status"] == 503
    assert call["body_canonical_sha256"] is None
    assert call["received"] == {"http_status": 503, "error": "upstream"}


def test_une_reponse_sur_disque_est_relue(tmp_path, monkeypatch):
    # D255 : `saved_path` n'accepte plus qu'un chemin sous la racine
    # temporaire de Claude. Ce test fabrique son faux `tool-results` dans
    # le `tmp_path` de pytest, donc il DOIT dire où est sa racine. Le
    # défaut de production, lui, ne change pas.
    monkeypatch.setattr(report_dossier, "RACINE_RESULTATS", tmp_path)
    saved = tmp_path / "tool-results" / "abc.txt"
    saved.parent.mkdir()
    saved.write_text(WITNESS["text"], encoding="utf-8")
    notice = f"Output too large. Full output saved to: {saved.as_posix()}"
    path = _write(tmp_path, [_use("f", "goal_simulator", {}, "t"), _result("f", notice, "u")])
    (call,) = assemble(path, "monthly", None, NOW)["calls"]
    assert call["received"] == json.loads(WITNESS["text"])
    assert call["result_file"] == saved.as_posix()


def test_les_absences_sont_nommees_jamais_devinees(tmp_path, monkeypatch):
    # D255 : cf. le test ci-dessus.
    monkeypatch.setattr(report_dossier, "RACINE_RESULTATS", tmp_path)
    gone = (tmp_path / "tool-results" / "parti.txt").as_posix()
    path = _write(tmp_path, [
        _use("a", "health", {}, "t"),
        _use("b", "health", {}, "t"), _result("b", f"Output saved to: {gone}", "u"),
        _use("c", "health", {}, "t"), _result("c", "Error: connector refused", "u"),
    ])
    calls = assemble(path, "morning", None, NOW)["calls"]
    assert [c["unavailable_reason"] for c in calls] == ["no_result", "result_file_missing", "not_json"]
    assert all(c["body_canonical_sha256"] is None and c["received"] is None for c in calls)
    assert calls[2]["text"] == "Error: connector refused"


def test_le_gabarit_est_cite_par_ses_octets_lf(tmp_path):
    lf, crlf = tmp_path / "lf.md", tmp_path / "crlf.md"
    lf.write_bytes(b"# Matin\nligne\n")
    crlf.write_bytes(b"# Matin\r\nligne\r\n")
    path = _write(tmp_path, [_use("g", "health", {}, "t"), _result("g", "{}", "u")])
    assert assemble(path, "morning", lf, NOW)["template_version"] == assemble(path, "morning", crlf, NOW)[
        "template_version"
    ]


def test_les_autres_outils_sont_ignores(tmp_path):
    other = {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "z", "name": "Bash", "input": {"command": "ls"}}]}}
    path = _write(tmp_path, [other, _result("z", "fichier", "u")])
    assert assemble(path, "morning", None, NOW)["calls"] == []


def test_codes_de_sortie(tmp_path):
    assert main([str(tmp_path / "absente.jsonl"), "--type", "morning"]) == 2
    vide = _write(tmp_path, [_prompt("rien")])
    out = tmp_path / "out"
    assert main([str(vide), "--type", "morning", "--out", str(out)]) == 3
    assert not out.exists()
    plein = _write(tmp_path, [_use("t1", "goal_simulator", {}, "t"), _result("t1", WITNESS["text"], "u")])
    assert main([str(plein), "--type", "morning", "--out", str(out)]) == 0
    (written,) = out.glob("*.json")
    assert json.loads(written.read_text(encoding="utf-8"))["calls"][0]["http_status"] == 200

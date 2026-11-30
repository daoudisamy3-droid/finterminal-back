"""Lot 23-0 : la sonde du journal MCP, hors réseau, sur des transcriptions fabriquées."""

from __future__ import annotations

import json

from scripts import measure_journal_mcp as probe


def _use(call_id: str, name: str, ts: str, **inp) -> dict:
    return {
        "timestamp": ts,
        "message": {"content": [{
            "type": "tool_use", "id": call_id,
            "name": f"mcp__claude_ai_FinTerminal__{name}", "input": inp,
        }]},
    }


def _result(call_id: str, text: str) -> dict:
    return {"message": {"content": [{
        "type": "tool_result", "tool_use_id": call_id,
        "content": [{"type": "text", "text": text}],
    }]}}


def _setup(tmp_path, monkeypatch, events):
    base = tmp_path / "projects"
    (base / "p").mkdir(parents=True)
    lines = "\n".join(json.dumps(e) for e in events)
    (base / "p" / "a.jsonl").write_text(lines, encoding="utf-8")
    # Une sous-session recopie les appels de sa parente : dédoublonnés par id.
    (base / "p" / "b.jsonl").write_text(lines, encoding="utf-8")
    monkeypatch.setattr(probe, "FROZEN", tmp_path / "gel.json")
    monkeypatch.setattr(probe, "OUT", tmp_path / "out.json")
    return base


def test_freeze_measures_served_bytes_and_counts_batch_symbols(tmp_path, monkeypatch):
    body = {"symbol": "EOG", "price": 1.5}
    saved = tmp_path / "tool-results" / "r.txt"
    saved.parent.mkdir()
    saved.write_text(json.dumps({"http_status": 200, "body": {"rows": list(range(50))}}), encoding="utf-8")
    events = [
        _use("a", "ticker_quote", "2026-11-27T01:00:00Z", symbol="EOG"),
        _result("a", json.dumps({"http_status": 200, "body": body}, indent=2)),
        _use("b", "tickers_batch", "2026-11-27T02:00:00Z", tool="ticker_quote", symbols="EOG, rio,EOG"),
        _result("b", json.dumps({"results": []})),
        _use("c", "ticker_ohlcv", "2026-11-28T02:00:00Z", symbol="RIO"),
        _result("c", f"Output too large, saved to {saved.as_posix()}"),
        _use("d", "health", "2026-11-28T03:00:00Z"),
        _result("d", "Error: timed out"),
    ]
    base = _setup(tmp_path, monkeypatch, events)

    assert probe.main(["--freeze", "--base", str(base)]) == 0

    rows = {r["tool"]: r for r in json.loads((tmp_path / "gel.json").read_text("utf-8"))["rows"]}
    assert len(rows) == 4
    # Octets SERVIS : le corps compact, pas le résultat indenté reçu par le client.
    compact = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    assert rows["ticker_quote"]["served_bytes"] == len(compact)
    assert rows["ticker_quote"]["bytes"] > len(compact)
    assert rows["tickers_batch"]["batch_symbols"] == 2
    assert rows["ticker_quote"]["batch_symbols"] is None
    assert rows["ticker_ohlcv"]["result"] == "file"
    assert rows["health"]["json"] is False and "served_bytes" not in rows["health"]

    out = json.loads((tmp_path / "out.json").read_text("utf-8"))
    assert out["calls"] == 4
    assert out["relay_calls_per_active_day"]["max"] == 3  # 1 quote + 2 symboles
    assert out["bytes"]["n"] == 3
    assert out["non_json"] == 1


def test_missing_frozen_file_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "FROZEN", tmp_path / "gel.json")
    monkeypatch.setattr(probe, "OUT", tmp_path / "out.json")
    assert probe.main([]) == 3
    assert probe.main(["--freeze", "--base", str(tmp_path / "vide")]) == 3
    assert not (tmp_path / "out.json").exists()

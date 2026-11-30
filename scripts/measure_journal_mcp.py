"""Lot 23-0 : ce que coûterait de garder chaque réponse du MCP, mesuré sur les appels réels.

Usage :
    python -m scripts.measure_journal_mcp            # relit le gel, écrit la mesure
    python -m scripts.measure_journal_mcp --freeze   # refait le gel depuis les sessions du poste

Le gel (`docs/phase0/journal-mcp-gel.json`) ne recopie AUCUN corps : une ligne
par appel d'outil FinTerminal relevé dans les transcriptions Claude Code du
poste (`~/.claude/projects/*/*.jsonl`) — jour, outil, nombre de symboles d'un
`tickers_batch`, octets de la réponse telle que le client l'a reçue, octets
après zlib, présence d'un `\\u0000`, statut HTTP, refus `payload_too_large`.
Une réponse trop grosse pour le client est sur disque (`tool-results/…`) : on
lit le fichier ; un fichier disparu est compté à part, jamais deviné.

Borne BASSE du volume : les appels faits depuis claude.ai (navigateur,
téléphone) ne laissent rien sur ce poste.

Sortie : 0 mesure écrite, 3 gel absent (rien d'écrit).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs/phase0/journal-mcp-gel.json"
OUT = ROOT / "docs/phase0/journal-mcp.json"
TOOL_PREFIX = "FinTerminal__"
# Plafond du transport (`app/mcp_server.py`, PAYLOAD_LIMIT_BYTES).
PAYLOAD_LIMIT_BYTES = 200 * 1024


def _result_text(content) -> str | None:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
        return "".join(parts)
    return None


def _saved_path(text: str) -> str | None:
    """Le client remplace une réponse trop grosse par le chemin du fichier."""
    if "tool-results" not in text or len(text) > 4000:
        return None
    for tok in text.replace("\\", "/").replace('"', " ").replace("'", " ").split():
        if "tool-results" in tok and tok.rstrip(".,)").endswith((".txt", ".json")):
            return tok.rstrip(".,)")
    return None


def _describe(text: str) -> dict:
    raw = text.encode("utf-8")
    row = {
        "bytes": len(raw),
        "zlib_bytes": len(zlib.compress(raw, 6)),
        "has_nul": ("\\u0000" in text) or ("\x00" in text),
        "http_status": None,
        "too_large": False,
        "json": True,
    }
    try:
        parsed = json.loads(text)
    except ValueError:
        row["json"] = False
        return row
    if isinstance(parsed, dict):
        row["http_status"] = parsed.get("http_status")
        row["too_large"] = parsed.get("error") == "payload_too_large"
    # Le client reçoit le résultat INDENTÉ par le SDK MCP ; le journal garderait
    # les octets SERVIS par l'API, compacts (Starlette : `separators=(",", ":")`,
    # `ensure_ascii=False`). Seul ce second chiffre dit le prix du stockage.
    served = parsed.get("body", parsed) if isinstance(parsed, dict) else parsed
    compact = json.dumps(served, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    row["served_bytes"] = len(compact)
    row["served_zlib_bytes"] = len(zlib.compress(compact, 6))
    return row


def freeze(base: Path) -> int:
    files = sorted(glob.glob(str(base / "*" / "*.jsonl")))
    if not files:
        sys.stdout.write("aucune transcription : gel non refait\n")
        return 3
    calls: dict[str, dict] = {}
    results: dict[str, str] = {}
    for path in files:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if TOOL_PREFIX not in line and "tool_result" not in line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                content = (ev.get("message") or {}).get("content")
                if not isinstance(content, list):
                    continue
                for c in content:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "tool_use" and TOOL_PREFIX in c.get("name", ""):
                        inp = c.get("input") or {}
                        # `tickers_batch(tool, symbols)` : une chaîne « A,B,C »,
                        # doublons retirés par l'outil — un `relay_get` par symbole.
                        tool = c["name"].split("__")[-1]
                        symbols = inp.get("symbols")
                        batch = None
                        if tool == "tickers_batch" and isinstance(symbols, str):
                            batch = len({s.strip().upper() for s in symbols.split(",") if s.strip()})
                        calls.setdefault(c["id"], {
                            "day": (ev.get("timestamp") or "")[:10] or None,
                            "tool": tool,
                            "batch_symbols": batch,
                        })
                    elif c.get("type") == "tool_result":
                        text = _result_text(c.get("content"))
                        if text is not None:
                            results.setdefault(c.get("tool_use_id"), text)
    rows = []
    for call_id, call in calls.items():
        row = dict(call)
        text = results.get(call_id)
        if text is None:
            row["result"] = "absent"
        else:
            saved = _saved_path(text)
            if saved is not None:
                if os.path.exists(saved):
                    text = Path(saved).read_text(encoding="utf-8", errors="replace")
                    row["result"] = "file"
                else:
                    row["result"] = "file_missing"
                    text = None
            else:
                row["result"] = "inline"
            if text is not None:
                row.update(_describe(text))
        rows.append(row)
    rows.sort(key=lambda r: (r["day"] or "", r["tool"]))
    # Une ligne par appel : le gel reste lisible dans un diff sans peser 500 Ko.
    lines = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows)
    FROZEN.write_text(
        f'{{"transcripts":{len(files)},"rows":[\n{lines}\n]}}\n', encoding="utf-8"
    )
    sys.stdout.write(f"gel : {len(rows)} appels, {len(files)} transcriptions\n")
    return 0


def _pct(sorted_values: list[int], q: float) -> int:
    return sorted_values[min(len(sorted_values) - 1, int(len(sorted_values) * q))]


def summarize() -> int:
    if not FROZEN.exists():
        sys.stdout.write("gel absent : lancer --freeze sur le poste\n")
        return 3
    data = json.loads(FROZEN.read_text(encoding="utf-8"))
    rows = data["rows"]
    measured = [r for r in rows if "bytes" in r]
    served = [r for r in measured if "served_bytes" in r]
    sizes = sorted(r["served_bytes"] for r in served)
    zsizes = [r["served_zlib_bytes"] for r in served]
    client_total = sum(r["bytes"] for r in served)
    dated = [r for r in rows if r["day"]]
    per_day: dict[str, int] = {}
    relay_per_day: dict[str, int] = {}
    for r in dated:
        per_day[r["day"]] = per_day.get(r["day"], 0) + 1
        relay_per_day[r["day"]] = relay_per_day.get(r["day"], 0) + (r["batch_symbols"] or 1)
    days = sorted(per_day)
    per_tool: dict[str, int] = {}
    for r in rows:
        per_tool[r["tool"]] = per_tool.get(r["tool"], 0) + 1
    mean_bytes = statistics.fmean(sizes)
    ratio = sum(sizes) / sum(zsizes)
    daily = sorted(relay_per_day.values())
    out = {
        "transcripts": data["transcripts"],
        "calls": len(rows),
        "calls_undated": len(rows) - len(dated),
        "results": {k: sum(1 for r in rows if r["result"] == k) for k in ("inline", "file", "file_missing", "absent")},
        "first_day": days[0],
        "last_day": days[-1],
        "active_days": len(days),
        "relay_calls_per_active_day": {
            "median": statistics.median(daily),
            "max": daily[-1],
            "max_day": max(relay_per_day, key=relay_per_day.get),
        },
        "batch_calls": sum(1 for r in rows if r["batch_symbols"]),
        "bytes": {
            "n": len(sizes),
            "median": statistics.median(sizes),
            "p90": _pct(sizes, 0.90),
            "p99": _pct(sizes, 0.99),
            "max": sizes[-1],
            "mean": round(mean_bytes),
            "total": sum(sizes),
        },
        "client_over_served": round(client_total / sum(sizes), 2),
        "zlib6_ratio": round(ratio, 2),
        "over_limit_served": sum(1 for s in sizes if s > PAYLOAD_LIMIT_BYTES),
        "too_large_refusals": sum(1 for r in measured if r["too_large"]),
        "non_json": sum(1 for r in measured if not r["json"]),
        "with_nul": sum(1 for r in measured if r["has_nul"]),
        "http_status": {
            str(k): sum(1 for r in measured if r["http_status"] == k)
            for k in sorted({r["http_status"] for r in measured}, key=lambda v: (v is None, v or 0))
        },
        "top_tools": sorted(per_tool.items(), key=lambda kv: -kv[1])[:10],
    }
    # Le prix d'un an, au rythme médian et au jour le plus chargé du relevé.
    out["year_raw_mb"] = {
        "median_day": round(out["relay_calls_per_active_day"]["median"] * 365 * mean_bytes / 1e6),
        "max_day": round(daily[-1] * 365 * mean_bytes / 1e6),
    }
    out["year_zlib_mb"] = {k: round(v / ratio) for k, v in out["year_raw_mb"].items()}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(out, ensure_ascii=True, indent=1) + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--base", default=str(Path.home() / ".claude" / "projects"))
    args = parser.parse_args(argv)
    if args.freeze:
        code = freeze(Path(args.base))
        if code:
            return code
    return summarize()


if __name__ == "__main__":
    raise SystemExit(main())

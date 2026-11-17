"""Phase 0 de R39 — les lettres de commentaires de la SEC, lues dans l'index.

Protocole : `docs/phase0/lettres-commentaires.md` (poussé avant la lecture du
panel, `be2efee`). Relit l'index figé `docs/phase0/lettres-commentaires-brut.json` :
aucun réseau, aucune base, aucun aléa, rejouable au bit près. Aucune lettre
n'est lue : la sonde compte des lignes d'index.

    python -m scripts.measure_lettres_commentaires [--json <f>]
    python -m scripts.measure_lettres_commentaires --freeze <réponse MCP>...

`--freeze` réécrit l'index figé à partir des réponses brutes de
`ticker_filings` enregistrées par le client MCP, en ne gardant que les champs
et les formes du protocole §2.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "lettres-commentaires-brut.json"
OUT = DOCS / "lettres-commentaires.json"

#: Protocole §1.
PANEL = ("RIO", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX")
#: Protocole §2.
READ_AT = "2026-11-17"
FORMS = frozenset({"UPLOAD", "CORRESP"})
FIELDS = ("form", "filingDate", "acceptanceDateTime", "accessionNumber", "size",
          "primaryDocument", "core_type")
#: Protocole §3.
THREAD_GAP_DAYS = 180
SENSITIVITY_GAPS = (90, 180, 365)
SERVED_FIELDS = ("form", "filingDate", "accessionNumber", "size")
#: Protocole §4.
C1_MIN_YEARS = 3.0
C2_MIN_SHARE = 0.80
C3_MIN_SHARE = 0.80
C4_MAX_BYTES = 20 * 1024


# --------------------------------------------------------------------- gel


def freeze_one(raw: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    body = raw.get("body") or {}
    symbol = body.get("symbol") or raw.get("symbol")
    if raw.get("http_status") != 200:
        return symbol, {"http_status": raw.get("http_status"), "error": raw.get("error")}
    filings = body["data"]["filings"]
    recent = filings["recent"]
    n = len(recent["form"])
    rows = [
        {f: recent[f][i] for f in FIELDS}
        for i in range(n)
        if recent["form"][i] in FORMS
    ]
    return symbol, {
        "http_status": 200,
        "source": body.get("source"),
        "recent_rows": n,
        "oldest_filing_date": min(recent["filingDate"]),
        "newest_filing_date": max(recent["filingDate"]),
        "files_pages": len(filings.get("files") or []),
        "rows": rows,
    }


# ------------------------------------------------------------------ mesure


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _ts(row: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(row["acceptanceDateTime"].replace("Z", "+00:00"))


def threads(rows: list[dict[str, Any]], gap_days: int) -> list[list[dict[str, Any]]]:
    """Fils : un écart de plus de `gap_days` entre deux lignes consécutives en ouvre un."""
    out: list[list[dict[str, Any]]] = []
    for row in sorted(rows, key=_ts):
        if out and (_ts(row) - _ts(out[-1][-1])).days <= gap_days:
            out[-1].append(row)
        else:
            out.append([row])
    return out


def _thread_view(t: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "start": t[0]["filingDate"],
        "end": t[-1]["filingDate"],
        "first_form": t[0]["form"],
        "last_form": t[-1]["form"],
        "uploads": sum(r["form"] == "UPLOAD" for r in t),
        "corresps": sum(r["form"] == "CORRESP" for r in t),
        "duration_days": _days(t[0]["filingDate"], t[-1]["filingDate"]),
        "opens_and_closes_with_upload": t[0]["form"] == "UPLOAD" and t[-1]["form"] == "UPLOAD",
    }


def served_bytes(rows: list[dict[str, Any]]) -> int:
    served = [{f: r[f] for f in SERVED_FIELDS} for r in rows]
    return len(json.dumps(served, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def measure_symbol(entry: dict[str, Any]) -> dict[str, Any]:
    if entry["http_status"] != 200:
        return {"http_status": entry["http_status"], "error": entry.get("error")}
    rows = entry["rows"]
    years = round(_days(entry["oldest_filing_date"], READ_AT) / 365.25, 2)
    out: dict[str, Any] = {
        "recent_rows": entry["recent_rows"],
        "window": [entry["oldest_filing_date"], entry["newest_filing_date"]],
        "years_covered": years,
        "complete": entry["files_pages"] == 0,
        "files_pages": entry["files_pages"],
        "uploads": sum(r["form"] == "UPLOAD" for r in rows),
        "corresps": sum(r["form"] == "CORRESP" for r in rows),
        "core_types": sorted({f"{r['form']}:{r['core_type']}" for r in rows}),
        "served_bytes": served_bytes(rows),
    }
    if rows:
        last = max(r["filingDate"] for r in rows)
        out["last_letter"] = last
        out["last_letter_age_days"] = _days(last, READ_AT)
        out["threads"] = [_thread_view(t) for t in threads(rows, THREAD_GAP_DAYS)]
        out["thread_counts"] = {str(g): len(threads(rows, g)) for g in SENSITIVITY_GAPS}
    else:
        out["last_letter"] = None
        out["threads"] = []
        out["thread_counts"] = {str(g): 0 for g in SENSITIVITY_GAPS}
    return out


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    per = {s: measure_symbol(frozen["symbols"][s]) for s in PANEL}
    ok = [s for s in PANEL if "recent_rows" in per[s]]
    c1_failing = [s for s in ok
                  if per[s]["years_covered"] < C1_MIN_YEARS and not per[s]["complete"]]
    all_threads = [t for s in ok for t in per[s]["threads"]]
    readable = sum(t["opens_and_closes_with_upload"] for t in all_threads)
    c2_share = round(readable / len(all_threads), 4) if all_threads else None
    with_letters = [s for s in ok if per[s]["threads"]]
    stable = [s for s in with_letters if len(set(per[s]["thread_counts"].values())) == 1]
    c3_share = round(len(stable) / len(with_letters), 4) if with_letters else None
    heaviest = max(ok, key=lambda s: per[s]["served_bytes"]) if ok else None
    durations = [t["duration_days"] for t in all_threads]
    return {
        "read_at": READ_AT,
        "symbols": per,
        "panel": {
            "read": ok,
            "with_letters": with_letters,
            "without_letters_in_window": [s for s in ok if not per[s]["threads"]],
            "threads": len(all_threads),
            "threads_opening_and_closing_with_upload": readable,
            "thread_duration_days": (
                {"median": statistics.median(durations), "min": min(durations), "max": max(durations)}
                if durations else None
            ),
            "heaviest": heaviest,
            "heaviest_bytes": per[heaviest]["served_bytes"] if heaviest else None,
        },
        "verdict": {
            "C1_index_dates_enough": not c1_failing,
            "C1_failing": c1_failing,
            "C2_threads_readable": c2_share is not None and c2_share >= C2_MIN_SHARE,
            "C2_share": c2_share,
            "C3_rule_stable": c3_share is not None and c3_share >= C3_MIN_SHARE,
            "C3_share": c3_share,
            "C3_unstable": [s for s in with_letters if s not in stable],
            "C4_block_fits": heaviest is None or per[heaviest]["served_bytes"] < C4_MAX_BYTES,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, default=OUT)
    ap.add_argument("--freeze", nargs="+", type=Path)
    args = ap.parse_args(argv)
    if args.freeze:
        symbols: dict[str, Any] = {}
        for p in args.freeze:
            s, e = freeze_one(json.loads(p.read_text(encoding="utf-8")))
            symbols[s] = e
        missing = [s for s in PANEL if s not in symbols]
        if missing:
            sys.stdout.write(f"symboles manquants : {missing}\n")
            return 2
        frozen = {"read_at": READ_AT, "tool": "ticker_filings",
                  "symbols": {s: symbols[s] for s in PANEL}}
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {sum(len(e.get('rows', [])) for e in symbols.values())} lignes\n")
        return 0
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(
        f"C1 {v['C1_index_dates_enough']} {v['C1_failing']} | C2 {v['C2_threads_readable']} "
        f"{v['C2_share']} | C3 {v['C3_rule_stable']} {v['C3_share']} {v['C3_unstable']} "
        f"| C4 {v['C4_block_fits']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

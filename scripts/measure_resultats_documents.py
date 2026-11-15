"""Phase 0 du lot 13 — quel dépôt porte les résultats, et quand.

Protocole : `docs/phase0/resultats-documents.md` (commité avant la lecture de
l'index). Relit l'index figé `docs/phase0/resultats-index.json` : aucun
réseau, aucune base, aucun aléa, rejouable au bit près. Aucun document n'est
lu : la sonde compte des lignes d'index.

    python -m scripts.measure_resultats_documents [--json <f>]
    python -m scripts.measure_resultats_documents --freeze <réponse MCP>... --extra <f>

`--freeze` réécrit l'index figé à partir des réponses brutes de
`ticker_filings` enregistrées par le client MCP, en ne gardant que les champs
et les formes du protocole §2.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import date
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "resultats-index.json"
OUT = DOCS / "resultats-documents.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA", "AIXA.DE", "EOG", "TMDX", "TTAN", "6525.T", "RS", "MPWR", "KEX", "ARDX")
#: Protocole §2.
WINDOW_START = "2024-11-15"
WINDOW_END = "2026-11-15"
FORMS = frozenset(
    "8-K 8-K/A 6-K 6-K/A 10-Q 10-Q/A 10-K 10-K/A 20-F 20-F/A 40-F 40-F/A".split()
)
FIELDS = ("form", "filingDate", "reportDate", "items", "accessionNumber", "size")
PERIODIC = ("10-Q", "10-K")
#: Protocole §4.
C1_MIN_MATCHED = 0.90
C2_MIN_MEDIAN_DAYS = 1


# --------------------------------------------------------------------- gel


def freeze_one(raw: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    body = raw.get("body") or {}
    symbol = body.get("symbol") or raw.get("symbol")
    if raw.get("http_status") != 200:
        return symbol, {
            "http_status": raw.get("http_status"),
            "error": raw.get("error"),
            "detail": raw.get("detail"),
        }
    recent = body["data"]["filings"]["recent"]
    n = len(recent["form"])
    rows = []
    for i in range(n):
        if recent["form"][i] not in FORMS:
            continue
        if not WINDOW_START <= recent["filingDate"][i] <= WINDOW_END:
            continue
        rows.append({f: recent[f][i] for f in FIELDS})
    return symbol, {
        "http_status": 200,
        "source": body.get("source"),
        "recent_rows": n,
        "oldest_filing_date": min(recent["filingDate"]),
        "rows": rows,
    }


# ------------------------------------------------------------------ mesure


def _items(row: dict[str, Any]) -> list[str]:
    return [s.strip() for s in (row.get("items") or "").split(",") if s.strip()]


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _stats(values: list[int]) -> dict[str, Any] | None:
    if not values:
        return None
    return {"n": len(values), "median": statistics.median(values), "min": min(values), "max": max(values)}


def measure_symbol(entry: dict[str, Any]) -> dict[str, Any]:
    if entry["http_status"] != 200:
        return {"profile": "hors_couverture", "http_status": entry["http_status"],
                "error": entry.get("error"), "detail": entry.get("detail")}
    rows = entry["rows"]
    base = lambda r: r["form"].split("/")[0]  # noqa: E731
    eight_k = [r for r in rows if base(r) == "8-K"]
    r202 = [r for r in eight_k if "2.02" in _items(r)]
    six_k = [r for r in rows if base(r) == "6-K"]
    forms = {
        "8-K": len(eight_k),
        "8-K_2.02": len(r202),
        "6-K": len(six_k),
        "10-Q": sum(base(r) == "10-Q" for r in rows),
        "10-K": sum(base(r) == "10-K" for r in rows),
        "20-F/40-F": sum(base(r) in ("20-F", "40-F") for r in rows),
    }
    if forms["10-Q"] or forms["10-K"]:
        profile = "domestique"
    elif forms["20-F/40-F"] or forms["6-K"]:
        profile = "étranger"
    else:
        profile = "aucun_rapport"
    out: dict[str, Any] = {
        "profile": profile,
        "truncated": entry["oldest_filing_date"] > WINDOW_START,
        "forms": forms,
    }
    if profile == "étranger":
        out["six_k_with_items"] = sum(bool(_items(r)) for r in six_k)
        out["six_k_with_items_share"] = (
            round(out["six_k_with_items"] / len(six_k), 4) if six_k else None
        )
    if profile != "domestique":
        return out

    # M2 / M3 : rapports périodiques d'origine, appariés au 8-K 2.02 le plus tardif
    reports = sorted((r for r in rows if r["form"] in PERIODIC), key=lambda r: r["filingDate"])
    used: set[str] = set()
    pairs = []
    for rep in reports:
        lo, hi = rep["reportDate"], rep["filingDate"]
        cands = [k for k in r202 if lo and lo <= k["filingDate"] <= hi]
        match = max(cands, key=lambda k: k["filingDate"]) if cands else None
        if match:
            used.add(match["accessionNumber"])
        pairs.append({
            "form": rep["form"], "reportDate": lo, "filingDate": hi,
            "release_filing_date": match["filingDate"] if match else None,
            "gap_days": _days(match["filingDate"], hi) if match else None,
        })
    matched = [p for p in pairs if p["gap_days"] is not None]
    out["reports"] = len(pairs)
    out["matched"] = len(matched)
    out["matched_share"] = round(len(matched) / len(pairs), 4) if pairs else None
    out["orphans"] = [p for p in pairs if p["gap_days"] is None]
    out["unmatched_releases"] = sorted(
        k["filingDate"] for k in r202 if k["accessionNumber"] not in used
    )
    out["gap_days"] = {
        f: _stats([p["gap_days"] for p in matched if p["form"] == f]) for f in PERIODIC
    }
    out["pairs"] = pairs
    out["size_bytes"] = {
        "8-K_2.02": _stats([r["size"] for r in r202]),
        "10-Q/10-K": _stats([r["size"] for r in rows if r["form"] in PERIODIC]),
    }
    return out


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    per = {s: measure_symbol(frozen["symbols"][s]) for s in PANEL}
    dom = [s for s in PANEL if per[s]["profile"] == "domestique"]
    failing = [s for s in dom if (per[s]["matched_share"] or 0) < C1_MIN_MATCHED]
    gaps = {
        f: [p["gap_days"] for s in dom for p in per[s]["pairs"]
            if p["form"] == f and p["gap_days"] is not None]
        for f in PERIODIC
    }
    all_gaps = gaps["10-Q"] + gaps["10-K"]
    median_all = statistics.median(all_gaps) if all_gaps else None
    foreign = {s: per[s]["six_k_with_items_share"] for s in PANEL if per[s]["profile"] == "étranger"}
    return {
        "window": [WINDOW_START, WINDOW_END],
        "symbols": per,
        "panel": {
            "domestic": dom,
            "foreign": sorted(foreign),
            "out_of_coverage": [s for s in PANEL if per[s]["profile"] == "hors_couverture"],
            "reports": sum(per[s]["reports"] for s in dom),
            "matched": sum(per[s]["matched"] for s in dom),
            "gap_days": {f: _stats(v) for f, v in gaps.items()},
            "gap_days_all_median": median_all,
        },
        "verdict": {
            "C1_release_key_is_8k_202": not failing,
            "C1_failing": failing,
            "C2_two_documents": median_all is not None and median_all >= C2_MIN_MEDIAN_DAYS,
            "C3_not_identifiable": sorted(s for s, v in foreign.items() if not v),
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, default=OUT)
    ap.add_argument("--freeze", nargs="+", type=Path)
    ap.add_argument("--extra", type=Path, help="réponses non 200, JSON {symbole: réponse}")
    args = ap.parse_args(argv)
    if args.freeze:
        symbols: dict[str, Any] = {}
        for p in args.freeze:
            s, e = freeze_one(json.loads(p.read_text(encoding="utf-8")))
            symbols[s] = e
        if args.extra:
            for s, raw in json.loads(args.extra.read_text(encoding="utf-8")).items():
                symbols[s] = freeze_one(raw)[1]
        missing = [s for s in PANEL if s not in symbols]
        if missing:
            sys.stdout.write(f"symboles manquants : {missing}\n")
            return 2
        frozen = {"read_at": "2026-11-15", "tool": "ticker_filings", "window": [WINDOW_START, WINDOW_END],
                  "symbols": {s: symbols[s] for s in PANEL}}
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {sum(len(e.get('rows', [])) for e in symbols.values())} lignes\n")
        return 0
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(
        f"C1 {v['C1_release_key_is_8k_202']} {v['C1_failing']} | C2 {v['C2_two_documents']} "
        f"| C3 {v['C3_not_identifiable']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

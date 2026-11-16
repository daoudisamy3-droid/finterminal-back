"""Phase 0 de R22 : nouveaux depots SEC sur les titres suivis.

Protocole : `docs/phase0/depots-watchlist.md` (pousse avant l'analyse, `d4d6527`).

    python -m scripts.measure_depots_watchlist --freeze <reponses MCP ticker_filings...>
    python -m scripts.measure_depots_watchlist            # relit le gel, rend D1-D5

Le reseau du poste refuse `data.sec.gov` sans contact declare : l'index se lit
par l'outil MCP `ticker_filings`, dont les reponses sont enregistrees sur disque
par le client (au-dela de son plafond). `--freeze` n'en garde que les lignes a
90 jours et la taille de chaque reponse. Sortie 3 sans rien ecrire si aucun
fichier ne se lit.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "depots-watchlist-brut.json"
OUT = ROOT / "depots-watchlist.json"

PANEL = ["RS", "MPWR", "KEX", "ARDX", "TTAN"]
OUT_OF_COVERAGE = ["6525.T"]
REF_DAY = date(2026, 11, 16)
WINDOWS = (1, 7, 30, 90)
COLS = ["accessionNumber", "filingDate", "acceptanceDateTime", "form", "items", "core_type", "primaryDocument"]
INSIDER_FORMS = {"3", "4", "5", "144", "3/A", "4/A", "5/A", "144/A"}
MCP_CAP = 200 * 1024
SCALE_TO = 25


def freeze(paths: list[str]) -> int:
    since = (REF_DAY - timedelta(days=max(WINDOWS))).isoformat()
    tickers = {}
    for p in paths:
        try:
            body = json.loads(Path(p).read_text(encoding="utf-8"))["body"]
        except (OSError, ValueError, KeyError) as exc:
            sys.stderr.write(f"illisible {p}: {type(exc).__name__}\n")
            continue
        recent = body["data"]["filings"]["recent"]
        n = len(recent["form"])
        rows = [
            {c: recent[c][i] for c in COLS}
            for i in range(n)
            if recent["filingDate"][i] >= since
        ]
        tickers[body["symbol"]] = {
            "mcp_response_bytes": Path(p).stat().st_size,
            "cik": body["data"]["cik"],
            "cik_source": body["data"].get("cik_source"),
            "recent_rows": n,
            "rows_90d": rows,
        }
    if not tickers:
        return 3
    raw = {
        "read_at": "2026-11-16T21:55Z/22:00Z",
        "read_by": "MCP ticker_filings",
        "ref_day": REF_DAY.isoformat(),
        "tickers": tickers,
    }
    RAW.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def _instant(s) -> datetime | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _served_row(sym: str, cik: str, r: dict) -> dict:
    acc = r["accessionNumber"]
    return {
        "symbol": sym,
        "form": r["form"],
        "items": r["items"] or None,
        "filing_date": r["filingDate"],
        "accepted_at": r["acceptanceDateTime"],
        "accession": acc,
        "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm",
    }


def _size(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def analyse(raw: dict) -> dict:
    per, all_rows, feed30 = {}, [], []
    for sym in PANEL:
        t = raw["tickers"].get(sym)
        if t is None:
            per[sym] = {"missing": True}
            continue
        rows = t["rows_90d"]
        all_rows += rows
        counts = {}
        for w in WINDOWS:
            since = (REF_DAY - timedelta(days=w)).isoformat()
            counts[f"{w}d"] = sum(r["filingDate"] >= since for r in rows)
        since30 = (REF_DAY - timedelta(days=30)).isoformat()
        served = [_served_row(sym, t["cik"], r) for r in rows if r["filingDate"] >= since30]
        feed30 += served
        per[sym] = {
            "counts": counts,
            "forms_90d": dict(Counter(r["form"] for r in rows).most_common()),
            "latest_accepted_at": rows[0]["acceptanceDateTime"] if rows else None,
            "index_bytes_upper_bound": t["mcp_response_bytes"],
            "recent_rows": t["recent_rows"],
        }
    parsed = sum(_instant(r["acceptanceDateTime"]) is not None for r in all_rows)
    d1 = round(parsed / len(all_rows), 4) if all_rows else None
    # Le jour UTC de l'acceptation n'est pas toujours `filingDate` (depot
    # accepte apres la cloture d'EDGAR) : « nouveau depuis » se lit sur l'heure.
    day_shift = sum(
        (i := _instant(r["acceptanceDateTime"])) is not None and i.date().isoformat() != r["filingDate"]
        for r in all_rows
    )
    insiders = sum(r["form"] in INSIDER_FORMS for r in all_rows)
    d3 = round(insiders / len(all_rows), 4) if all_rows else None
    sum30 = sum(p["counts"]["30d"] for p in per.values() if "counts" in p)
    row_sizes = [_size(r) for r in feed30]
    feed_bytes = _size(feed30)
    busiest = max((p["counts"]["30d"] for p in per.values() if "counts" in p), default=0)
    mean_row = round(sum(row_sizes) / len(row_sizes), 1) if row_sizes else None
    scaled = round(busiest * SCALE_TO * mean_row) if mean_row else None
    return {
        "protocol": "docs/phase0/depots-watchlist.md",
        "ref_day": REF_DAY.isoformat(),
        "out_of_coverage": OUT_OF_COVERAGE,
        "per_ticker": per,
        "D1_accepted_at_parsed": {
            "parsed": parsed,
            "rows": len(all_rows),
            "share": d1,
            "utc_day_differs_from_filing_date": day_shift,
        },
        "D2_sum": {f"{w}d": sum(p["counts"][f"{w}d"] for p in per.values() if "counts" in p) for w in WINDOWS},
        "D3_insider_forms": {"insider": insiders, "rows": len(all_rows), "share": d3},
        "D4_size": {
            "row_bytes_min": min(row_sizes, default=None),
            "row_bytes_max": max(row_sizes, default=None),
            "row_bytes_mean": mean_row,
            "feed_30d_watchlist_bytes": feed_bytes,
            "busiest_ticker_30d": busiest,
            "scaled_25_tickers_bytes": scaled,
        },
        "D5_index_bytes_upper_bound": {s: p.get("index_bytes_upper_bound") for s, p in per.items()},
        "criteria": {
            "C1_timestamp_ok": d1 is not None and d1 >= 0.99,
            "C2_no_pagination": sum30 <= 200,
            "C3_insiders_drown": d3 is not None and d3 > 0.5,
            "C4_scaled_under_100KB": scaled is not None and scaled <= 100 * 1024,
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", nargs="+")
    args = ap.parse_args()
    if args.freeze:
        code = freeze(args.freeze)
        if code:
            return code
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    out = analyse(raw)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: out[k] for k in ("D1_accepted_at_parsed", "D2_sum", "D3_insider_forms", "D4_size", "criteria")}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Phase 0 de D88 — les 8-K 2.02 déposés APRÈS le dernier rapport périodique.

    python -m scripts.measure_communique_sans_rapport --fetch   # SEC, fige l'index
    python -m scripts.measure_communique_sans_rapport           # hors réseau

Panel : les titres du portefeuille et de la liste suivie lus au MCP le
2026-12-04 (les deux lignes AIXA et 6525.T ne sont pas déposants SEC).

Deux questions : combien de jours un communiqué reste-t-il sans son rapport, et
parmi les 2.02 déposés après un rapport, combien deviennent le communiqué du
rapport suivant et combien non (donc ne peuvent pas être AFFIRMÉS communiqués).

`--fetch` lit `SEC_EDGAR_USER_AGENT` (jamais imprimé) et sort en 3 sans rien
écrire si la SEC ne répond pas.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from app.services import earnings_documents as ed

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "communique-sans-rapport-index.json"
OUT = DOCS / "communique-sans-rapport.json"

PANEL = ("RIO", "EOG", "TMDX", "TTAN", "NAVN", "RS", "MPWR", "KEX", "ARDX")
FORMS = frozenset(
    "8-K 8-K/A 6-K 10-Q 10-Q/A 10-K 10-K/A 20-F 40-F".split()
)
FIELDS = ("form", "filingDate", "reportDate", "items", "accessionNumber")
WINDOW_START = "2023-12-01"


def _get(url: str) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["SEC_EDGAR_USER_AGENT"]})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def fetch() -> int:
    if not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent\n")
        return 3
    symbols: dict[str, Any] = {}
    try:
        table = _get("https://www.sec.gov/files/company_tickers.json")
        ciks = {row["ticker"]: row["cik_str"] for row in table.values()}
        for symbol in PANEL:
            time.sleep(0.3)
            index = _get(f"https://data.sec.gov/submissions/CIK{ciks[symbol]:010d}.json")
            recent = index["filings"]["recent"]
            symbols[symbol] = [
                {f: recent[f][i] for f in FIELDS}
                for i, form in enumerate(recent["form"])
                if form in FORMS and recent["filingDate"][i] >= WINDOW_START
            ]
    except OSError as exc:
        sys.stdout.write(f"SEC injoignable : {type(exc).__name__}\n")
        return 3
    frozen = {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "source": "data.sec.gov/submissions (filings.recent)",
        "window_start": WINDOW_START,
        "symbols": symbols,
    }
    FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"fige : {sum(len(v) for v in symbols.values())} lignes\n")
    return 0


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _stats(values: list[int]) -> dict[str, Any] | None:
    if not values:
        return None
    return {"n": len(values), "median": statistics.median(values), "min": min(values), "max": max(values)}


def measure_symbol(rows: list[dict[str, Any]], today: str) -> dict[str, Any]:
    recent = {f: [r[f] for r in rows] for f in FIELDS}
    pairs = ed.pair_reports(recent)
    if not pairs["reports"]:
        return {"profile": pairs["profile"]}
    reports = pairs["reports"]
    last = reports[0]["filing_date"]
    releases = [
        r for r in rows
        if r["form"].split("/")[0] == "8-K" and "2.02" in ed._items(r["items"])
    ]
    paired = {r["release"]["accession_number"] for r in reports if r["release"]}
    # Entre le plus ancien rapport servi et le dernier : ce que la liste « depuis
    # le dernier rapport » aurait porté à chaque intervalle, jugé après coup.
    first = reports[-1]["filing_date"]
    past = [k for k in releases if first < k["filingDate"] <= last]
    later = [k for k in past if k["accessionNumber"] not in paired]
    served = {
        k["accession_number"]
        for key in ("reports", "other_item_202")
        for k in ([r["release"] for r in pairs[key] if r["release"]] if key == "reports" else pairs[key])
    }
    since = sorted((k for k in releases if k["filingDate"] > last), key=lambda k: k["filingDate"])
    return {
        "profile": pairs["profile"],
        "last_report": {"form": reports[0]["form"], "filing_date": last},
        "release_to_report_days": _stats(
            [_days(r["release"]["filing_date"], r["filing_date"]) for r in reports if r["release"]]
        ),
        "past_202_after_a_report": len(past),
        "past_became_release": len(past) - len(later),
        "past_never_release": [
            {"filing_date": k["filingDate"], "items": k["items"]} for k in later
        ],
        "since_last_report": [
            {
                "filing_date": k["filingDate"],
                "items": k["items"],
                "accession_number": k["accessionNumber"],
                "age_days": _days(k["filingDate"], today),
                "in_a_served_list": k["accessionNumber"] in served,
            }
            for k in since
        ],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args(argv)
    if args.fetch:
        code = fetch()
        if code:
            return code
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    today = frozen["read_at"][:10]
    per = {s: measure_symbol(frozen["symbols"][s], today) for s in PANEL}
    dom = [m for m in per.values() if "last_report" in m]
    gaps = [m["release_to_report_days"] for m in dom if m["release_to_report_days"]]
    result = {
        "read_at": frozen["read_at"],
        "symbols": per,
        "panel": {
            "domestic": len(dom),
            "release_to_report_days_min": min(g["min"] for g in gaps),
            "release_to_report_days_max": max(g["max"] for g in gaps),
            "past_202_after_a_report": sum(m["past_202_after_a_report"] for m in dom),
            "past_became_release": sum(m["past_became_release"] for m in dom),
            "since_last_report": sum(len(m["since_last_report"]) for m in dom),
        },
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Phase 0 de D173 - le salaire median face au ratio publie.

Protocole et criteres : `docs/phase0/mediane-salarie.md`, ecrits avant chaque
lecture.

    python -m scripts.measure_mediane_salarie            # relit les gels
    python -m scripts.measure_mediane_salarie --fetch    # lit le panel neuf a la SEC

Sortie 3 si un gel manque, si `EDGAR_IDENTITY` manque a la lecture, ou si
`ABBV`, le controle, n'a pas repondu.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

from app.services.governance import ratio_in_text
from scripts import measure_remuneration_dirigeant as d171

OUT = d171.RAW.with_name("mediane-salarie.json")
FRESH = d171.RAW.with_name("mediane-salarie-brut.json")
CONTROL = "ABBV"
CONTROLS = ["ABBV", "RS", "AVGO"]
FIRST_RANK, LAST_RANK = 41, 120
SECTION_CHARS = 3000
LOW, HIGH = 0.5, 2.0
RATIO_TOLERANCE = 0.05


def _panel() -> list[str]:
    request = urllib.request.Request(
        "https://www.sec.gov/files/company_tickers.json",
        headers={"User-Agent": os.environ["EDGAR_IDENTITY"]},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        table = json.load(response)
    tickers: list[str] = []
    seen: set[int] = set()
    for key in sorted(table, key=int):
        row = table[key]
        if row["cik_str"] not in seen:
            seen.add(row["cik_str"])
            tickers.append(row["ticker"])
    return CONTROLS + [t for t in tickers[FIRST_RANK - 1:LAST_RANK] if t not in CONTROLS]


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    d171.EXCERPT_CHARS = SECTION_CHARS
    rows: dict[str, dict] = {}
    for symbol in _panel():
        for attempt in range(d171.ATTEMPTS):
            try:
                rows[symbol] = d171._fetch_one(symbol)
                rows[symbol].pop("table", None)
                break
            except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                rows[symbol] = {"_error": type(exc).__name__}
                time.sleep(5 * (attempt + 1))
        sys.stdout.write(f"{symbol} {'erreur' if '_error' in rows[symbol] else 'lu'}\n")
        sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def analyse(raw: dict) -> dict:
    lines, not_judged = [], []
    for symbol, row in raw["symbols"].items():
        ratio = row.get("ratio") or {}
        if ratio.get("median") is None:
            continue
        median, published = float(ratio["median"]), ratio.get("ratio")
        last = max((y["end"] for y in row["served"]), default=None)
        witnesses = sorted(d171.rule(row["facts"], d171.TOTAL, last)[2].values()) if last else []
        line = {"symbol": symbol, "median": median, "ratio": published, "witnesses": witnesses}
        if not (published and float(published) > 0 and median > 0 and witnesses):
            not_judged.append(line)
            continue
        line["implied_over_published"] = [round(w / median / float(published), 4)
                                          for w in witnesses]
        section = row.get("ratio_excerpt", "")
        line["ratio_in_text"] = any(
            ratio_in_text(section, w / median) for w in witnesses
        )
        lines.append(line)
    contradicted = [x for x in lines
                    if all(not LOW <= q <= HIGH for q in x["implied_over_published"])]
    kept_off = [x for x in lines if x not in contradicted
                and all(abs(q - 1) > RATIO_TOLERANCE for q in x["implied_over_published"])]
    return {
        "read_at": raw["read_at"],
        "titles_read": sum(1 for r in raw["symbols"].values() if "facts" in r),
        "medians_read": len(lines) + len(not_judged),
        "judged": len(lines),
        "not_judged": not_judged,
        "removed_by_M": contradicted,
        "removed_by_M2": [x["symbol"] for x in contradicted if not x["ratio_in_text"]],
        "kept_off_by_more_than_5pct": kept_off,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien d'ecrit\n")
            return 3
        raw = fetch()
        if "facts" not in raw["symbols"].get(CONTROL, {}):
            sys.stdout.write("controle ABBV muet : rien d'ecrit\n")
            return 3
        FRESH.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not d171.RAW.exists() or not FRESH.exists():
        sys.stdout.write("gel absent\n")
        return 3
    result = {
        "panel_d171": analyse(json.loads(d171.RAW.read_text(encoding="utf-8"))),
        "panel_neuf": analyse(json.loads(FRESH.read_text(encoding="utf-8"))),
    }
    OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, indent=1, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""D175 : les montants decales de leur en-tete.

    python -m scripts.measure_montants_decales --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_montants_decales           # rejoue les deux gels
    python -m scripts.measure_montants_decales --lignes  # ecrit les lignes a relire (C2)

Protocole et criteres : docs/phase0/montants-decales.md.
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

from app.services.governance import read_offset_amounts
from scripts.measure_actions_administrateurs import (
    RAW as SEEN_RAW,
    ROOT,
    SUM_TOLERANCE,
    TABLES,
    _fetch_one,
    _unexplained,
    replay,
)
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = ROOT / "montants-decales-brut.json"
OUT = ROOT / "montants-decales.json"
LINES = ROOT.parent.parent / "mesures" / "d175_lignes.txt"

CONTROLS = ("JNJ", "GE", "AVGO", "PM")
FIRST_RANK, LAST_RANK = 41, 80


def _new_panel(seen: set[str]) -> list[str]:
    request = urllib.request.Request(
        "https://www.sec.gov/files/company_tickers.json",
        headers={"User-Agent": os.environ["EDGAR_IDENTITY"]},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        table = json.load(response)
    ranked: dict[int, str] = {}
    for key in sorted(table, key=int):
        ranked.setdefault(table[key]["cik_str"], table[key]["ticker"])
    return [t for t in list(ranked.values())[FIRST_RANK - 1:LAST_RANK] if t not in seen]


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    seen = set(json.loads(SEEN_RAW.read_text(encoding="utf-8"))["symbols"])
    rows: dict[str, dict] = {}
    for symbol in _new_panel(seen):
        for attempt in range(ATTEMPTS):
            try:
                rows[symbol] = _fetch_one(symbol)
                break
            except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                rows[symbol] = {"_error": type(exc).__name__}
                time.sleep(5 * (attempt + 1))
        sys.stdout.write(f"{symbol} {'erreur' if '_error' in rows[symbol] else 'lu'}\n")
        sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def read(table: str, grid: list | None, rule: bool) -> list[dict]:
    """Les lignes d'edgartools (regle de D172 comprise), avec ou sans la regle R."""
    from edgar.proxy import html_extractor as h

    saved = h._get_dollar_from_row, getattr(h, "_reads_offset_amounts", False)
    patterns = list(h._DIR_COMP_COLUMN_PATTERNS)
    if rule:
        read_offset_amounts(h)
    try:
        return replay(table, grid, True)
    finally:
        h._get_dollar_from_row, h._reads_offset_amounts = saved
        h._DIR_COMP_COLUMN_PATTERNS[:] = patterns


def compare(table: str, before: list[dict], after: list[dict]) -> dict:
    """C1 a C3. Des lignes peuvent s'AJOUTER : l'appariement suit l'ordre et le nom."""
    columns = TABLES[table]
    lost, gained, added, position = [], {}, 0, 0
    for previous in before:
        key = (previous["name"], previous.get("year"))
        for index in range(position, len(after)):
            row = after[index]
            if (row["name"], row.get("year")) == key and all(
                    row.get(c) == v for c, v in previous.items() if v not in (None, "")):
                for column in (*columns, "total"):
                    if row.get(column) is not None and previous.get(column) is None:
                        gained[column] = gained.get(column, 0) + 1
                added += index - position
                position = index + 1
                break
        else:
            lost.append(list(key))
    added += len(after) - position
    return {
        "rows_before": len(before), "rows_after": len(after), "rows_added": added,
        "lost": lost, "gained": gained,
        "unexplained_before": sum(_unexplained(r, columns) for r in before),
        "unexplained_after": sum(_unexplained(r, columns) for r in after),
    }


def analyse(raw: dict) -> dict:
    symbols: dict[str, dict] = {}
    for symbol, row in raw["symbols"].items():
        if "grids" not in row:
            symbols[symbol] = row
            continue
        symbols[symbol] = {
            table: compare(table,
                           read(table, row["grids"].get(table), False),
                           read(table, row["grids"].get(table), True))
            for table in TABLES
        }
    totals: dict[str, dict] = {}
    for table in TABLES:
        tables = [(s, v[table]) for s, v in symbols.items() if table in v]
        totals[table] = {
            "symbols_with_table": sum(1 for _, v in tables if v["rows_after"]),
            "rows_after": sum(v["rows_after"] for _, v in tables),
            "rows_added": sum(v["rows_added"] for _, v in tables),
            "symbols_gaining": [s for s, v in tables if v["gained"] or v["rows_added"]],
            "values_gained": sum(sum(v["gained"].values()) for _, v in tables),
            "rows_lost": sum(len(v["lost"]) for _, v in tables),
            "symbols_unexplained_before": [s for s, v in tables if v["unexplained_before"]],
            "symbols_unexplained_after": [s for s, v in tables if v["unexplained_after"]],
        }
    return {"read_at": raw["read_at"], "tables": totals, "symbols": symbols}


def lines_to_review(raws: list[dict]) -> str:
    """Pour chaque tableau qui gagne : l'en-tete, puis ligne brute et valeurs lues."""
    out: list[str] = []
    for raw in raws:
        for symbol, row in raw["symbols"].items():
            for table, grid in (row.get("grids") or {}).items():
                before, after = read(table, grid, False), read(table, grid, True)
                if before == after:
                    continue
                out.append(f"=== {symbol} {table} : {len(before)} -> {len(after)} lignes")
                out += [repr([(i, c[:28]) for i, c in enumerate(cells) if c])
                        for cells in grid[:12] if any(cells)]
                for entry in after:
                    if entry not in before:
                        out.append("  + " + " ".join(
                            f"{k}={v}" for k, v in entry.items() if v is not None and k != "title"))
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--lignes", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch()
        read_count = sum("grids" in v for v in raw["symbols"].values())
        if read_count < len(raw["symbols"]) // 2:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    seen = json.loads(SEEN_RAW.read_text(encoding="utf-8"))
    new = json.loads(RAW.read_text(encoding="utf-8"))
    if args.lignes:
        LINES.write_text(lines_to_review([seen, new]), encoding="utf-8")
        sys.stdout.write(f"ecrit {LINES.name}\n")
        return 0
    control = {
        "GE_stock_none": all(
            r["stock_awards"] is None
            for r in read("directors", seen["symbols"]["GE"]["grids"]["directors"], False)),
        "AVGO_directors_empty": not read(
            "directors", seen["symbols"]["AVGO"]["grids"]["directors"], False),
    }
    result = {"C0_control": control, "controls": CONTROLS,
              "seen": analyse(seen), "new": analyse(new)}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(
        {"C0": control, "seen": result["seen"]["tables"], "new": result["new"]["tables"]},
        indent=1) + "\n")
    return 0


if __name__ == "__main__":
    assert SUM_TOLERANCE == 2  # la tolerance du protocole
    sys.exit(main())

"""D174 : un intitule de poste servi comme le nom d'un dirigeant.

    python -m scripts.measure_noms_dirigeants --fetch   # lit la SEC (panels B et C), fige
    python -m scripts.measure_noms_dirigeants           # rejoue les trois gels

Protocole et criteres : docs/phase0/noms-dirigeants.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone

from app.services.governance import read_people_names, relax_proxy_headers
from scripts.measure_actions_administrateurs import RAW as RAW_A
from scripts.measure_actions_administrateurs import ROOT, TABLES, _fetch_one
from scripts.measure_remuneration_dirigeant import ATTEMPTS

PANEL_B = ROOT / "mediane-salarie-brut.json"
RAW_B = ROOT / "noms-dirigeants-brut.json"
PANEL_C = ROOT / "noms-dirigeants-panel-c.json"
RAW_C = ROOT / "noms-dirigeants-c-brut.json"
OUT = ROOT / "noms-dirigeants.json"

CONTROLS = ("MPWR", "CRWD")
AMOUNTS = (*TABLES["executives"], "total", "year")


def _grid(row: dict) -> list | None:
    return (row.get("grids") or {}).get("executives")


def fetch(panel: list[str]) -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    rows: dict[str, dict] = {}
    for symbol in panel:
        for attempt in range(ATTEMPTS):
            try:
                row = _fetch_one(symbol)
                if "grids" in row:
                    row["grids"] = {"executives": _grid(row)}
                rows[symbol] = row
                break
            except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                rows[symbol] = {"_error": type(exc).__name__}
                time.sleep(5 * (attempt + 1))
        sys.stdout.write(f"{symbol} {'erreur' if '_error' in rows[symbol] else 'lu'}\n")
        sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def replay(grid: list | None, named: bool) -> list[dict]:
    """Les lignes qu'edgartools tire de la grille gelee, avec ou sans la regle D174."""
    from edgar.proxy import html_extractor as h

    if not grid:
        return []
    relax_proxy_headers(h)  # D172, deja en production
    keep = (h._find_section_table, h._extract_table_grid,
            h._split_name_title, h.extract_summary_compensation,
            getattr(h, "_reads_people_names", False), h._split_header_data)
    if named:
        read_people_names(h)
    h._find_section_table = lambda *a, **k: True
    h._extract_table_grid = lambda _table: grid
    try:
        read = h.extract_summary_compensation(True)
    finally:
        (h._find_section_table, h._extract_table_grid,
         h._split_name_title, h.extract_summary_compensation,
         h._reads_people_names, h._split_header_data) = keep
    return [dict(vars(entry)) for entry in read or []]


def _flat(text: str) -> str:
    return " ".join(text.replace("​", "").split())


def compare(grid: list | None) -> dict:
    before, after = replay(grid, False), replay(grid, True)
    cells = [_flat(cell) for row in grid or [] for cell in row if cell]

    def twice(rows: list[dict]) -> int:
        keys = [(r["name"], r["year"]) for r in rows]
        return len(keys) - len(set(keys))

    return {
        "rows_before": len(before),
        "rows_after": len(after),
        "amounts_changed": sum(
            any(b[c] != a[c] for c in AMOUNTS) for b, a in zip(before, after)
        ) + abs(len(before) - len(after)),
        "duplicates_before": twice(before),
        "duplicates_after": twice(after),
        "names_not_printed": sorted(
            {r["name"] for r in after if not any(_flat(r["name"]) in c for c in cells)}
        ),
        "names_before": list(dict.fromkeys(r["name"] for r in before)),
        "names_after": list(dict.fromkeys(r["name"] for r in after)),
    }


def analyse(raws: dict[str, dict]) -> dict:
    result: dict = {}
    for panel, raw in raws.items():
        symbols = {s: compare(_grid(row)) for s, row in raw["symbols"].items() if _grid(row)}
        values = symbols.values()
        result[panel] = {
            "read_at": raw["read_at"],
            "tables": sum(1 for v in values if v["rows_after"]),
            "rows": sum(v["rows_after"] for v in values),
            "amounts_changed": sum(v["amounts_changed"] for v in values),
            "duplicates_created": [s for s, v in symbols.items()
                                   if v["duplicates_after"] > v["duplicates_before"]],
            "names_not_printed": {s: v["names_not_printed"] for s, v in symbols.items()
                                  if v["names_not_printed"]},
            "names_before": sum(len(v["names_before"]) for v in values),
            "names_after": sum(len(v["names_after"]) for v in values),
            "symbols_changed": [s for s, v in symbols.items()
                                if v["names_before"] != v["names_after"]],
            "symbols": symbols,
        }
    result["C0_control"] = {
        s: result["A"]["symbols"][s]["names_before"] != result["A"]["symbols"][s]["names_after"]
        for s in CONTROLS
    }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        seen = json.loads(RAW_A.read_text(encoding="utf-8"))["symbols"]
        panels = {
            RAW_B: [s for s in json.loads(PANEL_B.read_text(encoding="utf-8"))["symbols"]
                    if s not in seen],
            RAW_C: json.loads(PANEL_C.read_text(encoding="utf-8"))["symbols"],
        }
        for path, panel in panels.items():
            if path.exists():  # un gel ne se relit pas : il a ete juge tel quel
                continue
            raw = fetch(panel)
            read = sum(1 for row in raw["symbols"].values() if "_error" not in row)
            if read < len(panel) * 0.8:
                sys.stdout.write("trop d'erreurs : rien ecrit\n")
                return 3
            path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                            encoding="utf-8")
    raws = {"A": json.loads(RAW_A.read_text(encoding="utf-8"))}
    for name, path in (("B", RAW_B), ("C", RAW_C)):
        if path.exists():
            raws[name] = json.loads(path.read_text(encoding="utf-8"))
    result = analyse(raws)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    summary = {
        k: {key: v for key, v in value.items() if key != "symbols"}
        for k, value in result.items() if k != "C0_control"
    }
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(json.dumps({"C0": result["C0_control"], **summary}, ensure_ascii=False) + "\n")
    for panel in raws:
        for symbol, v in result[panel]["symbols"].items():
            sys.stdout.write(f"{panel} {symbol}: {' | '.join(v['names_after'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

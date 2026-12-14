"""D177 : les intitules encore servis comme des noms.

    python -m scripts.measure_intitules_restants --panel reponse.json  # choisit D
    python -m scripts.measure_intitules_restants --fetch   # lit la SEC (D), fige
    python -m scripts.measure_intitules_restants           # rejoue les quatre gels

« Avant » = la lecture de D174. Protocole et criteres :
docs/phase0/intitules-restants.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from app.services import governance
from scripts.measure_noms_dirigeants import (
    RAW_A, RAW_B, RAW_C, ROOT, AMOUNTS, _flat, _grid, fetch, replay)

PANEL_D = ROOT / "intitules-restants-panel-d.json"
RAW_D = ROOT / "intitules-restants-d-brut.json"
OUT = ROOT / "intitules-restants.json"

SIZE = 80
CONTROLS = {"B": ("PGR",), "C": ("APD", "CSX", "FAST", "HCA")}
# La coupe de D174, telle qu'en production : sans « Retired » ni « Group President ».
GLUED_D174 = re.compile(governance._GLUED_TITLE.pattern.replace(
    r"|Retired |Group (?=President)", ""))


def choose(answer: Path) -> list[str]:
    """Les premiers titres de la reponse du screener absents de tout gel."""
    seen: set[str] = set()
    for path in ROOT.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        symbols = data.get("symbols") if isinstance(data, dict) else None
        if isinstance(symbols, (dict, list)):
            seen |= {s for s in symbols if isinstance(s, str)}
    items = json.loads(answer.read_text(encoding="utf-8"))["body"]["items"]
    return [r["symbol"] for r in items
            if r["symbol"] not in seen and "." not in r["symbol"]][:SIZE]


def read_before(grid: list) -> list[dict]:
    keep = governance._GLUED_TITLE, governance._join_title_rows
    governance._GLUED_TITLE = GLUED_D174
    governance._join_title_rows = lambda entries, rows, titles: entries
    try:
        return replay(grid, True)
    finally:
        governance._GLUED_TITLE, governance._join_title_rows = keep


def compare(grid: list) -> dict:
    before, after = read_before(grid), replay(grid, True)
    cells = [_flat(cell) for row in grid for cell in row if cell]

    def twice(rows: list[dict]) -> int:
        keys = [(r["name"], r["year"]) for r in rows]
        return len(keys) - len(set(keys))

    return {
        "rows": len(after),
        "amounts_changed": sum(
            any(b[c] != a[c] for c in AMOUNTS) for b, a in zip(before, after)
        ) + abs(len(before) - len(after)),
        "duplicates_created": twice(after) > twice(before),
        "names_not_printed": sorted(
            {r["name"] for r in after if not any(_flat(r["name"]) in c for c in cells)}
        ),
        "changed_rows": [
            {"year": a["year"], "before": b["name"], "after": a["name"], "title": a["title"]}
            for b, a in zip(before, after) if b["name"] != a["name"]
        ],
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
            "tables": sum(1 for v in values if v["rows"]),
            "rows": sum(v["rows"] for v in values),
            "amounts_changed": sum(v["amounts_changed"] for v in values),
            "duplicates_created": [s for s, v in symbols.items() if v["duplicates_created"]],
            "names_not_printed": {s: v["names_not_printed"] for s, v in symbols.items()
                                  if v["names_not_printed"]},
            "names_before": sum(len(v["names_before"]) for v in values),
            "names_after": sum(len(v["names_after"]) for v in values),
            "changed": {s: v["changed_rows"] for s, v in symbols.items() if v["changed_rows"]},
            "names": {s: v["names_after"] for s, v in symbols.items()},
        }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.panel:
        if PANEL_D.exists():  # un panel choisi ne se rechoisit pas
            return 0
        panel = choose(args.panel)
        PANEL_D.write_text(json.dumps({"symbols": panel}) + "\n", encoding="utf-8")
        sys.stdout.write(" ".join(panel) + "\n")
        return 0
    if args.fetch and not RAW_D.exists():  # un gel ne se relit pas
        panel = json.loads(PANEL_D.read_text(encoding="utf-8"))["symbols"]
        raw = fetch(panel)
        if sum(1 for row in raw["symbols"].values() if "_error" not in row) < len(panel) * 0.8:
            sys.stdout.write("trop d'erreurs : rien ecrit\n")
            return 3
        RAW_D.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                         encoding="utf-8")
    paths = {"A": RAW_A, "B": RAW_B, "C": RAW_C, "D": RAW_D}
    raws = {name: json.loads(path.read_text(encoding="utf-8"))
            for name, path in paths.items() if path.exists()}
    result = analyse(raws)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, value in result.items():
        summary = {k: v for k, v in value.items() if k not in ("changed", "names")}
        sys.stdout.write(f"{panel} {json.dumps(summary, ensure_ascii=False)}\n")
        for symbol, rows in value["changed"].items():
            for row in rows:
                sys.stdout.write(f"  {symbol} {row['year']} {row['before']!r} -> "
                                 f"{row['after']!r} ({row['title']})\n")
    for symbol, names in result.get("D", {}).get("names", {}).items():
        sys.stdout.write(f"D {symbol}: {' | '.join(names)}\n")
    for panel, symbols in CONTROLS.items():
        for symbol in symbols:
            sys.stdout.write(f"C0 {symbol}: {symbol in result[panel]['changed']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

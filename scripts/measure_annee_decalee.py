"""D178 : l'annee decalee de son en-tete.

    python -m scripts.measure_annee_decalee --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_annee_decalee           # rejoue les trois gels
    python -m scripts.measure_annee_decalee --lignes  # ecrit les lignes a relire (C2)

Protocole et criteres : docs/phase0/annee-decalee.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

from app.services import governance
from scripts.measure_actions_administrateurs import RAW as SEEN_RAW, ROOT
from scripts.measure_montants_decales import RAW as SEEN_RAW_2
from scripts.measure_noms_dirigeants import fetch

RAW = ROOT / "annee-decalee-brut.json"
OUT = ROOT / "annee-decalee.json"
LINES = ROOT.parent.parent / "mesures" / "d178_lignes.txt"
CONTROL = "TMDX"
FIRST_RANK, LAST_RANK = 361, 440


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


def _seen() -> dict[str, dict]:
    """Les 89 circulaires deja gelees."""
    rows: dict[str, dict] = {}
    for path in (SEEN_RAW, SEEN_RAW_2):
        rows.update(json.loads(path.read_text(encoding="utf-8"))["symbols"])
    return rows


def _production():
    """edgartools tel que l'application le lit avant D178."""
    from edgar.proxy import html_extractor as h

    governance.relax_proxy_headers(h)  # D172
    governance.read_people_names(h)  # D174
    governance.read_offset_amounts(h)  # D175
    return h


def read(grid: list | None, rule: bool) -> list[dict]:
    if not grid:
        return []
    h = _production()
    keep = (h._find_section_table, h._extract_table_grid, h._split_header_data,
            h.extract_summary_compensation, getattr(h, "_reads_shifted_years", False))
    if rule:
        governance.read_shifted_years(h)
    h._find_section_table = lambda *a, **k: True
    h._extract_table_grid = lambda _table: grid
    try:
        entries = h.extract_summary_compensation(True)
    finally:
        (h._find_section_table, h._extract_table_grid, h._split_header_data,
         h.extract_summary_compensation, h._reads_shifted_years) = keep
    return [dict(vars(entry)) for entry in entries or []]


def controlled_totals(grid: list | None) -> list[int]:
    """Les totaux des lignes que la somme de D175 tient, qu'elles soient lues ou non."""
    if not grid:
        return []
    h = _production()
    headers, rows = h._split_header_data(
        grid, header_keywords=["salary", "total", "year", "name"])
    columns = h._build_column_map(headers, rows, h._classify_sct_column, min_columns=4)
    if len(columns) < 4 or "year" not in columns:
        return []
    found = [governance._offset_reading(row, columns, h._parse_comp_dollar) for row in rows]
    return [f["total"] for f in found if f and f["total"]]


def _key(row: dict) -> tuple:
    return tuple(sorted((k, v) for k, v in row.items() if k != "title"))


def analyse(symbols: dict[str, dict]) -> dict:
    lost, gaining, dropped = [], {}, {}
    tables = before_total = after_total = 0
    for symbol, row in symbols.items():
        grid = (row.get("grids") or {}).get("executives")
        before, after = read(grid, False), read(grid, True)
        tables += bool(after)
        before_total += len(before)
        after_total += len(after)
        kept = {_key(r) for r in after}
        lost += [[symbol, r["name"], r["year"]] for r in before if _key(r) not in kept]
        known = {_key(r) for r in before}
        new = [[r["name"], r["year"], r["total"]] for r in after if _key(r) not in known]
        if new:
            gaining[symbol] = new
        served = {r["total"] for r in after}
        missing = [t for t in controlled_totals(grid) if t not in served]
        if missing:
            dropped[symbol] = missing
    return {
        "tables_with_rows": tables, "rows_before": before_total, "rows_after": after_total,
        "rows_lost": lost, "rows_gained": gaining, "controlled_rows_still_dropped": dropped,
    }


def lines_to_review(symbols: dict[str, dict]) -> str:
    out: list[str] = []
    for symbol, row in symbols.items():
        grid = (row.get("grids") or {}).get("executives")
        before, after = read(grid, False), read(grid, True)
        if before == after:
            continue
        out.append(f"=== {symbol} : {len(before)} -> {len(after)} lignes")
        out += [repr([(i, c[:30]) for i, c in enumerate(cells) if c])
                for cells in grid if any(cells)]
        known = {_key(r) for r in before}
        out += [f"  + {r['name']} | {r['year']} | {r['total']}"
                for r in after if _key(r) not in known]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--lignes", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(_new_panel(set(_seen())))
        if sum("grids" in v for v in raw["symbols"].values()) < len(raw["symbols"]) // 2:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    seen, new = _seen(), json.loads(RAW.read_text(encoding="utf-8"))["symbols"]
    if args.lignes:
        LINES.write_text(lines_to_review({**seen, **new}), encoding="utf-8")
        sys.stdout.write(f"ecrit {LINES.name}\n")
        return 0
    control = seen[CONTROL]["grids"]["executives"]
    result = {
        "C0_control": {
            "2025_without_R": sum(r["year"] == 2025 for r in read(control, False)),
            "2025_with_R": [[r["name"], r["total"]] for r in read(control, True)
                            if r["year"] == 2025],
        },
        "seen": analyse(seen),
        "new": analyse(new),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

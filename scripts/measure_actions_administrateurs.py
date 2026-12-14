"""D172 : les colonnes d'administrateurs et de dirigeants perdues sur un en-tete colle.

    python -m scripts.measure_actions_administrateurs --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_actions_administrateurs           # rejoue le gel

Protocole et criteres : docs/phase0/actions-administrateurs.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from app.services.governance import relax_proxy_headers
from scripts.measure_remuneration_dirigeant import ATTEMPTS, _panel

ROOT = Path(__file__).resolve().parent.parent / "docs" / "phase0"
RAW = ROOT / "actions-administrateurs-brut.json"
OUT = ROOT / "actions-administrateurs.json"

CONTROLS = ("TTAN", "PODD")
SUM_TOLERANCE = 2
TABLES = {
    "directors": ("fees_earned", "stock_awards", "option_awards",
                  "non_equity_incentive", "pension_change", "other_compensation"),
    "executives": ("salary", "bonus", "stock_awards", "option_awards",
                   "non_equity_incentive", "pension_change", "other_compensation"),
}


def _fetch_one(symbol: str) -> dict:
    from edgar import Company
    from edgar.proxy import html_extractor as h

    filing = Company(symbol).get_filings(form="DEF 14A", amendments=False)
    filing = filing.latest(1) if filing is not None and len(filing) else None
    if filing is None:
        return {"no_proxy": True}
    tree = filing.obj()._html_tree
    found = {
        "directors": h._find_section_table(
            tree, h._DIR_COMP_HEADING_ANCHORS, h._DIR_COMP_HEADING_REJECTS,
            h._score_dir_comp_table),
        "executives": h._find_section_table(
            tree, ["summary compensation table"], [], h._score_sct_table),
    } if tree is not None else {}
    return {
        "filed": str(filing.filing_date),
        "accession": filing.accession_no,
        "grids": {k: None if v is None else h._extract_table_grid(v)
                  for k, v in found.items()},
    }


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    rows: dict[str, dict] = {}
    for symbol in _panel():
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


def replay(table: str, grid: list | None, relaxed: bool) -> list[dict]:
    """Les lignes qu'edgartools tire de la grille gelee, avec ou sans la regle R."""
    from edgar.proxy import html_extractor as h

    if not grid:
        return []
    names = {"directors": "_DIR_COMP_COLUMN_PATTERNS", "executives": "_SCT_COLUMN_PATTERNS"}
    saved = {n: list(getattr(h, n)) for n in names.values()}
    keep = (h._find_section_table, h._extract_table_grid)
    if relaxed:  # la regle R du protocole, §3 : celle que l'application applique
        relax_proxy_headers(h)
    h._find_section_table = lambda *a, **k: True
    h._extract_table_grid = lambda _table: grid
    try:
        read = (h.extract_director_compensation if table == "directors"
                else h.extract_summary_compensation)(True)
    finally:
        for name, patterns in saved.items():
            getattr(h, name)[:] = patterns
        h._find_section_table, h._extract_table_grid = keep
    return [dict(vars(entry)) for entry in read or []]


def _unexplained(row: dict, columns: tuple[str, ...]) -> bool:
    """Un total au-dela des honoraires et aucune autre composante lue (C3)."""
    total, first = row.get("total"), row.get(columns[0])
    return (total is not None and total - (first or 0) > SUM_TOLERANCE
            and all(row.get(c) is None for c in columns[1:]))


def compare(table: str, before: list[dict], after: list[dict]) -> dict:
    columns = TABLES[table]
    # Apparie par POSITION : deux dirigeants sortent parfois sous le meme « nom »
    # (un intitule de poste lu comme un nom), et une cle (nom, annee) les confond.
    key = lambda r: (r["name"], r.get("year"))
    lost, gained, broken = [], {}, []
    if [key(r) for r in before] != [key(r) for r in after]:
        lost.append(["lignes", len(before), len(after)])
    for previous, row in zip(before, after):
        lost += [[*key(row), c] for c, v in previous.items()
                 if v not in (None, "") and row.get(c) != v]
        fresh = [c for c in (*columns, "total")
                 if row.get(c) is not None and previous.get(c) is None]
        for column in fresh:
            gained[column] = gained.get(column, 0) + 1
        if fresh and row.get("total") is not None:
            parts = sum(row.get(c) or 0 for c in columns)
            if abs(parts - row["total"]) > SUM_TOLERANCE:
                broken.append({"row": list(key(row)), "total": row["total"], "sum": parts,
                               "values": {c: row.get(c) for c in columns}})
    return {
        "rows_before": len(before), "rows_after": len(after), "lost": lost,
        "gained": gained, "sum_broken": broken,
        "unexplained_before": sum(_unexplained(r, columns) for r in before),
        "unexplained_after": sum(_unexplained(r, columns) for r in after),
    }


def analyse(raw: dict) -> dict:
    symbols: dict[str, dict] = {}
    control: dict[str, bool] = {}
    for symbol, row in raw["symbols"].items():
        if "grids" not in row:
            symbols[symbol] = row
            continue
        symbols[symbol] = {
            table: compare(table,
                           replay(table, row["grids"].get(table), False),
                           replay(table, row["grids"].get(table), True))
            for table in TABLES
        }
        if symbol in CONTROLS:
            old = replay("directors", row["grids"].get("directors"), False)
            control[symbol] = bool(old) and all(r["stock_awards"] is None for r in old)
    totals: dict[str, dict] = {}
    for table in TABLES:
        read = [(s, v[table]) for s, v in symbols.items() if table in v]
        totals[table] = {
            "symbols_with_table": sum(1 for _, v in read if v["rows_after"]),
            "rows_after": sum(v["rows_after"] for _, v in read),
            "symbols_gaining": [s for s, v in read if v["gained"]],
            "values_gained": sum(sum(v["gained"].values()) for _, v in read),
            "values_lost": sum(len(v["lost"]) for _, v in read),
            "sum_broken": sum(len(v["sum_broken"]) for _, v in read),
            "symbols_unexplained_before": [s for s, v in read if v["unexplained_before"]],
            "symbols_unexplained_after": [s for s, v in read if v["unexplained_after"]],
        }
    return {"read_at": raw["read_at"], "C0_control": control, "tables": totals,
            "symbols": symbols}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch()
        if any(c not in raw["symbols"] or "grids" not in raw["symbols"][c] for c in CONTROLS):
            sys.stdout.write("controles illisibles : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    result = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: result[k] for k in ("C0_control", "tables")}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

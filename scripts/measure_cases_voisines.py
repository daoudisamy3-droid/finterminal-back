"""D182 : une case vide recopiait le montant d'a cote.

    python -m scripts.measure_cases_voisines --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_cases_voisines           # rejoue tous les gels

Protocole et criteres : docs/phase0/cases-voisines.md.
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

from app.services import governance
from scripts.measure_actions_administrateurs import ROOT, SUM_TOLERANCE, TABLES, _fetch_one
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = ROOT / "cases-voisines-brut.json"
OUT = ROOT / "cases-voisines.json"
CONTROL = "KR"
FIRST_RANK, LAST_RANK = 441, 600


def _grids(path) -> dict[str, dict]:
    """Les grilles d'un gel, s'il en porte."""
    try:
        frozen = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    symbols = frozen.get("symbols") if isinstance(frozen, dict) else None
    if not isinstance(symbols, dict):
        return {}
    return {
        symbol: {t: g for t, g in row["grids"].items() if t in TABLES and g}
        for symbol, row in symbols.items()
        if isinstance(row, dict) and isinstance(row.get("grids"), dict)
    }


def _seen() -> list[tuple[str, str, list]]:
    """Chaque grille gelee une seule fois, tous gels confondus sauf le neuf."""
    found: dict[str, tuple[str, str, list]] = {}
    for path in sorted(ROOT.glob("*.json")):
        if path == RAW:
            continue
        for symbol, tables in _grids(path).items():
            for table, grid in tables.items():
                found.setdefault(json.dumps([symbol, table, grid]), (symbol, table, grid))
    return list(found.values())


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


def fetch(panel: list[str]) -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    rows: dict[str, dict] = {}
    for symbol in panel:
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


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """La chaine de lecture de l'application, avec ou sans R, puis remise a nu."""
    from edgar.proxy import html_extractor as h

    saved = dict(vars(h))
    patterns = {n: list(getattr(h, n)) for n in governance._EXTRACTOR_PATTERNS}
    try:
        governance.relax_proxy_headers(h)
        governance.read_people_names(h)
        if rule:
            governance.read_own_cells(h)
        governance.read_offset_amounts(h)
        governance.read_shifted_years(h)
        governance.read_restricted_units(h)
        governance.read_option_headers(h)
        h._find_section_table = lambda *a, **k: True
        h._extract_table_grid = lambda _table: grid
        entries = (h.extract_director_compensation if table == "directors"
                   else h.extract_summary_compensation)(True)
        return [dict(vars(entry)) for entry in entries or []]
    finally:
        for name in set(vars(h)) - set(saved):
            delattr(h, name)
        for name, value in saved.items():
            setattr(h, name, value)
        for name, value in patterns.items():
            getattr(h, name)[:] = value


def _ties(row: dict, columns: tuple[str, ...]) -> bool:
    total = row.get("total")
    return total is not None and abs(sum(row.get(c) or 0 for c in columns) - total) <= SUM_TOLERANCE


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    rows = tying_before = tying_after = 0
    removed, changed, not_a_copy, broken = [], [], [], []
    for symbol, table, grid in grids:
        columns = TABLES[table]
        before, after = read(table, grid, False), read(table, grid, True)
        rows += len(after)
        if len(before) != len(after):
            changed.append([symbol, table, "lignes", len(before), len(after)])
            continue
        for old, new in zip(before, after):
            tying_before += _ties(old, columns)
            tying_after += _ties(new, columns)
            if _ties(old, columns) and not _ties(new, columns):
                broken.append([symbol, table, old["name"], old.get("year")])
            for column, value in old.items():
                if new.get(column) == value:
                    continue
                entry = [symbol, table, old["name"], old.get("year"), column, value,
                         new.get(column)]
                if new.get(column) is not None:
                    changed.append(entry)
                    continue
                removed.append(entry)
                if not any(old.get(c) == value for c in (*columns, "total", "year") if c != column):
                    not_a_copy.append(entry)
    return {
        "grids": len(grids), "rows": rows, "rows_tying_before": tying_before,
        "rows_tying_after": tying_after, "values_removed": removed,
        "values_changed": changed, "removed_not_a_copy": not_a_copy,
        "rows_no_longer_tying": broken,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    seen = _seen()
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(_new_panel({symbol for symbol, _, _ in seen}))
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    new = [(s, t, g) for s, tables in _grids(RAW).items() for t, g in tables.items()]
    control = [(t, g) for s, t, g in seen if s == CONTROL and t == "executives"]
    result = {
        "C0_control": {
            label: sum(r["bonus"] is not None and r["bonus"] == r["stock_awards"]
                       for t, g in control for r in read(t, g, rule))
            for label, rule in (("bonus_equals_stock_without_R", False),
                                ("bonus_equals_stock_with_R", True))
        },
        "seen": analyse(seen),
        "new": analyse(new),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

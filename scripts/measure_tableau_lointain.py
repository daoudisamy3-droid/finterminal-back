"""D188 : le tableau de paie des dirigeants que la recherche n'atteint pas.

    python -m scripts.measure_tableau_lointain --fetch   # lit la SEC, fige le panel
    python -m scripts.measure_tableau_lointain           # rejoue le gel

Le panel : les societes des gels qui ont une circulaire et aucun tableau.
Protocole et criteres : docs/phase0/tableau-lointain.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

from app.services import governance
from scripts import measure_salaire_decale as chain
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = ROOT / "tableau-lointain-brut.json"
OUT = ROOT / "tableau-lointain.json"
CONTROL = "UTHR"


def panel() -> list[str]:
    """Une circulaire lue et aucun tableau des dirigeants, tous gels confondus."""
    none, found = set(), set()
    for path in sorted(ROOT.glob("*.json")):
        if path == RAW:
            continue
        try:
            frozen = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        symbols = frozen.get("symbols") if isinstance(frozen, dict) else None
        for symbol, row in (symbols.items() if isinstance(symbols, dict) else ()):
            grids = row.get("grids") if isinstance(row, dict) else None
            if isinstance(grids, dict) and "executives" in grids:
                (found if grids["executives"] else none).add(symbol)
    return sorted(none - found)


def _fetch_one(symbol: str) -> dict:
    from edgar import Company
    from edgar.proxy import html_extractor as h

    filing = Company(symbol).get_filings(form="DEF 14A", amendments=False)
    filing = filing.latest(1) if filing is not None and len(filing) else None
    if filing is None:
        return {"no_proxy": True}
    statement = filing.obj()
    tree = statement._html_tree
    if tree is None:
        return {"no_tree": True}
    # La recherche d'edgartools telle quelle, puis la regle R.
    if h._find_section_table(tree, ["summary compensation table"], [],
                             h._score_sct_table) is not None:
        return {"found_today": True}
    table = governance._titled_sct_table(h, tree)
    total = statement.peo_total_comp
    return {
        "filed": str(filing.filing_date),
        "accession": filing.accession_no,
        "peo_total_comp": None if total is None or total != total else float(total),
        "grids": {"executives": None if table is None else h._extract_table_grid(table)},
    }


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    rows: dict[str, dict] = {}
    for symbol in panel():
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


def _ties(row: dict) -> bool:
    parts = sum(row.get(c) or 0 for c in governance._COMPENSATION_COLUMNS if c != "total")
    return row.get("total") is not None and abs(parts - row["total"]) <= 2


def analyse(symbols: dict[str, dict]) -> dict:
    served, refused, no_title, no_rows, matched, unmatched, untagged = {}, [], [], [], [], [], []
    names = titles = 0
    title_names = []
    for symbol, row in symbols.items():
        if "grids" not in row:
            continue
        grid = row["grids"]["executives"]
        if not grid:
            no_title.append(symbol)
            continue
        rows = chain.read("executives", grid, True)
        if not rows:
            no_rows.append(symbol)
            continue
        if not all(map(_ties, rows)):  # la regle 4 : tout ou rien
            refused.append([symbol, len(rows), sum(map(_ties, rows))])
            continue
        served[symbol] = len(rows)
        for entry in rows:
            names += 1
            if (governance._TITLE_LINE.match(entry["name"])
                    or governance._FUNCTION_WORD.search(entry["name"])):
                titles += 1
                title_names.append([symbol, entry["name"]])
        peo = row.get("peo_total_comp")
        if not peo:
            untagged.append(symbol)
            continue
        latest = max(entry["year"] for entry in rows)
        totals = [e["total"] for e in rows if e["year"] == latest]
        (matched if any(abs(t - peo) <= 0.01 * peo for t in totals) else unmatched).append(
            symbol if any(abs(t - peo) <= 0.01 * peo for t in totals)
            else [symbol, latest, peo, max(totals)])
    return {
        "panel": len(symbols),
        "errors": sorted(s for s, r in symbols.items() if "_error" in r),
        "found_today": sum("found_today" in r for r in symbols.values()),
        "no_proxy_or_tree": sum("no_proxy" in r or "no_tree" in r for r in symbols.values()),
        "companies_served": len(served), "rows_served": sum(served.values()),
        "no_title_found": len(no_title), "title_found_no_rows": no_rows,
        "refused_not_tying": refused,
        "C2_matched": len(matched), "C2_unmatched": unmatched, "C2_untagged": untagged,
        "C3_rows": names, "C3_title_names": title_names,
        "control": [[r["name"], r["year"], r["total"]]
                    for r in chain.read("executives",
                                        symbols[CONTROL]["grids"]["executives"], True)]
        if symbols.get(CONTROL, {}).get("grids", {}).get("executives") else None,
        "served": served,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch()
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    result = analyse(json.loads(RAW.read_text(encoding="utf-8"))["symbols"])
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: v for k, v in result.items() if k != "served"},
                                ensure_ascii=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""D191 : les tableaux de paie dont l'en-tete est etale sur plusieurs lignes.

    python -m scripts.measure_entete_etale --fetch vu   # lit la SEC, fige le panel
    python -m scripts.measure_entete_etale --fetch H    # le panel neuf
    python -m scripts.measure_entete_etale              # rejoue les gels

Le gel porte, par societe et par famille vide aujourd'hui, les grilles brutes
candidates. `H` : le panel neuf, lu apres le durcissement. Protocole : docs/phase0/entete-etale.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT, TABLES
from scripts.measure_remuneration_dirigeant import ATTEMPTS
from scripts.measure_salaire_decale import read

PANELS = {"vu": ROOT / "entete-etale-brut.json", "H": ROOT / "entete-etale-neuf-brut.json"}
OUT = ROOT / "entete-etale.json"
CONTROL = "EOG"
NEW_RANKS = 2401, 2700


def install() -> None:
    """La chaine de lecture de l'application, dans son ordre."""
    from edgar.proxy import html_extractor as h

    for step in ("relax_proxy_headers", "read_people_names", "read_own_cells",
                 "read_offset_amounts", "read_rowspan_headers", "read_shifted_years",
                 "read_restricted_units", "read_option_headers", "read_far_table"):
        getattr(governance, step)(h)


def _frozen(but: tuple) -> list[dict]:
    """Les `symbols` de chaque gel, sauf ceux de `but`."""
    out = []
    for path in sorted(ROOT.glob("*-brut.json")):
        frozen = None if path in but else json.loads(path.read_text(encoding="utf-8"))
        if isinstance(frozen, dict) and isinstance(frozen.get("symbols"), dict):
            out.append(frozen["symbols"])
    return out


def panel() -> list[str]:
    """Un tableau absent, ou trouve sans ligne lue, dans tous les gels qui le portent."""
    empty: dict[str, set[str]] = {t: set() for t in TABLES}
    full: dict[str, set[str]] = {t: set() for t in TABLES}
    for symbols in _frozen(tuple(PANELS.values())):
        for symbol, row in symbols.items():
            grids = row.get("grids") if isinstance(row, dict) else None
            for table in TABLES:
                if isinstance(grids, dict) and table in grids and symbol not in full[table]:
                    grid = grids[table]
                    (full if grid and read(table, grid, True) else empty)[table].add(symbol)
    return sorted({CONTROL}.union(*(empty[t] - full[t] for t in TABLES)))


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
    total = statement.peo_total_comp
    row: dict = {
        "filed": str(filing.filing_date), "accession": filing.accession_no,
        "peo_total_comp": None if total is None or total != total else float(total),
        "today": {}, "candidates": {},
    }
    for table, extract in (("executives", h.extract_summary_compensation),
                           ("directors", h.extract_director_compensation)):
        row["today"][table] = len(extract(tree) or [])
        if not row["today"][table]:
            start = time.monotonic()
            words = ("total", "fees", "retainer") if table == "directors" else ("total", "salary")
            row["candidates"][table] = [
                grid for grid in governance._titled_grids(h, tree, table == "directors")
                if (head := " ".join(c for r in grid[:9] for c in r).lower()) and "total" in head
                and any(w in head for w in words[1:])]
            row.setdefault("seconds", {})[table] = round(time.monotonic() - start, 2)
    return row


def _fetch_patiently(symbol: str) -> dict:
    for attempt in range(ATTEMPTS):
        try:
            row = _fetch_one(symbol)
            break
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            row = {"_error": type(exc).__name__}
            time.sleep(5 * (attempt + 1))
    sys.stdout.write(f"{symbol} {row.get('_error', 'lu')}\n")
    sys.stdout.flush()
    return row


def fetch(name: str) -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if name == "H":
        seen = {symbol for symbols in _frozen((PANELS["H"],)) for symbol in symbols}
        cases.FIRST_RANK, cases.LAST_RANK = NEW_RANKS
        symbols = cases._new_panel(seen)
    else:
        symbols = panel()
    sys.stdout.write(f"panel {len(symbols)}\n")
    install()
    with ThreadPoolExecutor(3) as pool:
        rows = dict(zip(symbols, pool.map(_fetch_patiently, symbols)))
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def _served(table: str, candidates: list) -> tuple[list[dict], list | None]:
    """Les lignes que la regle sert, par les fonctions de l'application."""
    for raw in candidates:
        grid = governance._stacked_grid(raw, table == "directors")
        rows = read(table, grid, True) if grid else []
        if governance._stacked_rows_hold(rows, grid, TABLES[table]):
            return rows, grid
    return [], None


def analyse(symbols: dict[str, dict]) -> dict:
    result: dict = {
        "panel": len(symbols),
        "errors": sorted(s for s, r in symbols.items() if "_error" in r),
        "no_proxy_or_tree": sum("no_proxy" in r or "no_tree" in r for r in symbols.values()),
    }
    for table in TABLES:
        empty = {s: r for s, r in symbols.items() if table in r.get("candidates", {})}
        served, refused, matched, unmatched, untagged, titles = {}, [], 0, [], [], []
        for symbol, row in empty.items():
            rows, _ = _served(table, row["candidates"][table])
            if not rows:
                if row["candidates"][table]:
                    refused.append(symbol)
                continue
            served[symbol] = [[governance._NOTE_AFTER_NAME.sub("", r["name"]),
                               *([r["year"]] if "year" in r else []), r["total"]] for r in rows]
            titles += [[symbol, r["name"]] for r in rows
                       if governance._TITLE_LINE.match(r["name"])
                       or governance._FUNCTION_WORD.search(r["name"])
                       or len(r["name"].split()) < 2]
            if table == "executives":
                peo, last = row["peo_total_comp"], max(r["year"] for r in rows)
                if not peo:
                    untagged.append(symbol)
                elif any(abs(r["total"] - peo) <= 0.01 * peo for r in rows if r["year"] == last):
                    matched += 1
                else:
                    unmatched.append([symbol, last, peo, max(r["total"] for r in rows
                                                             if r["year"] == last)])
        result[table] = {
            "empty_today": len(empty), "companies_served": len(served),
            "rows_served": sum(map(len, served.values())),
            "candidate_refused": refused, "C3_names": titles,
            "seconds_max": max((r["seconds"][table] for r in empty.values()), default=None),
            **({"C2_matched": matched, "C2_unmatched": unmatched, "C2_untagged": untagged}
               if table == "executives" else {}),
            "served": served,
        }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", choices=tuple(PANELS))
    args = parser.parse_args(argv)
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(args.fetch)
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        PANELS[args.fetch].write_text(
            json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    result = {name: analyse(json.loads(path.read_text(encoding="utf-8"))["symbols"])
              for name, path in PANELS.items() if path.exists()}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(
        {p: {k: ({a: b for a, b in v.items() if a != "served"} if isinstance(v, dict) else v)
             for k, v in r.items()} for p, r in result.items()}, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

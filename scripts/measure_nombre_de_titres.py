"""D210-5 : un nombre de titres servi comme des dollars, ou qui fait refuser le tableau (ATOS, GLPI).

    python -m scripts.measure_nombre_de_titres --fetch neuf     # lit la SEC, fige un panel
    python -m scripts.measure_nombre_de_titres --fetch neuf_2
    python -m scripts.measure_nombre_de_titres           # rejoue les gels, analyse le panel neuf

Chaque tableau est lu deux fois, avec la chaine d'avant le lot (`BEFORE`) et la courante.
`neuf` est cherche par la forme (recherche plein texte de la SEC) ; `neuf_2` est fait des
tableaux servis qu'aucun gel ne porte. Protocole : docs/phase0/nombre-de-titres.md.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import lxml.html

from app.services import governance
from scripts import measure_administrateurs_restants as restants
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = {"neuf": ROOT / "nombre-de-titres-brut.json", "neuf_2": ROOT / "nombre-de-titres-neuf-2-brut.json"}
OUT = ROOT / "nombre-de-titres.json"
BEFORE = "fbb50602"
CONTROL = ("ATOS", "VTVT", "GLPI", "RGR")
COLUMNS = governance._DIRECTOR_COLUMNS
PHRASES = ("Option Awards Outstanding", "Stock Awards Outstanding", "Outstanding Option Awards",
           "Number of Shares Underlying Stock Awards", "Number of Stock Awards",
           "Number of Option Awards", "Unvested Stock Awards", "Total Director Compensation")
SINCE, UNTIL = "2025-12-17", "2026-12-16"
PER_PHRASE = 30  # societes neuves par phrase
_COUNT = re.compile(r"#|\bnumber\s*of\b|outstanding|unvested|\bheld\b", re.I)


def _chains() -> tuple:
    base.BEFORE = BEFORE
    old, steps = base._governance_before(), list(base.CHAIN)
    base.CHAIN[:] = [s for s in steps if hasattr(old, s)]  # l'etape de ce lot n'y est pas
    before = base._extractor(old)
    base.CHAIN[:] = steps
    return before, base._extractor(governance)


def _page(grid: list[list[str]]):
    rows = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in grid)
    return lxml.html.fromstring(
        f"<html><body><p>Director Compensation Table</p><table>{rows}</table></body></html>")


def _rows(extractor, page) -> list[dict]:
    return base._rows(extractor.extract_director_compensation(page))


def _ties(row: dict) -> bool:
    return row["total"] is not None and abs(
        sum(row[c] or 0 for c in COLUMNS if c != "total") - row["total"]) <= 2


def compare(old: list[dict], new: list[dict]) -> dict | None:
    """Ce qui change, ou `None`."""
    if old == new:
        return None
    now = {r["name"]: r for r in new}
    return {
        "rows": [len(old), len(new)],
        "tying": [sum(map(_ties, old)), sum(map(_ties, new))],
        "moved": [[r["name"], c, r[c], now.get(r["name"], {}).get(c)] for r in old for c in COLUMNS
                  if r[c] is not None and now.get(r["name"], {}).get(c) != r[c]],
        "after": new,
    }


def replay(chains: tuple) -> dict:
    """Les grilles d'administrateurs gelees, puis les panels de D210."""
    grids = [(s, g) for s, t, g in base.cases._seen() if t == "directors"]
    changed = {}
    for symbol, grid in grids:
        page = _page(grid)
        if found := compare(*(_rows(c, page) for c in chains)):
            changed[symbol] = found
    result: dict = {"gels": {"grids": len(grids), "changed": changed}}
    for panel in ("vu", *restants.RANKS):
        rows = json.loads(restants._raw(panel).read_text(encoding="utf-8"))["symbols"]
        changed = {}
        for symbol, row in rows.items():
            if not row.get("tables"):
                continue
            page = lxml.html.fromstring(
                "<html><body>" + "".join(row["tables"]) + "</body></html>")
            if found := compare(*(_rows(c, page) for c in chains)):
                changed[symbol] = found
        result[f"D210 {panel}"] = {"circulars": len(rows), "changed": changed}
    return result


def _get(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
    for attempt in range(ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except OSError:
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(5 * (attempt + 1))


def new_panel() -> list[str]:
    """Les societes dont une circulaire ecrit une des phrases, jamais gelees ni relues."""
    table = _get("https://www.sec.gov/files/company_tickers.json")
    tickers: dict[int, str] = {}
    for key in sorted(table, key=int):
        tickers.setdefault(table[key]["cik_str"], table[key]["ticker"])
    seen = {s for path in ROOT.glob("*.json") for s in base.cases._grids(path)}
    for panel in ("vu", *restants.RANKS):
        seen |= set(json.loads(restants._raw(panel).read_text(encoding="utf-8"))["symbols"])
    for path in ROOT.glob("*-brut.json"):
        frozen = json.loads(path.read_text(encoding="utf-8"))
        panels = frozen.get("panels") if isinstance(frozen, dict) else None
        if isinstance(panels, dict):
            seen |= {s for rows in panels.values() if isinstance(rows, dict) for s in rows}
    found: dict[str, None] = {}
    for phrase in PHRASES:
        fresh: dict[str, None] = {}
        for start in (0, 100, 200, 300):
            query = urllib.parse.urlencode({
                "q": f'"{phrase}"', "forms": "DEF 14A", "dateRange": "custom",
                "startdt": SINCE, "enddt": UNTIL, "from": start})
            hits = _get(f"https://efts.sec.gov/LATEST/search-index?{query}")["hits"]["hits"]
            for hit in hits:
                for cik in hit["_source"]["ciks"]:
                    symbol = tickers.get(int(cik))
                    if symbol and symbol not in seen and symbol not in found:
                        fresh[symbol] = None
            time.sleep(0.5)
            if len(fresh) >= PER_PHRASE or len(hits) < 100:
                break
        found |= dict.fromkeys(list(fresh)[:PER_PHRASE])
    return list(found)


def served_panel() -> list[str]:
    """Les societes dont un lot precedent servait les administrateurs sans geler leur tableau."""
    frozen: set[str] = set()
    for path in ROOT.glob("*.json"):
        frozen |= {s for s, tables in base.cases._grids(path).items() if "directors" in tables}
    served: set[str] = set()
    for path in ROOT.glob("*-brut.json"):
        if path in RAW.values():
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        panels = raw.get("panels") if isinstance(raw, dict) else None
        for rows in panels.values() if isinstance(panels, dict) else ():
            served |= {s for s, r in rows.items() if isinstance(r, dict)
                       and isinstance(r.get("directors"), dict) and r["directors"].get("after")}
    for panel in ("vu", *restants.RANKS):
        rows = json.loads(restants._raw(panel).read_text(encoding="utf-8"))["symbols"]
        served |= {s for s, r in rows.items() if r.get("served")}
    first = json.loads(RAW["neuf"].read_text(encoding="utf-8"))["symbols"]
    return sorted(served - frozen - first.keys())


def _fetch_one(symbol: str, chains: tuple) -> dict:
    from edgar import Company

    filings = Company(symbol).get_filings(form="DEF 14A", amendments=False)
    filing = filings.latest(1) if filings is not None and len(filings) else None
    if filing is None:
        return {"no_proxy": True}
    tree = filing.obj()._html_tree
    read, seconds = [], []
    for chain in chains:
        started = time.perf_counter()
        read.append(_rows(chain, tree))
        seconds.append(round(time.perf_counter() - started, 2))
    old, new = read
    kept: list = []
    for table in tree.iter("table"):
        if any(a in kept for a in table.iterancestors("table")):
            continue
        grid = chains[1]._extract_table_grid(table)
        head = " ".join(c for r in grid[:restants.HEAD_ROWS] for c in r)
        if restants._fee_table(grid) and _COUNT.search(head):
            kept.append(table)
    return {"filed": str(filing.filing_date), "accession": filing.accession_no,
            "before": old, "after": new, "seconds": seconds, "tables": [restants._markup(t) for t in kept]}


def fetch(panel: str) -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    chains = _chains()

    def one(symbol: str) -> dict:
        for attempt in range(ATTEMPTS):
            try:
                return _fetch_one(symbol, chains)
            except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                row = {"_error": type(exc).__name__}
                time.sleep(5 * (attempt + 1))
        return row

    symbols = [*CONTROL, *new_panel()] if panel == "neuf" else served_panel()
    with ThreadPoolExecutor(3) as pool:
        rows = dict(zip(symbols, pool.map(one, symbols)))
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def analyse(rows: dict[str, dict]) -> dict:
    read = {s: r for s, r in rows.items() if "after" in r}
    counted = {s: r for s, r in read.items() if r["tables"]}
    return {
        "circulars": len(rows), "errors": sorted(s for s, r in rows.items() if "_error" in r),
        "read": len(read), "served": [sum(bool(r[k]) for r in read.values()) for k in ("before", "after")],
        "with_count_table": len(counted),
        "count_table_not_served": sorted(s for s, r in counted.items() if not r["after"]),
        "slowest_seconds": max((r["seconds"] for r in read.values() if "seconds" in r),
                               key=lambda s: s[1] - s[0], default=None),
        "changed": {s: c for s, r in read.items() if (c := compare(r["before"], r["after"]))},
        "rows_above_total": [
            [s, r["name"], r["total"]] for s, row in counted.items() for r in row["after"]
            if r["total"] and not _ties(r)],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", choices=tuple(RAW))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        path = RAW[args.fetch]
        if path.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(args.fetch)
        rows = raw["symbols"].values()
        if sum("_error" in r for r in rows) > len(rows) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                        encoding="utf-8")
        sys.stdout.write(f"{len(rows)} circulaires\n")
        return 0
    result = replay(_chains())
    for panel, path in RAW.items():
        if path.exists():
            rows = json.loads(path.read_text(encoding="utf-8"))["symbols"]
            if panel == "neuf":
                result["controle"] = {s: rows[s] for s in CONTROL}
            result[panel] = analyse({s: r for s, r in rows.items() if s not in CONTROL})
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

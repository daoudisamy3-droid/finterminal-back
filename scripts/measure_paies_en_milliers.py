"""D200 : une paie publiee en milliers de dollars est servie en dollars.

    python -m scripts.measure_paies_en_milliers --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_paies_en_milliers           # rejoue la regle sur le gel

Protocole et criteres : docs/phase0/paies-en-milliers.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS
from scripts.measure_tableau_de_cibles import _extractor, _rows

RAW = ROOT / "paies-en-milliers-brut.json"
OUT = ROOT / "paies-en-milliers.json"
CONTROL = {"ENTX": ["executives"], "EPRT": ["directors", "executives"],
           "FF": ["executives"], "INRE": ["directors"]}
UNCHANGED = ("PTBS", "ACBT", "HGV", "LILA", "YARW", "DKNG", "ALH")
QUERIES = {
    "neuf": '"summary compensation table" "dollar amounts in thousands"',
    "neuf_2": '"summary compensation table" "in thousands"',  # le premier ne rend que 3 titres
}
NEW_MAX = 120
SMALL = 20_000
SEARCH = "https://efts.sec.gov/LATEST/search-index"
TABLES = {"executives": "extract_summary_compensation", "directors": "extract_director_compensation"}


def _new_panel(query: str, skip: set[str]) -> dict:
    seen = skip | {s for path in ROOT.glob("*.json") if path != RAW for s in cases._grids(path)}
    tickers: dict[str, None] = {}
    total = None
    for start in range(0, 1000, 100):
        params = {"q": query, "forms": "DEF 14A", "dateRange": "custom",
                  "startdt": "2026-01-01", "enddt": "2026-12-15", "from": start}
        request = urllib.request.Request(f"{SEARCH}?{urllib.parse.urlencode(params)}",
                                         headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
        with urllib.request.urlopen(request, timeout=60) as response:
            hits = json.load(response)["hits"]
        total = hits["total"]["value"]
        for hit in hits["hits"]:
            found = re.search(r"\(([A-Z][A-Z.-]*)[,)]", hit["_source"]["display_names"][0])
            if found and found[1] not in seen:
                tickers.setdefault(found[1])
        if start + 100 >= total or not hits["hits"]:
            break
        time.sleep(0.5)
    return {"hits": total, "unseen": len(tickers), "symbols": list(tickers)[:NEW_MAX]}


def _fetch_one(symbol: str, extractor) -> dict:
    from edgar import Company

    filing = Company(symbol).get_filings(form="DEF 14A", amendments=False)
    filing = filing.latest(1) if filing is not None and len(filing) else None
    if filing is None:
        return {"no_proxy": True}
    statement = filing.obj()
    tree = statement._html_tree
    tables = {t: _rows(getattr(extractor, name)(tree)) for t, name in TABLES.items()}
    frame = statement._facts_dataframe
    facts = [] if frame is None else frame.to_dict("records")
    started = time.perf_counter()
    flat = re.sub(r"\s+", " ", tree.text_content())
    names = {r["name"] for rows in tables.values() for r in rows if r.get("name")}
    # Tout ce que R2 peut lire, et rien d'autre : l'unite et les 1 000 caracteres suivants.
    windows = [flat[max(0, m.start() - 200):m.end() + governance._UNIT_REACH]
               for m in governance._IN_THOUSANDS.finditer(flat)]
    return {
        "filed": str(filing.filing_date), "accession": filing.accession_no, "tables": tables,
        "tagged": governance.tagged_peo_totals(governance.build_peo_years(facts)),
        "units": len(windows), "seconds": round(time.perf_counter() - started, 3),
        "windows": [w for w in windows if any(n in w for n in names)],
    }


def fetch(raw: dict) -> dict:
    """Complete le gel : un panel deja fige ne se relit pas."""
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    extractor = _extractor(governance)
    frozen = raw.setdefault("panels", {})
    searches = raw.setdefault("search", {})
    for panel in ("vu", *QUERIES):
        if panel in frozen:
            continue
        symbols = [*CONTROL, *UNCHANGED]
        if panel in QUERIES:
            new = _new_panel(QUERIES[panel], {s for rows in frozen.values() for s in rows})
            symbols = new.pop("symbols")
            searches[panel] = {"query": QUERIES[panel], **new}
        rows = frozen[panel] = {}
        for symbol in symbols:
            for attempt in range(ATTEMPTS):
                try:
                    rows[symbol] = _fetch_one(symbol, extractor)
                    break
                except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                    rows[symbol] = {"_error": type(exc).__name__}
                    time.sleep(5 * (attempt + 1))
            sys.stdout.write(f"{panel} {symbol} {rows[symbol].get('_error', 'lu')}\n")
            sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "search": searches, "panels": frozen}


def served(row: dict, table: str) -> tuple[list[dict], bool]:
    build = (governance.build_compensation_rows if table == "executives"
             else governance.build_director_rows)
    rows, _ = build(row["tables"][table])
    # Deux fenetres ne doivent pas se prolonger l'une l'autre.
    text = (" " * 5 + "|" * governance._UNIT_REACH).join(row["windows"])
    tagged = row["tagged"] if table == "executives" else ()
    return rows, governance.published_in_thousands(rows, text, tagged)


def analyse(rows: dict[str, dict]) -> dict:
    read = {s: r for s, r in rows.items() if "tables" in r}
    converted, small = {}, {}
    for symbol, row in read.items():
        for table in TABLES:
            lines, thousands = served(row, table)
            totals = [r["total"] for r in lines if r["total"]]
            if thousands:
                tags = {t for t in row["tagged"]} if table == "executives" else set()
                converted[f"{symbol} {table}"] = {
                    "totals": totals[:4],
                    "tagged": any(abs(t * 1000 - tag) < 1000 for t in totals for tag in tags)}
            elif totals and max(totals) < SMALL:
                small[f"{symbol} {table}"] = totals[:4]
    return {
        "titles": len(rows), "errors": sorted(s for s, r in rows.items() if "_error" in r),
        "no_proxy": sum("no_proxy" in r for r in rows.values()), "read": len(read),
        "with_rows": {t: sum(bool(r["tables"][t]) for r in read.values()) for t in TABLES},
        "slowest_seconds": max((r["seconds"] for r in read.values()), default=None),
        "converted": converted, "C3_small_not_converted": small,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(json.loads(RAW.read_text(encoding="utf-8")) if RAW.exists() else {})
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    result = {"search": raw["search"], **{p: analyse(rows) for p, rows in raw["panels"].items()}}
    expected = {f"{s} {t}" for s, tables in CONTROL.items() for t in tables}
    result["C0_C1_pass"] = set(result["vu"]["converted"]) == expected
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

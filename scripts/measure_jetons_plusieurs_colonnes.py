"""D208-5 : deux colonnes de jetons d'administrateurs, une seule servie (JBHT, Citigroup).

    python -m scripts.measure_jetons_plusieurs_colonnes --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_jetons_plusieurs_colonnes           # rejoue les gels, analyse les panels

Chaque tableau est lu deux fois, avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D210-5. Protocole : docs/phase0/jetons-plusieurs-colonnes.md.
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

from scripts import measure_nombre_de_titres as counts
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAWS = (ROOT / "jetons-plusieurs-colonnes-brut.json", ROOT / "jetons-plusieurs-colonnes-brut-2.json")
OUT = ROOT / "jetons-plusieurs-colonnes.json"
BEFORE = "40b86723"
# Les neuf societes des gels, SDOT (milliers), puis des tableaux deja justes, dont les titres detenus ou suivis.
CONTROL = ("JBHT", "C", "DLTH", "WTBA", "FBK", "GTE", "CBNA", "WSBF", "HL", "SDOT")
UNCHANGED = ("NESR", "CMMB", "JPM", "JNJ", "ARR", "ULH", "KRMD", "VSTS", "CUZ", "EOG", "CRWD", "TMDX",
             "TTAN", "ADBE", "PODD", "RS", "MPWR")
PHRASES = ("Fees Earned or Paid in Stock", "Fees Paid in Stock", "Fees Earned in Stock", "Stock Retainer",
           "Equity Retainer", "Other Fees Earned or Paid in Cash", "Committee Fees Earned or Paid in Cash",
           "Bank Fees Earned", "Fees Earned or Paid in Shares")
SECOND = ("Fees Elected to be Paid in Stock", "Fees Paid in Shares", "Cash Retainer Paid in Stock",
          "Fees Taken in Stock", "Retainer Paid in Stock", "Meeting Fees Paid in Cash", *PHRASES)
YEARS = (("2025-06-17", "2026-12-17"), ("2022-06-17", "2025-06-16"))


def panels(second: bool) -> dict[str, list[str]]:
    """`hors_total` : servies a cote de leur total a D210-5. `neuf` : la forme, jamais gelee ni relue.

    `neuf_2` et `juste_2` (une societe sur douze de celles que D210-5 servait sur leur total)
    jugent la regle retouchee apres lecture du premier relevé (CVS).
    """
    read: dict[str, dict] = {}
    for path in counts.RAW.values():
        read |= json.loads(path.read_text(encoding="utf-8"))["symbols"]
    off = sorted(s for s, r in read.items()
                 if any(row["total"] and not counts._ties(row) for row in r.get("after", ())))
    counts.PHRASES = SECOND if second else PHRASES
    counts.SINCE, counts.UNTIL = YEARS[second]
    known = {*read, *CONTROL, *UNCHANGED}
    if second:
        first = json.loads(RAWS[0].read_text(encoding="utf-8"))["panels"]
        known |= {s for rows in first.values() for s in rows}
        right = sorted(s for s, r in read.items() if r.get("after") and s not in off)
        return {"controle_2": [*CONTROL, "CVS", "A", "FMCB"], "inchange_2": list(UNCHANGED),
                "juste_2": right[::12], "neuf_2": [s for s in counts.new_panel() if s not in known]}
    return {"controle": list(CONTROL), "inchange": list(UNCHANGED), "hors_total": off,
            "neuf": [s for s in counts.new_panel() if s not in known]}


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
        read.append(counts._rows(chain, tree))
        seconds.append(round(time.perf_counter() - started, 2))
    classify = chains[1]._classify_dir_comp_column
    several = []
    for table in tree.iter("table"):
        grid = chains[1]._extract_table_grid(table)
        if any(sum(classify(c) == "fees_earned" for c in row) > 1 for row in grid[:6]) and len(grid) < 60:
            several.append([[" ".join(c.split()) for c in row if c.strip()] for row in grid])
    return {"filed": str(filing.filing_date), "accession": filing.accession_no,
            "before": read[0], "after": read[1], "seconds": seconds, "grids": several[:3]}


def fetch(second: bool) -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    chains = counts._chains()

    def one(symbol: str) -> dict:
        for attempt in range(ATTEMPTS):
            try:
                return _fetch_one(symbol, chains)
            except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                row = {"_error": type(exc).__name__}
                time.sleep(5 * (attempt + 1))
        return row

    with ThreadPoolExecutor(3) as pool:
        return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "panels": {panel: dict(zip(symbols, pool.map(one, symbols)))
                           for panel, symbols in panels(second).items()}}


def analyse(rows: dict[str, dict]) -> dict:
    read = {s: r for s, r in rows.items() if "after" in r}
    return {
        "circulars": len(rows), "errors": sorted(s for s, r in rows.items() if "_error" in r),
        "read": len(read), "served": [sum(bool(r[k]) for r in read.values()) for k in ("before", "after")],
        "several_fee_columns": sorted(s for s, r in read.items() if r["grids"]),
        "off_total": {s: n for s, r in read.items()
                      if (n := sum(bool(x["total"]) and not counts._ties(x) for x in r["after"]))},
        "slowest_seconds": max((r["seconds"] for r in read.values()), key=lambda s: s[1] - s[0], default=None),
        "changed": {s: c for s, r in read.items() if (c := counts.compare(r["before"], r["after"]))},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    counts.BEFORE = BEFORE
    if args.fetch:
        target = next((p for p in RAWS if not p.exists()), None)
        if target is None:  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(target == RAWS[1])
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4 for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        target.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    result = counts.replay(counts._chains())
    result |= {panel: analyse(rows) for path in RAWS if path.exists()
               for panel, rows in json.loads(path.read_text(encoding="utf-8"))["panels"].items()}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

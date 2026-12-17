"""D210-6 : les administrateurs servis sous leur total (SCHW, CRH, MSEX).

    python -m scripts.measure_administrateurs_sous_total --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_administrateurs_sous_total           # rejoue les gels, analyse les panels

Chaque tableau est lu deux fois, avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D210-5 et D208-5. Protocole : docs/phase0/administrateurs-sous-total.md.
"""

from __future__ import annotations

import json
import sys
import time

from scripts import measure_administrateurs_restants as restants
from scripts import measure_jetons_plusieurs_colonnes as fees
from scripts import measure_nombre_de_titres as counts
from scripts.measure_actions_administrateurs import ROOT

NAMED = ("SCHW", "MSEX", "CRH", "PODD", "EXC", "AMN", "BRX", "RPRX", "CDP", "MAMO", "AR", "BLK", "MRSH", "SO",
         "WOLF", "FLZH", "LQDT", "MDT", "SQFT", "SDOT")
PHRASES = ("Fees Deferred into Restricted Stock Units", "Fees Deferred into Stock", "Retainer Deferred",
           "Cash Fees Deferred", "Common Stock Compensation", "Share Awards", "Annual Cash Retainer Fees",
           "Committee Chair Fees")


def panels(_second: bool) -> dict[str, list[str]]:
    read: dict[str, dict] = {}
    for path in counts.RAW.values():
        read |= json.loads(path.read_text(encoding="utf-8"))["symbols"]
    right = sorted(s for s, r in read.items() if r.get("after") and not any(
        row["total"] and not counts._ties(row) for row in r["after"]))
    counts.PHRASES = PHRASES
    known = {*read, *NAMED, *fees.UNCHANGED}
    return {"controle": [*NAMED, *(s for s in fees.UNCHANGED if s not in NAMED)], "juste": right[6::12],
            "neuf": [s for s in counts.new_panel() if s not in known]}


def fetch_one(symbol: str, chains: tuple) -> dict:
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
    grids: list = []
    if read[0] != read[1] or any(r["total"] and not counts._ties(r) for r in read[1]):
        totals = {f"{r['total']:,.0f}" for r in read[1] if r["total"]}
        for table in tree.iter("table"):
            grid = chains[1]._extract_table_grid(table)
            if len(grid) < 60 and restants._fee_table(grid) and any(
                    t in c for row in grid for c in row for t in totals):
                grids.append([[" ".join(c.split()) for c in row if c.strip()] for row in grid])
    return {"filed": str(filing.filing_date), "accession": filing.accession_no,
            "before": read[0], "after": read[1], "seconds": seconds, "grids": grids[:2]}


if __name__ == "__main__":
    fees.RAWS = (ROOT / "administrateurs-sous-total-brut.json",)
    fees.OUT = ROOT / "administrateurs-sous-total.json"
    fees.BEFORE = "006fd6a1"
    fees.panels, fees._fetch_one = panels, fetch_one
    sys.exit(fees.main())

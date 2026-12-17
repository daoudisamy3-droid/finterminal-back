"""D216 : une paie totale servie plus basse que le salaire (CINF, AROW, HY).

    python -m scripts.measure_total_sous_salaire --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_total_sous_salaire           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue deux fois, avec la chaine d'avant le lot (`BEFORE`) et la
courante. Protocole : docs/phase0/total-sous-salaire.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

from app.services import governance
from scripts import measure_exercice_dans_le_nom as named
from scripts import measure_exercices_omis as omis
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "total-sous-salaire-brut.json"
OUT = ROOT / "total-sous-salaire.json"
BEFORE = "aa87b515"
CONTROL = ("CINF", "AROW", "HY", "ASAN", "SCI", "ENPH", "PI", "ARLP", "SCIA")
PUBLISHED = ("WLKP", "ONMD", "HWM")  # le total bas est celui que l'emetteur imprime
PHRASES = ("Total Compen sation", "Other Compen sation")  # la coupure de CINF et d'AROW
SINCE, UNTIL = "2025-12-17", "2026-12-16"
COLUMNS = governance._COMPENSATION_COLUMNS


def low(row: dict) -> bool:
    return row["total"] is not None and any(
        (row[c] or 0) > row["total"] + 2 for c in COLUMNS if c != "total")


def _hyphenated() -> set[int]:
    """Les societes dont une circulaire coupe le mot, par la recherche plein texte de la SEC."""
    found: set[int] = set()
    for phrase in PHRASES:
        for start in (0, 100, 200, 300):
            query = urllib.parse.urlencode({
                "q": f'"{phrase}"', "forms": "DEF 14A", "dateRange": "custom",
                "startdt": SINCE, "enddt": UNTIL, "from": start})
            request = urllib.request.Request(
                f"https://efts.sec.gov/LATEST/search-index?{query}",
                headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
            with urllib.request.urlopen(request, timeout=60) as response:
                hits = json.load(response)["hits"]["hits"]
            found |= {int(cik) for hit in hits for cik in hit["_source"]["ciks"]}
            time.sleep(0.5)
            if len(hits) < 100:
                break
    return found


def panels() -> dict[str, list[str]]:
    """`forme` : le mot coupe, societe jamais gelee. `neuf` : la suite du panel de D203-4."""
    read = {s for path in (omis.RAW, named.RAW)
            for rows in json.loads(path.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    known = (*CONTROL, *PUBLISHED, *named.WITNESSES)
    chosen = omis.panels(known, read)
    request = urllib.request.Request("https://www.sec.gov/files/company_tickers.json",
                                     headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
    with urllib.request.urlopen(request, timeout=60) as response:
        table = json.load(response)
    tickers: dict[int, str] = {}
    for key in sorted(table, key=int):
        tickers.setdefault(table[key]["cik_str"], table[key]["ticker"])
    frozen = {s for s, t, _ in omis.base.cases._seen() if t == "executives"}
    form = sorted({tickers[c] for c in _hyphenated() if c in tickers} - frozen - set(known))
    return {"vu": chosen["vu"], "forme": form, "neuf": [s for s in chosen["neuf"] if s not in form]}


def replay() -> dict:
    """Les grilles de paie gelees, avant et apres."""
    omis.base.BEFORE = BEFORE
    chains = [omis.base._extractor(m) for m in (omis.base._governance_before(), governance)]
    grids = [(s, g) for s, t, g in omis.base.cases._seen() if t == "executives"]
    changed, still = {}, {}
    for symbol, grid in grids:
        tree = omis._page(grid)
        old, new = (omis.base._rows(c.extract_summary_compensation(tree)) for c in chains)
        if old != new:
            changed[symbol] = {"rows": [len(old), len(new)], "low": [sum(map(low, old)), sum(map(low, new))],
                               "off_total": sum(map(omis._off_total, new)), "after": new}
        if any(map(low, new)):
            still[symbol] = [[r["name"], r["year"], r["total"]] for r in new if low(r)]
    return {"grids": len(grids), "changed": changed, "still_low": still}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    omis.BEFORE = BEFORE
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = omis.fetch(panels())
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    result: dict = {"gel": replay()}
    if RAW.exists():
        for panel, rows in json.loads(RAW.read_text(encoding="utf-8"))["panels"].items():
            result[panel] = omis.base.analyse(rows)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

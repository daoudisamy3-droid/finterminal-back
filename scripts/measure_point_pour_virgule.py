"""D203-23 : un montant imprime avec un point a la place de la virgule (SYBT « 71.400 »).

    python -m scripts.measure_point_pour_virgule --panel       # fixe la liste des circulaires
    python -m scripts.measure_point_pour_virgule --fetch 0/4   # lit une part a la SEC
    python -m scripts.measure_point_pour_virgule               # reunit les parts, rejoue les gels, analyse

Les parts sont independantes et se lancent en parallele, quatre au plus (la SEC limite a dix requetes par seconde).

Les deux chaines ne sont rejouees que la ou une case a cette forme : ailleurs rien ne peut
differer. Protocole : docs/phase0/point-pour-virgule.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import lxml.html

from app.services import governance
from scripts import measure_exercices_omis as omis
from scripts import measure_nombre_de_titres as counts
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get
from scripts.measure_tableau_annonce import search

RAW = ROOT / "point-pour-virgule-brut.json"
LIST = ROOT / "point-pour-virgule-panel.json"
PARTS = ROOT.parent.parent / "mesures" / "d20323_parts"
OUT = ROOT / "point-pour-virgule.json"
BEFORE = "2aa63132"
QUERY = '"Fees Earned or Paid in Cash" "Summary Compensation Table"'
WEEKS = [date(2025, 3, 3) + timedelta(days=7 * i) for i in range(13)]
PANEL = 600
_WRITTEN = re.compile(rb">[\s$]*[1-9]\d{0,2}\.\d{3}\s*<")  # tri rapide, avant de lire la page
READERS = {"executives": ("extract_summary_compensation", governance._COMPENSATION_COLUMNS),
           "directors": ("extract_director_compensation", governance._DIRECTOR_COLUMNS)}


def chains() -> tuple[Any, Any]:
    base.BEFORE = BEFORE
    return base._extractor(base._governance_before()), base._extractor(governance)


def touched(grid: list[list[str]]) -> list[list[str]]:
    """Les lignes que la regle recrit, telles qu'imprimees."""
    return [[c for c in row if c.strip()] for row in grid if governance._with_typed_commas(row) != row]


def off(row: dict, columns: tuple[str, ...]) -> float | None:
    if row["total"] is None:
        return None
    return round(sum(row[c] or 0 for c in columns if c != "total") - row["total"], 2)


def compare(both: tuple[Any, Any], page: Any, kind: str) -> list | None:
    """Les lignes servies qui changent : avant, apres, et l'ecart au total de chacune."""
    name, columns = READERS[kind]
    old, new = (base._rows(getattr(chain, name)(page)) for chain in both)
    if old == new:
        return None
    return [{side: [{k: v for k, v in r.items() if v is not None} | {"off": off(r, columns)}
                    for r in rows if r not in other]
             for side, rows, other in (("before", old, new), ("after", new, old))}, [len(old), len(new)]]


def replay(both: tuple[Any, Any]) -> dict:
    result: dict = {"grids": 0, "changed": {}}
    for symbol, kind, grid in base.cases._seen():
        result["grids"] += 1
        if not touched(grid):
            continue
        page = omis._page(grid) if kind == "executives" else counts._page(grid)
        result["changed"][f"{symbol} {kind}"] = {"printed": touched(grid), "served": compare(both, page, kind)}
    return result


def panel() -> list[dict]:
    """Une circulaire par societe, dans l'ordre des semaines, prises a tour de role."""
    weeks = [search(QUERY, str(day), str(day + timedelta(days=6))) for day in WEEKS]
    chosen: dict[int, dict] = {}
    for rank in range(max(map(len, weeks))):
        for hits in weeks:
            if rank < len(hits) and len(chosen) < PANEL:
                accession, document = hits[rank]["_id"].split(":", 1)
                source = hits[rank]["_source"]
                if document.endswith(("htm", "html")):
                    chosen.setdefault(int(source["ciks"][0]), {
                        "cik": int(source["ciks"][0]), "name": source["display_names"][0],
                        "filed": source["file_date"], "accession": accession, "document": document})
    return list(chosen.values())


def fetch(part: int, parts: int) -> list[dict]:
    both = chains()
    # La grille telle qu'imprimee, sans la regle.
    plain = base.importlib.util.find_spec("edgar.proxy.html_extractor")
    printed = base.importlib.util.module_from_spec(plain)
    plain.loader.exec_module(printed)

    def download(row: dict) -> tuple[dict, bytes]:
        try:
            body = get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                       f"{row['accession'].replace('-', '')}/{row['document']}")
        except OSError as e:  # la cause est figee avec la societe
            return row | {"_error": f"{type(e).__name__} {getattr(e, 'code', '')}".strip()}, b""
        return row, body if _WRITTEN.search(body) else b""

    companies = []
    mine = json.loads(LIST.read_text(encoding="utf-8"))[part::parts]
    with ThreadPoolExecutor(2) as web:
        for row, body in web.map(download, mine):
            if body:
                tree = lxml.html.fromstring(body)
                row["printed"] = [r for table in tree.iter("table")
                                  for r in touched(printed._extract_table_grid(table))]
                if row["printed"]:
                    row["served"] = {kind: compare(both, tree, kind) for kind in READERS}
            companies.append(row)
    return companies


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", action="store_true")
    parser.add_argument("--fetch")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if (args.panel or args.fetch) and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
    if args.panel:
        if not LIST.exists():  # une liste fixee ne se refait pas
            LIST.write_text(json.dumps(panel(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    if args.fetch:
        part, parts = map(int, args.fetch.split("/"))
        PARTS.mkdir(parents=True, exist_ok=True)
        found = fetch(part, parts)
        (PARTS / f"fetch-{part}.json").write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
        sys.stdout.write(f"part {args.fetch} : {len(found)} circulaires, {sum('_error' in r for r in found)} en erreur\n")
        return 0
    if not RAW.exists() and LIST.exists():
        companies = [r for p in sorted(PARTS.glob("fetch-*.json")) for r in json.loads(p.read_text(encoding="utf-8"))]
        wanted = len(json.loads(LIST.read_text(encoding="utf-8")))
        if len(companies) != wanted or sum("_error" in r for r in companies) > wanted // 20:
            sys.stdout.write("panel incomplet ou illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps({"read_at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "companies": companies},
                                  ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    result: dict = {"gel": replay(chains())}
    if RAW.exists():
        companies = json.loads(RAW.read_text(encoding="utf-8"))["companies"]
        hits = [c for c in companies if c.get("printed")]
        result["panel"] = {
            "circulars": len(companies), "errors": [[c["name"], c["_error"]] for c in companies if "_error" in c],
            "with_such_a_cell": len(hits),
            "changed": [c for c in hits if any(c["served"].values())],
            "not_served": [[c["name"], c["printed"][:4]] for c in hits if not any(c["served"].values())]}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

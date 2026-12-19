"""D210-11 : « Director (Class II) » servi a la place de Ross Taylor (QTI, iSpecimen).

    python -m scripts.measure_fonction_sous_le_nom --panel      # fixe la liste du panel cible, une fois
    python -m scripts.measure_fonction_sous_le_nom --download   # en garde les pages, une fois
    python -m scripts.measure_fonction_sous_le_nom              # lit tout, ecrit docs/

« Avant » est la meme chaine, `_names_above_functions` rendant `None`. Une circulaire dont aucun tableau n'a la forme
sort identique par construction : seules les autres passent par les deux chaines. Protocole et criteres :
docs/phase0/fonction-sous-le-nom.md.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
import urllib.parse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from typing import Any

import lxml.html

from app.services import governance
from scripts import measure_administrateurs_derniers_vides as board
from scripts import measure_administrateurs_deux_exercices as years
from scripts import measure_nombre_de_titres as counts
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

OUT = ROOT / "fonction-sous-le-nom.json"
LIST = ROOT / "fonction-sous-le-nom-panel.json"
MESURES = ROOT.parent.parent / "mesures"
DISK = (MESURES / "d20328_neuf", MESURES / "d20328_pages")
CIBLE = MESURES / "d21011_pages"
PHRASES = ("Name and Position Fees Earned", "Name and Principal Position Fees Earned")
FILED = (2021, 2022, 2023, 2024, 2025)
PER_QUERY = 50
SISTERS = (1844505, 1558569)  # QTI, iSpecimen : leurs autres circulaires
WORKERS = 6


def panel() -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    seen = {p.name.split(".")[0] for folder in (*years.PAGES.values(), *DISK) for p in folder.iterdir()}
    for year in FILED:
        for phrase in PHRASES:
            query = urllib.parse.urlencode({"q": f'"{phrase}"', "forms": "DEF 14A", "dateRange": "custom",
                                            "startdt": f"{year}-01-01", "enddt": f"{year}-12-31"})
            kept = 0
            for hit in json.loads(get(f"https://efts.sec.gov/LATEST/search-index?{query}"))["hits"]["hits"]:
                accession, document = hit["_id"].split(":")
                cik = hit["_source"]["ciks"][0].lstrip("0")
                if (kept < PER_QUERY and cik not in rows and accession not in seen
                        and document.endswith((".htm", ".html"))):
                    rows[cik] = {"symbol": hit["_source"]["display_names"][0].split("  (")[0], "cik": int(cik),
                                 "filed": hit["_source"]["file_date"], "accession": accession, "document": document}
                    kept += 1
    listed = {r["accession"] for r in rows.values()}
    for cik in SISTERS:
        body = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
        recent = body["filings"]["recent"]
        for form, filed, accession, document in zip(
                recent["form"], recent["filingDate"], recent["accessionNumber"], recent["primaryDocument"]):
            if form == "DEF 14A" and accession not in seen | listed:
                rows[accession] = {"symbol": body["name"], "cik": cik, "filed": filed,
                                   "accession": accession, "document": document}
    return list(rows.values())


_EXTRACTOR: Any = None


def read(job: tuple[str, str, Any]) -> dict[str, Any]:
    global _EXTRACTOR
    _EXTRACTOR = _EXTRACTOR or base._extractor(governance)
    lot, name, source = job
    if isinstance(source, list):
        tree = counts._page(source)
    else:
        data = source.read_bytes()
        tree = lxml.html.fromstring(gzip.decompress(data) if source.suffix == ".gz" else data)
    result: dict[str, Any] = {"lot": lot, "symbol": name}
    rule = governance._names_above_functions
    if not any(rule(_EXTRACTOR._extract_table_grid(t)) for t in tree.iter("table") if t.find(".//table") is None):
        return result
    started = time.perf_counter()
    after = _EXTRACTOR.extract_director_compensation(tree)
    seconds = round(time.perf_counter() - started, 2)
    governance._names_above_functions = lambda raw: None
    try:
        before = _EXTRACTOR.extract_director_compensation(tree)
    finally:
        governance._names_above_functions = rule
    old, new = (board._route(e, _EXTRACTOR, tree) for e in (before, after))
    result |= {"form": True, "seconds": seconds, "before": [board._compact(r) for r in old]}
    if old == new:
        return result
    totals = {f"{r['total']:,.0f}" for r in new if r["total"]}
    lines = [tr for tr in tree.iter("tr") if tr.find(".//tr") is None]
    near = {j for i, tr in enumerate(lines) if any(t in tr.text_content() for t in totals) for j in (i - 1, i)}
    unpaid = [{k: v for k, v in r.items() if k != "name"} for r in new]
    return result | {
        "after": [board._compact(r) for r in new],
        "printed": [[c.strip() for c in lines[i].itertext() if c.strip()] for i in sorted(near) if i >= 0],
        "C1_amounts_changed": [r["name"] for r in old
                               if r["total"] is not None and {k: v for k, v in r.items() if k != "name"} not in unpaid]}


def jobs() -> list[tuple[str, str, Any]]:
    known = [(lot or "gel", name, source if isinstance(source, list) else
              years.PAGES[lot] / f"{source}.{'htm.gz' if lot == 'neuf' else 'html'}")
             for lot in ("gel", *years.PAGES) for lot, name, source in years.jobs(lot)]
    seen = {str(s.name).split(".")[0] for _, _, s in known if not isinstance(s, list)}
    disk = {p.name.split(".")[0]: p for folder in DISK for p in folder.glob("0*-*-*.html")}
    listed = json.loads(LIST.read_text(encoding="utf-8")) if LIST.exists() else []
    return [*known, *(("disque", a, p) for a, p in sorted(disk.items()) if a not in seen),
            *(("cible-2", r["symbol"], CIBLE / f"{r['accession']}.html") for r in listed)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", action="store_true")
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if (args.panel or args.download) and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
    if args.panel:
        if not LIST.exists():  # une liste fixee ne se refait pas
            LIST.write_text(json.dumps(panel(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(f"{len(json.loads(LIST.read_text(encoding='utf-8')))} circulaires\n")
        return 0
    if args.download:
        board.PAGES = CIBLE
        CIBLE.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(6) as web:
            missed = [m for m in web.map(board.download, json.loads(LIST.read_text(encoding="utf-8"))) if m]
        sys.stdout.write(f"manquees {missed}\n")
        return 3 if missed else 0
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(read, jobs(), chunksize=8))
    lots = {lot: {"read": len(own), "form": [r["symbol"] for r in own if "form" in r],
                  "changed": [r["symbol"] for r in own if "after" in r],
                  "C1_amounts_changed": {r["symbol"]: r["C1_amounts_changed"] for r in own if r.get("C1_amounts_changed")},
                  "slowest": max((r.get("seconds", 0) for r in own), default=0)}
            for lot in dict.fromkeys(r["lot"] for r in rows) if (own := [r for r in rows if r["lot"] == lot])}
    OUT.write_text(json.dumps({"lots": lots, "form": [r for r in rows if "form" in r]},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(lots, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

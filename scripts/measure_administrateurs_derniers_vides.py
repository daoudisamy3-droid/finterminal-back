"""D210-9 : des administrateurs sans aucune paie (MRVL, DAR, PTC), ou avec un total faux (TTI).

    python -m scripts.measure_administrateurs_derniers_vides --panel 2023     # fixe la liste des circulaires
    python -m scripts.measure_administrateurs_derniers_vides --download 2023  # les garde dans mesures/, une fois
    python -m scripts.measure_administrateurs_derniers_vides --read 2023      # lit un panel (ou `control`, `gel`)
    python -m scripts.measure_administrateurs_derniers_vides                  # reunit les lectures, ecrit docs/

Telecharger et lire sont separes : une regle se rejuge sans relire la SEC. « Avant » est la meme chaine sans la
relecture de D210-9. Protocole et criteres : docs/phase0/administrateurs-derniers-vides.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import lxml.html

from app.services import governance
from scripts import measure_nombre_de_titres as counts
from scripts import measure_point_pour_virgule as wide
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

LIST = ROOT / "administrateurs-derniers-vides-panel.json"
OUT = ROOT / "administrateurs-derniers-vides.json"
PAGES = ROOT.parent.parent / "mesures" / "d2109_pages"
STEP = "read_last_directors"
CONTROL = ("TTI", "AII", "ATRO", "DAR", "PETV", "SQFT", "MRVL", "PTC", "PARR", "SLRC", "IVDA",  # C0
           "WTRG", "ONCY", "SSB", "XOS", "AMN", "LBTYA", "PRKA", "AIM", "TRCK", "OXLC", "PPL", "LINC", "GDRZF")
MONDAYS = {"2023": date(2023, 3, 6), "2022": date(2022, 3, 7)}
PANEL = 240
WORKERS = 4
COLUMNS = governance._DIRECTOR_COLUMNS


def panel(name: str) -> list[dict[str, Any]]:
    if name == "control":
        ciks = {r["ticker"]: r["cik_str"] for r in json.loads(
            get("https://www.sec.gov/files/company_tickers.json")).values()}
        rows = []
        for symbol in CONTROL:
            recent = json.loads(get(
                f"https://data.sec.gov/submissions/CIK{ciks[symbol]:010d}.json"))["filings"]["recent"]
            i = recent["form"].index("DEF 14A")
            rows.append({"symbol": symbol, "cik": ciks[symbol], "filed": recent["filingDate"][i],
                         "accession": recent["accessionNumber"][i], "document": recent["primaryDocument"][i]})
        return rows
    wide.WEEKS, wide.PANEL = [MONDAYS[name] + timedelta(days=7 * i) for i in range(13)], PANEL
    return [{"symbol": c["name"].split("  (")[0], **{k: c[k] for k in ("cik", "filed", "accession", "document")}}
            for c in wide.panel()]


def download(row: dict[str, Any]) -> str | None:
    path = PAGES / f"{row['accession']}.html"
    try:
        if not path.exists():
            path.write_bytes(get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                                 f"{row['accession'].replace('-', '')}/{row['document']}"))
    except OSError as e:
        return f"{row['symbol']} {type(e).__name__}"
    return None


def _chain() -> tuple[Any, Any]:
    """L'extracteur d'avant, et la meme chaine relue ; la lecture d'avant n'est faite qu'une fois par page."""
    steps = list(base.CHAIN)
    base.CHAIN[:] = [s for s in steps if s != STEP]
    chain = base._extractor(governance)
    base.CHAIN[:] = steps
    plain, last = chain.extract_director_compensation, {}

    def once(tree: Any) -> Any:
        if last.get("tree") is not tree:
            last.update(tree=tree, found=plain(tree))
        return last["found"]

    chain.extract_director_compensation = once
    getattr(governance, STEP)(chain)
    return chain, once


def _route(entries: Any, chain: Any, tree: Any) -> list[dict[str, Any]]:
    rows, _ = governance.build_director_rows(base._rows(entries))
    rows, _ = governance.add_unsettled_awards(rows, chain, tree, True)
    return governance.without_name_notes(governance.add_unclassified(rows, chain, tree, directors=True))


def _compact(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if v is not None}


def compare(chain: Any, once: Any, tree: Any) -> dict[str, Any]:
    before = once(tree)
    started = time.perf_counter()
    after = chain.extract_director_compensation(tree)
    result = {"seconds": round(time.perf_counter() - started, 2), "rows": len(after or [])}
    if base._rows(before) == base._rows(after):
        return result
    old, new = _route(before, chain, tree), _route(after, chain, tree)
    totals = {f"{r['total']:,.0f}" for r in new if r["total"]}
    printed = [[c.strip() for c in tr.itertext() if c.strip()] for tr in tree.iter("tr")
               if tr.find(".//tr") is None and any(t in tr.text_content() for t in totals)]
    just = [r for r in old if r["total"] is not None and not governance.rows_off_total([r], COLUMNS)]
    return result | {"before": [_compact(r) for r in old], "after": [_compact(r) for r in new], "printed": printed,
                     "just_rows_changed": [r["name"] for r in just if r not in new],
                     "off": [governance.rows_off_total(r, COLUMNS) for r in (old, new)]}


_CHAIN: tuple[Any, Any] | None = None


def _read(job: tuple[str, Any]) -> dict[str, Any]:
    global _CHAIN
    _CHAIN = _CHAIN or _chain()
    name, source = job
    tree = counts._page(source) if isinstance(source, list) else lxml.html.fromstring(
        (PAGES / f"{source}.html").read_bytes())
    return {"symbol": name, **compare(*_CHAIN, tree)}


def analyse(rows: list[dict[str, Any]]) -> dict[str, Any]:
    changed = [r for r in rows if "after" in r]
    return {"read": len(rows), "served": sum(r["rows"] > 0 for r in rows), "rows": sum(r["rows"] for r in rows),
            "gained": sorted(r["symbol"] for r in changed if not r["before"]),
            "corrected": sorted(r["symbol"] for r in changed if r["before"]),
            "C1_just_rows_changed": {r["symbol"]: r["just_rows_changed"] for r in changed if r["just_rows_changed"]},
            "off": {r["symbol"]: r["off"] for r in changed}, "slowest": max(r["seconds"] for r in rows),
            "changed": changed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for action in ("--panel", "--download", "--read"):
        parser.add_argument(action)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    lists = json.loads(LIST.read_text(encoding="utf-8")) if LIST.exists() else {}
    if (args.panel or args.download) and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
    PAGES.mkdir(parents=True, exist_ok=True)
    if args.panel:
        if args.panel not in lists:  # une liste fixee ne se refait pas
            lists[args.panel] = panel(args.panel)
            LIST.write_text(json.dumps(lists, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    if args.download:
        with ThreadPoolExecutor(4) as web:
            missed = [m for m in web.map(download, lists[args.download]) if m]
        sys.stdout.write(f"{args.download} : {len(lists[args.download])} circulaires, manquees {missed}\n")
        return 3 if missed else 0
    if args.read:
        if args.read == "gel":
            jobs = [(s, g) for s, t, g in base.cases._seen() if t == "directors"]
        else:
            jobs = [(r["symbol"], r["accession"]) for r in lists[args.read]]
        with ProcessPoolExecutor(WORKERS) as pool:
            read = list(pool.map(_read, jobs, chunksize=4))
        result = analyse(read)
        (PAGES / f"lecture-{args.read}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        sys.stdout.write(json.dumps({k: v for k, v in result.items() if k != "changed"}, ensure_ascii=False) + "\n")
        return 0
    found = {p.stem.removeprefix("lecture-"): json.loads(p.read_text(encoding="utf-8"))
             for p in sorted(PAGES.glob("lecture-*.json"))}
    if not {"control", "gel", "2023"} <= found.keys():
        sys.stdout.write("lectures manquantes : rien ecrit\n")
        return 3
    OUT.write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

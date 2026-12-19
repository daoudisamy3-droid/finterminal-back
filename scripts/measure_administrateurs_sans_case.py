"""D210-8 : les montants d'administrateurs que nous ne rangeons pas (ARCT, FEMY, NAII), et les notes sur les noms.

    python -m scripts.measure_administrateurs_sans_case --panel       # fixe la liste des circulaires
    python -m scripts.measure_administrateurs_sans_case --fetch 0/4   # temoins et panel neuf, lus a la SEC
    python -m scripts.measure_administrateurs_sans_case --replay 0/4  # une part des grilles gelees
    python -m scripts.measure_administrateurs_sans_case               # reunit les parts et les analyse

Les quatre parts sont independantes et se lancent ensemble. Les lignes d'avant sont celles de la chaine de
l'application, avant `add_unclassified`. Protocole : docs/phase0/administrateurs-sans-case.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import lxml.html

from app.services import governance
from scripts import measure_nombre_de_titres as counts
from scripts import measure_point_pour_virgule as wide
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

RAW = ROOT / "administrateurs-sans-case-brut.json"
LIST = ROOT / "administrateurs-sans-case-panel.json"
OUT = ROOT / "administrateurs-sans-case.json"
PARTS = ROOT.parent.parent / "mesures" / "d2108_parts"
# Les trois du constat, les quatre noms a note, puis des totaux que l'emetteur publie faux (D210-6).
CONTROL = ("ARCT", "FEMY", "NAII", "SCHW", "SOTK", "CRH", "MSEX", "PODD", "AMN", "RPRX", "SDOT", "LQDT")
WEEKS = [date(2024, 3, 4) + timedelta(days=7 * i) for i in range(13)]
PANEL = 240
COLUMNS = governance._DIRECTOR_COLUMNS


def panel() -> list[dict[str, Any]]:
    """Les temoins, et 240 circulaires de 2024, une par societe, par la recherche de D203-23."""
    tickers = {r["ticker"]: r["cik_str"] for r in json.loads(
        get("https://www.sec.gov/files/company_tickers.json")).values()}
    rows = []
    for symbol in CONTROL:
        cik = tickers[symbol]
        recent = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))["filings"]["recent"]
        i = recent["form"].index("DEF 14A")
        rows.append({"symbol": symbol, "panel": "control", "cik": cik, "filed": recent["filingDate"][i],
                     "accession": recent["accessionNumber"][i], "document": recent["primaryDocument"][i]})
    wide.WEEKS, wide.PANEL = WEEKS, PANEL
    return rows + [{"symbol": c["name"].split("  (")[0], "panel": "neuf",
                    **{k: c[k] for k in ("cik", "filed", "accession", "document")}} for c in wide.panel()]


def complete(tree: Any, chain: Any) -> dict[str, Any]:
    """Les lignes de la route, puis la lecture neuve : ce qu'elle ajoute, et la ligne imprimee en regard."""
    rows, _ = governance.build_director_rows(base._rows(chain.extract_director_compensation(tree)))
    rows, _ = governance.add_unsettled_awards(rows, chain, tree, True)
    started = time.perf_counter()
    after = governance.add_unclassified(rows, chain, tree, directors=True)
    seconds = round(time.perf_counter() - started, 2)
    named = governance.without_name_notes(after)
    changed = []
    for old, new in zip(rows, after, strict=True):
        if old == {k: v for k, v in new.items() if k != "unclassified"} and not new["unclassified"]:
            continue
        total = f"{new['total']:,}".removesuffix(".0")
        changed.append({
            "name": new["name"], "total": new["total"], "unclassified": new["unclassified"],
            "filled": {c: new[c] for c in COLUMNS if new[c] != old[c]},
            "intact": all(old[c] in (None, new[c]) for c in COLUMNS),
            "off": new["total"] - sum(new[c] or 0 for c in COLUMNS if c != "total")
            - sum(a["amount"] for a in new["unclassified"] or ()),
            "printed": next(([c.strip() for c in r.itertext() if c.strip()] for r in tree.iter("tr")
                             if total in r.text_content() and new["name"].split()[-1] in r.text_content()), None)})
    return {"seconds": seconds, "rows": len(rows), "changed": changed,
            "off_before": governance.rows_off_total(rows, COLUMNS), "off_after": governance.rows_off_total(after, COLUMNS),
            "names": [[a["name"], b["name"]] for a, b in zip(after, named, strict=True) if a["name"] != b["name"]],
            "left": [{k: v for k, v in r.items() if v is not None} for r in after
                     if not r["unclassified"] and governance.rows_off_total([r], COLUMNS)]}


def fetch(part: int, parts: int) -> list[dict[str, Any]]:
    chain, mine = base._extractor(governance), json.loads(LIST.read_text(encoding="utf-8"))[part::parts]

    def page(row: dict[str, Any]) -> bytes | str:
        try:
            return get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                       f"{row['accession'].replace('-', '')}/{row['document']}")
        except OSError as e:  # la cause est figee avec la societe
            return type(e).__name__

    with ThreadPoolExecutor(2) as web:
        return [row | ({"error": body} if isinstance(body, str) else complete(lxml.html.fromstring(body), chain))
                for row, body in zip(mine, web.map(page, mine))]


def replay(part: int, parts: int) -> list[dict[str, Any]]:
    chain = base._extractor(governance)
    grids = [(s, g) for s, t, g in base.cases._seen() if t == "directors"]
    return [{"symbol": s, **complete(counts._page(g), chain)} for s, g in grids[part::parts]]


def analyse(rows: list[dict[str, Any]]) -> dict[str, Any]:
    read = [r for r in rows if "error" not in r]
    lines = [c for r in read for c in r["changed"]]
    return {
        "read": len(read), "errors": [r["symbol"] for r in rows if "error" in r], "served": sum(r["rows"] > 0 for r in read),
        "rows": sum(r["rows"] for r in read), "changed_rows": len(lines),
        "changed_amounts": sum(not c["intact"] for c in lines),
        "still_off": [[r["symbol"], c["name"], c["off"]] for r in read for c in r["changed"]
                      if abs(c["off"]) > governance._TOTAL_TOLERANCE],
        "changed": {r["symbol"]: [len(r["changed"]), r["off_before"], r["off_after"], sorted(
            {a["title"] for c in r["changed"] for a in c["unclassified"] or ()} | {k for c in r["changed"] for k in c["filled"]})]
            for r in read if r["changed"]},
        "names": {r["symbol"]: r["names"] for r in read if r["names"]},
        "left": {r["symbol"]: len(r["left"]) for r in read if r["left"]},
        "slowest": max(((r["seconds"], r["symbol"]) for r in read), default=None)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", action="store_true")
    parser.add_argument("--fetch")
    parser.add_argument("--replay")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if (args.panel or args.fetch) and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
    if args.panel:
        if not LIST.exists():  # une liste fixee ne se refait pas
            LIST.write_text(json.dumps(panel(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    PARTS.mkdir(parents=True, exist_ok=True)
    for name, work in (("fetch", fetch), ("replay", replay)):
        if asked := getattr(args, name):
            result = work(*map(int, asked.split("/")))
            (PARTS / f"{name}-{asked.replace('/', '-')}.json").write_text(
                json.dumps(result, ensure_ascii=False), encoding="utf-8")
            sys.stdout.write(f"{name} {asked} : {len(result)} ecrits\n")
            return 0
    if not RAW.exists():
        fetched, frozen = ([r for p in sorted(PARTS.glob(f"{n}-*.json")) for r in json.loads(p.read_text("utf-8"))]
                           for n in ("fetch", "replay"))
        if not fetched or not frozen or sum("error" in r for r in fetched) > len(fetched) // 20:
            sys.stdout.write("panel incomplet ou illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps({"read_at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "fetched": fetched,
                                   "gel": frozen}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    result = {"control": analyse([r for r in raw["fetched"] if r["panel"] == "control"]),
              "neuf": analyse([r for r in raw["fetched"] if r["panel"] == "neuf"]), "gel": analyse(raw["gel"])}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

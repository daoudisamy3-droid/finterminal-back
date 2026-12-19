"""D208-6 : un montant sans case dont l'intitule est celui du reglement va dans sa case (NVTS, BKYI).

    python -m scripts.measure_cases_reconnues --fetch 0/4    # temoins et panel neuf, lus a la SEC
    python -m scripts.measure_cases_reconnues --replay 0/4   # une part des grilles gelees
    python -m scripts.measure_cases_reconnues                # reunit les parts et les analyse
    python -m scripts.measure_cases_reconnues --route NVTS   # compare la vraie route au gel

Les quatre parts sont independantes et se lancent ensemble. « Avant » est la meme lecture, la regle eteinte.
Protocole : docs/phase0/cases-reconnues.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest import mock

import lxml.html

from app.services import governance
from scripts import measure_exercices_omis as omis
from scripts import measure_montants_sans_case as d2084
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

RAW = ROOT / "cases-reconnues-brut.json"
OUT = ROOT / "cases-reconnues.json"
PARTS = ROOT.parent.parent / "mesures" / "d2086_parts"
CONTROL = ("NVTS", "BKYI", "POCI", "ENBP", "WOR", "KLC", "CHCT", "PRK")
COLUMNS = governance._COMPENSATION_COLUMNS


def wanted() -> list[dict[str, Any]]:
    """Les temoins, et les 480 circulaires de D203-23 que D208-4 n'a pas lues en entier."""
    tickers = {r["ticker"]: r["cik_str"] for r in json.loads(
        get("https://www.sec.gov/files/company_tickers.json")).values()}
    rows = []
    for symbol in CONTROL:
        cik = tickers[symbol]
        recent = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))["filings"]["recent"]
        i = recent["form"].index("DEF 14A")
        rows.append({"symbol": symbol, "panel": "control", "cik": cik, "filed": recent["filingDate"][i],
                     "accession": recent["accessionNumber"][i], "document": recent["primaryDocument"][i]})
    wide = json.loads((ROOT / f"{d2084.WIDE}.json").read_text(encoding="utf-8"))["companies"]
    return rows + [{"symbol": c["name"].split("  (")[0], "panel": "neuf",
                    **{k: c[k] for k in ("cik", "filed", "accession", "document")}}
                   for i, c in enumerate(wide) if i % 5]


def compare(tree: Any, chain: Any) -> dict[str, Any]:
    """Les lignes avant et apres la regle, et pour chaque ligne remplie sa ligne imprimee."""
    rows, _ = governance.build_compensation_rows(base._rows(chain.extract_summary_compensation(tree)))
    rows, _ = governance.add_unsettled_awards(rows, chain, tree, False)
    with mock.patch.object(governance, "_rule_columns", lambda row, amounts: None):
        before = governance.add_unclassified(rows, chain, tree)
    after = governance.add_unclassified(rows, chain, tree)
    filled = []
    for old, new in zip(before, after, strict=True):
        if old == new:
            continue
        total = f"{new['total']:,}".removesuffix(".0")
        filled.append({
            "name": new["name"], "year": new["year"], "total": new["total"], "titles": old["unclassified"],
            "filled": {c: new[c] for c in COLUMNS if new[c] != old[c]},
            # C1 : une case deja servie ne change pas, et la ligne remplie fait son total.
            "intact": all(old[c] in (None, new[c]) for c in COLUMNS),
            "off": new["total"] - sum(new[c] or 0 for c in COLUMNS if c != "total"),
            "printed": next(([c.strip() for c in r.itertext() if c.strip()] for r in tree.iter("tr")
                             if total in r.text_content()), None)})
    return {"rows": len(rows), "filled": filled,
            "off_before": governance.rows_off_total(before, COLUMNS),
            "off_after": governance.rows_off_total(after, COLUMNS),
            "kept": sorted({a["title"] for r in after for a in r["unclassified"] or ()})}


def fetch(part: int, parts: int) -> list[dict[str, Any]]:
    chain, mine = base._extractor(governance), wanted()[part::parts]

    def page(row: dict[str, Any]) -> bytes | str:
        try:
            return get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                       f"{row['accession'].replace('-', '')}/{row['document']}")
        except OSError as e:  # la cause est figee avec la societe
            return type(e).__name__

    with ThreadPoolExecutor(2) as web:
        return [row | ({"error": body} if isinstance(body, str) else compare(lxml.html.fromstring(body), chain))
                for row, body in zip(mine, web.map(page, mine))]


def replay(part: int, parts: int) -> list[dict[str, Any]]:
    chain = base._extractor(governance)
    cached = PARTS.parent / "d20324_parts" / "grids.json"  # relire tous les gels coute plus que rejouer une part
    grids = (json.loads(cached.read_text(encoding="utf-8")) if cached.exists() else
             [(s, g) for s, t, g in base.cases._seen() if t == "executives" and base._is_pay_table(g)])
    return [{"symbol": s, **compare(omis._page(g), chain)} for s, g in grids[part::parts]]


def analyse() -> dict[str, Any]:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    report = {}
    for name in ("control", "neuf", "gel"):
        rows = raw["gel"] if name == "gel" else [r for r in raw["fetched"] if r["panel"] == name]
        read = [r for r in rows if "error" not in r]
        lines = [f for r in read for f in r["filled"]]
        report[name] = {
            "read": raw["gel_grids"] if name == "gel" else len(read),
            "errors": [r["symbol"] for r in rows if "error" in r], "with_rows": sum(r["rows"] > 0 for r in read),
            "filled_rows": len(lines), "changed_amounts": sum(not f["intact"] for f in lines),
            "still_off": sum(abs(f["off"]) > governance._TOTAL_TOLERANCE for f in lines),
            "filled": {r["symbol"]: [len(r["filled"]), r["off_before"], r["off_after"]] for r in read if r["filled"]},
            "kept": {r["symbol"]: r["kept"] for r in read if r["kept"]}}
    return report


def route(symbols: list[str]) -> int:
    """D208-4b : la reponse de la VRAIE route porte les montants du gel, ligne par ligne. 1 au premier ecart."""
    from fastapi.testclient import TestClient

    from app.main import app

    frozen = {r["symbol"]: r for r in json.loads(RAW.read_text(encoding="utf-8"))["fetched"]}
    code = 0
    with TestClient(app) as client:
        for symbol in symbols:
            for _ in range(4):  # plafond mural de 18 s sur un cache froid : la relance repond
                response = client.get(f"/api/v1/ticker/{symbol}/governance")
                if response.status_code != 503:
                    break
            if response.status_code != 200:
                sys.stdout.write(f"{symbol} : HTTP {response.status_code}\n")
                return 3
            pay = response.json()["data"]["executive_compensation"]
            served = {(r["name"], r["year"]): r for r in pay["rows"]}
            same = pay["rows_off_total"] == frozen[symbol]["off_after"] and all(
                served[f["name"], f["year"]]["unclassified"] is None
                and all(served[f["name"], f["year"]][c] == v for c, v in f["filled"].items())
                for f in frozen[symbol]["filled"])
            code = code if same else 1
            sys.stdout.write(f"{symbol} : {len(frozen[symbol]['filled'])} lignes remplies, hors total "
                             f"{pay['rows_off_total']}, {'identique' if same else 'ECART'}\n")
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", nargs="+")
    parser.add_argument("--fetch")
    parser.add_argument("--replay")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if (args.fetch or args.route) and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
    if args.route:
        return route(args.route)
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
                                   "gel": [r for r in frozen if r["filled"] or r["kept"]],
                                   "gel_grids": len(frozen)}, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    result = analyse()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

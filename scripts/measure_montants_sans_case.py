"""D208-4 : des montants publies que nous ne rangeons pas (WOR, PRK, KLC).

    python -m scripts.measure_montants_sans_case --fetch 0/4    # temoins et panel neuf, lus a la SEC
    python -m scripts.measure_montants_sans_case --replay 0/4   # une part des grilles gelees
    python -m scripts.measure_montants_sans_case                # reunit les parts et les analyse

Les quatre parts sont independantes et se lancent ensemble. La lecture mesuree vient APRES la chaine et ne
rend que des lignes completees : C1 compare quand meme chaque champ d'avant.
Protocole : docs/phase0/montants-sans-case.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import lxml.html

from app.services import governance
from scripts import measure_exercices_omis as omis
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

RAW = ROOT / "montants-sans-case-brut.json"
OUT = ROOT / "montants-sans-case.json"
PARTS = ROOT.parent.parent / "mesures" / "d2084_parts"
CONTROL = ("WOR", "PRK", "KLC", "NAII", "IMUX", "QURE", "CPTP", "GRML", "FEMY", "ALLO", "RGR", "OIS", "FOCL", "OPK")
PANELS = ("paie-intitules-restants-brut", "paie-seul-montant-brut", "tableau-annonce-brut", "tableau-annonce-brut-3")
WIDE = "point-pour-virgule-brut"
PAY = [c for c in governance._COMPENSATION_COLUMNS if c != "total"]


def wanted() -> list[dict[str, Any]]:
    """Les temoins, les societes des panels figes sous leur total, et une circulaire sur cinq de D203-23."""
    tickers = {r["ticker"]: r["cik_str"] for r in json.loads(
        get("https://www.sec.gov/files/company_tickers.json")).values()}
    rows = []
    for symbol in CONTROL:
        cik = tickers[symbol]
        recent = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))["filings"]["recent"]
        i = recent["form"].index("DEF 14A")
        rows.append({"symbol": symbol, "panel": "control", "cik": cik, "filed": recent["filingDate"][i],
                     "accession": recent["accessionNumber"][i], "document": recent["primaryDocument"][i]})
    for name in PANELS:
        for symbol, c in json.loads((ROOT / f"{name}.json").read_text(encoding="utf-8"))["companies"].items():
            paid = (c.get("after") or {}).get("rows") or []
            if any((r["total"] or 0) - sum(r[k] or 0 for k in PAY) > 2 for r in paid):
                rows.append({"symbol": symbol, "panel": "neuf",
                             **{k: c[k] for k in ("cik", "filed", "accession", "document")}})
    for c in json.loads((ROOT / f"{WIDE}.json").read_text(encoding="utf-8"))["companies"][::5]:
        rows.append({"symbol": c["name"].split("  (")[0], "panel": "neuf",
                     **{k: c[k] for k in ("cik", "filed", "accession", "document")}})
    return list({r["accession"]: r for r in reversed(rows)}.values())  # un temoin reste un temoin (CPTP)


def complete(tree: Any, chain: Any) -> dict[str, Any]:
    """Les lignes de la chaine de l'application, puis la lecture neuve et ce qu'elle ajoute."""
    # D208-4b : les lignes de la route, en decimaux. Les entiers d'edgartools cachaient un champ toujours vide.
    rows, _ = governance.build_compensation_rows(base._rows(chain.extract_summary_compensation(tree)))
    rows, _ = governance.add_unsettled_awards(rows, chain, tree, False)
    started = time.perf_counter()
    after = governance.add_unclassified(rows, chain, tree)
    return {"seconds": round(time.perf_counter() - started, 2), "rows": len(rows),
            "intact": rows == [{k: v for k, v in r.items() if k != "unclassified"} for r in after],
            "off_before": governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS),
            "off_after": governance.rows_off_total([r for r in after if not r["unclassified"]],
                                                   governance._COMPENSATION_COLUMNS),
            "completed": [{k: v for k, v in r.items() if v is not None} for r in after if r["unclassified"]]}


def fetch(part: int, parts: int) -> list[dict[str, Any]]:
    chain, mine = base._extractor(governance), wanted()[part::parts]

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
    cached = PARTS.parent / "d20324_parts" / "grids.json"  # relire tous les gels coute plus que rejouer une part
    grids = (json.loads(cached.read_text(encoding="utf-8")) if cached.exists() else
             [(s, g) for s, t, g in base.cases._seen() if t == "executives" and base._is_pay_table(g)])
    return [{"symbol": s, **complete(omis._page(g), chain)} for s, g in grids[part::parts]]


def analyse() -> dict[str, Any]:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    report = {}
    for name in ("control", "neuf", "gel"):
        rows = raw["gel"] if name == "gel" else [r for r in raw["fetched"] if r["panel"] == name]
        read = [r for r in rows if "error" not in r]
        report[name] = {
            "read": len(read), "errors": [r["symbol"] for r in rows if "error" in r],
            "served": sum(r["rows"] > 0 for r in read), "changed_fields": [r["symbol"] for r in read if not r["intact"]],
            "off_before": sum(r["off_before"] > 0 for r in read), "rows_off_before": sum(r["off_before"] for r in read),
            "rows_off_after": sum(r["off_after"] for r in read),
            "completed": {r["symbol"]: [len(r["completed"]), r["off_before"], r["off_after"],
                                        sorted({a["title"] for c in r["completed"] for a in c["unclassified"]})]
                          for r in read if r["completed"]},
            "left": {r["symbol"]: r["off_after"] for r in read if r["off_after"]},
            "slowest": max(((r["seconds"], r["symbol"]) for r in read), default=None)}
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch")
    parser.add_argument("--replay")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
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
                                   "gel": [r for r in frozen if r["off_before"] or not r["intact"]],
                                   "gel_grids": len(frozen)}, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    result = analyse()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

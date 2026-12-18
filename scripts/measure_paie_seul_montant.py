"""D203-21 : un tableau de paie ou chacun n'a que son salaire reste vide (RMCO, NXTT, CAPS, ZEO).

    python -m scripts.measure_paie_seul_montant --panel          # fixe la liste des circulaires
    python -m scripts.measure_paie_seul_montant --fetch 0/8      # lit une part a la SEC et la fige
    python -m scripts.measure_paie_seul_montant --replay 0/8     # rejoue une part des grilles gelees
    python -m scripts.measure_paie_seul_montant                  # reunit les parts et les analyse

Les parts sont independantes et se lancent en parallele (quatre au plus, pour la memoire du poste).
La chaine d'avant (`BEFORE`) n'est rejouee que la ou une regle neuve a joue : ailleurs, rien ne
peut differer. Protocole : docs/phase0/paie-un-seul-montant.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.services import governance
from scripts import measure_exercices_omis as omis
from scripts import measure_tableau_annonce as annonce
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

LIST = ROOT / "paie-seul-montant-panel.json"
RAW = ROOT / "paie-seul-montant-brut.json"
OUT = ROOT / "paie-seul-montant.json"
PARTS = ROOT.parent.parent / "mesures" / "d20321_parts"
BEFORE = "605856a9"
CONTROL = {"RMCO": 3, "NXTT": 7, "CAPS": 8, "ZEO": 6, "ACCS": 0, "ITP": 0}
TABLE = '"Summary Compensation Table" '
QUERIES = (TABLE + '"Other Annual Compensation"', TABLE + '"shell company" "sole officer"',
           TABLE + '"did not receive any compensation" "smaller reporting company"',
           TABLE + '"going concern" "smaller reporting company"')
PERIODS = tuple((f"{y}-01-01", f"{y}-12-18") for y in (2026, 2025, 2024, 2023))
PER_QUERY = 60
COLUMNS = governance._COMPENSATION_COLUMNS
_OTHER_ANNUAL = re.compile(r"\s*other\s*annual\s*compensation", re.I)
_GC = re.compile(r"[a-zà-ÿ] GC$")
_chains: dict[str, Any] = {}
_fired: list[str] = []


def start_chains() -> None:
    """Les deux chaines, et un temoin qui note quand une regle neuve change une decision."""
    base.BEFORE = BEFORE
    before = base._governance_before()
    _chains.update(before=(before, base._extractor(before)), after=(governance, base._extractor(governance)))
    proven, lone = governance._proven_table, governance._lone_pay_holds

    def watched_proven(entries: list, grids: list) -> bool:
        held = proven(entries, grids)
        if held != before._proven_table(entries, grids):
            _fired.append("R3")
        return held

    def watched_lone(*args: Any) -> bool:
        held = lone(*args)
        if held:
            _fired.append("R1")
        return held

    governance._proven_table, governance._lone_pay_holds = watched_proven, watched_lone


def read(tree: Any) -> dict:
    _fired.clear()
    result: dict = {}
    for side in ("after", "before"):
        rules, chain = _chains[side]
        started = time.perf_counter()
        rows = base._rows(chain.extract_summary_compensation(tree))
        result[side] = {"rows": rows, "seconds": round(time.perf_counter() - started, 2),
                        "unread": rules.unread_pay_rows(rows, chain, tree)}
        if side == "after":
            if any(_OTHER_ANNUAL.match(td.text_content() or "") for td in tree.iter("td", "th")):
                _fired.append("R2")
            if any(_GC.search(" ".join((td.text_content() or "").split())) for td in tree.iter("td", "th")):
                _fired.append("R4")
            result["fired"] = sorted(set(_fired))
            if not _fired:
                break
    if result["fired"]:
        served = {f"{r['total']:,}" for r in result["after"]["rows"] if r["total"]}
        grids = (governance._titled_grids(_chains["after"][1], tree, False, loose=True))
        result["grid"] = next(([[c for c in row if c] for row in g][:40] for g in grids
                               if any(governance._amount_cells(row) & served for row in g)), None)
    return result


def panel() -> dict:
    """La plus recente circulaire de chaque societe jamais lue par D203-20, et les temoins."""
    earlier: dict[str, dict] = {}
    for path in (annonce.RAW, annonce.RAW_2, annonce.RAW_3):
        earlier |= json.loads(path.read_text(encoding="utf-8"))["companies"]
    tickers: dict[int, str] = {}
    for row in json.loads(get("https://www.sec.gov/files/company_tickers.json")).values():
        tickers.setdefault(row["cik_str"], row["ticker"])
    asked = [(q, p) for q in QUERIES for p in PERIODS]
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda a: annonce.search(a[0], *a[1]), asked))
    chosen: dict[str, dict] = {}
    for query in QUERIES:
        kept = 0
        for (q, _), hits in zip(asked, answers):
            for hit in hits if q == query else ():
                accession, document = hit["_id"].split(":", 1)
                cik = int(hit["_source"]["ciks"][0])
                symbol = tickers.get(cik)
                if (kept == PER_QUERY or symbol is None or symbol in chosen or symbol in earlier
                        or not document.endswith(("htm", "html"))):
                    continue
                kept += 1
                chosen[symbol] = {"query": query, "filed": hit["_source"]["file_date"], "cik": cik,
                                  "accession": accession, "document": document}
    control = {s: {k: earlier[s][k] for k in ("filed", "cik", "accession", "document")} | {"query": "control"}
               for s in CONTROL}
    return control | chosen


def fetch(part: int, parts: int) -> dict:
    import lxml.html

    start_chains()
    mine = list(json.loads(LIST.read_text(encoding="utf-8")).items())[part::parts]

    def page(entry: tuple[str, dict]) -> bytes:
        row = entry[1]
        return get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                   f"{row['accession'].replace('-', '')}/{row['document']}")

    with ThreadPoolExecutor(2) as web:
        return {symbol: row | read(lxml.html.fromstring(body))
                for (symbol, row), body in zip(mine, web.map(page, mine))}


def replay(part: int, parts: int) -> dict:
    start_chains()
    cached = PARTS / "grids.json"  # relire tous les gels coute plus que rejouer une part
    if not cached.exists():
        cached.write_text(json.dumps([(s, g) for s, t, g in base.cases._seen()
                                      if t == "executives" and base._is_pay_table(g)]), encoding="utf-8")
    grids = json.loads(cached.read_text(encoding="utf-8"))
    changed = []
    for symbol, grid in grids[part::parts]:
        found = read(omis._page(grid))
        if found["fired"] and found["before"]["rows"] != found["after"]["rows"]:
            changed.append([symbol, found])
    return {"grids": len(grids[part::parts]), "changed": changed}


def off_total(row: dict) -> bool:
    return row["total"] is None or abs(row["total"] - sum(row[c] or 0 for c in COLUMNS if c != "total")) > 2


def differences(found: dict) -> dict:
    after = {(r["name"], r["year"]): r for r in found["after"]["rows"]}
    return {
        "fired": found["fired"], "rows": [len(found[side]["rows"]) for side in ("before", "after")],
        "unread": [found[side]["unread"] for side in ("before", "after")],
        "moved": [[r["name"], r["year"]] for r in found["before"]["rows"] if any(
            r[c] is not None and after.get((r["name"], r["year"]), {}).get(c) != r[c] for c in COLUMNS)],
        "off_total": [[r["name"], r["year"]] for r in found["after"]["rows"]
                      if any(r[c] is not None for c in COLUMNS) and off_total(r)]}


def analyse() -> dict:
    companies = json.loads(RAW.read_text(encoding="utf-8"))["companies"]
    frozen = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PARTS.glob("replay-*.json"))]
    neuf = {s: c for s, c in companies.items() if c["query"] != "control"}
    return {
        "C0_control": {s: [sum(r["total"] is not None for r in companies[s]["after"]["rows"]), n,
                           companies[s]["after"]["unread"]] for s, n in CONTROL.items()},
        "C1_gel": {"grids": sum(f["grids"] for f in frozen),
                   "changed": [[s, differences(c)] for f in frozen for s, c in f["changed"]]},
        "panel": {"companies": len(neuf), "served": sum(bool(c["after"]["rows"]) for c in neuf.values()),
                  "still_empty_unread": sorted(s for s, c in neuf.items()
                                               if not c["after"]["rows"] and c["after"]["unread"]),
                  "changed": {s: differences(c) for s, c in neuf.items()
                              if c["fired"] and c["before"]["rows"] != c["after"]["rows"]}},
        "C5_slowest": sorted(([c["after"]["seconds"], s] for s, c in companies.items()), reverse=True)[:3]}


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
    PARTS.mkdir(parents=True, exist_ok=True)
    try:
        if args.panel:
            if not LIST.exists():  # une liste fixee ne se refait pas
                chosen = panel()
                LIST.write_text(json.dumps(chosen, separators=(",", ":")) + "\n", encoding="utf-8")
                sys.stdout.write(f"{len(chosen)} circulaires\n")
            return 0
        for name, work in (("fetch", fetch), ("replay", replay)):
            if asked := getattr(args, name):
                part, parts = map(int, asked.split("/"))
                result = work(part, parts)
                (PARTS / f"{name}-{part}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
                sys.stdout.write(f"{name} {asked} : {len(result)} ecrits\n")
                return 0
    except OSError as e:
        sys.stdout.write(f"SEC illisible ({type(e).__name__}: {e}) : rien ecrit\n")
        return 3
    if not RAW.exists():
        companies: dict = {}
        for path in sorted(PARTS.glob("fetch-*.json")):
            companies |= json.loads(path.read_text(encoding="utf-8"))
        if missing := set(json.loads(LIST.read_text(encoding="utf-8"))) - set(companies):
            sys.stdout.write(f"{len(missing)} circulaires pas encore lues : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps({"read_at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()),
                                   "companies": companies}, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    result = analyse()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":"))[:9000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

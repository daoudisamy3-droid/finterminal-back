"""D203-24 : des tableaux de paie reconnus mais vides (EVFM, SURG, AMTX, ACCS, TSGB).

    python -m scripts.measure_paie_intitules_restants --panel        # fixe la liste des circulaires
    python -m scripts.measure_paie_intitules_restants --fetch 0/12   # lit une part a la SEC et la fige
    python -m scripts.measure_paie_intitules_restants --replay 0/24  # rejoue une part des grilles gelees
    python -m scripts.measure_paie_intitules_restants                # reunit les parts et les analyse

Les parts sont independantes : quatre a la fois au plus, pour la memoire du poste et la SEC.
La chaine d'avant (`BEFORE`) n'est rejouee que la ou une regle neuve a change quelque chose :
ailleurs, rien ne peut differer. Protocole : docs/phase0/paie-intitules-restants.md.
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

import lxml.html

from app.services import governance
from scripts import measure_exercices_omis as omis
from scripts import measure_paie_seul_montant as earlier
from scripts import measure_tableau_annonce as annonce
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

LIST = ROOT / "paie-intitules-restants-panel.json"
RAW = ROOT / "paie-intitules-restants-brut.json"
OUT = ROOT / "paie-intitules-restants.json"
PARTS = ROOT.parent.parent / "mesures" / "d20324_parts"
BEFORE = "a4d6fc5e"
CONTROL = {"EVFM": 6, "SURG": 7, "AMTX": 8, "ACCS": 6, "TSGB": 9, "BBLG": 0}
TABLE = '"Summary Compensation Table" '
QUERIES = (TABLE + '"Retention Bonus" "smaller reporting company"', TABLE + '"Warrant Awards"',
           TABLE + '"Long-Term Compensation" "Securities Underlying"', TABLE + '"Signing Bonus" "Annual Bonus"')
PERIODS = tuple((f"{y}-01-01", f"{y}-12-18") for y in (2026, 2025, 2024, 2023))
PER_QUERY = 50
_WARRANT = re.compile(r"\s*options?\s*/\s*warrants?\s*awards?\b", re.I)
_chains: dict[str, Any] = {}
_fired: list[str] = []


def start_chains() -> None:
    """Les deux chaines, et des temoins qui notent quand une regle neuve change une decision."""
    base.BEFORE = BEFORE
    before = base._governance_before()
    _chains.update(before=(before, base._extractor(before)), after=(governance, base._extractor(governance)))

    def watch(name: str, rule: str, differs: Any) -> None:
        current = getattr(governance, name)

        def watched(*args: Any) -> Any:
            result = current(*args)
            if differs(result, *args):
                _fired.append(rule)
            return result

        setattr(governance, name, watched)

    watch("_with_one_bonus", "R1", lambda result, grid, _: result is not grid)
    watch("_stacked_grid", "R3", lambda result, *args: result != before._stacked_grid(*args))
    watch("_names_after_a_gap", "R4", lambda result, _: bool(result))
    watch("_lone_pay_holds", "R5", lambda result, *args: result != before._lone_pay_holds(*args))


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
            if any(_WARRANT.match(td.text_content() or "") for td in tree.iter("td", "th")):
                _fired.append("R2")
            result["fired"] = sorted(set(_fired))
            if not result["fired"]:
                break
    if result["fired"] and result["before"]["rows"] != result["after"]["rows"]:
        served = {f"{r['total']:,}" for r in result["after"]["rows"] if r["total"]}
        grids = governance._titled_grids(_chains["after"][1], tree, False, loose=True)
        result["grid"] = next(([[c for c in row if c] for row in g][:40] for g in grids
                               if any(governance._amount_cells(row) & served for row in g)), None)
    return result


def panel() -> dict:
    """La plus recente circulaire de chaque societe qu'aucun panel de D203-20 ou D203-21 n'a lue."""
    known: dict[str, dict] = json.loads(earlier.LIST.read_text(encoding="utf-8"))
    for path in (annonce.RAW, annonce.RAW_2, annonce.RAW_3):
        known |= json.loads(path.read_text(encoding="utf-8"))["companies"]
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
                if (kept == PER_QUERY or symbol is None or symbol in chosen or symbol in known
                        or not document.endswith(("htm", "html"))):
                    continue
                kept += 1
                chosen[symbol] = {"query": query, "filed": hit["_source"]["file_date"], "cik": cik,
                                  "accession": accession, "document": document}
    return {s: {k: known[s][k] for k in ("filed", "cik", "accession", "document")} | {"query": "control"}
            for s in CONTROL} | chosen


def fetch(part: int, parts: int) -> dict:
    start_chains()
    mine = list(json.loads(LIST.read_text(encoding="utf-8")).items())[part::parts]

    def page(entry: tuple[str, dict]) -> bytes | str:
        row = entry[1]
        try:
            return get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                       f"{row['accession'].replace('-', '')}/{row['document']}")
        except OSError as e:  # la cause est figee avec la societe
            return type(e).__name__

    with ThreadPoolExecutor(2) as web:
        return {symbol: row | ({"_error": body} if isinstance(body, str) else read(lxml.html.fromstring(body)))
                for (symbol, row), body in zip(mine, web.map(page, mine))}


def replay(part: int, parts: int) -> dict:
    start_chains()
    cached = PARTS / "grids.json"
    if not cached.exists():  # relire tous les gels coute plus que rejouer une part
        cached.write_text(json.dumps([(s, g) for s, t, g in base.cases._seen()
                                      if t == "executives" and base._is_pay_table(g)]), encoding="utf-8")
    grids = json.loads(cached.read_text(encoding="utf-8"))[part::parts]
    changed = []
    for symbol, grid in grids:
        found = read(omis._page(grid))
        if found["fired"] and found["before"]["rows"] != found["after"]["rows"]:
            changed.append([symbol, found])
    return {"grids": len(grids), "changed": changed}


def analyse() -> dict:
    companies = json.loads(RAW.read_text(encoding="utf-8"))["companies"]
    frozen = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PARTS.glob("replay-*.json"))]
    neuf = {s: c for s, c in companies.items() if c["query"] != "control" and "_error" not in c}
    return {
        "C0_control": {s: [sum(r["total"] is not None for r in companies[s]["after"]["rows"]), n,
                           companies[s]["after"]["unread"]] for s, n in CONTROL.items()},
        "C1_gel": {"grids": sum(f["grids"] for f in frozen),
                   "changed": [[s, earlier.differences(c)] for f in frozen for s, c in f["changed"]]},
        "panel": {"companies": len(neuf), "served": sum(bool(c["after"]["rows"]) for c in neuf.values()),
                  "errors": [s for s, c in companies.items() if "_error" in c],
                  "still_empty_unread": sorted(s for s, c in neuf.items()
                                               if not c["after"]["rows"] and c["after"]["unread"]),
                  "changed": {s: earlier.differences(c) for s, c in neuf.items()
                              if c["fired"] and c["before"]["rows"] != c["after"]["rows"]}},
        "C5_slowest": sorted(([c["after"]["seconds"], s] for s, c in companies.items() if "after" in c),
                             reverse=True)[:3]}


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
    if not RAW.exists():
        companies: dict = {}
        for path in sorted(PARTS.glob("fetch-*.json")):
            companies |= json.loads(path.read_text(encoding="utf-8"))
        wanted = set(json.loads(LIST.read_text(encoding="utf-8")))
        if wanted - set(companies) or sum("_error" in c for c in companies.values()) > len(wanted) // 20:
            sys.stdout.write("panel incomplet ou illisible : rien ecrit\n")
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

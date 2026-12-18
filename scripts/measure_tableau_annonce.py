"""D203-20 : un tableau de paie sans titre, annonce par une phrase, n'est pas lu (NTRB, PANL).

    python -m scripts.measure_tableau_annonce --fetch    # lit la SEC, fige le panel
    python -m scripts.measure_tableau_annonce            # analyse le gel et rejoue les grilles concernees

Meme lecture qu'a D203-19 (`measure_titre_sans_table`), avec la chaine d'avant ce lot.
Protocole : docs/phase0/tableau-annonce-par-une-phrase.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from typing import Any

from app.services import governance
from scripts import measure_actions_en_prime as bonus
from scripts import measure_exercices_omis as omis
from scripts import measure_tableau_de_cibles as base
from scripts import measure_titre_sans_table as titre
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get
from scripts.measure_numero_du_bulletin import SEARCH

RAW = ROOT / "tableau-annonce-brut.json"  # le premier panel, qui a fait ajouter R3 et R4
RAW_2 = ROOT / "tableau-annonce-brut-2.json"  # le second, qui a fait ajouter R5
RAW_3 = ROOT / "tableau-annonce-brut-3.json"
OUT = ROOT / "tableau-annonce.json"
BEFORE = "235f7beb"
CONTROL = {"NTRB": 8, "MDBH": 6, "PANL": 6, "BNKK": 7, "ITP": 0}
WITHOUT = ' -"Summary Compensation Table"'
QUERIES = ('"Name and Principal Position"' + WITHOUT, '"All Other Compensation"' + WITHOUT)
PERIODS = (("2026-05-01", "2026-12-18"), ("2026-01-01", "2026-04-30"), ("2025-07-01", "2025-12-31"),
           ("2025-01-01", "2025-06-30"), ("2024-01-01", "2024-12-31"), ("2023-01-01", "2023-12-31"))
OLDER = (("2022-01-01", "2022-12-31"), ("2021-01-01", "2021-12-31"), ("2020-01-01", "2020-12-31"),
         ("2019-01-01", "2019-12-31"))
SEARCHES_2 = ([(q, p) for q in QUERIES for p in OLDER]
              + [(q + WITHOUT, p) for q in ('"Executive Compensation Table"',
                                            '"compensation of our named executive officers"') for p in PERIODS + OLDER])
SEARCHES_3 = [(q, (f"{y}-01-01", f"{y}-12-31")) for q in QUERIES for y in range(2018, 2013, -1)]
PER_QUERY = 60
COLUMNS = governance._COMPENSATION_COLUMNS
_NEW_HEADERS = re.compile(r"\s*(?:options?\s*/\s*awards?\b|shares\W*(?:\(\$\)|\$|\(\w{1,2}\)|\W)*$)", re.I)


def search(query: str, start: str, end: str) -> list[dict]:
    """Au plus cent circulaires. La recherche rend parfois sa propre panne en 200, sans « hits »."""
    url = SEARCH + urllib.parse.urlencode({
        "q": query, "forms": "DEF 14A", "dateRange": "custom", "startdt": start, "enddt": end})
    for _ in range(8):
        if "hits" in (found := json.loads(get(url))):
            return found["hits"]["hits"]
        time.sleep(5)
    raise OSError("recherche plein texte en panne")


def panel(control: tuple[str, ...], searches: list, known: set[str]) -> dict[str, dict]:
    tickers: dict[int, str] = {}
    by_symbol: dict[str, int] = {}
    for row in json.loads(get("https://www.sec.gov/files/company_tickers.json")).values():
        tickers.setdefault(row["cik_str"], row["ticker"])
        by_symbol[row["ticker"]] = row["cik_str"]
    chosen: dict[str, dict] = {}
    for symbol in control:
        filed = json.loads(get(f"https://data.sec.gov/submissions/CIK{by_symbol[symbol]:010d}.json"))["filings"]["recent"]
        i = filed["form"].index("DEF 14A")
        chosen[symbol] = {"query": "control", "filed": filed["filingDate"][i], "cik": by_symbol[symbol],
                          "accession": filed["accessionNumber"][i], "document": filed["primaryDocument"][i]}
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda asked: search(asked[0], *asked[1]), searches))
    for (query, _), hits in zip(searches, answers):
        kept = 0
        for hit in hits:
            accession, document = hit["_id"].split(":", 1)
            cik = int(hit["_source"]["ciks"][0])
            symbol = tickers.get(cik)
            if (kept == PER_QUERY or symbol is None or symbol in chosen or symbol in known
                    or not document.endswith(("htm", "html"))):
                continue
            kept += 1
            chosen[symbol] = {"query": query, "filed": hit["_source"]["file_date"], "cik": cik,
                              "accession": accession, "document": document}
    return chosen


def read(item: tuple[str, dict, bytes]) -> tuple[str, dict]:
    import lxml.html

    symbol, row, page = item
    tree = lxml.html.fromstring(page)
    extractor = titre._chains[1][1]
    titled = next(governance._titled_grids(extractor, tree, False, loose=True, announced=False), None) is not None
    tables = [] if titled else list(governance._announced_tables(extractor, tree))
    result = row | {"chars": len(page), "titled": titled, "announced": len(tables), "why": [
        [" ".join(" ".join(t.xpath("preceding::text()[position()<40]")).split())[-300:],
         [[c for c in r if c] for r in extractor._extract_table_grid(t)][:24]] for t in tables]}
    if titled and any(_NEW_HEADERS.match(" ".join((td.text_content() or "").split())) for td in tree.iter("td", "th")):
        result["why"] = ["intitule de R2"]
    if not result["why"]:
        return symbol, result
    for side, (rules, chain) in zip(("before", "after"), titre._chains):
        started = time.perf_counter()
        rows = base._rows(chain.extract_summary_compensation(tree))
        result[side] = {"rows": rows, "seconds": round(time.perf_counter() - started, 2),
                        "unread": rules.unread_pay_rows(rows, chain, tree)}
    return symbol, result


def fetch(control: tuple[str, ...], searches: list, known: set[str]) -> dict:
    chosen = panel(control, searches, known)
    if RAW_2.exists():  # REKR, la circulaire de 2019 du second panel
        chosen["REKR"] = {k: v for k, v in json.loads(RAW_2.read_text(encoding="utf-8"))["companies"]["REKR"].items()
                          if k in ("query", "filed", "cik", "accession", "document")}

    def page(entry: tuple[str, dict]) -> tuple[str, dict, bytes]:
        symbol, row = entry
        return symbol, row, get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                                f"{row['accession'].replace('-', '')}/{row['document']}")

    with ThreadPoolExecutor(6) as web, ProcessPoolExecutor(4, initializer=start_chains) as pool:
        jobs = [pool.submit(read, item) for item in web.map(page, chosen.items())]
        companies = dict(job.result() for job in jobs)
    return {"read_at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "companies": companies}


def start_chains() -> None:
    titre.BEFORE = BEFORE  # un processus neuf relit le module
    titre.start_chains()


def _can_change(grid: list[list[str]]) -> bool:
    """R2 a ses intitules, R5 son mot ; R3 ne joue que si un meme nom ouvre deux lignes."""
    names = [first[:8].lower() for row in grid if (first := " ".join(next((c for c in row if c.strip()), "").split()))
             and re.match(r"[^\W\d_]{2}", first)]
    return (len(set(names)) < len(names) or any(re.search(r"advis[eo]r", c, re.I) for row in grid for c in row)
            or any(_NEW_HEADERS.match(c) for row in grid[:12] for c in row))


def replay_part(part: int) -> dict[str, Any]:
    grids = [g for g in base.cases._seen() if g[1] == "executives" and _can_change(g[2])][part::4]
    omis.base.cases._seen = lambda: grids
    bonus.BEFORE = BEFORE
    return bonus.replay()


def replay() -> dict[str, Any]:
    """C1 et C6 : les grilles de dirigeants gelees ou R2, R3 ou R5 peut jouer, en quatre parts.

    Les 2 653 grilles ont ete rejouees en entier avec R1 a R4 : seule REBN changeait.
    """
    total: dict[str, Any] = {}
    with ProcessPoolExecutor(4) as pool:
        for part in pool.map(replay_part, range(4)):
            for key, value in part.items():
                if isinstance(value, dict):
                    total.setdefault(key, {}).update(value)
                else:
                    total[key] = total[key] + value if key in total else value
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        asked = {RAW: (tuple(CONTROL), [(q, p) for q in QUERIES for p in PERIODS]),
                 RAW_2: (("NNVC", "ROLR"), SEARCHES_2), RAW_3: ((), SEARCHES_3)}
        path = next((p for p in asked if not p.exists()), None)
        if path is None:  # un gel ne se relit pas
            return 0
        known = {s for p in asked if p.exists() for s in json.loads(p.read_text(encoding="utf-8"))["companies"]}
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
            return 3
        try:
            raw = fetch(*asked[path], known)
        except OSError as e:
            sys.stdout.write(f"SEC illisible ({type(e).__name__}: {e}) : rien ecrit\n")
            return 3
        path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    result: dict[str, Any] = {}
    for name, path, control in (("panel_1", RAW, CONTROL), ("panel_2", RAW_2, {"NNVC": 4, "ROLR": 11}),
                                ("panel_3", RAW_3, {"REKR": 6})):
        raw = json.loads(path.read_text(encoding="utf-8"))
        companies = raw["companies"]
        analysed = titre.analyse(companies)
        analysed["gained"] = {s: counts[:2] for s, counts in analysed["gained"].items()}
        result[name] = {
            "read_at": raw["read_at"], "untitled": sum(not c["titled"] for c in companies.values()), **analysed,
            "C0_control": {s: [len(companies[s].get("after", {"rows": []})["rows"]), n] for s, n in control.items()},
            "C5_slowest": sorted(([c["after"]["seconds"], s] for s, c in companies.items() if c["why"]),
                                 reverse=True)[:5]}
    result["C1_C6_gel"] = replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":"))[:9000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""D203-19 : un tableau de paie titre sans le mot « Table » n'est pas lu (PCAR, RBC).

    python -m scripts.measure_titre_sans_table --fetch    # lit la SEC, fige le panel
    python -m scripts.measure_titre_sans_table            # analyse le gel et rejoue les grilles concernees

Chaque circulaire ou la regle peut jouer est lue avec la chaine d'avant le lot (`BEFORE`) et la
courante ; les autres sont identiques par construction, et comptees.
Protocole : docs/phase0/titre-sans-table.md.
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
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get
from scripts.measure_numero_du_bulletin import SEARCH

RAW = ROOT / "titre-sans-table-brut.json"
OUT = ROOT / "titre-sans-table.json"
BEFORE = "bdad95bb"
# titre : accession de la circulaire lue a D203-18, document, lignes attendues
CONTROL = {"PCAR": 15, "RBC": 15, "COFS": 7, "DOMH": 5, "CVGI": 12}
QUERIES = ('"Summary Compensation" -"Summary Compensation Table"', '"Summary of Executive Compensation"',
           '"Summary of Compensation Table"', '"Discretionary Bonus"')
PER_QUERY = 60
COLUMNS = governance._COMPENSATION_COLUMNS
_BONUS = re.compile(r"discretionary\s*bonus", re.I)
_chains: list[Any] = []


def hits(query: str, start: str = "2025-01-01") -> list[dict]:
    found: list[dict] = []
    for at in (0, 100):
        url = SEARCH + urllib.parse.urlencode({
            "q": query, "forms": "DEF 14A", "dateRange": "custom", "startdt": start,
            "enddt": "2026-12-18", "from": at})
        found += json.loads(get(url))["hits"]["hits"]
    return found


def panel() -> dict[str, dict]:
    """La derniere circulaire de chaque societe rendue, `PER_QUERY` au plus par phrase."""
    tickers: dict[int, str] = {}
    for row in json.loads(get("https://www.sec.gov/files/company_tickers.json")).values():
        tickers.setdefault(row["cik_str"], row["ticker"])
    chosen: dict[str, dict] = {}
    for query in QUERIES:
        latest: dict[str, dict] = {}
        for hit in hits(query):
            accession, document = hit["_id"].split(":", 1)
            symbol = tickers.get(int(hit["_source"]["ciks"][0]))
            if symbol is None or symbol in chosen or not document.endswith(("htm", "html")):
                continue
            row = {"query": query, "filed": hit["_source"]["file_date"], "cik": int(hit["_source"]["ciks"][0]),
                   "accession": accession, "document": document}
            if symbol not in latest or row["filed"] > latest[symbol]["filed"]:
                latest[symbol] = row
        chosen |= dict(list(latest.items())[:PER_QUERY])
    return chosen


def start_chains() -> None:
    base.BEFORE = BEFORE
    rules = base._governance_before(), governance
    _chains[:] = [(r, base._extractor(r)) for r in rules]


def can_change(extractor: Any, tree: Any) -> list[str]:
    """Les passages que seul le titre neuf reconnait, et l'intitule neuf : sinon rien ne change."""
    old = _chains[0][0]
    texts = {" ".join((el.text_content() or "").replace("\u200b", "").split())
             for el in tree.iter() if el.tag in extractor._HEADING_TAGS}
    titles = {t for t in texts if 0 < len(t) <= 150 and governance._LOOSE_TITLE.fullmatch(t.lower())
              and not old._LOOSE_TITLE.fullmatch(t.lower()) and not old._SCT_TITLE.fullmatch(t.lower())}
    cells = {t for t in texts | {" ".join(td.text_content().split()) for td in tree.iter("td")}
             if len(t) < 60 and _BONUS.match(t)}
    return sorted(titles) + sorted(cells)


def read(item: tuple[str, dict, bytes]) -> tuple[str, dict]:
    import lxml.html

    symbol, row, page = item
    tree = lxml.html.fromstring(page)
    result = row | {"chars": len(page), "why": can_change(_chains[1][1], tree)}
    if not result["why"]:
        return symbol, result
    for side, (rules, extractor) in zip(("before", "after"), _chains):
        started = time.perf_counter()
        rows = base._rows(extractor.extract_summary_compensation(tree))
        seconds = round(time.perf_counter() - started, 2)
        result[side] = {"rows": rows, "seconds": seconds, "unread": rules.unread_pay_rows(rows, extractor, tree)}
    return symbol, result


def fetch() -> dict:
    chosen = panel()

    def page(entry: tuple[str, dict]) -> tuple[str, dict, bytes]:
        symbol, row = entry
        return symbol, row, get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                                f"{row['accession'].replace('-', '')}/{row['document']}")

    # Quatre lecteurs : la chaine garde son etat dans le module d'edgartools, et la page pese des dizaines de Mo.
    with ThreadPoolExecutor(6) as web, ProcessPoolExecutor(4, initializer=start_chains) as pool:
        jobs = [pool.submit(read, item) for item in web.map(page, chosen.items())]
        companies = dict(job.result() for job in jobs)
    return {"read_at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "companies": companies}


def off_total(row: dict) -> bool:
    return row["total"] is None or abs(row["total"] - sum(row[c] or 0 for c in COLUMNS if c != "total")) > 2


def analyse(companies: dict[str, dict]) -> dict:
    played = {s: c for s, c in companies.items() if c["why"]}
    changed = {s: c for s, c in played.items() if c["before"]["rows"] != c["after"]["rows"]}
    moved, off = {}, []
    for symbol, c in changed.items():
        after = {(r["name"], r["year"]): r for r in c["after"]["rows"]}
        moves = [[r["name"], r["year"]] for r in c["before"]["rows"]
                 if any(r[k] is not None and after.get((r["name"], r["year"]), {}).get(k) != r[k] for k in COLUMNS)]
        if moves:
            moved[symbol] = moves
        off += [[symbol, r["name"], r["year"]] for r in c["after"]["rows"]
                if any(r[k] is not None for k in COLUMNS) and off_total(r) and r not in c["before"]["rows"]]
    return {
        "companies": len(companies), "can_change": len(played),
        "served": [sum(bool(c[side]["rows"]) for c in played.values()) for side in ("before", "after")],
        "gained": {s: [len(c["before"]["rows"]), len(c["after"]["rows"]), c["why"]] for s, c in changed.items()},
        "C2_changed_amounts": moved, "C2_gained_off_total": off,
        "C4_counts": {s: [c["before"]["unread"], c["after"]["unread"], len(c["after"]["rows"])]
                      for s, c in played.items() if c["before"]["unread"] != c["after"]["unread"]},
        "still_empty": sorted(s for s, c in played.items() if not c["after"]["rows"]),
        "C5_slower": sorted(([round(c["after"]["seconds"] - c["before"]["seconds"], 2), s]
                             for s, c in played.items()), reverse=True)[:3]}


def replay() -> dict:
    """C1 : les seules grilles gelees que R2 peut toucher."""
    grids = [g for g in base.cases._seen()
             if g[1] == "executives" and any(_BONUS.search(c) for row in g[2] for c in row)]
    omis.base.cases._seen = lambda: grids
    bonus.BEFORE = BEFORE
    return {"titles": sorted({g[0] for g in grids})} | bonus.replay()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
            return 3
        try:
            raw = fetch()
        except OSError as e:
            sys.stdout.write(f"SEC illisible ({type(e).__name__}) : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    result = {"read_at": raw["read_at"], "panel": analyse(raw["companies"]),
              "C0_control": {s: [len(c["after"]["rows"]), n, c["after"]["unread"]]
                             for s, n in CONTROL.items() if (c := raw["companies"].get(s)) and c["why"]},
              "C1_gel": replay()}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":"))[:7000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

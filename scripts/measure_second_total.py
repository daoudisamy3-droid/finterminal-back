"""D204 : une seconde colonne « Total ... » prend la place de la paie totale.

    python -m scripts.measure_second_total --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_second_total           # compare sans et avec la regle

Protocole et criteres : docs/phase0/second-total.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_actions_autres_intitules as synonyms
from scripts import measure_cases_voisines as cases
from scripts import measure_entetes_marques as marks
from scripts import measure_paies_en_milliers as search
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "second-total-brut.json"
OUT = ROOT / "second-total.json"
AT = synonyms.CHAIN.index("read_award_synonyms") + 1
CHAIN = (*synonyms.CHAIN[:AT], "read_two_totals", *synonyms.CHAIN[AT:])
QUERIES = ('"total compensation from the fund complex"',
           '"summary compensation table" "SEC total"',
           '"director compensation" "total number of outstanding"')
PER_QUERY = 40


def read(table: str, grid: list, rule: bool) -> list[dict]:
    return marks.read(table, grid, rule, tested="read_two_totals", chain=CHAIN)


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    result = marks.analyse(grids, read)
    for key in ("C3_broken", "pension_is_total_before"):  # propres a D195-1
        del result[key]
    totals = {}
    for symbol, table, grid in grids:
        before, after = read(table, grid, False), read(table, grid, True)
        if before != after:
            old = {(r["name"], r.get("year")): r["total"] for r in before}
            totals[f"{symbol} {table}"] = [
                [r["name"], r.get("year"), old.get((r["name"], r.get("year"))), r["total"],
                 cases._ties(r, TABLES[table])] for r in after]
    return {**result, "before_after_ties": totals}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cases.RAW = RAW
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        panel: list[str] = []
        searches = []
        for query in QUERIES:
            found = search._new_panel(query, set(panel))
            symbols = found.pop("symbols")[:PER_QUERY]
            searches.append({"query": query, **found, "kept": len(symbols)})
            panel += symbols
        raw = {"search": searches, **cases.fetch(panel)}
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    result = {"vu": analyse(cases._seen())}
    if RAW.exists():
        raw = json.loads(RAW.read_text(encoding="utf-8"))
        result["neuf"] = {
            "search": raw["search"], "titles": len(raw["symbols"]),
            "errors": sorted(s for s, v in raw["symbols"].items() if "_error" in v),
            **analyse([(symbol, table, grid) for symbol, tables in cases._grids(RAW).items()
                       for table, grid in tables.items()])}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel_name, part in result.items():
        sys.stdout.write(f"== {panel_name}\n")
        for key, value in part.items():
            sys.stdout.write(f"  {key} {json.dumps(value, ensure_ascii=False)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

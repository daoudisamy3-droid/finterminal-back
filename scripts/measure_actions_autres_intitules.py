"""D198 : les actions recues sous « Share Awards », « RSU Awards » et voisins.

    python -m scripts.measure_actions_autres_intitules --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_actions_autres_intitules           # compare sans et avec la regle

Protocole et criteres : docs/phase0/actions-autres-intitules.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_cases_voisines as cases
from scripts import measure_entetes_marques as marks
from scripts import measure_poste_a_part as position
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "actions-autres-intitules-brut.json"
OUT = ROOT / "actions-autres-intitules.json"
RANKS = 4001, 4400
AT = position.CHAIN.index("read_named_headers") + 1
CHAIN = (*position.CHAIN[:AT], "read_award_synonyms", *position.CHAIN[AT:])
GAINED = ("stock_awards", "option_awards")


def read(table: str, grid: list, rule: bool) -> list[dict]:
    return marks.read(table, grid, rule, tested="read_award_synonyms", chain=CHAIN)


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    result = marks.analyse(grids, read)
    del result["C3_broken"]  # le C3 de D195-1, sans rapport
    touched, gained, people = [], [], {}
    for symbol, table, _, _, _, _ in result["changed"]:
        grid = next(g for s, t, g in grids if (s, t) == (symbol, table)
                    and read(t, g, False) != read(t, g, True))
        before, after = read(table, grid, False), read(table, grid, True)
        new = {(r["name"], r.get("year")): r for r in after}
        for old in before:
            now = new[(old["name"], old.get("year"))]
            fields = [k for k in old if old[k] != now[k] and k != "title"]
            if any(old[k] is not None for k in fields):
                touched.append([symbol, table, old["name"], old.get("year")])
            if set(fields) - set(GAINED):
                gained.append([symbol, table, old["name"], old.get("year"), fields])
        if len(after) > len(before):
            people[f"{symbol} {table}"] = sorted({r["name"] for r in after})
    return {**result, "C3_value_changed": touched, "C3_other_field_filled": gained,
            "names_of_grown_tables": people}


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
        cases.FIRST_RANK, cases.LAST_RANK = RANKS
        raw = cases.fetch(cases._new_panel({symbol for symbol, _, _ in cases._seen()}))
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4 or (
            sum(any((v.get("grids") or {}).values()) for v in raw["symbols"].values()) < 20
        ):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    result = {"vu": analyse(cases._seen())}
    if RAW.exists():
        result["neuf"] = analyse([(symbol, table, grid)
                                  for symbol, tables in cases._grids(RAW).items()
                                  for table, grid in tables.items()])
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, part in result.items():
        sys.stdout.write(f"== {panel}\n")
        for key, value in part.items():
            sys.stdout.write(f"  {key} {json.dumps(value, ensure_ascii=False)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

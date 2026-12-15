"""D197-1 : un poste servi a la place d'une personne, ou attribue a un autre.

    python -m scripts.measure_poste_a_part --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_poste_a_part           # compare sans et avec les regles

Protocole et criteres : docs/phase0/poste-a-part.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from unittest import mock

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts import measure_entetes_marques as marks
from scripts import measure_nom_sous_annee as below
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "poste-a-part-brut.json"
OUT = ROOT / "poste-a-part.json"
RANKS = 3701, 4000
AT = below.CHAIN.index("read_names_below") + 1
CHAIN = (*below.CHAIN[:AT], "read_position_column", *below.CHAIN[AT:])


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """La chaine de l'application ; sans R1 a R3 quand `rule` est faux."""
    if rule:
        return marks.read(table, grid, True, chain=CHAIN)
    old = governance._TITLE_LINE.pattern.replace("sevp|", "").replace(r"|md(?= &|,| and\b)", "")
    assert old != governance._TITLE_LINE.pattern
    with (mock.patch.object(governance, "_TITLE_LINE", re.compile(old, re.I)),
          mock.patch.object(governance, "_TITLE_GOES_ON", re.compile(",$"))):
        return marks.read(table, grid, True, chain=below.CHAIN)


def _money(rows: list[dict]) -> list[tuple]:
    return [tuple(v for k, v in r.items() if k not in ("name", "title")) for r in rows]


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    executives = [(s, g) for s, t, g in grids if t == "executives"]
    money, unprinted, functions, doubled, changed, rows = [], [], [], [], [], 0
    for symbol, grid in executives:
        before, after = read("executives", grid, False), read("executives", grid, True)
        rows += len(after)
        if before == after:
            continue
        if _money(before) != _money(after):
            money.append(symbol)
        if marks._twice(after) > marks._twice(before):
            doubled.append(symbol)
        text = governance._flat_cell(" ".join(c for row in grid for c in row))
        for name in sorted({a["name"] for b, a in zip(before, after) if a["name"] != b["name"]}):
            if any(word not in text for word in name.split()):
                unprinted.append([symbol, name])
            if governance._FUNCTION_WORD.search(name):
                functions.append([symbol, name])
        changed.append({"symbol": symbol, "rows": [
            [a["year"], a["total"], b["name"], b["title"], a["name"], a["title"]]
            for b, a in zip(before, after) if a != b
        ]})
    return {
        "executive_tables": len(executives), "rows": rows, "C1_money_or_rows": money,
        "C2_not_printed": unprinted, "C2_function_word": functions, "C3_duplicates": doubled,
        "changed": changed,
    }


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
            if key != "changed":
                sys.stdout.write(f"  {key} {json.dumps(value, ensure_ascii=False)}\n")
        for table in part["changed"]:
            sys.stdout.write(f"  -- {table['symbol']}\n")
            for row in table["rows"]:
                sys.stdout.write(f"     {' | '.join(map(str, row))}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

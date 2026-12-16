"""D197-2 : un nom de dirigeant garde un morceau de poste, ou un poste porte sa paie.

    python -m scripts.measure_noms_mal_coupes --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_noms_mal_coupes           # compare sans et avec les regles

Protocole et criteres : docs/phase0/noms-mal-coupes.md.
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
from scripts import measure_entete_deux_lignes as chain
from scripts import measure_entetes_marques as marks
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "noms-mal-coupes-brut.json"
OUT = ROOT / "noms-mal-coupes.json"
RANKS = 5301, 5600
NEVER = re.compile(r"(?!)")
# L'etat d'avant la retouche : tout ce que D197-2 change passe par ces noms.
BEFORE = {
    "_TITLE_LINE": re.compile(
        governance._TITLE_LINE.pattern.replace(r"[js]r\.|of |", r"sr\.|"), re.I),
    "_NAME_END": NEVER,
    "_INVISIBLE": NEVER,
    "_NOTE_AFTER_NAME": re.compile(r"(?:\s*\(\w{1,2}\)|(?:\s*,)?\s*\d{1,2}/?|\*)+$"),
}


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """La chaine de l'application ; sans R1 a R4 quand `rule` est faux."""
    if rule:
        return chain.read(table, grid, True)
    with mock.patch.multiple(governance, **BEFORE):
        return chain.read(table, grid, True)


def _money(rows: list[dict]) -> list[tuple]:
    return [tuple(v for k, v in r.items() if k not in ("name", "title")) for r in rows]


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    money, unprinted, doubled, directors, changed, rows = [], [], [], [], [], 0
    for symbol, table, grid in grids:
        before, after = read(table, grid, False), read(table, grid, True)
        rows += len(after)
        if before == after:
            continue
        if table != "executives":
            directors.append(symbol)
            continue
        if _money(before) != _money(after):
            money.append(symbol)
        if marks._twice(after) > marks._twice(before):
            doubled.append(symbol)
        text = governance._INVISIBLE.sub(
            "", governance._flat_cell(" ".join(c for row in grid for c in row)))
        pairs = {}
        for old, now in zip(before, after):
            if old["name"] != now["name"]:
                if any(word not in text for word in now["name"].split()):
                    unprinted.append([symbol, now["name"]])
                pairs[old["name"]] = [now["name"], old["title"], now["title"]]
        changed.append({"symbol": symbol, "names": pairs})
    return {
        "tables": len(grids), "rows": rows, "C1_money_or_rows": money,
        "C1_directors": directors, "C2_not_printed": unprinted, "C3_duplicates": doubled,
        "changed_tables": len(changed),
        "changed_names": sum(len(c["names"]) for c in changed), "changed": changed,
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
            for old, (now, title, new_title) in table["names"].items():
                sys.stdout.write(f"  {table['symbol']} | {old} => {now} | {title} => {new_title}\n")
            if not table["names"]:
                sys.stdout.write(f"  {table['symbol']} | poste seul\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

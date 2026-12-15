"""D195-3 : les actions publiees sur plusieurs colonnes, et les exercices de tirets.

    python -m scripts.measure_actions_plusieurs_colonnes --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_actions_plusieurs_colonnes           # compare sans et avec la regle

Protocole et criteres : docs/phase0/actions-plusieurs-colonnes.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import governance
from scripts import measure_actions_autres_intitules as synonyms
from scripts import measure_cases_voisines as cases
from scripts import measure_entetes_marques as marks
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "actions-plusieurs-colonnes-brut.json"
OUT = ROOT / "actions-plusieurs-colonnes.json"
RANKS = 4401, 4700
TESTED = "read_split_awards"
CONTROL = ("GS", "GEN", "FELE", "MRK")


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """La chaine de l'application sur une grille gelee, puis remise a nu.

    La grille est posee AVANT la chaine : la regle la retouche, `marks.read` la
    poserait par-dessus.
    """
    from edgar.proxy import html_extractor as h

    saved = dict(vars(h))
    patterns = {n: list(getattr(h, n)) for n in governance._EXTRACTOR_PATTERNS}
    try:
        h._find_section_table = lambda *a, **k: True
        h._extract_table_grid = lambda _table: grid
        for step in (*synonyms.CHAIN, *((TESTED,) if rule else ())):
            getattr(governance, step)(h)
        entries = (h.extract_director_compensation if table == "directors"
                   else h.extract_summary_compensation)(True)
        return [dict(vars(entry)) for entry in entries or []]
    finally:
        for name in set(vars(h)) - set(saved):
            delattr(h, name)
        for name, value in saved.items():
            setattr(h, name, value)
        for name, value in patterns.items():
            getattr(h, name)[:] = value


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    grids = [g for g in grids if g[1] == "executives"]
    result = marks.analyse(grids, read)
    for key in ("C3_broken", "pension_is_total_before"):  # propres a D195-1
        del result[key]
    columns = (*TABLES["executives"], "total")
    moved, lost, names, control = [], [], {}, {}
    for symbol, table, grid in grids:
        before, after = read(table, grid, False), read(table, grid, True)
        if symbol in CONTROL:
            control.setdefault(symbol, []).append(
                [len(after), sum(cases._ties(r, TABLES[table]) for r in after)])
        if before == after:
            continue
        new = {(r["name"], r.get("year")): r for r in after}
        for old in before:
            now = new.get((old["name"], old.get("year")))
            if now is None:
                lost.append([symbol, old["name"], old.get("year"),
                             any(old[c] is not None for c in columns)])
                continue
            fields = {c: [old[c], now[c]] for c in columns if old[c] != now[c]}
            if fields:
                moved.append([symbol, old["name"], old.get("year"), fields])
        names[symbol] = sorted({r["name"] for r in after})
    return {**result, "C0_rows_and_tying": control, "C2_rows_gone_was_paid": lost,
            "C3_values_changed": moved, "names": names}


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

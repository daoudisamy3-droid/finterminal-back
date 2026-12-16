"""D195-1 : une note collee ou un « total hors retraite » fausse la colonne.

    python -m scripts.measure_entetes_marques --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_entetes_marques           # compare sans et avec la regle

Protocole et criteres : docs/phase0/entetes-marques.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from types import SimpleNamespace

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "entetes-marques-brut.json"
OUT = ROOT / "entetes-marques.json"
RANKS = 3101, 3300
CHAIN = (
    "relax_proxy_headers", "read_people_names", "read_marked_headers", "read_own_cells",
    "read_offset_amounts", "read_rowspan_headers", "read_stacked_cells",
    "read_shifted_years", "read_restricted_units", "read_option_headers",
    "read_glued_year",
)


def read(table: str, grid: list, rule: bool, tested: str = "read_marked_headers",
         chain: tuple[str, ...] = CHAIN, frozen_grid: bool = True) -> list[dict]:
    """La chaine de lecture de l'application, avec ou sans la regle, puis remise a nu."""
    from edgar.proxy import html_extractor as h

    saved = dict(vars(h))
    patterns = {n: list(getattr(h, n)) for n in governance._EXTRACTOR_PATTERNS}
    try:
        for step in chain:
            if rule or step != tested:
                getattr(governance, step)(h)
        if frozen_grid:
            h._find_section_table = lambda *a, **k: True
            h._extract_table_grid = lambda _table: grid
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


def _pension_is_total(row: dict, columns: tuple[str, ...]) -> bool:
    return bool(row.get("total")) and row.get("pension_change") == row["total"] and any(
        row.get(c) for c in columns if c != "pension_change"
    )


def analyse(grids: list[tuple[str, str, list]], reader=read) -> dict:
    changed, broke_c1, broke_c2, broke_c3, untied_new = [], [], [], [], []
    doubled, partial = [], []
    rows = tying_before = tying_after = pension_before = 0
    for symbol, table, grid in grids:
        columns = TABLES[table]
        before, after = reader(table, grid, False), reader(table, grid, True)
        rows += len(after)
        ties_before = sum(cases._ties(r, columns) for r in before)
        ties_after = sum(cases._ties(r, columns) for r in after)
        tying_before += ties_before
        tying_after += ties_after
        pension_before += sum(_pension_is_total(r, columns) for r in before)
        broke_c3 += [[symbol, table, r["name"], r.get("year")]
                     for r in after if _pension_is_total(r, columns)]
        if before == after:
            continue
        changed.append([symbol, table, len(before), len(after), ties_before, ties_after])
        if len(after) < len(before) or ties_after < ties_before:
            broke_c2.append(changed[-1])
        if _twice(after) > _twice(before):
            doubled.append([symbol, table, _twice(before), _twice(after)])
        if table == "executives" and not before and not all(
            governance._served_whole(SimpleNamespace(**r)) for r in after
        ):
            partial.append(changed[-1])
        new = {(r["name"], r.get("year")): r for r in after}
        for old in before:
            now = new.get((old["name"], old.get("year")))
            if cases._ties(old, columns) and (now is None or not cases._ties(now, columns) or any(
                old[c] is not None and old[c] != now[c] for c in (*columns, "total")
            )):
                broke_c1.append([symbol, table, old["name"], old.get("year")])
        old_rows = {(r["name"], r.get("year")): r for r in before}
        for now in after:
            old = old_rows.get((now["name"], now.get("year")), {})
            fresh = [c for c in (*columns, "total")
                     if now.get(c) is not None and now.get(c) != old.get(c)]
            if fresh and not cases._ties(now, columns):
                untied_new.append([symbol, table, now["name"], now.get("year"), fresh])
    return {
        "tables": len(grids), "rows": rows, "changed_tables": len(changed),
        "tying_before": tying_before, "tying_after": tying_after,
        "pension_is_total_before": pension_before,
        "C1_broken": broke_c1, "C2_broken": broke_c2, "C3_broken": broke_c3,
        "C5_untied_new": untied_new, "C6_new_partial_table": partial,
        "C7_new_duplicates": doubled, "changed": changed,
    }


def _twice(rows: list[dict]) -> int:
    keys = [(r["name"], r.get("year")) for r in rows]
    return len(keys) - len(set(keys))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cases.RAW = RAW
    if args.fetch and not RAW.exists():  # un gel ne se relit pas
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
                text = json.dumps(value, ensure_ascii=False)
                sys.stdout.write(f"  {key} {text[:1500]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

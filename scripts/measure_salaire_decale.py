"""D186 : le salaire de Berkshire etait servi en prime.

    python -m scripts.measure_salaire_decale --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_salaire_decale           # rejoue tous les gels

Protocole et criteres : docs/phase0/salaire-decale.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "salaire-decale-brut.json"
OUT = ROOT / "salaire-decale.json"
CONTROL = "BRK-B"
FIRST_RANK, LAST_RANK = 1201, 1400
# Troisieme panel : juge C2 ter.
RAW3 = ROOT / "salaire-decale-3-brut.json"
THIRD_RANKS = 1401, 1600


def read(table: str, grid: list, rule: bool) -> list[dict]:
    """La chaine de lecture de l'application, avec ou sans R, puis remise a nu."""
    from edgar.proxy import html_extractor as h

    saved = dict(vars(h))
    patterns = {n: list(getattr(h, n)) for n in governance._EXTRACTOR_PATTERNS}
    try:
        governance.relax_proxy_headers(h)
        governance.read_people_names(h)
        governance.read_own_cells(h)
        governance.read_offset_amounts(h)
        if rule:
            governance.read_rowspan_headers(h)
        governance.read_shifted_years(h)
        governance.read_restricted_units(h)
        governance.read_option_headers(h)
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


def _total_only(old: dict, new: dict, columns: tuple[str, ...]) -> bool:
    """C1 bis : seul un total vide arrive, et il couvre les composantes lues."""
    return (
        old.get("total") is None and new.get("total") is not None
        and all(old[k] == new[k] for k in old if k != "total")
        and sum(new.get(c) or 0 for c in columns if c != "total")
        <= new["total"] + cases.SUM_TOLERANCE
    )


def analyse(grids: list[tuple[str, str, list]]) -> dict:
    rows = tying_before = tying_after = 0
    moved, broke_c1, broke_c2, added, broken = [], [], [], [], []
    for symbol, table, grid in grids:
        columns = TABLES[table]
        before, after = read(table, grid, False), read(table, grid, True)
        rows += len(after)
        keys = [(r["name"], r.get("year")) for r in before]
        extra = [r for r in after if (r["name"], r.get("year")) not in keys]
        if len(before) != len(after):
            # C2 ter : rien de perdu, et toute ligne ajoutee tombe sur son total.
            if len(after) - len(extra) != len(before) or not all(
                cases._ties(r, columns) for r in extra
            ):
                broke_c2.append([symbol, table, len(before), len(after)])
                continue
            added.append([symbol, table, len(extra)])
            tying_after += len(extra)
            after = [r for r in after if r not in extra]
        for old, new in zip(before, after):
            tying_before += cases._ties(old, columns)
            tying_after += cases._ties(new, columns)
            if old == new:
                continue
            where = [symbol, table, old["name"], old.get("year")]
            moved.append(where)
            if not cases._ties(new, columns) and not _total_only(old, new, columns):
                broke_c1.append(where)
            if cases._ties(old, columns):
                broken.append(where)
    return {
        "grids": len(grids), "rows": rows, "rows_tying_before": tying_before,
        "rows_tying_after": tying_after, "rows_changed": len(moved),
        "companies_changed": sorted({w[0] for w in moved}),
        "C1bis_broken": broke_c1, "C2ter_broken": broke_c2, "tables_added": added,
        "C3_broken": broken,
    }


def _panel(path) -> list[tuple[str, str, list]]:
    if not path.exists():
        return []
    return [(s, t, g) for s, tables in cases._grids(path).items()
            for t, g in tables.items()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    cases.RAW = RAW
    third = _panel(RAW3)
    keys = {json.dumps(list(g)) for g in third}
    seen = [g for g in cases._seen() if json.dumps(list(g)) not in keys]
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        target = RAW3 if RAW.exists() else RAW
        cases.FIRST_RANK, cases.LAST_RANK = (
            THIRD_RANKS if target == RAW3 else (FIRST_RANK, LAST_RANK))
        raw = cases.fetch(cases._new_panel({symbol for symbol, _, _ in seen}))
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        target.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    new, third = _panel(RAW), _panel(RAW3)
    control = [(t, g) for s, t, g in seen if s == CONTROL and t == "executives"]
    result = {
        "C0_control": {
            label: [[r["name"], r["year"], r["salary"], r["bonus"], r["total"]]
                    for t, g in control for r in read(t, g, rule)][:6]
            for label, rule in (("without_R", False), ("with_R", True))
        },
        "seen": analyse(seen),
        "new": analyse(new),
        "third": analyse(third),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

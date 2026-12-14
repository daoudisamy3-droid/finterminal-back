"""D179 : la colonne « Restricted Stock Units ».

    python -m scripts.measure_unites_restreintes --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_unites_restreintes           # rejoue les trois gels

Protocole et criteres : docs/phase0/unites-restreintes.md.
"""

from __future__ import annotations

import argparse
import json
import sys

from app.services.governance import read_offset_amounts, read_restricted_units
from scripts import measure_montants_decales as d175
from scripts.measure_actions_administrateurs import (
    ROOT,
    TABLES,
    compare,
    replay,
)

RAW = ROOT / "unites-restreintes-brut.json"
RAW2 = ROOT / "unites-restreintes-2-brut.json"
OUT = ROOT / "unites-restreintes.json"
PANELS = {RAW: (441, 600), RAW2: (601, 760)}


def read(table: str, grid: list | None, rule: bool) -> list[dict]:
    """Les lignes servies avant D179 (D172 et D175 comprises), avec ou sans R."""
    from edgar.proxy import html_extractor as h

    names = ("_DIR_COMP_COLUMN_PATTERNS", "_SCT_COLUMN_PATTERNS")
    saved = {n: list(getattr(h, n)) for n in names}
    dollar = h._get_dollar_from_row, getattr(h, "_reads_offset_amounts", False)
    read_offset_amounts(h)
    if rule:
        read_restricted_units(h)
    try:
        return replay(table, grid, True)
    finally:
        h._get_dollar_from_row, h._reads_offset_amounts = dollar
        for name, patterns in saved.items():
            getattr(h, name)[:] = patterns


def moved_or_lost(before: list[dict], after: list[dict]) -> list:
    """C1 bis : par nom et exercice ; un montant peut seulement passer a `stock_awards`.

    Un « nom » revient parfois sur plusieurs lignes (intitule lu comme un nom) :
    chaque ligne d'avant prend la ligne restante qui lui ressemble le plus.
    """
    left, out = list(after), []
    for previous in before:
        key = (previous["name"], previous.get("year"))
        def missing(row: dict) -> list:
            return [c for c, v in previous.items()
                    if v not in (None, "") and row.get(c) != v and row.get("stock_awards") != v]
        same = [r for r in left if (r["name"], r.get("year")) == key]
        if not same:
            out.append([previous["name"], "ligne"])
            continue
        best = min(same, key=lambda r: len(missing(r)))
        left.remove(best)
        out += [[previous["name"], c] for c in missing(best)]
    return out


def analyse(raw: dict) -> dict:
    gains, lost, bis, broken, tables = {}, [], [], [], 0
    for symbol, row in raw["symbols"].items():
        for table in TABLES:
            grid = row.get("grids", {}).get(table)
            if not grid:
                continue
            tables += 1
            before, after = read(table, grid, False), read(table, grid, True)
            found = compare(table, before, after)
            bis += [[symbol, table, *x] for x in moved_or_lost(before, after)]
            lost += [[symbol, table, *x] for x in found["lost"]]
            broken += [{"symbol": symbol, "table": table, **x} for x in found["sum_broken"]]
            if found["gained"]:
                gains[f"{symbol} {table}"] = found["gained"]
    return {
        "symbols": len(raw["symbols"]),
        "unreadable": [s for s, r in raw["symbols"].items() if "_error" in r],
        "tables": tables, "gains": gains, "lost": lost, "lost_c1bis": bis, "sum_broken": broken,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="le second panel")
    args = parser.parse_args(argv)
    if args.fetch:
        d175.FIRST_RANK, d175.LAST_RANK = PANELS[RAW2]
        raw = d175.fetch()
        if sum("grids" in v for v in raw["symbols"].values()) < len(raw["symbols"]) // 2:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW2.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    gels = {name: json.loads(path.read_text(encoding="utf-8"))
            for name, path in (("seen_d172", d175.SEEN_RAW), ("seen_d175", d175.RAW),
                               ("new", RAW), ("new_2", RAW2))}
    cat = gels["seen_d175"]["symbols"]["CAT"]["grids"]["directors"]
    control = all(r["stock_awards"] is None for r in read("directors", cat, False))
    result = {"C0_control": control, **{n: analyse(g) for n, g in gels.items()}}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write("C0_control " + str(control) + "\n")
    for name in gels:
        r = result[name]
        sys.stdout.write(f"{name}: {r['symbols']} societes, gains {list(r['gains'])}, "
                         f"C1bis {r['lost_c1bis']}, somme {len(r['sum_broken'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

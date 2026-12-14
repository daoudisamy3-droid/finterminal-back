"""D183 : des exercices manquent chez JPM et IQV.

    python -m scripts.measure_exercices_manquants --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_exercices_manquants --avant   # fige la lecture du code d'avant
    python -m scripts.measure_exercices_manquants           # compare
    python -m scripts.measure_exercices_manquants --lignes  # grilles a relire (C2)

Protocole et criteres : docs/phase0/exercices-manquants.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT, TABLES

RAW = ROOT / "exercices-manquants-brut.json"
BEFORE = ROOT / "exercices-manquants-avant.json"
OUT = ROOT / "exercices-manquants.json"
LINES = ROOT.parent.parent / "mesures" / "d183_lignes.txt"
CONTROLS = ("JPM", "IQV")
FIRST_RANK, LAST_RANK = 1001, 1120


def _panels() -> tuple[list, list]:
    """(vu, neuf) : chaque grille une fois, les memes des deux cotes d'une comparaison."""
    seen: dict[str, tuple] = {}
    for path in sorted(ROOT.glob("*.json")):
        if path in (RAW, BEFORE):
            continue
        for symbol, tables in cases._grids(path).items():
            for table, grid in tables.items():
                seen.setdefault(json.dumps([symbol, table, grid]), (symbol, table, grid))
    frozen = cases._grids(RAW) if RAW.exists() else {}
    new = [(s, t, g) for s, tables in frozen.items() for t, g in tables.items()]
    return list(seen.values()), new


def _read(grids: list) -> list:
    return [cases.read(table, grid, True) for _, table, grid in grids]


def _values(row: dict, table: str) -> dict:
    return {c: row.get(c) for c in (*TABLES[table], "total")}


def compare(grids: list, before: list, after: list) -> dict:
    lost, filled, gained, untied = [], [], [], []
    for (symbol, table, _), old_rows, new_rows in zip(grids, before, after):
        left = list(new_rows)
        for old in old_rows:
            same = [r for r in left
                    if (r["name"], r.get("year")) == (old["name"], old.get("year"))]
            # Une valeur connue ne change pas ; un vide peut se remplir.
            kept = next((r for r in same if all(
                v is None or r.get(c) == v for c, v in _values(old, table).items())), None)
            if kept is None:
                lost.append([symbol, table, old["name"], old.get("year")])
                continue
            left.remove(kept)
            if _values(kept, table) != _values(old, table):
                filled.append([symbol, table, kept["name"], kept.get("year"), kept.get("total")])
                if not cases._ties(kept, TABLES[table]):
                    untied.append(filled[-1])
        for row in left:
            gained.append([symbol, table, row["name"], row.get("year"), row.get("total")])
            if not cases._ties(row, TABLES[table]):
                untied.append(gained[-1])
    return {
        "grids": len(grids), "rows_before": sum(map(len, before)),
        "rows_after": sum(map(len, after)), "rows_lost_or_changed": lost,
        "rows_filled": filled, "rows_gained": gained, "gained_or_filled_not_tying": untied,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--avant", action="store_true")
    parser.add_argument("--lignes", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        cases.FIRST_RANK, cases.LAST_RANK = FIRST_RANK, LAST_RANK
        raw = cases.fetch(cases._new_panel({s for s, _, _ in _panels()[0]}))
        if sum("_error" in v for v in raw["symbols"].values()) > len(raw["symbols"]) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    seen, new = _panels()
    if args.avant:
        BEFORE.write_text(json.dumps({"seen": _read(seen), "new": _read(new)},
                                     separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    after = {"seen": _read(seen), "new": _read(new)}
    if args.lignes:
        out = []
        for name, grids in (("seen", seen), ("new", new)):
            for (symbol, table, grid), old, now in zip(grids, before[name], after[name]):
                if old == now:
                    continue
                out.append(f"=== {name} {symbol} {table} : {len(old)} -> {len(now)}")
                out += [repr([(i, c[:40]) for i, c in enumerate(cells) if c])
                        for cells in grid if any(cells)]
                out += [f"  > {r['name']} | {r.get('year')} | {r.get('total')}"
                        for r in now if r not in old]
        LINES.write_text("\n".join(out) + "\n", encoding="utf-8")
        return 0
    result = {
        "C0_control": {
            symbol: {
                label: [[r["name"], r.get("year"), r.get("total")]
                        for (s, t, _), rows in zip(seen, readings["seen"])
                        if s == symbol and t == "executives" for r in rows]
                for label, readings in (("before", before), ("after", after))
            }
            for symbol in CONTROLS
        },
        "seen": compare(seen, before["seen"], after["seen"]),
        "new": compare(new, before["new"], after["new"]),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

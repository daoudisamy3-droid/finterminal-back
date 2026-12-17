"""D203-5 : des lignes de paie publiees ne sont pas servies, et rien ne le dit (HWM, AZZ).

    python -m scripts.measure_exercices_non_lus --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_exercices_non_lus           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante, puis
ses lignes payees non servies sont comptees. Protocole : docs/phase0/exercices-non-lus.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from types import SimpleNamespace

from app.services import governance
from scripts import measure_exercice_dans_le_nom as named
from scripts import measure_exercices_omis as omis
from scripts import measure_lignes_glissees as shifted
from scripts import measure_total_sous_salaire as low
from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "exercices-non-lus-brut.json"
OUT = ROOT / "exercices-non-lus.json"
BEFORE = "a12a706e"
CONTROL = {"HWM": 16, "AZZ": 14}
OPEN = (*CONTROL, "PHM", "CERT", "FSLY", "EFX", "LFCR", "THRY", "BB", "MDXG", "LAZ", "ABT", "EMN",
        "MTN", "PJT", "ROL", "EOG", "CRWD", "MU", "EL", "APH")


def panels() -> dict[str, list[str]]:
    """`neuf` : ni tableau gele, ni circulaire relue par un lot de paie passe."""
    read = {s for path in (omis.RAW, named.RAW, low.RAW, low.RAW_2)
            for rows in json.loads(path.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    return omis.panels(OPEN, read)


def _unread(rows: list[dict], extractor, tree) -> dict:
    """Le compte servi, et les lignes qu'il vise, pour la relecture a la main."""
    started = time.perf_counter()
    count = governance.unread_pay_rows(rows, extractor, tree)
    result = {"count": count, "seconds": round(time.perf_counter() - started, 2)}
    if count:
        served = {row["total"] for row in rows} - {None}
        result["lines"] = [
            [" ".join(c.split())[:40] for c in row if c.strip()]
            for grid in governance._titled_grids(extractor, tree, False, loose=True) for row in grid
            if any(map(governance._is_bare_year, row)) and len(governance._amount_cells(row)) > 1
            and not served & set(map(extractor._parse_comp_dollar, row))][:20]
    return result


def fetch(titles: dict[str, list[str]]) -> dict:
    """Comme `omis.fetch`, avec le compte des lignes non servies."""
    fetch_one = omis.base._fetch_one

    def one(symbol: str, before, after) -> dict:
        seen: dict = {}

        def extract(tree):
            seen["tree"], seen["rows"] = tree, after.extract_summary_compensation(tree)
            return seen["rows"]

        result = fetch_one(symbol, before, SimpleNamespace(
            extract_summary_compensation=extract,
            extract_director_compensation=after.extract_director_compensation))
        if seen:
            result["unread"] = _unread(omis.base._rows(seen["rows"]), after, seen["tree"])
        return result

    omis.BEFORE, omis.base._fetch_one = BEFORE, one
    try:
        return omis.fetch(titles)
    finally:
        omis.base._fetch_one = fetch_one


def replay() -> dict:
    """Les grilles gelees : ce qui change, et ce que le compte signale."""
    omis.base.BEFORE = BEFORE
    chains = [omis.base._extractor(m) for m in (omis.base._governance_before(), governance)]
    changed, partial, empty, unknown = [], {}, {}, {}
    grids = [(s, g) for s, t, g in omis.base.cases._seen()
             if t == "executives" and omis.base._is_pay_table(g)]
    for symbol, grid in grids:
        tree = omis._page(grid)
        old, new = (omis.base._rows(c.extract_summary_compensation(tree)) for c in chains)
        changed += [symbol] if old != new else []
        count = governance.unread_pay_rows(new, chains[1], tree)
        if count is None:
            unknown[symbol] = len(new)
        elif count:
            (partial if new else empty)[symbol] = [len(new), count]
    return {"grids": len(grids), "changed": changed, "partial": partial, "empty": empty,
            "unknown_served_rows": unknown}


def _counts(rows: dict[str, dict]) -> dict:
    read = {s: r for s, r in rows.items() if "unread" in r}
    served = {s: r for s, r in read.items() if r["executives"]["after"]}
    return {
        "served": len(served),
        "complete": sum(r["unread"]["count"] == 0 for r in served.values()),
        "partial": {s: [r["executives"]["after"], r["unread"]["count"]]
                    for s, r in served.items() if r["unread"]["count"]},
        "unknown": sorted(s for s, r in served.items() if r["unread"]["count"] is None),
        "empty_with_table": {s: r["unread"]["count"] for s, r in read.items()
                             if s not in served and r["unread"]["count"]},
        "empty_unknown": sorted(s for s, r in read.items()
                                if s not in served and r["unread"]["count"] is None),
        "slowest_count_seconds": max(r["unread"]["seconds"] for r in read.values()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(panels())
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    panels_ = json.loads(RAW.read_text(encoding="utf-8"))["panels"]
    result: dict = {
        panel: omis.base.analyse(rows) | {"C1_changed_amounts": shifted.changed_amounts(rows),
                                          "unread": _counts(rows)}
        for panel, rows in panels_.items()}
    result["C0_control"] = {s: [panels_["vu"][s]["executives"]["after"], n] for s, n in CONTROL.items()}
    result["gel"] = replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

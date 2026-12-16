"""D203-4 : des exercices de paie publies ne sont pas servis, sans que rien le dise (EL, SPGI).

    python -m scripts.measure_exercices_omis --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_exercices_omis           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue deux fois, avec la chaine d'avant le lot (`BEFORE`) et la
courante, par les fonctions de D201. Protocole : docs/phase0/exercices-omis.md.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

from app.services import governance
from scripts import measure_lignes_glissees as shifted
from scripts import measure_tableau_de_cibles as base
from scripts import measure_tableaux_vides as empty
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = ROOT / "exercices-omis-brut.json"
OUT = ROOT / "exercices-omis.json"
BEFORE = "e111c4af"
CONTROL = ("EL", "SPGI", "PTC", "ECL", "NCLH", "PINS", "HWM")
OPEN = (*CONTROL, "APH", "CAKE", "WTFC", "STC", "YUMC", "AZZ", "XPO", "PAA", "KR", "EAF", "MAIA",
        "OEC", "PPTA", "NYC", "TSCO", "RBBN", "AFG")
MAX_RANK = 5000
COLUMNS = governance._COMPENSATION_COLUMNS


def panels(known: tuple[str, ...] = OPEN, read_since: frozenset | set = frozenset()) -> dict[str, list[str]]:
    """`neuf` : tableau de dirigeants jamais gele, circulaire jamais relue par D201, D203 ni D203-2."""
    request = urllib.request.Request(
        "https://www.sec.gov/files/company_tickers.json",
        headers={"User-Agent": os.environ["EDGAR_IDENTITY"]},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        table = json.load(response)
    ranked: dict[int, str] = {}
    for key in sorted(table, key=int):
        ranked.setdefault(table[key]["cik_str"], table[key]["ticker"])
    frozen, absent = set(), set()
    for path in sorted(ROOT.glob("*.json")):
        for symbol, tables in base.cases._grids(path).items():
            (frozen if "executives" in tables else absent).add(symbol)
    read = {s for raw in (base.RAW, empty.RAW, shifted.RAW)
            for rows in json.loads(raw.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    names = [s for s in ranked.values() if s not in frozen | read | read_since and s not in known]
    never = [s for s in list(ranked.values())[:MAX_RANK] if s in names and s not in absent]
    return {"vu": list(known), "neuf": [s for s in names if s in absent][::2] + never[::8]}


def fetch(titles: dict[str, list[str]]) -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    base.BEFORE = BEFORE
    chains = base._extractor(base._governance_before()), base._extractor(governance)
    frozen: dict[str, dict] = {}
    for panel, symbols in titles.items():
        rows = frozen[panel] = {}
        for symbol in symbols:
            for attempt in range(ATTEMPTS):
                try:
                    rows[symbol] = base._fetch_one(symbol, *chains)
                    break
                except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                    rows[symbol] = {"_error": type(exc).__name__}
                    time.sleep(5 * (attempt + 1))
            sys.stdout.write(f"{panel} {symbol} {json.dumps(rows[symbol])[:150]}\n")
            sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "panels": frozen}


def _page(grid: list[list[str]]):
    import lxml.html

    rows = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in grid)
    return lxml.html.fromstring(
        f"<html><body><p>Summary Compensation Table</p><table>{rows}</table></body></html>")


def _off_total(row: dict) -> bool:
    return abs((row["total"] or 0) - sum(row[c] or 0 for c in COLUMNS if c != "total")) > 2


def replay() -> dict:
    """Les grilles de paie deja gelees, avant et apres."""
    base.BEFORE = BEFORE
    old_chain, new_chain = base._extractor(base._governance_before()), base._extractor(governance)
    grids = [(s, g) for s, t, g in base.cases._seen() if t == "executives" and base._is_pay_table(g)]
    gained, broken, off = {}, [], []
    for symbol, grid in grids:
        tree = _page(grid)
        old, new = (base._rows(chain.extract_summary_compensation(tree))
                    for chain in (old_chain, new_chain))
        if old == new:
            continue
        now = {(r["name"], r["year"]): r for r in new}
        served = {(r["name"], r["year"]) for r in old}
        gained[symbol] = [len(old), len(new)]
        broken += [[symbol, r["name"], r["year"]] for r in old
                   if any(r[c] is not None and now.get((r["name"], r["year"]), {}).get(c) != r[c]
                          for c in COLUMNS)]
        off += [[symbol, r["name"], r["year"]] for k, r in now.items()
                if k not in served and _off_total(r)]
    return {"grids": len(grids), "titles_gaining": len(gained),
            "rows_added": sum(b - a for a, b in gained.values()),
            "C1_changed": broken, "rows_added_off_total": off, "gained": gained}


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
    result = {panel: base.analyse(rows) | {"C1_changed_amounts": shifted.changed_amounts(rows)}
              for panel, rows in panels_.items()}
    result["C0_control"] = {
        s: [panels_["vu"][s]["executives"][k] for k in ("before", "after")] for s in CONTROL}
    result["gel"] = replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

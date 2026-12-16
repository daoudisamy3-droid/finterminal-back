"""D210 : le tableau des administrateurs est publie, et jamais trouve (WU, KO, ON, CTAS).

    python -m scripts.measure_administrateurs_sans_titre --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_administrateurs_sans_titre           # analyse le gel

Le choix du tableau depend de la page entiere : chaque circulaire est lue deux fois, avec
la chaine d'avant le lot (`BEFORE`) et la courante, par les fonctions de D201.
Protocole et criteres : docs/phase0/administrateurs-sans-titre.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from app.services import governance
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = ROOT / "administrateurs-sans-titre-brut.json"
OUT = ROOT / "administrateurs-sans-titre.json"
BEFORE = "2ac5af05"
CONTROL = "WU"
OPEN = (CONTROL, "KO", "PG", "KKR", "STBI", "GTES", "MSTR", "TTD")


def panels() -> dict[str, list[str]]:
    """Les titres geles sans grille d'administrateurs ; `neuf` n'a pas servi a ecrire la regle."""
    frozen: set[str] = set()
    absent: set[str] = set()
    for path in sorted(ROOT.glob("*.json")):
        if path == RAW:
            continue
        for symbol, tables in base.cases._grids(path).items():
            (frozen if "directors" in tables else absent).add(symbol)
    unseen = sorted(absent - frozen)
    seen = sorted({*unseen[::6], *OPEN})
    return {"vu": seen, "neuf": [s for s in unseen[1::6] if s not in seen]}


def _amounts(row: list[str]) -> list[str]:
    return [c for c in row if governance._amount_cells([c])]


def _source(extractor, tree, rows: list[dict]) -> dict:
    """La grille d'ou viennent les lignes, et la premiere ligne payee du tableau suivant."""
    tables = [extractor._extract_table_grid(t) for t in tree.iter("table")]
    for i, raw in enumerate(tables):
        grid, unit = governance._director_grid(raw)
        names = " ".join(governance._flat_cell(c) for row in grid or [] for c in row)
        if grid and all(r["name"] in names for r in rows):
            after = next((g for g in tables[i + 1:i + 3] if any(map(any, g))), [])
            paid = next((r for r in after if len(_amounts(r)) > 1), None)
            headed = any(governance._FEES_TITLE.search(c) for r in after for c in r)
            return {"grid": [[governance._flat_cell(c) for c in row if c.strip()] for row in grid],
                    "unit": unit, "next_paid_row": None if headed or not paid else
                    [governance._flat_cell(c) for c in paid if c.strip()]}
    return {}


def _fetch_one(symbol: str, before, after) -> dict:
    from edgar import Company

    result = base._fetch_one(symbol, before, after)
    if "directors" in result and not result["directors"]["same"]:
        filing = Company(symbol).get_filings(form="DEF 14A", amendments=False).latest(1)
        result["directors"] |= _source(before, filing.obj()._html_tree, result["directors"]["rows"])
    return result


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    base.BEFORE = BEFORE
    previous = base._governance_before()
    previous.read_director_tables = lambda extractor: None  # l'etape du lot, absente d'avant
    chains = base._extractor(previous), base._extractor(governance)

    def one(symbol: str) -> dict:
        for attempt in range(ATTEMPTS):
            try:
                return _fetch_one(symbol, *chains)
            except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                row = {"_error": type(exc).__name__}
                time.sleep(5 * (attempt + 1))
        return row

    frozen: dict[str, dict] = {}
    with ThreadPoolExecutor(3) as pool:
        for panel, symbols in panels().items():
            frozen[panel] = dict(zip(symbols, pool.map(one, symbols)))
            sys.stdout.write(f"{panel} {len(symbols)}\n")
            sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "panels": frozen}


def analyse(rows: dict[str, dict]) -> dict:
    result = base.analyse(rows)
    result["slowest_directors_seconds"] = max(
        r["directors"]["seconds"] for r in rows.values() if "directors" in r)
    off_row, lost, continued = [], [], {}
    for symbol, row in rows.items():
        table = row.get("directors") or {}
        if "grid" not in table:
            if table and not table["same"]:
                lost.append([symbol, "grille introuvable"])
            continue
        for entry in table["rows"]:
            cells = next((" ".join(r) for r in table["grid"]
                          if r and r[0].startswith(entry["name"])), "")
            for column in governance._DIRECTOR_COLUMNS:
                amount = entry[column]
                if amount and f"{round(amount * table['unit']):,}" not in cells:
                    off_row.append([symbol, entry["name"], column, amount])
        published = [r for r in table["grid"][1:] if len(_amounts(r)) > 1
                     and len(r[0]) > 2 and not r[0].lower().startswith("total")]
        if len(published) > len(table["rows"]):
            lost.append([symbol, len(published), len(table["rows"])])
        if table["next_paid_row"]:
            continued[symbol] = table["next_paid_row"]
    return {**result, "C2_amount_off_its_row": off_row, "C4_rows_lost": lost,
            "C4_next_table": continued}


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
        raw = fetch()
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    panels_ = json.loads(RAW.read_text(encoding="utf-8"))["panels"]
    result = {panel: analyse(rows) for panel, rows in panels_.items()}
    result["C0_control"] = [[r["name"], r["total"]]
                            for r in panels_["vu"][CONTROL]["directors"]["rows"]]
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

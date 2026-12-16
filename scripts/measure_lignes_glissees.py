"""D203-2 : tableaux de paie vides ou a trous (CWT, NWL, CHDN, IT).

    python -m scripts.measure_lignes_glissees --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_lignes_glissees           # analyse le gel

Chaque circulaire est lue deux fois, avec la chaine d'avant le lot (`BEFORE`) et la
courante, par les fonctions de D201. Protocole : docs/phase0/lignes-glissees.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

from app.services import governance
from scripts import measure_tableau_de_cibles as base
from scripts import measure_tableaux_vides as empty
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = ROOT / "lignes-glissees-brut.json"
OUT = ROOT / "lignes-glissees.json"
BEFORE = "e4fb7d26"
CONTROL = ("CWT", "NWL", "CHDN", "IT")
OPEN = (*CONTROL, "BW", "GERN", "CHE", "PRK", "TFX", "BRBR", "CMCO", "HQY", "ROG", "EXP", "PCOR",
        "CLDX", "PCVX", "BARK", "INVH", "HCSG", "MYRG", "KRMN", "CCOI", "IMCR")
MAX_RANK = 5000


def panels() -> dict[str, list[str]]:
    """`neuf` : tableau de dirigeants jamais gele, et circulaire jamais relue par D201 ni D203."""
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
    read = {s for raw in (base.RAW, empty.RAW)
            for rows in json.loads(raw.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    names = [s for s in ranked.values() if s not in frozen | read and s not in OPEN]
    never = [s for s in list(ranked.values())[:MAX_RANK] if s in names and s not in absent]
    return {"vu": list(OPEN), "neuf": [s for s in names if s in absent][::3] + never[::9]}


def _fetch_one(symbol: str, before, after) -> dict:
    """La ligne de D201, et la duree de la lecture d'avant."""
    started = time.perf_counter()
    row = base._fetch_one(symbol, before, after)
    row["seconds"] = round(time.perf_counter() - started, 2)
    return row


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    base.BEFORE = BEFORE
    before = base._governance_before()
    before.read_rows_under_year = lambda extractor: None  # l'etape du lot, absente d'avant
    chains = base._extractor(before), base._extractor(governance)
    frozen: dict[str, dict] = {}
    for panel, symbols in panels().items():
        rows = frozen[panel] = {}
        for symbol in symbols:
            for attempt in range(ATTEMPTS):
                try:
                    rows[symbol] = _fetch_one(symbol, *chains)
                    break
                except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                    rows[symbol] = {"_error": type(exc).__name__}
                    time.sleep(5 * (attempt + 1))
            sys.stdout.write(f"{panel} {symbol} {json.dumps(rows[symbol])[:150]}\n")
            sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "panels": frozen}


def changed_amounts(rows: dict[str, dict]) -> list:
    """C1 : une ligne servie avant qui disparait, ou un montant servi avant qui change."""
    found = []
    for symbol, row in rows.items():
        for table in ("executives", "directors"):
            if row.get(table, {}).get("same", True):
                continue
            new = {(r["name"], r.get("year")): r for r in row[table]["rows"]}
            for old in row[table]["old"]:
                now = new.get((old["name"], old.get("year")), {})
                found += [[symbol, table, old["name"], old.get("year"), column]
                          for column, value in old.items()
                          if isinstance(value, (int, float)) and now.get(column) != value]
    return found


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
    result = {panel: base.analyse(rows) | {"C1_changed_amounts": changed_amounts(rows)}
              for panel, rows in panels_.items()}
    result["C0_control"] = {s: panels_["vu"][s]["executives"]["after"] for s in CONTROL}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

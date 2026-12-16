"""D203 : des tableaux de paie restent vides (PEP, KEX, PBH, SRI, RPAY, PATK).

    python -m scripts.measure_tableaux_vides --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_tableaux_vides           # analyse le gel

Chaque circulaire est lue deux fois, avec la chaine d'avant le lot (`BEFORE`) et la
courante, par les fonctions de D201. Protocole : docs/phase0/tableaux-de-paie-vides.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

from app.services import governance
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = ROOT / "tableaux-de-paie-vides-brut.json"
OUT = ROOT / "tableaux-de-paie-vides.json"
BEFORE = "e8c00833"
CONTROL = ("PEP", "KEX", "PBH", "SRI", "RPAY", "PATK")
OPEN = (*CONTROL, "EG", "MARA", "GTLB", "NNE", "ESE", "GABC", "PKG", "UBSI", "FBRT", "BW", "CWT",
        "CHE", "NWL", "GERN", "LE", "ARWR", "ATNI", "GPN", "MAGN", "PURR", "RLMD", "BCAL")


def panels() -> dict[str, list[str]]:
    """`neuf` : la liste de D201 (aucun tableau de dirigeants trouve), tranches jamais lues."""
    frozen: set[str] = set()
    absent: set[str] = set()
    for path in sorted(ROOT.glob("*.json")):
        if path in (base.RAW, RAW):
            continue
        for symbol, tables in base.cases._grids(path).items():
            (frozen if "executives" in tables else absent).add(symbol)
    unseen = [s for s in sorted(absent - frozen) if s not in OPEN]
    read = {s for rows in json.loads(base.RAW.read_text(encoding="utf-8"))["panels"].values()
            for s in rows}
    return {"vu": list(OPEN), "neuf": [s for i, s in enumerate(unseen)
                                       if i % 5 in (2, 3) and s not in read]}


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    base.BEFORE = BEFORE
    before = base._governance_before()
    before.read_untitled_tables = lambda extractor: None  # l'etape du lot, absente d'avant
    chains = base._extractor(before), base._extractor(governance)
    frozen: dict[str, dict] = {}
    for panel, symbols in panels().items():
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
    result = {panel: base.analyse(rows) for panel, rows in panels_.items()}
    result["C0_control"] = {s: panels_["vu"][s]["executives"]["after"] for s in CONTROL}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

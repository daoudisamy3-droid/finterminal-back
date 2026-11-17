"""Complément de Phase 0 de R24 (R24-1a) — l'erreur de GDPNow selon la position dans le trimestre.

    .venv/Scripts/python -m scripts.measure_gdpnow_horizon
    .venv/Scripts/python -m scripts.measure_gdpnow_horizon --workbook mesures/gdpnow.xlsx

**LECTURE SEULE, sans réseau.** Relit le gel de la Phase 0
(`docs/phase0/gdpnow-brut.json`) et écrit `docs/phase0/gdpnow-horizon.json`.
Protocole et critères : `docs/phase0/gdpnow.md` §7, commité avant ce script
(`43864f8`).

La règle de classe est celle du module servi (`app/services/gdpnow.py`) : la
sonde l'IMPORTE, elle n'en tient pas une seconde copie. `--workbook` rejoue en
plus `parse_workbook` du module sur un classeur téléchargé et le compare au gel.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import date
from pathlib import Path

from app.services import gdpnow as g

BRUT = Path("docs/phase0/gdpnow-brut.json")
OUT = Path("docs/phase0/gdpnow-horizon.json")

C8_MIN_ESTIMATES = 200

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_NO_DATA = 3


def _frozen(brut: dict) -> dict:
    atl = brut.get("atlanta") or {}
    return {
        "track_record": atl.get("track_record") or [],
        "current_evolution": atl.get("current_evolution") or [],
        "archives": atl.get("archives") or [],
    }


def _compare(parsed: dict, frozen: dict) -> dict:
    """Le module lit-il le classeur comme la sonde de la Phase 0 ?"""
    out = {}
    for key in ("track_record", "current_evolution", "archives"):
        a, b = parsed[key], frozen[key]
        # Le classeur publié peut avoir avancé depuis le gel : on compare la
        # partie commune, et on dit ce qui s'est ajouté.
        common = min(len(a), len(b))
        out[key] = {
            "module": len(a),
            "frozen": len(b),
            "common_identical": json.dumps(a[:common], sort_keys=True) == json.dumps(b[:common], sort_keys=True)
            if key != "track_record"
            else json.dumps(a[-common:], sort_keys=True) == json.dumps(b[-common:], sort_keys=True),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workbook", type=Path, help="classeur téléchargé, pour rejouer parse_workbook")
    args = parser.parse_args(argv)

    brut = json.loads(BRUT.read_text(encoding="utf-8"))
    parsed = _frozen(brut)
    if not parsed["track_record"] or not parsed["archives"]:
        sys.stdout.write("gel incomplet : sortie 3\n")
        return EXIT_NO_DATA

    res: dict = {"brut_read_at": brut.get("read_at")}

    # S10
    s10 = g.error_by_horizon(parsed)
    res["S10_error_by_quarter_position_ex2020"] = s10

    # S11 : délai fin du trimestre → publication (archives).
    pubs = {}
    for _, q, _, pub in parsed["archives"]:
        if q and pub:
            pubs[q] = pub
    lags = [(date.fromisoformat(p) - date.fromisoformat(q)).days for q, p in pubs.items()]
    res["S11_publication_lag_days"] = {
        "quarters": len(lags),
        "median": statistics.median(lags),
        "min": min(lags),
        "max": max(lags),
    }

    # Classe de l'estimation en cours du gel (illustration, pas un critère).
    ev = parsed["current_evolution"]
    fred_rows = (brut.get("fred_gdpnow") or {}).get("rows") or []
    if ev and fred_rows:
        q_end = g.quarter_end_of(fred_rows[-1][0])
        res["current_estimate"] = {
            "date": ev[-1]["date"],
            "quarter_end": q_end,
            "days_to_quarter_end": (date.fromisoformat(q_end) - date.fromisoformat(ev[-1]["date"])).days,
            "class": g.horizon_class(ev[-1]["date"], q_end),
        }

    maes = [s10[k]["mae"] for k in g.HORIZON_CLASSES]
    c7 = None if None in maes else all(a > b for a, b in zip(maes, maes[1:]))
    c8 = all(s10[k]["n"] >= C8_MIN_ESTIMATES for k in g.HORIZON_CLASSES)
    res["criteria"] = {
        "C7_ordered": {"mae": maes, "pass": c7},
        "C8_enough": {"n": [s10[k]["n"] for k in g.HORIZON_CLASSES], "pass": c8},
    }

    if args.workbook:
        live = g.parse_workbook(args.workbook.read_bytes())
        res["module_replay"] = None if live is None else _compare(live, parsed)

    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, c in res["criteria"].items():
        sys.stdout.write(f"{name}: {c['pass']}\n")
    if c7 is None:
        return EXIT_NO_DATA
    return EXIT_OK if (c7 and c8) else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())

"""Phase 0 de D220-2 - la circulaire date-t-elle ses exercices un an a cote ?

Protocole et criteres : `docs/phase0/exercice-voisin.md`. Relit le gel de
`scripts.measure_benefice_circulaire`, sans reseau.

    python -m scripts.measure_exercice_voisin                # moitie dev
    python -m scripts.measure_exercice_voisin --moitie neuf
"""

from __future__ import annotations

import argparse
import json
import sys

from app.services import governance
from scripts.measure_benefice_circulaire import FROZEN


def analyse(raw: dict, half: str) -> dict:
    firms = {c: f for c, f in raw["firms"].items() if (int(c) % 2 == 0) == (half == "dev")}
    shifted, near = {}, {}
    for cik, firm in firms.items():
        years, reports = firm["years"], firm["reports"]
        moved = governance.shifted_year_ends(years, reports)
        if moved:
            shifted[firm["name"]] = {"cik": cik, "accn": firm["accn"], "years": years, "moved": moved}
            continue
        for sign in (1, -1):
            matches = [e for e, v in years.items()
                       if governance.matching_powers(v, reports.get(governance.neighbour_end(e, reports, sign)))]
            if len(matches) >= 2:
                near[firm["name"]] = {"cik": cik, "sign": sign, "matches": matches, "years": years, "reports": reports}
    return {"half": half, "firms": len(firms), "shifted": shifted, "near": near}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--moitie", choices=("dev", "neuf"), default="dev")
    args = parser.parse_args(argv)
    if not FROZEN.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    result = analyse(json.loads(FROZEN.read_text(encoding="utf-8")), args.moitie)
    sys.stdout.write(f"{result['half']}: {result['firms']} societes\n")
    for key in ("shifted", "near"):
        sys.stdout.write(f"{key}: {len(result[key])}\n")
        for name, row in result[key].items():
            sys.stdout.write(f"   {name}: {json.dumps(row)}\n".encode("ascii", "replace").decode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

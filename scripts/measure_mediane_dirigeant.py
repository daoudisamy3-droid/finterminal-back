"""D202 : un salaire median servi qui est le total d'un dirigeant.

    python -m scripts.measure_mediane_dirigeant

Protocole et criteres : docs/phase0/mediane-dirigeant.md. Relit les gels
(aucune lecture reseau) : les medianes de D171 et de D173, comparees aux totaux
des dirigeants lus par la chaine de l'application sur les grilles gelees, et aux
totaux balises de chaque exercice.
"""

from __future__ import annotations

import json
import sys

from scripts import measure_cases_voisines as cases
from scripts import measure_mediane_salarie as d173
from scripts import measure_poste_a_part as read_chain
from scripts.measure_actions_administrateurs import ROOT

OUT = ROOT / "mediane-dirigeant.json"


def _medians() -> dict[str, dict]:
    found: dict[str, dict] = {}
    for path in (d173.d171.RAW, d173.FRESH):
        raw = json.loads(path.read_text(encoding="utf-8"))
        for symbol, row in raw["symbols"].items():
            median = (row.get("ratio") or {}).get("median")
            if median is not None:
                found[symbol] = {
                    "median": float(median),
                    "ratio": (row.get("ratio") or {}).get("ratio"),
                    "tagged": sorted({float(y["peo_total_comp"]) for y in row.get("served", [])
                                      if y.get("peo_total_comp")}),
                }
    return found


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    medians = _medians()
    totals: dict[str, set[float]] = {}
    for symbol, table, grid in cases._seen():
        if table == "executives" and symbol in medians:
            totals.setdefault(symbol, set()).update(
                float(r["total"]) for r in read_chain.read("executives", grid, True)
                if r.get("total"))
    equal, near = [], []
    for symbol, line in medians.items():
        every = totals.get(symbol, set()) | set(line["tagged"])
        hit = sorted(t for t in every if abs(t - line["median"]) < 1)
        close = sorted(t for t in every if 0 < abs(t - line["median"]) <= 0.01 * line["median"])
        if hit:
            equal.append({"symbol": symbol, **line, "equal_to": hit})
        elif close:
            near.append({"symbol": symbol, "median": line["median"], "close_to": close})
    result = {
        "medians_read": len(medians),
        "with_executive_grid": sum(1 for s in medians if s in totals),
        "C1_median_equals_a_total": equal,
        "C3_within_1pct_not_equal": near,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

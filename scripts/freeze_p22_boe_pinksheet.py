"""R155 : fige les moyennes annuelles du petrole de la Banque mondiale (lues au MCP, pas au reseau).

    python -m scripts.freeze_p22_boe_pinksheet <reponse_mcp.json>

Le MCP `commodities_pink_sheet_series` sert des points mensuels ; la mesure de
raccord de `measure_p22_boe` ne compare que des ANNEES entieres, donc on ne garde
que les annees a douze mois, moyennees, avec le nombre de mois compte. Une annee
incomplete est ecartee et nommee, jamais moyennee.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "p22-boe-pinksheet.json"


def annuel(history: list[dict]) -> tuple[dict[str, float], list[int]]:
    par_an: dict[int, list[float]] = defaultdict(list)
    for p in history:
        if p.get("value") is not None:
            par_an[int(p["period"][:4])].append(float(p["value"]))
    pleines = {str(a): round(sum(v) / 12, 4) for a, v in sorted(par_an.items()) if len(v) == 12}
    return pleines, sorted(a for a, v in par_an.items() if len(v) != 12)


def main(path: str) -> int:
    rep = json.loads(Path(path).read_text(encoding="utf-8"))
    data = rep["body"]["data"]
    out = {"source": "world_bank via MCP commodities_pink_sheet_series", "updated_on": data.get("updated_on"), "series": {}}
    for cle, s in data["series"].items():
        annees, partielles = annuel(s["history"])
        out["series"][cle] = {"unit": s["unit"], "moyenne_annuelle": annees, "annees_incompletes": partielles}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"{len(out['series'])} series -> {OUT.name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

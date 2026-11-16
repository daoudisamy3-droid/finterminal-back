"""Phase 0 de la dette D12 — un BPA déposé en cents sous l'unité `USD/shares`.

Mesure : `docs/phase0/bpa-echelle.md`. Relit les companyfacts déjà figés dans
`tests/fixtures/xbrl/` : aucun réseau, aucune base, rejouable au bit près.

Pour chaque exercice où le BPA dilué, le résultat net et le nombre moyen
d'actions diluées sont servis, le rapport

    BPA servi / (résultat net / actions diluées)

vaut ~1 quand le BPA est dans l'unité qu'il déclare. Les séries sont lues par
`xbrl_facts.build_concept`, AVANT la garde d'`extract_fundamentals` : la
mesure reste la même une fois la garde posée.

    python -m scripts.measure_bpa_echelle [--json <f>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from app.services import xbrl_facts

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "xbrl"
OUT = ROOT / "docs" / "phase0" / "bpa-echelle.json"


def _series(facts: dict[str, Any], name: str) -> dict[int, dict[str, Any]]:
    taxonomy, currency = xbrl_facts.profile(facts)
    rows, _ = xbrl_facts.build_concept(
        facts, xbrl_facts.CONCEPTS[name], currency, xbrl_facts.taxonomy_order(taxonomy)
    )
    return {row["year"]: row for row in rows}


def measure() -> dict[str, Any]:
    issuers: list[dict[str, Any]] = []
    points: list[dict[str, Any]] = []
    for path in sorted(FIXTURES.glob("*.json")):
        facts = json.loads(path.read_text(encoding="utf-8"))
        taxonomy, currency = xbrl_facts.profile(facts)
        eps = _series(facts, "eps_diluted")
        ni = _series(facts, "net_income")
        sh = _series(facts, "shares_outstanding_diluted")
        compared = 0
        for year in sorted(eps):
            if year not in ni or not sh.get(year, {}).get("value"):
                continue
            implied = ni[year]["value"] / sh[year]["value"]
            if implied == 0:
                continue
            compared += 1
            points.append({
                "fixture": path.stem,
                "year": year,
                "eps_served": eps[year]["value"],
                "implied": round(implied, 6),
                "ratio": round(eps[year]["value"] / implied, 4),
                "form": eps[year]["form"],
                "filed": eps[year]["filed"],
            })
        issuers.append({
            "fixture": path.stem,
            "taxonomy": taxonomy,
            "currency": currency,
            "eps_years": len(eps),
            "years_compared": compared,
        })
    healthy = [p["ratio"] for p in points if abs(p["ratio"]) < 10]
    off = [p for p in points if abs(p["ratio"]) >= 10]
    return {
        "fixtures": len(issuers),
        "issuers": issuers,
        "points_compared": len(points),
        "healthy_ratio_min": min(healthy) if healthy else None,
        "healthy_ratio_max": max(healthy) if healthy else None,
        "off_by_factor": off,
        "points": points,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, default=OUT)
    args = parser.parse_args(argv)
    result = measure()
    args.json.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    sys.stdout.write(
        f"{result['fixtures']} companyfacts, {result['points_compared']} exercices compares, "
        f"sains de {result['healthy_ratio_min']} a {result['healthy_ratio_max']}, "
        f"{len(result['off_by_factor'])} hors bande\n"
    )
    for p in result["off_by_factor"]:
        sys.stdout.write(f"  {p['fixture']} {p['year']} ratio {p['ratio']} ({p['form']} {p['filed']})\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

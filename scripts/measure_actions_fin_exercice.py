"""Phase 0 de D20 — le nombre d'actions de fin d'exercice sur le chemin Yahoo.

Protocole : `docs/phase0/actions-fin-exercice.md` (commité avant toute lecture
au MCP). Une entrée, aucune lecture réseau : les réponses de
`ticker_fundamentals_long` figées dans `docs/phase0/actions-fin-exercice-brut.json`,
champs recopiés par exercice.

    python -m scripts.measure_actions_fin_exercice [--json <f>]

Sortie 3 sans rien écrire si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "actions-fin-exercice-brut.json"
OUT = DOCS / "actions-fin-exercice.json"

#: Protocole §2, fixé avant la lecture.
PANEL_A = (
    "AGM-A AKO-A AKO-B AXIA-P BF-A BF-B BH-A BIO-B BRK-A BRK-B CIG-C CRD-A CRD-B "
    "DCOM-P ETI-P GEF-B GTN-A HEI-A HVT-A LEN-B MKC-V MOG-A MOG-B PBR-A PHXE-P "
    "TAP-A TFIN-P TY-P UHAL-B WSO-B"
).split()
PANEL_B = "ASML.AS 7203.T RIO.L AIXA.DE SAP.DE NESN.SW TSCO.L 6525.T VALE3.SA".split()
PANEL_C = "NOVO-B.CO ERIC-B.ST VOLV-B.ST".split()

#: Protocole §3 : bande des écarts ordinaires, et bornes de la zone grise.
BAND = (0.5, 2.0)
GREY = (0.1, 10.0)


def ratios(entry: dict[str, Any]) -> dict[int, float]:
    """`R = diluée / fin d'exercice` par exercice, les deux servis et > 0."""
    out: dict[int, float] = {}
    for row in entry.get("years") or []:
        dil, end = row.get("shares_outstanding_diluted"), row.get("shares_outstanding_end")
        if isinstance(dil, (int, float)) and isinstance(end, (int, float)) and dil > 0 and end > 0:
            out[int(row["year"])] = dil / end
    return out


def outside(r: float) -> bool:
    return not (BAND[0] <= r <= BAND[1])


def grey(r: float) -> bool:
    return (BAND[1] < r < GREY[1]) or (GREY[0] < r < BAND[0])


def eps_check(entry: dict[str, Any]) -> dict[int, float]:
    """C5 : `(résultat net / BPA dilué) / moyenne diluée`, ≈ 1 si même base."""
    out: dict[int, float] = {}
    for row in entry.get("years") or []:
        ni, eps, dil = row.get("net_income"), row.get("eps_diluted"), row.get("shares_outstanding_diluted")
        if all(isinstance(v, (int, float)) for v in (ni, eps, dil)) and eps and dil:
            out[int(row["year"])] = round((ni / eps) / dil, 4)
    return out


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    by_symbol = {e["symbol"]: e for e in frozen["symbols"]}

    def panel(names: list[str]) -> dict[str, Any]:
        served = [s for s in names if by_symbol.get(s, {}).get("http_status") == 200]
        r = {s: ratios(by_symbol[s]) for s in served}
        flagged = {
            s: {y: round(v, 3) for y, v in rs.items() if outside(v)}
            for s, rs in r.items() if any(outside(v) for v in rs.values())
        }
        values = [v for rs in r.values() for v in rs.values()]
        return {
            "served": len(served),
            "of": len(names),
            "not_served": [s for s in names if s not in served],
            "points": len(values),
            "r_min": round(min(values), 4) if values else None,
            "r_max": round(max(values), 4) if values else None,
            "symbols_outside_band": flagged,
            "symbols_without_point": [s for s, rs in r.items() if not rs],
        }

    a, b, c = panel(PANEL_A), panel(PANEL_B), panel(PANEL_C)
    all_points = [
        (s, y, v)
        for names in (PANEL_A, PANEL_B, PANEL_C)
        for s in names if by_symbol.get(s, {}).get("http_status") == 200
        for y, v in ratios(by_symbol[s]).items()
    ]
    grey_points = [{"symbol": s, "year": y, "r": round(v, 4)} for s, y, v in all_points if grey(v)]
    flagged_symbols = sorted(
        set(a["symbols_outside_band"]) | set(b["symbols_outside_band"]) | set(c["symbols_outside_band"])
    )
    c1_holds = bool(b["points"]) and not b["symbols_outside_band"]
    return {
        "band": list(BAND),
        "grey_bounds": list(GREY),
        "C1_witnesses": b,
        "C1_holds": c1_holds,
        "C2_classes_abroad": c,
        "C3_us_dash_classes": a,
        "C4_grey_points": grey_points,
        "C5_eps_basis_of_diluted": {s: eps_check(by_symbol[s]) for s in flagged_symbols},
        "decision": (
            "withdraw_and_name" if c1_holds and not grey_points
            else "name_grey_points_first" if grey_points
            else "no_ratio_rule"
        ),
        "sources": {s: by_symbol[s].get("source") for s in by_symbol},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if not FROZEN.exists():
        sys.stdout.write("gel MCP absent : rien ecrit\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(
        f"C1 temoins R {result['C1_witnesses']['r_min']}..{result['C1_witnesses']['r_max']} "
        f"({'tenu' if result['C1_holds'] else 'non tenu'}) ; "
        f"C2 {sorted(result['C2_classes_abroad']['symbols_outside_band'])} ; "
        f"C3 {sorted(result['C3_us_dash_classes']['symbols_outside_band'])} ; "
        f"C4 {len(result['C4_grey_points'])} point(s) gris ; decision {result['decision']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

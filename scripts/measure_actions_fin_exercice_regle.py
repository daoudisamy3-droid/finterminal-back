"""D20-1 — la règle par émetteur sur le nombre d'actions de fin d'exercice.

Protocole : `docs/phase0/actions-fin-exercice-regle.md` (commité avant toute
lecture au MCP). Aucune lecture réseau : relit le gel du panel neuf
(`actions-fin-exercice-regle-brut.json`) et celui de D20-0
(`actions-fin-exercice-brut.json`), même forme.

    python -m scripts.measure_actions_fin_exercice_regle [--json <f>]

Sortie 3 sans rien écrire si un gel manque.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from scripts.measure_actions_fin_exercice import FROZEN as FROZEN_D20_0
from scripts.measure_actions_fin_exercice import ratios

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "actions-fin-exercice-regle-brut.json"
OUT = DOCS / "actions-fin-exercice-regle.json"

#: Protocole §1 : bornes écrites dans D20-0 §6.3, avant la lecture.
BAND = (0.9, 1.1)
#: Protocole §4, K3 : « près de la borne ».
NEAR = ((0.8, 0.9), (1.1, 1.25))
#: Protocole §4, K2 : ce que la règle doit retirer des 42 de D20-0, et rien d'autre.
EXPECTED_D20_0 = frozenset({"BRK-B", "BH-A", "AKO-A", "AKO-B", "PBR-A", "BF-A", "BF-B", "GEF-B"})


def inside(r: float) -> bool:
    return BAND[0] <= r <= BAND[1]


def withdrawn(entry: dict[str, Any]) -> bool:
    """La règle : un seul exercice hors bande retire toute la série."""
    return any(not inside(r) for r in ratios(entry).values())


def classify(entry: dict[str, Any]) -> dict[str, Any]:
    """Protocole §3 : chaque exercice hors bande, `événement`, `base` ou `indéterminé`."""
    rows = {int(r["year"]): r for r in entry.get("years") or []}
    points = []
    for year, r in sorted(ratios(entry).items()):
        if inside(r):
            continue
        nxt = (rows.get(year + 1) or {}).get("shares_outstanding_diluted")
        end = rows[year]["shares_outstanding_end"]
        if isinstance(nxt, (int, float)) and nxt > 0:
            s = nxt / end
            kind = "evenement" if inside(s) else "base"
            points.append({"year": year, "r": round(r, 4), "s": round(s, 4), "kind": kind})
        else:
            points.append({"year": year, "r": round(r, 4), "s": None, "kind": "indetermine"})
    kinds = {p["kind"] for p in points}
    verdict = "defaut" if "base" in kinds else "faux_positif" if kinds == {"evenement"} else "indetermine"
    return {"verdict": verdict, "points": points}


def worst(entry: dict[str, Any]) -> float | None:
    rs = list(ratios(entry).values())
    return max(rs, key=lambda r: abs(math.log(r))) if rs else None


def apply_rule(frozen: dict[str, Any]) -> dict[str, Any]:
    served = [e for e in frozen["symbols"] if e.get("http_status") == 200]
    out = {e["symbol"]: classify(e) for e in served if withdrawn(e)}
    kept = {e["symbol"]: worst(e) for e in served if not withdrawn(e)}
    kept_with_point = {s: w for s, w in kept.items() if w is not None}
    near = sorted(
        s for s, w in kept_with_point.items()
        if any(lo <= w < hi if lo < 1 else lo < w <= hi for lo, hi in NEAR)
    )
    return {
        "served": len(served),
        "of": len(frozen["symbols"]),
        "not_served": [e["symbol"] for e in frozen["symbols"] if e.get("http_status") != 200],
        "without_point": sorted(s for s, w in kept.items() if w is None),
        "withdrawn": out,
        "kept_worst_r": {s: round(w, 4) for s, w in sorted(kept_with_point.items())},
        "kept_max_abs_log_r": (
            round(max(abs(math.log(w)) for w in kept_with_point.values()), 4) if kept_with_point else None
        ),
        "near_border": near,
    }


def measure(new: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
    panel = apply_rule(new)
    replay = apply_rule(old)
    false_positives = sorted(s for s, c in panel["withdrawn"].items() if c["verdict"] == "faux_positif")
    k2 = set(replay["withdrawn"]) == EXPECTED_D20_0
    return {
        "band": list(BAND),
        "K1_false_positives": false_positives,
        "K2_replay_d20_0": {
            "holds": k2,
            "withdrawn": sorted(replay["withdrawn"]),
            "expected": sorted(EXPECTED_D20_0),
            "verdicts": {s: c["verdict"] for s, c in sorted(replay["withdrawn"].items())},
        },
        "K3_margin": {
            "kept_max_abs_log_r": panel["kept_max_abs_log_r"],
            "near_border": panel["near_border"],
        },
        "panel": panel,
        "decision": (
            "script_or_freeze_wrong" if not k2
            else "rule_open_for_d20_2" if not false_positives
            else "name_only"
        ),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if not FROZEN.exists() or not FROZEN_D20_0.exists():
        sys.stdout.write("gel MCP absent : rien ecrit\n")
        return 3
    result = measure(
        json.loads(FROZEN.read_text(encoding="utf-8")),
        json.loads(FROZEN_D20_0.read_text(encoding="utf-8")),
    )
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    p = result["panel"]
    sys.stdout.write(
        f"panel {p['served']}/{p['of']} servis ; retires {sorted(p['withdrawn'])} ; "
        f"K1 faux positifs {result['K1_false_positives']} ; "
        f"K2 {'tenu' if result['K2_replay_d20_0']['holds'] else 'NON tenu'} ; "
        f"K3 pres de la borne {result['K3_margin']['near_border']} ; decision {result['decision']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

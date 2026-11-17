"""Phase 0 de R31 — la fiche synthèse d'une page.

Protocole : `docs/phase0/fiche-synthese.md` (§1 à §4 commités avant la lecture).
Relit les valeurs figées `docs/phase0/fiche-synthese-gel.json`, recopiées des
payloads du MCP FinTerminal : aucun réseau, aucune base, rejouable au bit près.

    python -m scripts.measure_fiche_synthese [--json <f>]

Sort en 3 sans rien écrire si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "fiche-synthese-gel.json"
OUT = DOCS / "fiche-synthese.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA.DE", "EOG", "NVO", "CRWD", "TTAN")
#: Protocole §2 — 26 concepts en six rubriques.
RUBRICS: dict[str, tuple[str, ...]] = {
    "identite": ("name", "sector", "country", "currency", "exchange"),
    "cours": ("price", "market_cap", "high_52w", "low_52w"),
    "valorisation": ("pe_trailing", "pe_forward", "pb", "ev_ebitda", "dividend_yield"),
    "qualite": ("roic", "interest_coverage", "net_debt_to_ebitda", "piotroski", "altman_z"),
    "risque": ("volatility_1y", "beta", "max_drawdown"),
    "consensus_actionnaires": (
        "target_mean", "analyst_count", "institutions_pct", "insiders_pct",
    ),
}
#: Protocole §3.
C1_SERVED_MIN = 5
C1_DROP_MAX = 2
C2_MAX_BYTES = 10_240
C3_MAX_REL_GAP = 0.01
C4_MAX_TOOLS = 8


def _compact(obj: Any) -> int:
    """Taille au format SERVI (JSON compact), cf. la doctrine."""
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == []


def rubric_served(concepts: dict[str, Any], names: tuple[str, ...]) -> bool:
    """Servie = au moins la moitié des concepts non nuls ; `0` est une valeur."""
    present = sum(not _empty((concepts.get(n) or {}).get("value")) for n in names)
    return present * 2 >= len(names)


def c1(rows: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for rubric, names in RUBRICS.items():
        served = [s for s in PANEL if rubric_served(rows[s]["concepts"], names)]
        n = len(served)
        verdict = (
            "servie" if n >= C1_SERVED_MIN
            else "retiree" if n <= C1_DROP_MAX
            else "gardee_avec_null"
        )
        missing = {
            s: [
                c for c in names
                if _empty((rows[s]["concepts"].get(c) or {}).get("value"))
            ]
            for s in PANEL
        }
        out[rubric] = {
            "served_on": served, "n": n, "verdict": verdict,
            "null_concepts": {s: m for s, m in missing.items() if m},
        }
    return out


def c2(rows: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for s in PANEL:
        sheet = {
            "symbol": s,
            "concepts": {
                c: rows[s]["concepts"].get(c)
                for names in RUBRICS.values() for c in names
            },
        }
        full = rows[s].get("full_bytes") or {}
        known = [v for v in full.values() if isinstance(v, int)]
        out[s] = {
            "sheet_bytes": _compact(sheet),
            "full_bytes_known": sum(known) if known else None,
            "full_bytes_tools": len(known),
        }
    return out


def c3(rows: dict[str, Any]) -> dict[str, Any]:
    gaps: dict[str, Any] = {}
    for s in PANEL:
        for concept, alts in (rows[s].get("alternatives") or {}).items():
            main = (rows[s]["concepts"].get(concept) or {}).get("value")
            for alt in alts:
                v = alt.get("value")
                if not isinstance(main, (int, float)) or not isinstance(v, (int, float)):
                    continue
                rel = abs(v - main) / abs(main) if main else None
                gaps.setdefault(concept, []).append({
                    "symbol": s, "main": main, "alt": v, "alt_tool": alt.get("tool"),
                    "rel_gap": None if rel is None else round(rel, 6),
                    "over": rel is not None and rel > C3_MAX_REL_GAP,
                })
    return gaps


def c4(rows: dict[str, Any]) -> int:
    tools = {
        (v or {}).get("tool")
        for s in PANEL for v in rows[s]["concepts"].values()
        if (v or {}).get("tool")
    }
    return len(tools)


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    rows = frozen["rows"]
    r1, r2 = c1(rows), c2(rows)
    n_tools = c4(rows)
    c1_pass = all(v["verdict"] == "servie" for v in r1.values())
    c2_pass = all(v["sheet_bytes"] <= C2_MAX_BYTES for v in r2.values())
    surviving = sum(v["verdict"] != "retiree" for v in r1.values())
    decision = (
        "C" if surviving < 3 or not c2_pass
        else "A" if c1_pass
        else "B"
    )
    return {
        "read_at": frozen.get("read_at"),
        "c1": r1, "c1_pass": c1_pass,
        "c2": r2, "c2_pass": c2_pass,
        "c3": c3(rows),
        "c4_tools": n_tools, "c4_over": n_tools > C4_MAX_TOOLS,
        "decision": decision,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(OUT))
    args = ap.parse_args(argv)
    if not FROZEN.exists():
        sys.stderr.write(f"gel absent : {FROZEN.name}\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    Path(args.json).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    sys.stdout.write(
        f"decision {result['decision']} ; C1 {result['c1_pass']} ; "
        f"C2 {result['c2_pass']} ; outils {result['c4_tools']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

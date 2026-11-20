"""Phase 0 de R65-0 : ce que la feuille « 20-F et conversion de devise » ajoute encore.

Protocole : `docs/phase0/rapports-20f-devise.md` (criteres ecrits avant la mesure).

    python -m scripts.measure_rapports_20f_devise     # relit le gel, rend C1 a C4

Le gel `rapports-20f-devise-brut.json` vient du MCP (`ticker_fundamentals_long`) :
le reseau du cloud et du pilote n'atteint pas l'API, donc rien n'est relu en ligne.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "rapports-20f-devise-brut.json"
OUT = ROOT / "rapports-20f-devise.json"

ANNUAL_20F = {"20-F", "20-F/A"}
MIN_YEARS = 8
MIN_CONCEPTS = 30


def evaluate(issuer: dict) -> dict:
    forms = set(issuer["forms"])
    eur = issuer.get("eur_equivalent") or {}
    cur = issuer["currency"]
    years = issuer["years_max"] - issuer["years_min"] + 1
    return {
        "C1_forms_20f_only": forms <= ANNUAL_20F,
        "C2_eur_rate_served": bool(
            eur.get("rate") and eur.get("indicative") is True and cur in eur.get("applies_to_units", [])
        ),
        "C3_depth": years >= MIN_YEARS,
        "C4_concepts": issuer["concepts_with_data"] >= MIN_CONCEPTS,
        "years": years,
        "missing_concepts": issuer["missing_concepts"],
        "series_gaps": issuer.get("series_gaps", {}),
    }


def analyse(raw: dict) -> dict:
    results = {sym: evaluate(v) for sym, v in raw.items()}
    ok = all(
        r[k] for r in results.values() for k in ("C1_forms_20f_only", "C2_eur_rate_served", "C3_depth", "C4_concepts")
    )
    return {"issuers": results, "verdict": "deja_livre_clore_sans_code" if ok else "ecart_a_traiter"}


def main() -> int:
    if not RAW.exists():
        sys.stdout.write("gel absent\n")
        return 3
    out = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

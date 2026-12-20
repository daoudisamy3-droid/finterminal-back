"""D231 : « 1 an » d'une serie hebdomadaire est a 52 semaines, pas 53.

    python -m scripts.measure_variation_hebdo

Rejoue `docs/phase0/variation-hebdo-gel.json` (WALCL, gel du MCP) contre
`build_enriched_indicator`.

Critere ecrit AVANT la lecture : au 2026-12-16 la reference « 1 an » est le
2025-12-17 (364 jours) et la variation vaut +2,94 % ; l'ancienne regle (a ou
avant) prenait le 2025-12-10 (371 jours, +3,22 %).
Sortie 0 si le critere tient, 1 sinon.
"""
import json
import sys
from datetime import date
from pathlib import Path

from app.services.macro_enrichment import (
    build_enriched_indicator,
    find_value_at_or_before,
    shift_months,
)

GEL = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "variation-hebdo-gel.json"


def main() -> int:
    raw = json.loads(GEL.read_text(encoding="utf-8"))["series"]["WALCL"]
    items = [(date.fromisoformat(d), float(v)) for d, v in raw]
    out = build_enriched_indicator(items, is_rate_like=False)
    old = find_value_at_or_before(items, shift_months(items[-1][0], 12))
    old_pct = (items[-1][1] / old[1] - 1) * 100.0
    ref = date.fromisoformat(out["ref_date_1y"])
    sys.stdout.write(
        f"ancienne regle {old[0]} ({(items[-1][0] - old[0]).days} j) {old_pct:+.2f} % ; "
        f"regle du service {ref} ({(items[-1][0] - ref).days} j) {out['change_1y_pct']:+.2f} %\n"
    )
    ok = (
        out["ref_date_1y"] == "2025-12-17"
        and round(out["change_1y_pct"], 2) == 2.94
        and round(old_pct, 2) == 3.22
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

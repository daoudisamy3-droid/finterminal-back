"""D167 — pourquoi la case « émetteur » est vide face au secteur.

Relit le relevé MCP figé à côté et compte, par métrique, les statuts du dernier
exercice. Aucun réseau.

    python -m scripts.measure_cause_societe_secteur
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

FROZEN = Path(__file__).resolve().parents[1] / "docs/phase0/cause-societe-secteur.json"


def main() -> None:
    titres = json.loads(FROZEN.read_text(encoding="utf-8"))["titres"]
    for metric in ("payout_ratio", "fcf_dividend_coverage", "shares_change_pct"):
        counts = Counter(t[metric] for t in titres.values())
        print(f"{metric} sur {len(titres)} : {dict(counts)}")


if __name__ == "__main__":
    main()

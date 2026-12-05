"""D98 — la source que la fiche prête aux parts détenues.

Relit le gel `docs/phase0/source-actionnaires.json` (relevé par le MCP) et
compte les cases où la source écrite sur la fiche n'est pas celle que
`ticker_holders` donne au champ (`data.aggregate.sources`). Hors réseau.

    python -m scripts.measure_source_actionnaires
"""

from __future__ import annotations

import json
from pathlib import Path

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "source-actionnaires.json"


def mismatches(gel: dict) -> list[tuple[str, str, str, str]]:
    return [
        (symbol, concept, cell["sheet_source"], cell["holders_field_source"])
        for symbol, title in gel["titles"].items()
        for concept, cell in title["fields"].items()
        if cell["sheet_source"] != cell["holders_field_source"]
    ]


def main() -> None:
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    wrong = mismatches(gel)
    total = sum(len(t["fields"]) for t in gel["titles"].values())
    print(f"cases lues : {total} ; source fausse : {len(wrong)}")
    for symbol, concept, sheet, field in wrong:
        print(f"{symbol} {concept} : fiche {sheet}, champ {field}")


if __name__ == "__main__":
    main()

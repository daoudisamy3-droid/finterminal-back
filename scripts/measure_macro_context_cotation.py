"""D60 : la carte du portefeuille contredit-elle la page Marches ?

Relit le gel `docs/phase0/macro-context-cotation.json` (les deux reponses
servies a la meme minute). Un symbole est contredit si le cours differe de plus
de 0,05 % ou la variation de plus de 0,05 point.

    python -m scripts.measure_macro_context_cotation
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

FROZEN = Path("docs/phase0/macro-context-cotation.json")


def contradicted(card: dict, page: dict) -> bool:
    price_gap = abs(card["price"] / page["price"] - 1) * 100
    change_gap = abs(card["percent_change"] - page["percent_change"])
    return price_gap > 0.05 or change_gap > 0.05


def main() -> int:
    data = json.loads(FROZEN.read_text(encoding="utf-8"))
    bad = 0
    for symbol, card in data["macro_context"].items():
        page = data["marches"][symbol]
        flag = contradicted(card, page)
        bad += flag
        sys.stdout.write(
            f"{symbol:8} carte {card['price']:>11.2f} {card['percent_change']:+6.2f}"
            f"  page {page['price']:>11.2f} {page['percent_change']:+6.2f}"
            f"  {'CONTREDIT' if flag else 'ok'}\n"
        )
    sys.stdout.write(f"contredits : {bad} / {len(data['macro_context'])}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

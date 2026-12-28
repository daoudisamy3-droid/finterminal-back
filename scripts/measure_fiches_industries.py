"""Lot 3-2b — les libelles d'industrie que `/profile` sert, et ce que les tables en disent.

    python -m scripts.measure_fiches_industries

Relit le gel `docs/phase0/filtre-sectoriel-fiches.json` (fiches lues par le MCP
`ticker_profile`, la production n'etant pas joignable depuis un script : doctrine
« une Phase 0 se mesure par le MCP ») et rend, par source, les libelles vus, ceux
que la table nomme et ceux qu'elle laisse sans activite. Sortie 1 si une fiche
yfinance porte une cle que le screener ne connait pas, ou si un libelle FMP
nomme une activite sans que la table le dise. Aucun verdict.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from app.services import shariah_activities as sa

GEL = Path("docs/phase0/filtre-sectoriel-fiches.json")


def main() -> int:
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    fiches = gel["fiches"]
    fmp = Counter(f["industry"] for f in fiches if f["source"] == "fmp")
    yahoo = [f for f in fiches if f["source"] == "yfinance"]
    bad = 0
    sys.stdout.write(f"fiches : {len(fiches)} (FMP {sum(fmp.values())}, yfinance {len(yahoo)})\n")
    sys.stdout.write(f"libelles FMP : {len(fmp)}\n")
    for label, n in sorted(fmp.items()):
        known = label in sa.FMP_PROFILE_LABELS
        named = label in sa.FMP_PROFILE
        sys.stdout.write(f"  {label:42s} x{n}  connu={known}  rattache={named}\n")
        if not known:
            bad += 1
    for f in yahoo:
        label = sa.yahoo_label_from_key(f["industryKey"])
        sys.stdout.write(f"  yfinance {f['symbol']}: {f['industryKey']} -> {label}\n")
        if label is None:
            bad += 1
    unseen = sorted(sa.FMP_PROFILE_LABELS - set(fmp))
    sys.stdout.write(f"libelles de la table jamais vus dans le gel : {unseen}\n")
    return 1 if bad or unseen else 0


if __name__ == "__main__":
    raise SystemExit(main())

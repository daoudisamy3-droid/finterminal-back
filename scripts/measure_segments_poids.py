"""R35-1a - poids du dernier exercice decoupe, tel que le job l'ecrit, sur la vraie SEC.

    python -m scripts.measure_segments_poids NVO JNJ XOM

Lit le dernier depot annuel de chaque titre par `sec_read` (le job lui-meme),
range par `assemble`, et rend pour l'exercice le plus recent le nombre de faits
et le poids JSON compact selon le nombre de dimensions gardees (1, 2, 3, tout).
N'ecrit rien. Sortie 3 sans contact SEC (`docs/phase0/segments-revenus.md` §6.6).
"""

from __future__ import annotations

import json
import logging
import sys

from app.services.revenue_segments import assemble
from scripts.refresh_presented_statements import _identity
from scripts.refresh_revenue_segments import sec_read


def main(argv: list[str]) -> int:
    if not _identity():
        sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien lu\n")
        return 3
    logging.getLogger("edgar").setLevel(logging.WARNING)
    from edgar import set_identity

    set_identity(_identity())
    for sym in argv:
        years = assemble(sec_read(sym))["fiscal_years"]
        if not years:
            sys.stdout.write(f"{sym} aucun decoupage\n")
            continue
        y = years[0]
        for cap in (1, 2, 3, 99):
            facts = [f for f in y["facts"] if len(f["dimensions"]) <= cap]
            size = len(json.dumps(facts, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
            sys.stdout.write(f"{sym} {y['end']} dims<={cap} {len(facts)} faits {size} octets\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

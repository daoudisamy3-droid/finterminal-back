"""R47-1a - le vrai job contre les gels de R47-0 et R47-0b, en lecture seule.

    python -m scripts.measure_sections_10k_job

Lit, par `sec_list` et `sec_read` du job, les deux derniers 10-K de sept titres
des deux gels et compare la longueur de chaque item a celle du gel, au
caractere. N'ecrit rien. Sortie 3 sans contact SEC pose, 1 au moindre ecart.
Resultat du 2026-11-24 : `docs/phase0/sections-10k.md` §8.
"""

from __future__ import annotations

import json
import logging
import sys

from scripts import measure_sections_10k as r0
from scripts import measure_sections_10k_bornes as r0b

SYMBOLS = ("EOG", "NAVN", "TTAN", "ARDX", "MPWR", "NUE", "AVGO")


def main() -> int:
    if not r0._identity():
        sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse\n")
        return 3
    from edgar import set_identity

    from scripts import refresh_tenk_sections as job

    logging.getLogger("edgar").setLevel(logging.ERROR)
    set_identity(r0._identity())
    raw: dict = {}
    for path in (r0.RAW, r0b.RAW):
        raw.update(json.loads(path.read_text(encoding="utf-8"))["symbols"])
    same = diff = 0
    for sym in SYMBOLS:
        gel = {f["accession_no"]: f for f in raw[sym]["filings"]}
        for f in job.sec_list(sym)["filings"]:
            g = gel.get(f["accession_no"])
            if g is None:
                sys.stdout.write(f"{sym} {f['accession_no']} absent du gel\n")
                continue
            got = job.sec_read(f["accession_no"])["chars"]
            want = {it: c.get("chars") for it, c in g["items"].items()}
            same += got == want
            diff += got != want
            sys.stdout.write(f"{sym} {f['accession_no']} "
                             + ("identique\n" if got == want else f"ECART {got} vs {want}\n"))
    sys.stdout.write(f"identiques {same}, ecarts {diff}\n")
    return 1 if diff else 0


if __name__ == "__main__":
    raise SystemExit(main())

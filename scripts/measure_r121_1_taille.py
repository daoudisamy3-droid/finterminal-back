"""R121-1 — taille servie et temps de calcul de `/fundamentals/as-of`.

Rejouable : `python -m scripts.measure_r121_1_taille` (lit
`mesures/companyfacts.zip`, le bulk SEC du 2026-11-23).

Mesuré au format SERVI (JSON compact, doctrine), au défaut (`years=3`) et au
plafond (`years=10`), sur le panel de R121-0 et sur les plus gros payloads du
bulk que nomme la doctrine (JPM, BAC, BHP, Toyota). Le plafond MCP est 200 Ko.
"""

from __future__ import annotations

import json
import sys
import time
import zipfile

from app.services import xbrl_pit

ZIP = "mesures/companyfacts.zip"
CIKS = {
    "EOG": 821189, "RIO": 863064, "BSX": 885725, "ADBE": 796343, "PODD": 1145197,
    "JPM": 19617, "BAC": 70858, "BHP": 811809, "TM": 1094517, "GE": 40545,
}
AS_OF = "2024-03-15"


def main() -> int:
    zf = zipfile.ZipFile(ZIP)
    worst = 0
    for symbol, cik in CIKS.items():
        facts = json.loads(zf.read(f"CIK{cik:010d}.json"))
        line = [symbol]
        for years in (xbrl_pit.DEFAULT_YEARS, xbrl_pit.MAX_YEARS):
            t0 = time.perf_counter()
            body = xbrl_pit.build(facts, AS_OF, years)
            elapsed = time.perf_counter() - t0
            size = len(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
            worst = max(worst, size)
            line.append(f"years={years} {size / 1024:.1f} Ko {elapsed:.2f} s")
        sys.stdout.write(" | ".join(line) + "\n")
    sys.stdout.write(f"pire cas : {worst / 1024:.1f} Ko\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

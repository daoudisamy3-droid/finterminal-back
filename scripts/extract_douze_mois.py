"""D228 : les douze mois glissants de chaque déposant, sortis UNE fois de l'archive SEC.

    python -m scripts.extract_douze_mois --archive mesures/companyfacts.zip

Aucun réseau. Cinq processus. Protocole : `docs/phase0/multiple-douze-mois.md`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import xbrl_facts as xf  # noqa: E402
from app.services import xbrl_ttm  # noqa: E402

OUT = Path("mesures/douze-mois.json")
WORKERS = 5
RECENT = re.compile(rb'"end":\s*"202[56]-')


def read_one(cik: int, raw: dict[str, Any]) -> dict[str, Any] | None:
    fundamentals = xf.extract_fundamentals(raw)
    concepts = fundamentals["concepts"]
    if fundamentals["taxonomy"] != xf.USGAAP or fundamentals["currency"] != "USD":
        return None
    if not concepts["net_income"]["series"] or concepts["net_income"]["series"][0]["year"] < 2025:
        return None
    assets = concepts["assets"]["series"]
    return {
        "cik": cik, "entity": raw.get("entityName"),
        "assets": assets[0]["value"] if assets else None,
        "annual": {n: (concepts[n]["series"] or [None])[0] for n in xbrl_ttm.TTM_CONCEPTS},
        "ttm": xbrl_ttm.extract_trailing(raw, xf.USGAAP, "USD", concepts),
    }


def read_slice(job: tuple[str, int, int]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    archive, part, parts = job
    counts: Counter[str] = Counter()
    out = []
    with zipfile.ZipFile(archive) as zf:
        for name in sorted(n for n in zf.namelist() if n.startswith("CIK"))[part::parts]:
            counts["files"] += 1
            body = zf.read(name)
            if not RECENT.search(body):
                counts["no_recent_period"] += 1
                continue
            line = read_one(int(Path(name).stem[3:13]), json.loads(body))
            if line is None:
                counts["not_us_gaap_usd_2025"] += 1
                continue
            out.append(line)
    return out, dict(counts)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    args = parser.parse_args()
    started = time.time()
    lines: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    with ProcessPoolExecutor(WORKERS) as pool:
        jobs = [(args.archive, i, WORKERS) for i in range(WORKERS)]
        for part, seen in pool.map(read_slice, jobs):
            lines += part
            counts.update(seen)
    lines.sort(key=lambda r: r["cik"])
    OUT.write_text(json.dumps({"counts": counts, "issuers": lines}), encoding="utf-8")
    sys.stdout.write(f"{dict(counts)} issuers={len(lines)} {time.time() - started:.0f}s\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

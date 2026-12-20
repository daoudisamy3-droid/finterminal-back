"""D224 : les balises de dette de chaque déposant, sorties UNE fois de l'archive SEC.

L'archive (1,4 Go) se relit en un quart d'heure ; ce relevé compact permet de
rejouer `scripts/measure_dette_postes.py` en quelques secondes. Aucun réseau.

    python -m scripts.extract_dette_postes --archive mesures/companyfacts.zip

Cinq processus (poste à huit cœurs). Un fichier qui ne nomme aucune balise de
dette longue, ou aucune clôture depuis 2024, est écarté sur ses octets, compté.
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

from app.services import quality_scores as qs  # noqa: E402
from app.services import xbrl_facts as xf  # noqa: E402

OUT = Path("mesures/dette-postes.json")
WORKERS = 5
MIN_YEAR = 2024
RECENT = re.compile(rb'"end":\s*"202[4-9]-')
LONG_TAGS = (
    "LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations",
    "LongTermBorrowings",
)
TAGS = LONG_TAGS + (
    "LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "DebtCurrent",
    "ShortTermBorrowings", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
    "DebtLongtermAndShorttermCombinedAmount", "DebtInstrumentCarryingAmount",
)
CONCEPTS = (
    "interest_expense", "operating_income", "depreciation_amortization",
    "cash_and_equivalents", "assets", "liabilities", "liabilities_current",
)


def read_one(cik: int, raw: dict[str, Any]) -> dict[str, Any] | None:
    fundamentals = xf.extract_fundamentals(raw)
    currency = fundamentals["currency"]
    if fundamentals["taxonomy"] != xf.USGAAP or not currency:
        return None
    series = qs._Series(fundamentals)
    years = sorted(series.values.get("net_income", {}), reverse=True)
    if not years or years[0] < MIN_YEAR:
        return None
    closings = xf.fiscal_year_ends(raw)
    gaap = raw["facts"]["us-gaap"]
    tags: dict[str, dict[int, list[Any]]] = {}
    for tag in TAGS:
        rows, _ = xf.series_for_tag(gaap, tag, xf.INSTANT, currency, closings=closings)
        if rows:
            tags[tag] = {y: [r["value"], r["end"], r["filed"]] for y, r in rows.items()}
    return {
        "cik": cik, "entity": raw.get("entityName"), "year": years[0],
        "classified": series.has_any("assets_current") or series.has_any("liabilities_current"),
        "tags": tags,
        "concepts": {c: {p["year"]: p["value"] for p in fundamentals["concepts"][c]["series"]}
                     for c in CONCEPTS},
    }


def read_slice(job: tuple[str, int, int]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    archive, part, parts = job
    counts: Counter[str] = Counter()
    out = []
    needles = [f'"{t}"'.encode() for t in LONG_TAGS]
    with zipfile.ZipFile(archive) as zf:
        for name in sorted(n for n in zf.namelist() if n.startswith("CIK"))[part::parts]:
            counts["files"] += 1
            body = zf.read(name)
            if not any(n in body for n in needles):
                counts["no_long_term_debt_tag"] += 1
                continue
            if not RECENT.search(body):
                counts["no_recent_period"] += 1
                continue
            line = read_one(int(Path(name).stem[3:13]), json.loads(body))
            if line is None:
                counts["outside_population"] += 1
                continue
            counts["kept"] += 1
            out.append(line)
    return out, dict(counts)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()
    parts = WORKERS * 8
    lines: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    with ProcessPoolExecutor(WORKERS) as pool:
        for got, seen in pool.map(read_slice, [(str(args.archive), i, parts) for i in range(parts)]):
            lines += got
            counts.update(seen)
    lines.sort(key=lambda r: r["cik"])
    OUT.write_text(json.dumps({"archive": args.archive.name, "counts": dict(counts), "lines": lines}),
                   encoding="utf-8")
    sys.stdout.write(f"{dict(counts)} en {time.monotonic() - started:.0f} s\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
